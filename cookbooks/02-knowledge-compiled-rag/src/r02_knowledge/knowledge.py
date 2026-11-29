"""Compiled hybrid knowledge store (SQLite FTS5 + deterministic cosine similarity)."""

from __future__ import annotations

import hashlib
import json
import math
import re
import sqlite3
from dataclasses import dataclass
from pathlib import Path
from typing import Any

_TOKEN_RE = re.compile(r"[a-z0-9]+")
_VECTOR_DIMS = 1024
_DOMAIN_SHORT_TOKENS = frozenset({"eu", "us", "ga", "po", "ip"})
_STOPWORDS = frozenset(
    {
        "the",
        "and",
        "for",
        "with",
        "that",
        "this",
        "from",
        "are",
        "was",
        "were",
        "what",
        "how",
        "can",
        "does",
        "did",
        "about",
        "your",
        "our",
        "into",
        "have",
        "has",
        "had",
        "will",
        "would",
        "could",
        "should",
        "when",
        "where",
        "which",
        "who",
        "there",
        "their",
        "they",
        "you",
        "please",
        "not",
        "but",
        "all",
        "any",
        "out",
        "get",
        "use",
    }
)


@dataclass(frozen=True)
class KnowledgeDocument:
    doc_id: str
    title: str
    section: str
    effective_date: str
    category: str
    content: str
    quote: str


@dataclass(frozen=True)
class KnowledgeCitation:
    doc_id: str
    title: str
    section: str
    effective_date: str
    quote: str
    score: float
    origin: str = "static_kb"

    def to_dict(self) -> dict[str, Any]:
        return {
            "doc_id": self.doc_id,
            "title": self.title,
            "section": self.section,
            "effective_date": self.effective_date,
            "quote": self.quote,
            "score": round(self.score, 4),
            "origin": self.origin,
        }


def _tokenize(text: str) -> list[str]:
    return [
        t
        for t in _TOKEN_RE.findall(text.lower())
        if (len(t) >= 3 or t in _DOMAIN_SHORT_TOKENS) and t not in _STOPWORDS
    ]


def _embed_deterministic(text: str) -> list[float]:
    """Deterministic hashed word + character-trigram vector for zero-cost local retrieval."""
    vec = [0.0] * _VECTOR_DIMS
    tokens = _tokenize(text)
    for tok in tokens:
        h = int(hashlib.blake2b(tok.encode("utf-8"), digest_size=4).hexdigest(), 16)
        vec[h % _VECTOR_DIMS] += 2.0
        if len(tok) >= 3:
            for i in range(len(tok) - 2):
                tri = tok[i : i + 3]
                th = int(hashlib.blake2b(tri.encode("utf-8"), digest_size=4).hexdigest(), 16)
                vec[th % _VECTOR_DIMS] += 0.5
    norm = math.sqrt(sum(v * v for v in vec))
    if norm > 0:
        vec = [v / norm for v in vec]
    return vec


def _cosine(a: list[float], b: list[float]) -> float:
    return sum(x * y for x, y in zip(a, b, strict=True))


class CloudPulseKnowledgeStore:
    """In-memory SQLite FTS5 + vector hybrid index over curated CloudPulse policy artifacts."""

    def __init__(self, data_path: Path | None = None) -> None:
        self.data_path = data_path or (Path(__file__).parent / "data" / "cloudpulse_kb.json")
        raw_items = json.loads(self.data_path.read_text(encoding="utf-8"))
        self.documents: list[KnowledgeDocument] = [KnowledgeDocument(**item) for item in raw_items]
        self._docs_by_id: dict[str, KnowledgeDocument] = {d.doc_id: d for d in self.documents}
        self._vectors: dict[str, list[float]] = {
            d.doc_id: _embed_deterministic(f"{d.title} {d.section} {d.category} {d.content}")
            for d in self.documents
        }
        self._conn = sqlite3.connect(":memory:", check_same_thread=False)
        self._conn.execute(
            "CREATE VIRTUAL TABLE kb_fts USING fts5(doc_id UNINDEXED, title, section, category, content)"
        )
        self._conn.executemany(
            "INSERT INTO kb_fts (doc_id, title, section, category, content) VALUES (?, ?, ?, ?, ?)",
            [(d.doc_id, d.title, d.section, d.category, d.content) for d in self.documents],
        )

    def list_metadata(self) -> list[dict[str, str]]:
        return [
            {
                "doc_id": d.doc_id,
                "title": d.title,
                "section": d.section,
                "effective_date": d.effective_date,
                "category": d.category,
            }
            for d in self.documents
        ]

    def search(
        self, query: str, *, top_k: int = 3, min_score: float = 0.20
    ) -> list[KnowledgeCitation]:
        tokens = _tokenize(query)
        if not tokens:
            return []

        # 1. Lexical FTS5 score (OR query over sanitized tokens)
        fts_query = " OR ".join(f'"{t}"' for t in dict.fromkeys(tokens[:10]))
        fts_scores: dict[str, float] = {}
        try:
            rows = self._conn.execute(
                "SELECT doc_id, bm25(kb_fts) FROM kb_fts WHERE kb_fts MATCH ? LIMIT 10",
                (fts_query,),
            ).fetchall()
            for doc_id, bm25_val in rows:
                # SQLite bm25() returns negative scores where more negative = better match
                fts_scores[doc_id] = 1.0 / (1.0 + math.exp(bm25_val / 3.0))
        except sqlite3.OperationalError:
            pass

        # 2. Vector cosine score
        q_vec = _embed_deterministic(query)
        scored: list[KnowledgeCitation] = []
        for doc in self.documents:
            vec_score = _cosine(q_vec, self._vectors[doc.doc_id])
            lex_score = fts_scores.get(doc.doc_id, 0.0)
            # Hybrid score: require meaningful lexical or strong semantic signal
            combined = 0.55 * lex_score + 0.45 * vec_score
            if lex_score == 0.0 and vec_score < 0.35:
                continue
            if combined >= min_score:
                scored.append(
                    KnowledgeCitation(
                        doc_id=doc.doc_id,
                        title=doc.title,
                        section=doc.section,
                        effective_date=doc.effective_date,
                        quote=doc.quote,
                        score=combined,
                    )
                )

        scored.sort(key=lambda c: c.score, reverse=True)
        return scored[: max(1, min(top_k, 5))]
