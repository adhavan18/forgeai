"""hybrid retrieval: bm25 (exact terms: part numbers, clause ids) + small dense model
(paraphrases), fused with reciprocal rank fusion so neither score scale has to be tuned."""
from __future__ import annotations

import hashlib
import math
import os
from collections import Counter
from pathlib import Path
from typing import Optional

import numpy as np

from .docs import Chunk
from .llm import ROOT
from .schemas import RetrievalConfig
from .textutil import content_tokens

os.environ.setdefault("HF_HUB_DISABLE_SYMLINKS_WARNING", "1")
_EMB = None
_EMB_FAILED = False
EMB_MODEL = os.getenv("FORGE_EMBED_MODEL", "BAAI/bge-small-en-v1.5")
EMB_DIR = ROOT / ".cache" / "emb"


def _embedder():
    global _EMB, _EMB_FAILED
    if _EMB is None and not _EMB_FAILED:
        try:
            from fastembed import TextEmbedding
            _EMB = TextEmbedding(EMB_MODEL, cache_dir=str(ROOT / ".cache" / "fastembed"))
        except Exception as e:  # pragma: no cover
            print(f"[retrieval] dense model unavailable ({e}); falling back to bm25 only")
            _EMB_FAILED = True
    return _EMB


def embed_passages(texts: list[str]) -> Optional[np.ndarray]:
    m = _embedder()
    if m is None:
        return None
    EMB_DIR.mkdir(parents=True, exist_ok=True)
    out: list[Optional[np.ndarray]] = []
    todo, idx = [], []
    for i, t in enumerate(texts):
        f = EMB_DIR / (hashlib.sha1((EMB_MODEL + t).encode()).hexdigest() + ".npy")
        if f.exists():
            out.append(np.load(f))
        else:
            out.append(None)
            todo.append(t)
            idx.append(i)
    if todo:
        for i, v in zip(idx, m.passage_embed(todo)):
            v = np.asarray(v, dtype=np.float32)
            v /= (np.linalg.norm(v) + 1e-9)
            np.save(EMB_DIR / (hashlib.sha1((EMB_MODEL + texts[i]).encode()).hexdigest() + ".npy"), v)
            out[i] = v
    return np.vstack(out)  # type: ignore[arg-type]


def embed_query(q: str) -> Optional[np.ndarray]:
    m = _embedder()
    if m is None:
        return None
    v = np.asarray(next(iter(m.query_embed([q]))), dtype=np.float32)
    return v / (np.linalg.norm(v) + 1e-9)


class BM25:
    def __init__(self, docs: list[list[str]], k1: float = 1.4, b: float = 0.75):
        self.docs = docs
        self.k1, self.b = k1, b
        self.avg = sum(map(len, docs)) / max(1, len(docs))
        df = Counter(t for d in docs for t in set(d))
        n = len(docs)
        self.idf = {t: math.log(1 + (n - c + 0.5) / (c + 0.5)) for t, c in df.items()}
        self.tf = [Counter(d) for d in docs]

    def scores(self, q: list[str]) -> np.ndarray:
        out = np.zeros(len(self.docs), dtype=np.float32)
        for i, (tf, d) in enumerate(zip(self.tf, self.docs)):
            s = 0.0
            for t in q:
                if t in tf:
                    f = tf[t]
                    s += self.idf[t] * f * (self.k1 + 1) / (f + self.k1 * (1 - self.b + self.b * len(d) / self.avg))
            out[i] = s
        return out


class Index:
    def __init__(self, chunks: list[Chunk], cfg: RetrievalConfig):
        self.chunks = chunks
        self.cfg = cfg
        self.bm25 = BM25([content_tokens(c.header_text()) for c in chunks])
        self.vecs = embed_passages([c.header_text() for c in chunks])

    def expand(self, q: str) -> str:
        low = q.lower()
        extra = [s for term, syns in self.cfg.query_expansion.items() if term.lower() in low for s in syns]
        return q + (" " + " ".join(extra) if extra else "")

    def search(self, q: str, k: Optional[int] = None) -> tuple[list[tuple[Chunk, float]], float]:
        """returns ([(chunk, fused_score)], best dense similarity)."""
        k = k or self.cfg.top_k
        qx = self.expand(q)
        bm = self.bm25.scores(content_tokens(qx))
        ranks_bm = np.argsort(-bm)
        fused = np.zeros(len(self.chunks), dtype=np.float32)
        best_sim = 0.0
        for r, i in enumerate(ranks_bm[:50]):
            if bm[i] > 0:
                fused[i] += self.cfg.bm25_weight / (60 + r)
        if self.vecs is not None:
            qv = embed_query(qx)
            sims = self.vecs @ qv
            best_sim = float(sims.max()) if len(sims) else 0.0
            for r, i in enumerate(np.argsort(-sims)[:50]):
                fused[i] += self.cfg.dense_weight / (60 + r)
        else:
            best_sim = float(min(1.0, bm.max() / 10)) if len(bm) else 0.0
        top = np.argsort(-fused)[:k]
        return [(self.chunks[i], float(fused[i])) for i in top if fused[i] > 0], best_sim
