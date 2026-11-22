"""
MODULE 3 - Embedding and Vector Database
========================================
Turns text chunks into dense vectors with a Sentence-Transformers model and
stores them in a FAISS index for fast semantic (meaning-based) search.

Design:
  * Embeddings are L2-normalised, so the inner product used by FAISS equals
    cosine similarity (1.0 = same meaning, ~0 = unrelated).
  * Each vector's FAISS id is the chunk's id in the SQLite `chunks` table,
    so a search result can be mapped straight back to its text and source.
  * The index is saved to data/index/ after every change, so it survives restarts.
"""
from __future__ import annotations

import hashlib
import json
import logging
import re
import threading

try:  # load PyTorch's OpenMP runtime before FAISS's copy (avoids a macOS crash)
    import torch  # noqa: F401
except ImportError:  # torch is not needed for the test embedder
    pass
import faiss
import numpy as np

from app import config

log = logging.getLogger(__name__)
faiss.omp_set_num_threads(1)


# --------------------------------------------------------------------------
# Embedding models
# --------------------------------------------------------------------------
class SentenceTransformerEmbedder:
    """Real semantic embeddings (default: all-MiniLM-L6-v2, 384 dimensions)."""

    def __init__(self, model_name: str):
        from sentence_transformers import SentenceTransformer

        try:
            # Already downloaded: load the local copy. No network calls, so startup is
            # faster, there are no Hugging Face warnings, and the app works offline.
            self.model = SentenceTransformer(model_name, device="cpu", local_files_only=True)
            log.info("Loaded embedding model '%s' from the local cache.", model_name)
        except Exception:  # noqa: BLE001 - not cached yet (first run)
            log.info("Downloading embedding model '%s' (first run only)...", model_name)
            self.model = SentenceTransformer(model_name, device="cpu")
        self.name = model_name
        self.dim = int(self.embed(["dimension check"]).shape[1])

    def embed(self, texts: list[str]) -> np.ndarray:
        vectors = self.model.encode(
            texts,
            batch_size=32,
            normalize_embeddings=True,
            convert_to_numpy=True,
            show_progress_bar=len(texts) > 64,
        )
        return np.asarray(vectors, dtype="float32")


class HashingEmbedder:
    """
    Keyword-hashing embedder used ONLY for automated tests and offline checks
    (EMBEDDING_BACKEND=hash). It is not semantic - do not use it for the demo.
    """

    def __init__(self, dim: int = 512):
        self.name = "hashing-test-embedder"
        self.dim = dim

    def embed(self, texts: list[str]) -> np.ndarray:
        out = np.zeros((len(texts), self.dim), dtype="float32")
        for row, text in enumerate(texts):
            words = re.findall(r"[a-z0-9]+", text.lower())
            for w in words + [f"{a}_{b}" for a, b in zip(words, words[1:])]:
                h = int(hashlib.md5(w.encode()).hexdigest(), 16)
                out[row, h % self.dim] += 1.0
        norms = np.linalg.norm(out, axis=1, keepdims=True)
        norms[norms == 0] = 1.0
        return out / norms


_embedder = None
_embedder_lock = threading.Lock()


def get_embedder():
    """Load the embedding model once and reuse it (loading takes a few seconds)."""
    global _embedder
    with _embedder_lock:
        if _embedder is None:
            if config.EMBEDDING_BACKEND == "hash":
                _embedder = HashingEmbedder()
            else:
                _embedder = SentenceTransformerEmbedder(config.EMBEDDING_MODEL)
        return _embedder


def embed_texts(texts: list[str]) -> np.ndarray:
    return get_embedder().embed(texts)


def embed_query(text: str) -> np.ndarray:
    return get_embedder().embed([normalize_for_embedding(text)])[0]


_ORDINALS = {"first": 1, "second": 2, "third": 3, "fourth": 4, "fifth": 5, "sixth": 6,
             "seventh": 7, "eighth": 8, "ninth": 9, "tenth": 10}
_ROMAN = {"i": 1, "ii": 2, "iii": 3, "iv": 4, "v": 5, "vi": 6, "vii": 7, "viii": 8, "ix": 9, "x": 10}
_UNIT_WORDS = r"(semester|sem|unit|year|module|section|part)"


def normalize_for_embedding(text: str) -> str:
    """
    Make numbered academic terms look the same to the embedding model, so that
    "semester 5", "5th sem", "fifth semester", "Semester - 05" and "Semester V"
    all match each other. Only the embedded text is changed, never the stored text.
    """
    t = re.sub(r"\bsem\b\.?", "semester", text, flags=re.I)
    # "fifth semester" / "5th semester" -> "semester 5"
    t = re.sub(r"\b(first|second|third|fourth|fifth|sixth|seventh|eighth|ninth|tenth)\s+" + _UNIT_WORDS + r"\b",
               lambda m: f"{m.group(2)} {_ORDINALS[m.group(1).lower()]}", t, flags=re.I)
    t = re.sub(r"\b(\d{1,2})(?:st|nd|rd|th)\s+" + _UNIT_WORDS + r"\b", r"\2 \1", t, flags=re.I)
    # "Semester - 05" / "Semester: V" -> "Semester 5"
    t = re.sub(_UNIT_WORDS + r"\s*[-–—:.]?\s*(viii|vii|iii|ix|iv|vi|ii|x|v|i)\b",
               lambda m: f"{m.group(1)} {_ROMAN[m.group(2).lower()]}", t, flags=re.I)
    t = re.sub(_UNIT_WORDS + r"\s*[-–—:.]?\s*0*(\d{1,2})\b", r"\1 \2", t, flags=re.I)
    return t


def chunk_embedding_text(title: str, chunk_text: str) -> str:
    """
    Text that is actually embedded for a chunk. Prefixing the document title
    gives every chunk context ("Examination Rules: ... 75% attendance ...")
    which noticeably improves retrieval for short chunks.
    """
    return normalize_for_embedding(f"{title}\n{chunk_text}")


# --------------------------------------------------------------------------
# FAISS vector store
# --------------------------------------------------------------------------
class VectorStore:
    INDEX_FILE = "faiss.index"
    META_FILE = "index_meta.json"

    def __init__(self):
        self._lock = threading.RLock()
        self.index: faiss.IndexIDMap | None = None
        self.needs_rebuild = False   # set when the saved index doesn't match the current model

    # ---------- persistence ----------
    def load(self) -> None:
        with self._lock:
            config.ensure_dirs()
            index_path = config.INDEX_DIR / self.INDEX_FILE
            meta_path = config.INDEX_DIR / self.META_FILE
            if index_path.exists() and meta_path.exists():
                meta = json.loads(meta_path.read_text())
                if meta.get("model") == self._model_id():
                    self.index = faiss.read_index(str(index_path))
                    log.info("Loaded FAISS index with %d vectors", self.index.ntotal)
                    return
                log.warning(
                    "Embedding model changed (%s -> %s); the index will be rebuilt.",
                    meta.get("model"), self._model_id(),
                )
                self.needs_rebuild = True
            self.index = None   # created lazily on first add (needs the model's dimension)

    def save(self) -> None:
        with self._lock:
            if self.index is None:
                return
            faiss.write_index(self.index, str(config.INDEX_DIR / self.INDEX_FILE))
            meta = {"model": self._model_id(), "dim": self.index.d, "count": self.index.ntotal}
            (config.INDEX_DIR / self.META_FILE).write_text(json.dumps(meta, indent=2))

    EMBEDDING_TEXT_VERSION = 2   # bump when chunk_embedding_text changes -> index rebuilds on start

    @classmethod
    def _model_id(cls) -> str:
        model = "hash" if config.EMBEDDING_BACKEND == "hash" else config.EMBEDDING_MODEL
        return f"{model}|text-v{cls.EMBEDDING_TEXT_VERSION}"

    def _ensure_index(self, dim: int) -> None:
        if self.index is None:
            self.index = faiss.IndexIDMap(faiss.IndexFlatIP(dim))

    # ---------- operations ----------
    @property
    def count(self) -> int:
        return 0 if self.index is None else int(self.index.ntotal)

    def add(self, ids: list[int], vectors: np.ndarray) -> None:
        if not ids:
            return
        with self._lock:
            self._ensure_index(vectors.shape[1])
            self.index.add_with_ids(
                np.ascontiguousarray(vectors, dtype="float32"),
                np.asarray(ids, dtype="int64"),
            )
            self.save()

    def remove(self, ids: list[int]) -> None:
        if not ids or self.index is None:
            return
        with self._lock:
            self.index.remove_ids(np.asarray(ids, dtype="int64"))
            self.save()

    def search(self, query_vector: np.ndarray, k: int) -> list[tuple[int, float]]:
        """Return [(chunk_id, cosine_score), ...] best first."""
        with self._lock:
            if self.index is None or self.index.ntotal == 0:
                return []
            k = min(k, self.index.ntotal)
            scores, ids = self.index.search(
                np.asarray([query_vector], dtype="float32"), k
            )
        return [(int(i), float(s)) for i, s in zip(ids[0], scores[0]) if i != -1]

    def reset(self) -> None:
        with self._lock:
            self.index = None
            self.needs_rebuild = False
            for name in (self.INDEX_FILE, self.META_FILE):
                path = config.INDEX_DIR / name
                if path.exists():
                    path.unlink()


_store: VectorStore | None = None


def get_store() -> VectorStore:
    global _store
    if _store is None:
        _store = VectorStore()
        _store.load()
    return _store

