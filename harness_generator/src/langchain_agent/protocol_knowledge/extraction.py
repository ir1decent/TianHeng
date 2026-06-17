from __future__ import annotations

import re
import uuid
from collections import defaultdict

from .models import (
    EvidenceRef,
    ExtractionRun,
    FSMTransition,
    GrammarField,
    ProtocolChunk,
    ProtocolFSM,
    ProtocolGrammar,
)
from .retrieval import confidence_from_evidence


_FIELD_LINE_RE = re.compile(
    r"(?i)(?:field|字段|参数)\s*[:：]?\s*([A-Za-z_][A-Za-z0-9_]{1,}|[\u4e00-\u9fff]{2,20})"
    r"(?:.*?(?:type|类型)\s*[:：]?\s*([A-Za-z0-9_\[\]-]+))?"
    r"(?:.*?(?:length|len|长度)\s*[:：]?\s*([A-Za-z0-9_\[\].-]+))?"
)
_ERROR_CODE_RE = re.compile(r"(?i)(0x[0-9a-f]+|\b\d{3,5}\b).{0,48}(error|错误|失败|异常|reject|invalid)")
_CHECKSUM_RE = re.compile(r"(?i)(crc[0-9]*|checksum|校验和|签名|hash).{0,80}")
_STATE_RE = re.compile(r"(?i)\b(idle|init|handshake|auth|authenticated|connected|open|transfer|closed|error|timeout)\b|([\u4e00-\u9fff]{2,12}状态)")
_TRANSITION_RE = re.compile(r"(?i)(\w+|[\u4e00-\u9fff]{2,12})\s*(?:->|到|进入|转移至)\s*(\w+|[\u4e00-\u9fff]{2,12})(?:.*?(?:when|if|条件|触发)\s*[:：]?\s*([^.;。；]+))?")


def _evidence(chunk: ProtocolChunk, quote: str = "") -> EvidenceRef:
    sp = chunk.source_pointer
    return EvidenceRef(
        document_id=sp.document_id or chunk.document_id,
        document_name=sp.document_name,
        page=sp.page,
        section_no=sp.chapter_no,
        clause_no=sp.clause_no,
        table_no=sp.table_no,
        row_no=sp.row_no,
        chunk_id=chunk.chunk_id,
        quote=(quote or chunk.content[:180]).strip(),
    )


def extract_protocol_grammar(project_id: str, chunks: list[ProtocolChunk]) -> ExtractionRun:
    fields: dict[str, GrammarField] = {}
    error_codes: list[dict] = []
    checksum_rules: list[dict] = []
    constraints: list[dict] = []
    all_evidence: list[EvidenceRef] = []

    for chunk in chunks:
        text = chunk.content
        for match in _FIELD_LINE_RE.finditer(text):
            name = match.group(1).strip()
            if not name:
                continue
            ev = _evidence(chunk, match.group(0))
            existing = fields.get(name)
            if existing is None:
                fields[name] = GrammarField(
                    name=name,
                    data_type=(match.group(2) or "").strip(),
                    length=(match.group(3) or "").strip(),
                    confidence=0.55,
                    evidence_refs=[ev],
                )
            else:
                existing.evidence_refs.append(ev)
                if not existing.data_type and match.group(2):
                    existing.data_type = match.group(2).strip()
                if not existing.length and match.group(3):
                    existing.length = match.group(3).strip()
            all_evidence.append(ev)
        for match in _ERROR_CODE_RE.finditer(text):
            ev = _evidence(chunk, match.group(0))
            error_codes.append({"code": match.group(1), "description": match.group(0), "confidence": 0.55, "evidence_refs": [ev.model_dump()]})
            all_evidence.append(ev)
        for match in _CHECKSUM_RE.finditer(text):
            ev = _evidence(chunk, match.group(0))
            checksum_rules.append({"algorithm": match.group(1), "description": match.group(0), "confidence": 0.5, "evidence_refs": [ev.model_dump()]})
            all_evidence.append(ev)
        if any(k in text.lower() for k in ("length", "payload", "crc", "checksum", "长度", "载荷", "校验")):
            ev = _evidence(chunk)
            constraints.append({"description": text[:240], "confidence": 0.45, "evidence_refs": [ev.model_dump()]})

    for field in fields.values():
        field.confidence = confidence_from_evidence(len(field.evidence_refs))
    grammar = ProtocolGrammar(
        project_id=project_id,
        fields=sorted(fields.values(), key=lambda f: f.name),
        error_codes=error_codes,
        checksum_rules=checksum_rules,
        field_constraints=constraints[:40],
        confidence=confidence_from_evidence(len(all_evidence)),
        evidence_refs=all_evidence[:50],
        conflicts=[],
    )
    return ExtractionRun(
        run_id=f"ext_{uuid.uuid4().hex}",
        project_id=project_id,
        kind="grammar",
        input_chunk_ids=[c.chunk_id for c in chunks],
        output=grammar.model_dump(),
        confidence=grammar.confidence,
        conflicts=grammar.conflicts,
    )


def extract_protocol_fsm(project_id: str, chunks: list[ProtocolChunk]) -> ExtractionRun:
    states: set[str] = set()
    transitions: list[FSMTransition] = []
    exceptional: set[str] = set()
    evidence: list[EvidenceRef] = []
    seen_edges: set[tuple[str, str, str]] = set()

    for chunk in chunks:
        text = chunk.content
        for match in _STATE_RE.finditer(text):
            state = (match.group(1) or match.group(2) or "").strip()
            if state:
                states.add(state)
                if state.lower() in {"error", "timeout"} or "异常" in state:
                    exceptional.add(state)
                evidence.append(_evidence(chunk, match.group(0)))
        for match in _TRANSITION_RE.finditer(text):
            source = match.group(1).strip()
            target = match.group(2).strip()
            condition = (match.group(3) or "").strip()
            key = (source.lower(), target.lower(), condition.lower())
            if key in seen_edges:
                continue
            seen_edges.add(key)
            states.update([source, target])
            ev = _evidence(chunk, match.group(0))
            transitions.append(
                FSMTransition(
                    source=source,
                    target=target,
                    condition=condition,
                    trigger=condition,
                    confidence=0.58,
                    evidence_refs=[ev],
                )
            )
            evidence.append(ev)

    if not transitions:
        grouped: dict[str, list[ProtocolChunk]] = defaultdict(list)
        for chunk in chunks:
            for label in chunk.entity_labels:
                grouped[label].append(chunk)
        if grouped.get("state"):
            ordered = grouped["state"][:8]
            for prev, cur in zip(ordered, ordered[1:]):
                source = (prev.source_pointer.clause_no or prev.chunk_id[-8:]).strip()
                target = (cur.source_pointer.clause_no or cur.chunk_id[-8:]).strip()
                transitions.append(FSMTransition(source=source, target=target, confidence=0.32, evidence_refs=[_evidence(prev), _evidence(cur)]))

    fsm = ProtocolFSM(
        project_id=project_id,
        states=sorted(states),
        transitions=transitions,
        exceptional_states=sorted(exceptional),
        rollback_paths=[],
        confidence=confidence_from_evidence(len(evidence)),
        evidence_refs=evidence[:50],
        conflicts=[],
    )
    return ExtractionRun(
        run_id=f"ext_{uuid.uuid4().hex}",
        project_id=project_id,
        kind="fsm",
        input_chunk_ids=[c.chunk_id for c in chunks],
        output=fsm.model_dump(),
        confidence=fsm.confidence,
        conflicts=fsm.conflicts,
    )
