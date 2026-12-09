# -*- coding: utf-8 -*-
"""Lightweight pure-Python TF-IDF RAG store over industrial HMI troubleshooting knowledge."""

from dataclasses import dataclass
import json
import math
from pathlib import Path
import re
from typing import Dict, List
import numpy as np


DEFAULT_KB_PATH = Path(__file__).resolve().parent.parent / "data" / "docs" / "hmi_troubleshooting_kb.json"


@dataclass
class KnowledgeDoc:
    """Single troubleshooting knowledge document."""

    doc_id: str
    title: str
    category: str
    symptoms: str
    root_cause: str
    solution: str
    keywords: List[str]

    def full_text(self) -> str:
        """Combine searchable fields into one indexable text string."""
        kw = " ".join(self.keywords)
        return f"{self.doc_id} {self.title} {self.category} {self.symptoms} {self.root_cause} {self.solution} {kw}"


@dataclass
class RetrievedChunk:
    """Retrieved knowledge document paired with cosine similarity score."""

    doc: KnowledgeDoc
    score: float


def tokenize_mixed(text: str) -> List[str]:
    """Tokenize mixed Chinese/English technical text into ASCII words and CJK unigrams/bigrams."""
    lowered = text.lower()
    tokens: List[str] = re.findall(r"[a-z0-9_#.-]{2,}|##\.##", lowered)
    cjk_runs = re.findall(r"[\u4e00-\u9fff]+", lowered)
    for run in cjk_runs:
        tokens.extend(list(run))
        if len(run) >= 2:
            tokens.extend(run[i : i + 2] for i in range(len(run) - 1))
    return tokens


class LocalRagStore:
    """Zero-external-DB TF-IDF vector retriever for HMI failure diagnosis."""

    def __init__(self, kb_path: Path = DEFAULT_KB_PATH):
        self.kb_path = Path(kb_path)
        raw_items = json.loads(self.kb_path.read_text(encoding="utf-8"))
        self.docs: List[KnowledgeDoc] = [KnowledgeDoc(**item) for item in raw_items]
        self.vocab: Dict[str, int] = {}
        self.idf: np.ndarray = np.array([], dtype=np.float32)
        self.doc_matrix: np.ndarray = np.zeros((0, 0), dtype=np.float32)
        self._build_index()

    def _build_index(self) -> None:
        tokenized_docs = [tokenize_mixed(doc.full_text()) for doc in self.docs]
        df: Dict[str, int] = {}
        for tokens in tokenized_docs:
            for tok in set(tokens):
                df[tok] = df.get(tok, 0) + 1

        self.vocab = {tok: idx for idx, tok in enumerate(sorted(df.keys()))}
        num_docs = len(self.docs)
        vocab_size = len(self.vocab)
        self.idf = np.zeros(vocab_size, dtype=np.float32)
        for tok, idx in self.vocab.items():
            self.idf[idx] = math.log((1.0 + num_docs) / (1.0 + df[tok])) + 1.0

        matrix = np.zeros((num_docs, vocab_size), dtype=np.float32)
        for row_i, tokens in enumerate(tokenized_docs):
            vec = self._vectorize(tokens)
            matrix[row_i] = vec
        self.doc_matrix = matrix

    def _vectorize(self, tokens: List[str]) -> np.ndarray:
        vec = np.zeros(len(self.vocab), dtype=np.float32)
        if not tokens:
            return vec
        counts: Dict[int, int] = {}
        for tok in tokens:
            idx = self.vocab.get(tok)
            if idx is not None:
                counts[idx] = counts.get(idx, 0) + 1
        for idx, cnt in counts.items():
            tf = 1.0 + math.log(cnt)
            vec[idx] = tf * self.idf[idx]
        norm = float(np.linalg.norm(vec))
        if norm > 0:
            vec /= norm
        return vec

    def retrieve(self, query: str, top_k: int = 3) -> List[RetrievedChunk]:
        """Return top_k most relevant knowledge documents ranked by TF-IDF cosine similarity."""
        if not self.docs:
            return []
        q_vec = self._vectorize(tokenize_mixed(query))
        scores = self.doc_matrix @ q_vec
        ranked_indices = np.argsort(scores)[::-1][:top_k]
        return [
            RetrievedChunk(doc=self.docs[int(idx)], score=float(scores[int(idx)]))
            for idx in ranked_indices
        ]

    @staticmethod
    def format_context(chunks: List[RetrievedChunk]) -> str:
        """Format retrieved chunks into a compact prompt context block."""
        lines: List[str] = []
        for ch in chunks:
            d = ch.doc
            lines.append(
                f"[{d.doc_id}] ({d.category} | score={ch.score:.3f}) {d.title}\n"
                f"  症状: {d.symptoms}\n"
                f"  根因: {d.root_cause}\n"
                f"  建议: {d.solution}"
            )
        return "\n".join(lines)
