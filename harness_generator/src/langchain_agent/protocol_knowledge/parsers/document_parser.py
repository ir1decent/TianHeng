from __future__ import annotations

import csv
import json
import re
import shutil
import subprocess
import tempfile
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from ..models import ImportFailure


@dataclass
class ParsedSection:
    text: str
    page: int | None = None
    chapter_no: str = ""
    clause_no: str = ""
    level: int = 1


@dataclass
class ParsedTable:
    table_no: str
    headers: list[str]
    rows: list[dict[str, Any]]
    page: int | None = None
    unit: str = ""


@dataclass
class ParsedDocument:
    page_count: int = 0
    sections: list[ParsedSection] = field(default_factory=list)
    tables: list[ParsedTable] = field(default_factory=list)
    failures: list[ImportFailure] = field(default_factory=list)
    parser: str = ""


_SECTION_RE = re.compile(r"^\s*((?:\d+\.)+\d*|第[一二三四五六七八九十百千0-9]+[章节条])\s*(.*)$")
_SUPPORTED_TEXT_SUFFIXES = {".txt", ".md", ".rst", ".csv", ".json", ".xml", ".yaml", ".yml"}
_OFFICE_SUFFIXES = {".doc", ".docx", ".wps", ".wpt", ".et"}


def _detect_section(line: str) -> tuple[str, int]:
    match = _SECTION_RE.match(line or "")
    if not match:
        return "", 1
    no = match.group(1).strip().rstrip(".")
    level = max(1, no.count(".") + 1 if re.match(r"^\d", no) else 1)
    return no, level


def _sections_from_text(text: str, *, page: int | None = None) -> list[ParsedSection]:
    lines = [ln.rstrip() for ln in (text or "").splitlines()]
    out: list[ParsedSection] = []
    buf: list[str] = []
    current_no = ""
    current_level = 1

    def flush() -> None:
        nonlocal buf
        body = "\n".join(x for x in buf if x.strip()).strip()
        if body:
            out.append(ParsedSection(text=body, page=page, chapter_no=current_no, clause_no=current_no, level=current_level))
        buf = []

    for line in lines:
        no, level = _detect_section(line)
        if no and buf:
            flush()
            current_no = no
            current_level = level
        elif no:
            current_no = no
            current_level = level
        buf.append(line)
    flush()
    if not out and text.strip():
        out.append(ParsedSection(text=text.strip(), page=page, level=1))
    return out


def _parse_text(path: Path) -> ParsedDocument:
    text = path.read_text(encoding="utf-8", errors="replace")
    tables: list[ParsedTable] = []
    if path.suffix.lower() == ".csv":
        with path.open("r", encoding="utf-8", errors="replace", newline="") as fh:
            rows = list(csv.DictReader(fh))
        headers = list(rows[0].keys()) if rows else []
        tables.append(ParsedTable(table_no="csv-1", headers=headers, rows=rows, page=1))
    elif path.suffix.lower() == ".json":
        try:
            parsed = json.loads(text)
            if isinstance(parsed, list) and parsed and isinstance(parsed[0], dict):
                tables.append(ParsedTable(table_no="json-1", headers=list(parsed[0].keys()), rows=parsed, page=1))
        except Exception:
            pass
    return ParsedDocument(
        page_count=1,
        sections=_sections_from_text(text, page=1),
        tables=tables,
        parser="text",
    )


def _parse_pdf(path: Path) -> ParsedDocument:
    failures: list[ImportFailure] = []
    sections: list[ParsedSection] = []
    tables: list[ParsedTable] = []
    page_count = 0

    try:
        import fitz  # type: ignore

        with fitz.open(str(path)) as doc:
            page_count = len(doc)
            for idx, page in enumerate(doc, start=1):
                text = page.get_text("text") or ""
                sections.extend(_sections_from_text(text, page=idx))
    except Exception as exc:
        failures.append(ImportFailure(code="pdf_text_parse_failed", message=str(exc)))

    try:
        import pdfplumber  # type: ignore

        with pdfplumber.open(str(path)) as pdf:
            page_count = page_count or len(pdf.pages)
            table_idx = 0
            for page_idx, page in enumerate(pdf.pages, start=1):
                for raw_table in page.extract_tables() or []:
                    if not raw_table:
                        continue
                    header = [str(x or "").strip() for x in raw_table[0]]
                    rows: list[dict[str, Any]] = []
                    for raw_row in raw_table[1:]:
                        row = {header[i] or f"col_{i + 1}": str(raw_row[i] or "").strip() for i in range(min(len(header), len(raw_row)))}
                        if any(row.values()):
                            rows.append(row)
                    if rows:
                        table_idx += 1
                        tables.append(ParsedTable(table_no=f"T{table_idx}", headers=header, rows=rows, page=page_idx))
    except Exception as exc:
        failures.append(ImportFailure(code="pdf_table_parse_degraded", message=str(exc)))

    return ParsedDocument(
        page_count=page_count,
        sections=sections,
        tables=tables,
        failures=failures,
        parser="pdf",
    )


def _parse_docx(path: Path) -> ParsedDocument:
    try:
        import docx  # type: ignore
    except Exception as exc:
        return ParsedDocument(
            failures=[ImportFailure(code="docx_dependency_missing", message=str(exc))],
            parser="docx",
        )

    document = docx.Document(str(path))
    text = "\n".join(p.text for p in document.paragraphs if p.text and p.text.strip())
    tables: list[ParsedTable] = []
    for idx, table in enumerate(document.tables, start=1):
        rows = []
        headers = [cell.text.strip() for cell in table.rows[0].cells] if table.rows else []
        for raw in table.rows[1:]:
            values = [cell.text.strip() for cell in raw.cells]
            row = {headers[i] or f"col_{i + 1}": values[i] for i in range(min(len(headers), len(values)))}
            if any(row.values()):
                rows.append(row)
        if rows:
            tables.append(ParsedTable(table_no=f"T{idx}", headers=headers, rows=rows, page=None))
    return ParsedDocument(page_count=0, sections=_sections_from_text(text), tables=tables, parser="docx")


def _convert_office_to_docx(path: Path) -> Path | None:
    soffice = shutil.which("soffice") or shutil.which("libreoffice")
    if not soffice:
        return None
    tmpdir = Path(tempfile.mkdtemp(prefix="protocol-office-"))
    subprocess.run(
        [soffice, "--headless", "--convert-to", "docx", "--outdir", str(tmpdir), str(path)],
        check=False,
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
        timeout=60,
    )
    converted = tmpdir / f"{path.stem}.docx"
    return converted if converted.is_file() else None


def parse_document(path: str | Path, file_type: str = "") -> ParsedDocument:
    p = Path(path)
    suffix = (file_type or p.suffix.lower().lstrip(".")).lower()
    dot_suffix = f".{suffix}" if suffix else p.suffix.lower()
    if dot_suffix in _SUPPORTED_TEXT_SUFFIXES:
        return _parse_text(p)
    if dot_suffix == ".pdf":
        return _parse_pdf(p)
    if dot_suffix == ".docx":
        return _parse_docx(p)
    if dot_suffix in _OFFICE_SUFFIXES:
        converted = _convert_office_to_docx(p)
        if converted:
            parsed = _parse_docx(converted)
            parsed.parser = "libreoffice-docx"
            return parsed
        return ParsedDocument(
            failures=[ImportFailure(code="office_conversion_unavailable", message="LibreOffice/soffice is not available or conversion failed")],
            parser="office-conversion",
        )
    try:
        return _parse_text(p)
    except Exception as exc:
        return ParsedDocument(
            failures=[ImportFailure(code="unsupported_format", message=f"Unsupported file type {dot_suffix}: {exc}")],
            parser="unknown",
        )
