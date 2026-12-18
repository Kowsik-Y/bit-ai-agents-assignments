"""Search over policy chunks.

`VectorRetriever` is the working baseline. `HybridRetriever` is SPEC-05.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Protocol

from support_agent.rag.bm25 import BM25Index
from support_agent.rag.chunker import Chunk
from support_agent.rag.embedder import Embedder, cosine


@dataclass(frozen=True)
class RetrievedChunk:
    chunk: Chunk
    score: float

    def to_dict(self) -> dict[str, Any]:
        return {
            "citation": self.chunk.id,
            "source": self.chunk.source,
            "source_title": self.chunk.source_title,
            "section": self.chunk.section,
            "text": self.chunk.text,
            "score": round(self.score, 4),
        }


class Retriever(Protocol):
    chunks: list[Chunk]

    def search(self, query: str, top_k: int = 3) -> list[RetrievedChunk]: ...


class VectorRetriever:
    def __init__(self, chunks: list[Chunk], embedder: Embedder) -> None:
        self.chunks = list(chunks)
        self.embedder = embedder
        self._vectors = embedder.embed([c.text for c in self.chunks]) if self.chunks else []

    def search(self, query: str, top_k: int = 3) -> list[RetrievedChunk]:
        if not self.chunks:
            return []
        query_vector = self.embedder.embed([query])[0]
        scored = [
            RetrievedChunk(chunk, cosine(query_vector, vector))
            for chunk, vector in zip(self.chunks, self._vectors, strict=True)
        ]
        scored.sort(key=lambda r: r.score, reverse=True)
        return scored[:top_k]


class HybridRetriever:
    """Keyword (BM25) plus vector search with a relevance threshold. See SPEC-05."""

    def __init__(
        self,
        chunks: list[Chunk],
        embedder: Embedder,
        *,
        alpha: float = 0.5,
        min_score: float = 0.15,
        bm25_scale: float = 4.0,
    ) -> None:
        self.chunks = list(chunks)
        self.embedder = embedder
        self.alpha = alpha
        self.min_score = min_score
        self.bm25_scale = bm25_scale
        texts = [c.text for c in self.chunks]
        self._vectors = embedder.embed(texts) if self.chunks else []
        self._bm25 = BM25Index(texts)

    def search(self, query: str, top_k: int = 3) -> list[RetrievedChunk]:
        if not query.strip() or not self.chunks or top_k <= 0:
            return []
        query_vector = self.embedder.embed([query])[0]
        bm25_scores = self._bm25.scores(query)
        best_by_section: dict[str, RetrievedChunk] = {}

        for chunk, vector, bm25 in zip(self.chunks, self._vectors, bm25_scores, strict=True):
            cos_score = max(0.0, cosine(query_vector, vector))
            bm25_norm = bm25 / (bm25 + self.bm25_scale) if bm25 > 0.0 else 0.0
            score = self.alpha * cos_score + (1.0 - self.alpha) * bm25_norm
            if score < self.min_score:
                continue
            existing = best_by_section.get(chunk.section_id)
            if existing is None or score > existing.score:
                best_by_section[chunk.section_id] = RetrievedChunk(chunk, score)

        ranked = sorted(best_by_section.values(), key=lambda r: r.score, reverse=True)
        return ranked[:top_k]
