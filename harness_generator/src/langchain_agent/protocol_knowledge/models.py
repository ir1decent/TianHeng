from __future__ import annotations

from datetime import datetime, timezone
from typing import Any, Literal

from pydantic import BaseModel, Field


def utc_now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


JsonDict = dict[str, Any]


class EvidenceRef(BaseModel):
    document_id: str
    document_name: str = ""
    page: int | None = None
    section_no: str = ""
    clause_no: str = ""
    table_no: str = ""
    row_no: int | None = None
    chunk_id: str = ""
    quote: str = ""


class ConflictItem(BaseModel):
    field: str = ""
    message: str
    sources: list[EvidenceRef] = Field(default_factory=list)
    priority: Literal["low", "medium", "high"] = "medium"


class ProtocolProjectCreate(BaseModel):
    name: str
    protocol_type: str = ""
    current_version: str = ""
    description: str = ""


class ProtocolProject(BaseModel):
    project_id: str
    name: str
    protocol_type: str = ""
    current_version: str = ""
    description: str = ""
    created_at: str = Field(default_factory=utc_now_iso)
    updated_at: str = Field(default_factory=utc_now_iso)


class DocumentUploadRequest(BaseModel):
    filename: str
    content_base64: str
    source: str = ""
    version: str = ""


class ImportFailure(BaseModel):
    code: str
    message: str
    page: int | None = None
    locator: str = ""


class ImportQualitySummary(BaseModel):
    page_count: int = 0
    section_count: int = 0
    table_count: int = 0
    key_item_count: int = 0
    chunk_count: int = 0
    failed: list[ImportFailure] = Field(default_factory=list)
    duplicate_of: str | None = None
    parser: str = ""


class ProtocolDocument(BaseModel):
    document_id: str
    project_id: str
    filename: str
    file_type: str = ""
    file_hash: str
    storage_path: str = ""
    source: str = ""
    version: str = ""
    import_status: Literal["pending", "parsed", "failed", "duplicate"] = "pending"
    quality_summary: ImportQualitySummary = Field(default_factory=ImportQualitySummary)
    duplicate_of: str | None = None
    created_at: str = Field(default_factory=utc_now_iso)
    updated_at: str = Field(default_factory=utc_now_iso)


class SourcePointer(BaseModel):
    document_id: str
    document_name: str = ""
    page: int | None = None
    chapter_no: str = ""
    clause_no: str = ""
    table_no: str = ""
    row_no: int | None = None


class ProtocolChunk(BaseModel):
    chunk_id: str
    project_id: str
    document_id: str
    content: str
    tags: list[str] = Field(default_factory=list)
    entity_labels: list[str] = Field(default_factory=list)
    source_pointer: SourcePointer
    quality: JsonDict = Field(default_factory=dict)
    score: float = 0.0
    related_chunks: list[str] = Field(default_factory=list)


class ProtocolSearchResponse(BaseModel):
    results: list[ProtocolChunk] = Field(default_factory=list)
    total: int = 0
    degraded: bool = False
    degraded_reason: str = ""


class GrammarField(BaseModel):
    name: str
    data_type: str = ""
    length: str = ""
    boundary: str = ""
    enum_values: list[str] = Field(default_factory=list)
    constraints: list[str] = Field(default_factory=list)
    confidence: float = 0.5
    evidence_refs: list[EvidenceRef] = Field(default_factory=list)
    conflicts: list[ConflictItem] = Field(default_factory=list)


class ProtocolGrammar(BaseModel):
    project_id: str
    fields: list[GrammarField] = Field(default_factory=list)
    error_codes: list[JsonDict] = Field(default_factory=list)
    checksum_rules: list[JsonDict] = Field(default_factory=list)
    field_constraints: list[JsonDict] = Field(default_factory=list)
    confidence: float = 0.0
    evidence_refs: list[EvidenceRef] = Field(default_factory=list)
    conflicts: list[ConflictItem] = Field(default_factory=list)


class FSMTransition(BaseModel):
    source: str
    target: str
    trigger: str = ""
    condition: str = ""
    timing: str = ""
    confidence: float = 0.5
    evidence_refs: list[EvidenceRef] = Field(default_factory=list)
    conflicts: list[ConflictItem] = Field(default_factory=list)


class ProtocolFSM(BaseModel):
    project_id: str
    states: list[str] = Field(default_factory=list)
    transitions: list[FSMTransition] = Field(default_factory=list)
    exceptional_states: list[str] = Field(default_factory=list)
    rollback_paths: list[JsonDict] = Field(default_factory=list)
    confidence: float = 0.0
    evidence_refs: list[EvidenceRef] = Field(default_factory=list)
    conflicts: list[ConflictItem] = Field(default_factory=list)


class ExtractionRun(BaseModel):
    run_id: str
    project_id: str
    kind: Literal["grammar", "fsm"]
    status: Literal["success", "failed"] = "success"
    input_chunk_ids: list[str] = Field(default_factory=list)
    output: JsonDict = Field(default_factory=dict)
    confidence: float = 0.0
    conflicts: list[ConflictItem] = Field(default_factory=list)
    error: str = ""
    created_at: str = Field(default_factory=utc_now_iso)


class TaskPackageRequest(BaseModel):
    instruction: str
    user_id: str = ""
    session_id: str = ""
    permissions: list[str] = Field(default_factory=list)


class TaskPackage(BaseModel):
    package_id: str
    project_id: str
    intent: str
    normalized_input: str
    entities: list[JsonDict] = Field(default_factory=list)
    context_refs: list[EvidenceRef] = Field(default_factory=list)
    constraints: JsonDict = Field(default_factory=dict)
    tools: list[JsonDict] = Field(default_factory=list)
    execution_policy: JsonDict = Field(default_factory=dict)
    risk_flags: list[str] = Field(default_factory=list)
    created_at: str = Field(default_factory=utc_now_iso)
