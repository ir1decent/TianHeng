from __future__ import annotations

import math
import re
from collections import Counter

from .models import ProtocolChunk, ProtocolSearchResponse
from .store import ProtocolStore


_TOKEN_RE = re.compile(r"[A-Za-z_][A-Za-z0-9_:/.-]*|[\u4e00-\u9fff]{2,}")


def _tokens(text: str) -> list[str]:
    return [m.group(0).lower() for m in _TOKEN_RE.finditer(text or "")]


def _score(query_terms: list[str], content: str, labels: list[str]) -> float:
    if not query_terms:
        return 0.0
    counts = Counter(_tokens(content))
    total = sum(counts.values()) or 1
    score = 0.0
    for term in query_terms:
        score += counts.get(term, 0) / total
        if term in content.lower():
            score += 0.3
        if term in labels:
            score += 0.2
    return score


class ProtocolRetriever:
    def __init__(self, store: ProtocolStore) -> None:
        self.store = store

    def expand_query(self, project_id: str, query: str) -> list[str]:
        base = set(_tokens(query))
        lowered = query.lower()
        for term in self.store.list_terms(project_id):
            canonical = str(term.get("canonical") or "").lower()
            alias = str(term.get("alias") or "").lower()
            if canonical and canonical in lowered and alias:
                base.add(alias)
            if alias and alias in lowered and canonical:
                base.add(canonical)
        return sorted(base)

    def search(self, project_id: str, query: str, *, top_k: int = 8, include_refs: bool = True) -> ProtocolSearchResponse:
        terms = self.expand_query(project_id, query)
        chunks = self.store.list_chunks(project_id)
        scored: list[ProtocolChunk] = []
        for chunk in chunks:
            score = _score(terms, chunk.content, chunk.entity_labels)
            if score <= 0:
                continue
            related = self.store.related_chunk_ids(project_id, chunk.chunk_id) if include_refs else []
            chunk.score = round(float(score), 6)
            chunk.related_chunks = related[:5]
            scored.append(chunk)
        scored.sort(key=lambda c: (-c.score, c.chunk_id))
        top = scored[: max(1, min(top_k, 50))]
        return ProtocolSearchResponse(
            results=top,
            total=len(scored),
            degraded=True,
            degraded_reason="vector_index_unavailable_keyword_retrieval_used",
        )

    def broad_context(self, project_id: str, query: str = "", limit: int = 24) -> list[ProtocolChunk]:
        if query.strip():
            hits = self.search(project_id, query, top_k=limit).results
            if hits:
                return hits
        chunks = self.store.list_chunks(project_id)
        chunks.sort(key=lambda c: (c.source_pointer.document_name, c.source_pointer.page or 0, c.chunk_id))
        return chunks[:limit]


def confidence_from_evidence(count: int, conflict_count: int = 0) -> float:
    if count <= 0:
        return 0.0
    base = min(0.92, 0.45 + math.log1p(count) / 4.0)
    return round(max(0.05, base - conflict_count * 0.12), 3)
