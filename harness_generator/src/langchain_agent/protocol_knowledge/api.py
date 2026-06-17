from __future__ import annotations

import base64
import uuid
from pathlib import Path
from typing import Any

from fastapi import APIRouter, HTTPException, Request

from .chunking import build_project_chunks
from .extraction import extract_protocol_fsm, extract_protocol_grammar
from .middleware import build_task_package
from .models import (
    DocumentUploadRequest,
    ImportFailure,
    ImportQualitySummary,
    ProtocolProjectCreate,
    TaskPackageRequest,
)
from .parsers import parse_document
from .retrieval import ProtocolRetriever
from .store import ProtocolStore


router = APIRouter(prefix="/api/protocol", tags=["protocol"])


def init_protocol_store(app: Any) -> ProtocolStore:
    store = ProtocolStore.from_env()
    store.init_schema()
    app.state.protocol_store = store
    return store


def _store(request: Request) -> ProtocolStore:
    store = getattr(request.app.state, "protocol_store", None)
    if store is None:
        store = init_protocol_store(request.app)
    return store


@router.post("/projects")
def create_project(payload: ProtocolProjectCreate, request: Request):
    if not payload.name.strip():
        raise HTTPException(status_code=400, detail="project name is required")
    return _store(request).create_project(payload).model_dump()


@router.get("/projects")
def list_projects(request: Request):
    return {"items": [p.model_dump() for p in _store(request).list_projects()]}


@router.post("/projects/{project_id}/documents")
def upload_document(project_id: str, payload: DocumentUploadRequest, request: Request):
    store = _store(request)
    if store.get_project(project_id) is None:
        raise HTTPException(status_code=404, detail="protocol project not found")
    try:
        content = base64.b64decode(payload.content_base64, validate=True)
    except Exception:
        raise HTTPException(status_code=400, detail="content_base64 is not valid base64") from None
    if not payload.filename.strip():
        raise HTTPException(status_code=400, detail="filename is required")
    if not content:
        raise HTTPException(status_code=400, detail="uploaded document is empty")
    doc = store.create_document(
        project_id=project_id,
        filename=payload.filename,
        content=content,
        version=payload.version,
        source=payload.source,
    )
    return doc.model_dump()


@router.get("/projects/{project_id}/documents")
def list_project_documents(project_id: str, request: Request):
    store = _store(request)
    if store.get_project(project_id) is None:
        raise HTTPException(status_code=404, detail="protocol project not found")
    return {"items": [doc.model_dump() for doc in store.list_documents(project_id)]}


@router.get("/documents/{document_id}")
def get_document(document_id: str, request: Request):
    doc = _store(request).get_document(document_id)
    if doc is None:
        raise HTTPException(status_code=404, detail="protocol document not found")
    return doc.model_dump()


@router.get("/documents/{document_id}/quality")
def get_document_quality(document_id: str, request: Request):
    doc = _store(request).get_document(document_id)
    if doc is None:
        raise HTTPException(status_code=404, detail="protocol document not found")
    return doc.quality_summary.model_dump()


@router.post("/documents/{document_id}/parse")
def parse_protocol_document(document_id: str, request: Request):
    store = _store(request)
    doc = store.get_document(document_id)
    if doc is None:
        raise HTTPException(status_code=404, detail="protocol document not found")
    if doc.import_status == "duplicate":
        return doc.model_dump()
    path = Path(doc.storage_path)
    if not path.is_file():
        quality = ImportQualitySummary(
            failed=[ImportFailure(code="stored_file_missing", message=f"Stored file not found: {doc.storage_path}")]
        )
        return store.update_document_status(document_id, "failed", quality).model_dump()
    parsed = parse_document(path, doc.file_type)
    sections: list[dict[str, Any]] = []
    for item in parsed.sections:
        sp = {
            "document_id": doc.document_id,
            "document_name": doc.filename,
            "page": item.page,
            "chapter_no": item.chapter_no,
            "clause_no": item.clause_no,
        }
        sections.append(
            {
                "section_id": f"sec_{uuid.uuid4().hex}",
                "content": item.text,
                "page": item.page,
                "chapter_no": item.chapter_no,
                "clause_no": item.clause_no,
                "level": item.level,
                "source_pointer": sp,
            }
        )
    tables: list[dict[str, Any]] = []
    for item in parsed.tables:
        sp = {
            "document_id": doc.document_id,
            "document_name": doc.filename,
            "page": item.page,
            "table_no": item.table_no,
        }
        tables.append(
            {
                "table_id": f"tbl_{uuid.uuid4().hex}",
                "table_no": item.table_no,
                "headers": item.headers,
                "rows": item.rows,
                "page": item.page,
                "unit": item.unit,
                "source_pointer": sp,
            }
        )
    store.replace_document_parse_results(document=doc, sections=sections, tables=tables)
    quality = ImportQualitySummary(
        page_count=parsed.page_count,
        section_count=len(sections),
        table_count=len(tables),
        key_item_count=sum(len(t.get("rows", [])) for t in tables),
        failed=parsed.failures,
        parser=parsed.parser,
    )
    status = "failed" if parsed.failures and not sections and not tables else "parsed"
    updated = store.update_document_status(document_id, status, quality)
    _rebuild_chunks(store, doc.project_id)
    updated = store.get_document(document_id) or updated
    return updated.model_dump()


def _rebuild_chunks(store: ProtocolStore, project_id: str):
    sections, tables = store.get_sections_and_tables(project_id)
    chunks, terms, references = build_project_chunks(project_id, sections, tables)
    store.replace_project_chunks(project_id, chunks, terms, references)
    for doc in store.list_documents(project_id):
        if doc.import_status == "parsed":
            quality = doc.quality_summary
            quality.chunk_count = len([c for c in chunks if c.document_id == doc.document_id])
            store.update_document_status(doc.document_id, "parsed", quality)
    return chunks


@router.post("/projects/{project_id}/chunks/rebuild")
def rebuild_chunks(project_id: str, request: Request):
    store = _store(request)
    if store.get_project(project_id) is None:
        raise HTTPException(status_code=404, detail="protocol project not found")
    chunks = _rebuild_chunks(store, project_id)
    return {"ok": True, "chunk_count": len(chunks)}


@router.get("/projects/{project_id}/chunks/search")
def search_chunks(project_id: str, request: Request, q: str = "", top_k: int = 8):
    store = _store(request)
    if store.get_project(project_id) is None:
        raise HTTPException(status_code=404, detail="protocol project not found")
    response = ProtocolRetriever(store).search(project_id, q, top_k=top_k)
    return response.model_dump()


@router.post("/projects/{project_id}/extract/grammar")
def extract_grammar(project_id: str, request: Request):
    store = _store(request)
    if store.get_project(project_id) is None:
        raise HTTPException(status_code=404, detail="protocol project not found")
    chunks = ProtocolRetriever(store).broad_context(project_id, "field error checksum length payload code state", limit=80)
    run = extract_protocol_grammar(project_id, chunks)
    store.create_extraction(run)
    return run.model_dump()


@router.post("/projects/{project_id}/extract/fsm")
def extract_fsm(project_id: str, request: Request):
    store = _store(request)
    if store.get_project(project_id) is None:
        raise HTTPException(status_code=404, detail="protocol project not found")
    chunks = ProtocolRetriever(store).broad_context(project_id, "state status transition timeout handshake auth close", limit=80)
    run = extract_protocol_fsm(project_id, chunks)
    store.create_extraction(run)
    return run.model_dump()


@router.get("/extractions/{run_id}")
def get_extraction(run_id: str, request: Request):
    run = _store(request).get_extraction(run_id)
    if run is None:
        raise HTTPException(status_code=404, detail="protocol extraction not found")
    return run.model_dump()


@router.post("/projects/{project_id}/task-package")
def create_task_package(project_id: str, payload: TaskPackageRequest, request: Request):
    store = _store(request)
    if store.get_project(project_id) is None:
        raise HTTPException(status_code=404, detail="protocol project not found")
    return build_task_package(store, project_id, payload).model_dump()
