from __future__ import annotations

import re
import uuid

from .models import EvidenceRef, TaskPackage, TaskPackageRequest
from .retrieval import ProtocolRetriever
from .store import ProtocolStore


_RISK_PATTERNS = (
    ("resource_exhaustion", re.compile(r"(?i)(大量|全量|所有|无限|unlimited|stress|并发|压力)")),
    ("permission_boundary", re.compile(r"(?i)(删除|覆盖|生产|prod|admin|权限|secret|token)")),
    ("external_execution", re.compile(r"(?i)(执行|运行|调用工具|shell|docker|deploy|部署)")),
)


def _intent(text: str) -> str:
    lowered = text.lower()
    if any(x in lowered for x in ("grammar", "字段", "语法", "校验", "错误码")):
        return "extract_protocol_grammar"
    if any(x in lowered for x in ("fsm", "状态机", "状态", "转移", "流程")):
        return "extract_protocol_fsm"
    if any(x in lowered for x in ("search", "查询", "检索", "条款")):
        return "retrieve_protocol_knowledge"
    return "protocol_task"


def build_task_package(store: ProtocolStore, project_id: str, request: TaskPackageRequest) -> TaskPackage:
    instruction = " ".join((request.instruction or "").split())
    retriever = ProtocolRetriever(store)
    hits = retriever.search(project_id, instruction, top_k=5).results if instruction else []
    context_refs = [
        EvidenceRef(
            document_id=h.source_pointer.document_id or h.document_id,
            document_name=h.source_pointer.document_name,
            page=h.source_pointer.page,
            section_no=h.source_pointer.chapter_no,
            clause_no=h.source_pointer.clause_no,
            table_no=h.source_pointer.table_no,
            row_no=h.source_pointer.row_no,
            chunk_id=h.chunk_id,
            quote=h.content[:180],
        )
        for h in hits
    ]
    risk_flags = [name for name, pattern in _RISK_PATTERNS if pattern.search(instruction)]
    intent = _intent(instruction)
    tools = [
        {"name": "protocol.search_chunks", "schema": {"project_id": "string", "query": "string", "top_k": "integer"}},
        {"name": "protocol.extract_grammar", "schema": {"project_id": "string"}},
        {"name": "protocol.extract_fsm", "schema": {"project_id": "string"}},
    ]
    if intent == "retrieve_protocol_knowledge":
        tools = tools[:1]
    return TaskPackage(
        package_id=f"pkg_{uuid.uuid4().hex}",
        project_id=project_id,
        intent=intent,
        normalized_input=instruction,
        entities=[{"label": label, "value": label} for h in hits for label in h.entity_labels][:20],
        context_refs=context_refs,
        constraints={
            "user_id": request.user_id,
            "session_id": request.session_id,
            "permissions": request.permissions,
            "evidence_required": True,
            "max_reference_depth": 1,
        },
        tools=tools,
        execution_policy={
            "requires_review": bool(risk_flags),
            "allow_code_mutation": False,
            "allow_external_execution": "external_execution" not in risk_flags,
        },
        risk_flags=risk_flags,
    )
