from __future__ import annotations

import hashlib
import json
import os
import sqlite3
import threading
import uuid
from pathlib import Path
from typing import Any

from .models import (
    ExtractionRun,
    ImportQualitySummary,
    ProtocolChunk,
    ProtocolDocument,
    ProtocolProject,
    ProtocolProjectCreate,
    SourcePointer,
    utc_now_iso,
)


def _json_dump(value: Any) -> str:
    return json.dumps(value, ensure_ascii=False, default=str)


def _json_load(value: Any, default: Any) -> Any:
    if value is None:
        return default
    if not isinstance(value, str):
        return value
    try:
        return json.loads(value)
    except Exception:
        return default


class ProtocolStore:
    """Postgres-first protocol knowledge store with SQLite fallback for tests/dev."""

    def __init__(self, database_url: str = "", sqlite_path: str | Path | None = None, storage_dir: str | Path | None = None) -> None:
        self.database_url = (database_url or "").strip()
        self.kind = "postgres" if self.database_url else "sqlite"
        output_dir = Path(os.environ.get("SHERPA_OUTPUT_DIR") or "output")
        self.sqlite_path = Path(sqlite_path or os.environ.get("SHERPA_PROTOCOL_SQLITE_PATH") or output_dir / "protocol.db")
        self.storage_dir = Path(storage_dir or os.environ.get("SHERPA_PROTOCOL_STORAGE_DIR") or output_dir / "protocol-documents")
        self._lock = threading.Lock()

    @classmethod
    def from_env(cls) -> "ProtocolStore":
        return cls(os.environ.get("DATABASE_URL", ""))

    def _connect(self):
        if self.kind == "postgres":
            import psycopg
            from psycopg.rows import dict_row

            return psycopg.connect(self.database_url, autocommit=False, row_factory=dict_row)
        self.sqlite_path.parent.mkdir(parents=True, exist_ok=True)
        conn = sqlite3.connect(str(self.sqlite_path), timeout=10)
        conn.row_factory = sqlite3.Row
        conn.execute("PRAGMA journal_mode=WAL")
        conn.execute("PRAGMA synchronous=NORMAL")
        return conn

    def _try_enable_vector_extension(self) -> None:
        if self.kind != "postgres":
            return
        try:
            with self._connect() as conn:
                conn.execute("CREATE EXTENSION IF NOT EXISTS vector")
                conn.commit()
        except Exception:
            # pgvector is an enhancement; keyword retrieval remains available.
            return

    def init_schema(self) -> None:
        self._try_enable_vector_extension()
        with self._connect() as conn:
            cur = conn.cursor()
            if self.kind == "postgres":
                json_type = "JSONB"
                text_pk = "TEXT PRIMARY KEY"
            else:
                json_type = "TEXT"
                text_pk = "TEXT PRIMARY KEY"

            cur.execute(
                f"""
                CREATE TABLE IF NOT EXISTS protocol_projects (
                    project_id {text_pk},
                    name TEXT NOT NULL,
                    protocol_type TEXT,
                    current_version TEXT,
                    description TEXT,
                    created_at TEXT,
                    updated_at TEXT
                )
                """
            )
            cur.execute(
                f"""
                CREATE TABLE IF NOT EXISTS protocol_documents (
                    document_id {text_pk},
                    project_id TEXT NOT NULL,
                    filename TEXT NOT NULL,
                    file_type TEXT,
                    file_hash TEXT NOT NULL,
                    storage_path TEXT,
                    source TEXT,
                    version TEXT,
                    import_status TEXT,
                    quality_summary {json_type},
                    duplicate_of TEXT,
                    created_at TEXT,
                    updated_at TEXT
                )
                """
            )
            cur.execute("CREATE INDEX IF NOT EXISTS idx_protocol_documents_project ON protocol_documents(project_id)")
            cur.execute("CREATE INDEX IF NOT EXISTS idx_protocol_documents_hash ON protocol_documents(project_id, file_hash)")
            cur.execute(
                f"""
                CREATE TABLE IF NOT EXISTS protocol_sections (
                    section_id {text_pk},
                    project_id TEXT NOT NULL,
                    document_id TEXT NOT NULL,
                    content TEXT NOT NULL,
                    page INTEGER,
                    chapter_no TEXT,
                    clause_no TEXT,
                    level INTEGER,
                    source_pointer {json_type}
                )
                """
            )
            cur.execute(
                f"""
                CREATE TABLE IF NOT EXISTS protocol_tables (
                    table_id {text_pk},
                    project_id TEXT NOT NULL,
                    document_id TEXT NOT NULL,
                    table_no TEXT,
                    headers {json_type},
                    rows_json {json_type},
                    page INTEGER,
                    unit TEXT,
                    source_pointer {json_type}
                )
                """
            )
            cur.execute(
                f"""
                CREATE TABLE IF NOT EXISTS protocol_chunks (
                    chunk_id {text_pk},
                    project_id TEXT NOT NULL,
                    document_id TEXT NOT NULL,
                    content TEXT NOT NULL,
                    tags {json_type},
                    entity_labels {json_type},
                    source_pointer {json_type},
                    quality {json_type},
                    embedding {json_type}
                )
                """
            )
            cur.execute("CREATE INDEX IF NOT EXISTS idx_protocol_chunks_project ON protocol_chunks(project_id)")
            cur.execute(
                """
                CREATE TABLE IF NOT EXISTS protocol_references (
                    ref_id TEXT PRIMARY KEY,
                    project_id TEXT NOT NULL,
                    from_chunk_id TEXT NOT NULL,
                    to_chunk_id TEXT NOT NULL,
                    ref_type TEXT,
                    evidence TEXT
                )
                """
            )
            cur.execute(
                """
                CREATE TABLE IF NOT EXISTS protocol_terms (
                    term_id TEXT PRIMARY KEY,
                    project_id TEXT NOT NULL,
                    canonical TEXT NOT NULL,
                    alias TEXT NOT NULL,
                    scope TEXT
                )
                """
            )
            cur.execute(
                f"""
                CREATE TABLE IF NOT EXISTS protocol_extractions (
                    run_id {text_pk},
                    project_id TEXT NOT NULL,
                    kind TEXT NOT NULL,
                    status TEXT,
                    input_chunk_ids {json_type},
                    output {json_type},
                    confidence REAL,
                    conflicts {json_type},
                    error TEXT,
                    created_at TEXT
                )
                """
            )
            conn.commit()

    def _row_to_project(self, row: Any) -> ProtocolProject:
        return ProtocolProject(**dict(row))

    def _row_to_document(self, row: Any) -> ProtocolDocument:
        d = dict(row)
        d["quality_summary"] = _json_load(d.get("quality_summary"), {})
        return ProtocolDocument(**d)

    def _row_to_chunk(self, row: Any, score: float = 0.0, related: list[str] | None = None) -> ProtocolChunk:
        d = dict(row)
        d["tags"] = _json_load(d.get("tags"), [])
        d["entity_labels"] = _json_load(d.get("entity_labels"), [])
        d["source_pointer"] = _json_load(d.get("source_pointer"), {})
        d["quality"] = _json_load(d.get("quality"), {})
        d["score"] = score
        d["related_chunks"] = related or []
        return ProtocolChunk(**d)

    def create_project(self, data: ProtocolProjectCreate) -> ProtocolProject:
        now = utc_now_iso()
        project = ProtocolProject(
            project_id=f"proto_{uuid.uuid4().hex}",
            name=data.name.strip(),
            protocol_type=data.protocol_type.strip(),
            current_version=data.current_version.strip(),
            description=data.description.strip(),
            created_at=now,
            updated_at=now,
        )
        with self._lock, self._connect() as conn:
            conn.execute(
                "INSERT INTO protocol_projects VALUES (?, ?, ?, ?, ?, ?, ?)" if self.kind == "sqlite" else
                "INSERT INTO protocol_projects VALUES (%s, %s, %s, %s, %s, %s, %s)",
                (
                    project.project_id,
                    project.name,
                    project.protocol_type,
                    project.current_version,
                    project.description,
                    project.created_at,
                    project.updated_at,
                ),
            )
            conn.commit()
        return project

    def list_projects(self) -> list[ProtocolProject]:
        with self._connect() as conn:
            rows = conn.execute("SELECT * FROM protocol_projects ORDER BY created_at DESC").fetchall()
        return [self._row_to_project(r) for r in rows]

    def get_project(self, project_id: str) -> ProtocolProject | None:
        q = "SELECT * FROM protocol_projects WHERE project_id = ?" if self.kind == "sqlite" else "SELECT * FROM protocol_projects WHERE project_id = %s"
        with self._connect() as conn:
            row = conn.execute(q, (project_id,)).fetchone()
        return self._row_to_project(row) if row else None

    def create_document(
        self,
        *,
        project_id: str,
        filename: str,
        content: bytes,
        version: str = "",
        source: str = "",
    ) -> ProtocolDocument:
        digest = hashlib.sha256(content).hexdigest()
        suffix = Path(filename).suffix.lower().lstrip(".") or "txt"
        now = utc_now_iso()
        existing = self.find_document_by_hash(project_id, digest)
        document_id = f"doc_{uuid.uuid4().hex}"
        status = "duplicate" if existing else "pending"
        duplicate_of = existing.document_id if existing else None
        quality = ImportQualitySummary(duplicate_of=duplicate_of)
        self.storage_dir.mkdir(parents=True, exist_ok=True)
        storage_path = self.storage_dir / project_id / f"{document_id}_{Path(filename).name}"
        storage_path.parent.mkdir(parents=True, exist_ok=True)
        storage_path.write_bytes(content)
        doc = ProtocolDocument(
            document_id=document_id,
            project_id=project_id,
            filename=filename,
            file_type=suffix,
            file_hash=digest,
            storage_path=str(storage_path),
            source=source,
            version=version,
            import_status=status,
            quality_summary=quality,
            duplicate_of=duplicate_of,
            created_at=now,
            updated_at=now,
        )
        q = (
            "INSERT INTO protocol_documents VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)"
            if self.kind == "sqlite"
            else "INSERT INTO protocol_documents VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s::jsonb, %s, %s, %s)"
        )
        with self._lock, self._connect() as conn:
            conn.execute(
                q,
                (
                    doc.document_id,
                    doc.project_id,
                    doc.filename,
                    doc.file_type,
                    doc.file_hash,
                    doc.storage_path,
                    doc.source,
                    doc.version,
                    doc.import_status,
                    _json_dump(doc.quality_summary.model_dump()),
                    doc.duplicate_of,
                    doc.created_at,
                    doc.updated_at,
                ),
            )
            conn.commit()
        return doc

    def find_document_by_hash(self, project_id: str, digest: str) -> ProtocolDocument | None:
        q = (
            "SELECT * FROM protocol_documents WHERE project_id = ? AND file_hash = ? AND import_status <> 'duplicate' ORDER BY created_at ASC LIMIT 1"
            if self.kind == "sqlite"
            else "SELECT * FROM protocol_documents WHERE project_id = %s AND file_hash = %s AND import_status <> 'duplicate' ORDER BY created_at ASC LIMIT 1"
        )
        with self._connect() as conn:
            row = conn.execute(q, (project_id, digest)).fetchone()
        return self._row_to_document(row) if row else None

    def get_document(self, document_id: str) -> ProtocolDocument | None:
        q = "SELECT * FROM protocol_documents WHERE document_id = ?" if self.kind == "sqlite" else "SELECT * FROM protocol_documents WHERE document_id = %s"
        with self._connect() as conn:
            row = conn.execute(q, (document_id,)).fetchone()
        return self._row_to_document(row) if row else None

    def list_documents(self, project_id: str) -> list[ProtocolDocument]:
        q = "SELECT * FROM protocol_documents WHERE project_id = ? ORDER BY created_at DESC" if self.kind == "sqlite" else "SELECT * FROM protocol_documents WHERE project_id = %s ORDER BY created_at DESC"
        with self._connect() as conn:
            rows = conn.execute(q, (project_id,)).fetchall()
        return [self._row_to_document(r) for r in rows]

    def update_document_status(self, document_id: str, status: str, quality: ImportQualitySummary) -> ProtocolDocument:
        now = utc_now_iso()
        q = (
            "UPDATE protocol_documents SET import_status = ?, quality_summary = ?, updated_at = ? WHERE document_id = ?"
            if self.kind == "sqlite"
            else "UPDATE protocol_documents SET import_status = %s, quality_summary = %s::jsonb, updated_at = %s WHERE document_id = %s"
        )
        with self._lock, self._connect() as conn:
            conn.execute(q, (status, _json_dump(quality.model_dump()), now, document_id))
            conn.commit()
        doc = self.get_document(document_id)
        if doc is None:
            raise KeyError(document_id)
        return doc

    def replace_document_parse_results(
        self,
        *,
        document: ProtocolDocument,
        sections: list[dict[str, Any]],
        tables: list[dict[str, Any]],
    ) -> None:
        with self._lock, self._connect() as conn:
            param = "?" if self.kind == "sqlite" else "%s"
            conn.execute(f"DELETE FROM protocol_sections WHERE document_id = {param}", (document.document_id,))
            conn.execute(f"DELETE FROM protocol_tables WHERE document_id = {param}", (document.document_id,))
            section_q = (
                "INSERT INTO protocol_sections VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)"
                if self.kind == "sqlite"
                else "INSERT INTO protocol_sections VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s::jsonb)"
            )
            for item in sections:
                conn.execute(
                    section_q,
                    (
                        item["section_id"],
                        document.project_id,
                        document.document_id,
                        item["content"],
                        item.get("page"),
                        item.get("chapter_no", ""),
                        item.get("clause_no", ""),
                        int(item.get("level") or 1),
                        _json_dump(item.get("source_pointer", {})),
                    ),
                )
            table_q = (
                "INSERT INTO protocol_tables VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)"
                if self.kind == "sqlite"
                else "INSERT INTO protocol_tables VALUES (%s, %s, %s, %s, %s::jsonb, %s::jsonb, %s, %s, %s::jsonb)"
            )
            for item in tables:
                conn.execute(
                    table_q,
                    (
                        item["table_id"],
                        document.project_id,
                        document.document_id,
                        item.get("table_no", ""),
                        _json_dump(item.get("headers", [])),
                        _json_dump(item.get("rows", [])),
                        item.get("page"),
                        item.get("unit", ""),
                        _json_dump(item.get("source_pointer", {})),
                    ),
                )
            conn.commit()

    def get_sections_and_tables(self, project_id: str) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
        q_sections = "SELECT * FROM protocol_sections WHERE project_id = ?" if self.kind == "sqlite" else "SELECT * FROM protocol_sections WHERE project_id = %s"
        q_tables = "SELECT * FROM protocol_tables WHERE project_id = ?" if self.kind == "sqlite" else "SELECT * FROM protocol_tables WHERE project_id = %s"
        with self._connect() as conn:
            sections = [dict(r) for r in conn.execute(q_sections, (project_id,)).fetchall()]
            tables = [dict(r) for r in conn.execute(q_tables, (project_id,)).fetchall()]
        for row in sections:
            row["source_pointer"] = _json_load(row.get("source_pointer"), {})
        for row in tables:
            row["headers"] = _json_load(row.get("headers"), [])
            row["rows"] = _json_load(row.get("rows_json") or row.get("rows"), [])
            row["source_pointer"] = _json_load(row.get("source_pointer"), {})
        return sections, tables

    def replace_project_chunks(
        self,
        project_id: str,
        chunks: list[ProtocolChunk],
        terms: list[dict[str, str]],
        references: list[dict[str, str]],
    ) -> None:
        with self._lock, self._connect() as conn:
            param = "?" if self.kind == "sqlite" else "%s"
            for table in ("protocol_chunks", "protocol_terms", "protocol_references"):
                conn.execute(f"DELETE FROM {table} WHERE project_id = {param}", (project_id,))
            chunk_q = (
                "INSERT INTO protocol_chunks VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)"
                if self.kind == "sqlite"
                else "INSERT INTO protocol_chunks VALUES (%s, %s, %s, %s, %s::jsonb, %s::jsonb, %s::jsonb, %s::jsonb, %s::jsonb)"
            )
            for chunk in chunks:
                conn.execute(
                    chunk_q,
                    (
                        chunk.chunk_id,
                        chunk.project_id,
                        chunk.document_id,
                        chunk.content,
                        _json_dump(chunk.tags),
                        _json_dump(chunk.entity_labels),
                        _json_dump(chunk.source_pointer.model_dump()),
                        _json_dump(chunk.quality),
                        _json_dump([]),
                    ),
                )
            term_q = "INSERT INTO protocol_terms VALUES (?, ?, ?, ?, ?)" if self.kind == "sqlite" else "INSERT INTO protocol_terms VALUES (%s, %s, %s, %s, %s)"
            for term in terms:
                conn.execute(term_q, (f"term_{uuid.uuid4().hex}", project_id, term["canonical"], term["alias"], term.get("scope", "")))
            ref_q = "INSERT INTO protocol_references VALUES (?, ?, ?, ?, ?, ?)" if self.kind == "sqlite" else "INSERT INTO protocol_references VALUES (%s, %s, %s, %s, %s, %s)"
            for ref in references:
                conn.execute(ref_q, (f"ref_{uuid.uuid4().hex}", project_id, ref["from_chunk_id"], ref["to_chunk_id"], ref.get("ref_type", ""), ref.get("evidence", "")))
            conn.commit()

    def list_chunks(self, project_id: str) -> list[ProtocolChunk]:
        q = "SELECT * FROM protocol_chunks WHERE project_id = ?" if self.kind == "sqlite" else "SELECT * FROM protocol_chunks WHERE project_id = %s"
        with self._connect() as conn:
            rows = conn.execute(q, (project_id,)).fetchall()
        return [self._row_to_chunk(r) for r in rows]

    def list_terms(self, project_id: str) -> list[dict[str, str]]:
        q = "SELECT canonical, alias, scope FROM protocol_terms WHERE project_id = ?" if self.kind == "sqlite" else "SELECT canonical, alias, scope FROM protocol_terms WHERE project_id = %s"
        with self._connect() as conn:
            return [dict(r) for r in conn.execute(q, (project_id,)).fetchall()]

    def related_chunk_ids(self, project_id: str, chunk_id: str) -> list[str]:
        q = (
            "SELECT to_chunk_id FROM protocol_references WHERE project_id = ? AND from_chunk_id = ?"
            if self.kind == "sqlite"
            else "SELECT to_chunk_id FROM protocol_references WHERE project_id = %s AND from_chunk_id = %s"
        )
        with self._connect() as conn:
            rows = conn.execute(q, (project_id, chunk_id)).fetchall()
        return [str(dict(r).get("to_chunk_id") or "") for r in rows]

    def create_extraction(self, run: ExtractionRun) -> ExtractionRun:
        q = (
            "INSERT INTO protocol_extractions VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)"
            if self.kind == "sqlite"
            else "INSERT INTO protocol_extractions VALUES (%s, %s, %s, %s, %s::jsonb, %s::jsonb, %s, %s::jsonb, %s, %s)"
        )
        with self._lock, self._connect() as conn:
            conn.execute(
                q,
                (
                    run.run_id,
                    run.project_id,
                    run.kind,
                    run.status,
                    _json_dump(run.input_chunk_ids),
                    _json_dump(run.output),
                    run.confidence,
                    _json_dump([c.model_dump() for c in run.conflicts]),
                    run.error,
                    run.created_at,
                ),
            )
            conn.commit()
        return run

    def get_extraction(self, run_id: str) -> ExtractionRun | None:
        q = "SELECT * FROM protocol_extractions WHERE run_id = ?" if self.kind == "sqlite" else "SELECT * FROM protocol_extractions WHERE run_id = %s"
        with self._connect() as conn:
            row = conn.execute(q, (run_id,)).fetchone()
        if not row:
            return None
        d = dict(row)
        d["input_chunk_ids"] = _json_load(d.get("input_chunk_ids"), [])
        d["output"] = _json_load(d.get("output"), {})
        d["conflicts"] = _json_load(d.get("conflicts"), [])
        return ExtractionRun(**d)
