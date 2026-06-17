from __future__ import annotations

import re
from typing import Any

from .models import ProtocolChunk, SourcePointer


_FIELD_RE = re.compile(r"(?i)\b([A-Za-z_][A-Za-z0-9_]{2,})\b")
_ERROR_RE = re.compile(r"(?i)(error|err|错误|异常|失败|0x[0-9a-f]+|\b\d{3,5}\b)")
_STATE_RE = re.compile(r"(?i)(state|status|状态|idle|init|open|closed|auth|handshake|connected|disconnect)")
_TIMER_RE = re.compile(r"(?i)(timeout|timer|定时器|超时|重传)")
_CHECKSUM_RE = re.compile(r"(?i)(crc|checksum|校验|签名|hash|digest)")
_REF_RE = re.compile(r"(?i)(?:see|refer to|参见|见|参考)\s*(?:section|clause|table|表|条款)?\s*([A-Za-z0-9_.-]+)")


def _labels(text: str, tags: list[str]) -> list[str]:
    labels = set()
    if "table" in tags:
        labels.add("table")
    if _ERROR_RE.search(text):
        labels.add("error_code")
    if _STATE_RE.search(text):
        labels.add("state")
    if _TIMER_RE.search(text):
        labels.add("timer")
    if _CHECKSUM_RE.search(text):
        labels.add("checksum")
    for name in _FIELD_RE.findall(text):
        if "_" in name or name.lower().endswith(("id", "len", "type", "code", "flag")):
            labels.add("field")
            break
    return sorted(labels)


def build_project_chunks(
    project_id: str,
    sections: list[dict[str, Any]],
    tables: list[dict[str, Any]],
) -> tuple[list[ProtocolChunk], list[dict[str, str]], list[dict[str, str]]]:
    chunks: list[ProtocolChunk] = []
    terms: dict[tuple[str, str], dict[str, str]] = {}
    lookup: dict[str, str] = {}

    for idx, section in enumerate(sections, start=1):
        sp = section.get("source_pointer") or {}
        text = str(section.get("content") or "").strip()
        if not text:
            continue
        chunk_id = f"chk_{section.get('document_id')}_s{idx}"
        pointer = SourcePointer(**sp)
        chunk = ProtocolChunk(
            chunk_id=chunk_id,
            project_id=project_id,
            document_id=str(section.get("document_id") or pointer.document_id),
            content=text,
            tags=["section"] + (["clause"] if section.get("clause_no") else []),
            entity_labels=_labels(text, ["section"]),
            source_pointer=pointer,
            quality={"length": len(text), "level": int(section.get("level") or 1)},
        )
        chunks.append(chunk)
        if pointer.clause_no:
            lookup[pointer.clause_no.lower()] = chunk_id
        if pointer.chapter_no:
            lookup[pointer.chapter_no.lower()] = chunk_id

    for table in tables:
        rows = table.get("rows") or []
        headers = [str(x) for x in (table.get("headers") or [])]
        for row_idx, row in enumerate(rows, start=1):
            text = " | ".join(f"{k}: {v}" for k, v in dict(row).items() if str(v).strip())
            if not text:
                continue
            sp = dict(table.get("source_pointer") or {})
            sp["row_no"] = row_idx
            pointer = SourcePointer(**sp)
            table_no = str(table.get("table_no") or pointer.table_no or "")
            chunk_id = f"chk_{table.get('document_id')}_t{table_no}_{row_idx}"
            content = f"Table {table_no} row {row_idx}: {text}"
            chunk = ProtocolChunk(
                chunk_id=chunk_id,
                project_id=project_id,
                document_id=str(table.get("document_id") or pointer.document_id),
                content=content,
                tags=["table", "row"],
                entity_labels=_labels(content, ["table"]),
                source_pointer=pointer,
                quality={"headers": headers, "length": len(content)},
            )
            chunks.append(chunk)
            if table_no:
                lookup[table_no.lower()] = chunk_id
            for k, v in dict(row).items():
                key = str(k).strip()
                value = str(v).strip()
                if key and value and len(value) <= 64:
                    terms.setdefault((value.lower(), key.lower()), {"canonical": value, "alias": key, "scope": table_no})

    references: list[dict[str, str]] = []
    for chunk in chunks:
        for ref in _REF_RE.findall(chunk.content):
            target = lookup.get(ref.lower())
            if target and target != chunk.chunk_id:
                references.append(
                    {
                        "from_chunk_id": chunk.chunk_id,
                        "to_chunk_id": target,
                        "ref_type": "cross_reference",
                        "evidence": ref,
                    }
                )

    return chunks, list(terms.values()), references
