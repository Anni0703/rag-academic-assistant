"""
MODULE 4 - Query Processing and Retrieval
=========================================
Validates the student's question, converts it into an embedding with the SAME
model used for the documents (Module 3), and retrieves the most relevant
chunks from the FAISS vector database.

Steps (Figure 4.4 of the synopsis):
    validate query -> (follow-up handling) -> query embedding
    -> similarity search (top-k) -> relevance threshold -> relevant context
Hybrid search (v1.2): a BM25 keyword index over the same passages adds candidates that
share the question's exact words, and its normalised score is added to the semantic
score with weight HYBRID_WEIGHT. The relevance threshold still uses the semantic score.
If nothing passes the threshold, the caller tells the student that the
information is not in the knowledge base instead of guessing.
"""
from __future__ import annotations

import re
import threading
from dataclasses import asdict, dataclass

import numpy as np

from app import config
from app.database import get_conn
from app.modules import m3_vector_store


class QueryError(Exception):
    """Raised for invalid queries (empty, too long...)."""


@dataclass
class RetrievedChunk:
    chunk_id: int
    document_id: int
    title: str
    category: str
    filename: str
    file_type: str
    page: int | None
    text: str
    score: float          # cosine similarity, 0..1 (higher = more relevant)
    chunk_index: int = 0
    expanded: bool = False   # True if added because the passage before it continues here
    boost: float = 0.0       # re-ranking adjustment for semester / unit numbers (see below)
    keyword: float = 0.0     # normalised BM25 keyword score, 0..1 (hybrid search)

    def to_dict(self) -> dict:
        d = asdict(self)
        d["score"] = round(self.score, 4)
        return d


# --------------------------------------------------------------------------
# Query validation and pre-processing
# --------------------------------------------------------------------------
def validate_query(question: str) -> str:
    q = " ".join((question or "").split())
    if len(q) < 2:
        raise QueryError("Please type a question.")
    if len(q) > config.MAX_QUERY_CHARS:
        raise QueryError(f"Question is too long (max {config.MAX_QUERY_CHARS} characters).")
    if not re.search(r"[A-Za-z0-9ऀ-ॿ]", q):
        raise QueryError("Please type a question using words.")
    return q


_GREETING = re.compile(
    r"^(hi+|hello+|hey+|hii+|namaste|good (morning|afternoon|evening)|yo)\b[\s!.?]*$", re.I
)
_THANKS = re.compile(r"^(thanks?|thank you|thx|ty|ok(ay)?|great|cool|nice)\b[\s!.?a-z]*$", re.I)
_WHO = re.compile(r"^(who|what) are you\??$|^what can you do\??$|^help\??$", re.I)


def small_talk_reply(question: str) -> str | None:
    """Friendly replies for greetings etc., so they don't hit the knowledge base."""
    q = question.strip()
    if _GREETING.match(q) or _WHO.match(q):
        return (
            f"Hello! I'm the Academic Query Assistant for {config.INSTITUTION_NAME}. "
            "Ask me about syllabi, examination rules, the academic calendar, notices or "
            "academic regulations, and I'll answer from the official documents with sources."
        )
    if _THANKS.match(q) and len(q.split()) <= 4:
        return "You're welcome! Ask me anything else about your academics."
    return None


_FOLLOW_UP_HINT = re.compile(
    r"\b(it|its|this|that|these|those|they|them|their|he|she|same|above|more|also)\b", re.I
)


def build_search_query(question: str, history: list[dict] | None) -> str:
    """
    Make follow-up questions searchable on their own.
    "What is its credit value?" after "Tell me about Computer Networks" becomes
    "Tell me about Computer Networks What is its credit value?".
    """
    if not history:
        return question
    previous_user = [m["content"] for m in history if m.get("role") == "user" and m.get("content")]
    if not previous_user:
        return question
    is_short = len(question.split()) <= 6
    if is_short or _FOLLOW_UP_HINT.search(question):
        return f"{previous_user[-1]} {question}"
    return question


# --------------------------------------------------------------------------
# Semantic retrieval
# --------------------------------------------------------------------------
def _load_chunks(ids: list[int]) -> dict[int, dict]:
    if not ids:
        return {}
    placeholders = ",".join("?" * len(ids))
    with get_conn() as conn:
        rows = conn.execute(
            f"""SELECT c.id, c.document_id, c.chunk_index, c.page, c.text,
                       d.title, d.category, d.filename, d.file_type
                FROM chunks c JOIN documents d ON d.id = c.document_id
                WHERE c.id IN ({placeholders})""",
            ids,
        ).fetchall()
    return {r["id"]: dict(r) for r in rows}


# --------------------------------------------------------------------------
# Number-aware re-ranking
# --------------------------------------------------------------------------
# Sentence embeddings barely tell "semester 1" from "semester 5", so the Semester 1
# course table can outrank the Semester 5 one. When a question names a semester,
# unit, module or chapter, passages about that exact number move up and passages
# about a different number move down. Only the ordering changes: the relevance
# threshold still uses the raw similarity score.
_REF = re.compile(r"\b(semester|unit|module|chapter)\s+(\d{1,2})\b", re.IGNORECASE)
REF_MATCH_BOOST = 0.12      # passage is about the asked number
REF_LIST_BOOST = 0.03       # passage lists many numbers (e.g. a table of contents)
REF_MISMATCH_PENALTY = 0.06  # passage is about a different number


def structural_refs(text: str) -> dict[str, set[int]]:
    refs: dict[str, set[int]] = {}
    for kind, num in _REF.findall(m3_vector_store.normalize_for_embedding(text)):
        refs.setdefault(kind.lower(), set()).add(int(num))
    return refs


def ref_adjustment(query_refs: dict[str, set[int]], chunk_text: str) -> float:
    if not query_refs:
        return 0.0
    chunk_refs = structural_refs(chunk_text)
    adjustment = 0.0
    for kind, wanted in query_refs.items():
        have = chunk_refs.get(kind)
        if not have:
            continue
        if wanted & have:
            adjustment += REF_MATCH_BOOST if len(have) <= 2 else REF_LIST_BOOST
        else:
            adjustment -= REF_MISMATCH_PENALTY
    return adjustment


# --------------------------------------------------------------------------
# Keyword index (BM25) for hybrid search
# --------------------------------------------------------------------------
def keyword_tokens(text: str) -> list[str]:
    """Lower-case words and numbers, with "5th sem" / "Semester V" written as "semester 5"."""
    return re.findall(r"[a-z0-9]+", m3_vector_store.normalize_for_embedding(text).lower())


class KeywordIndex:
    """
    Okapi BM25 over every passage (document title + passage text).
    Rebuilt automatically when documents or passages change; for a few thousand
    passages this takes milliseconds.
    """

    def __init__(self):
        self._lock = threading.Lock()
        self._signature = None
        self._ids: list[int] = []
        self._bm25 = None

    @staticmethod
    def _current_signature(conn) -> tuple:
        row = conn.execute(
            """SELECT (SELECT COUNT(*) FROM chunks) AS n, (SELECT MAX(id) FROM chunks) AS last,
                      (SELECT MAX(updated_at) FROM documents) AS updated"""
        ).fetchone()
        return (row["n"], row["last"], row["updated"])

    def _refresh(self) -> None:
        with get_conn() as conn:
            signature = self._current_signature(conn)
            if signature == self._signature:
                return
            rows = conn.execute(
                "SELECT c.id, c.text, d.title FROM chunks c JOIN documents d ON d.id = c.document_id ORDER BY c.id"
            ).fetchall()
        from rank_bm25 import BM25Okapi

        self._ids = [r["id"] for r in rows]
        corpus = [keyword_tokens(f"{r['title']} {r['text']}") for r in rows]
        self._bm25 = BM25Okapi(corpus) if corpus else None
        self._signature = signature

    def scores(self, query: str, top_n: int) -> dict[int, float]:
        """{chunk_id: score scaled to 0..1} for the top_n passages with a positive BM25 score."""
        tokens = keyword_tokens(query)
        with self._lock:
            self._refresh()
            if self._bm25 is None or not tokens:
                return {}
            raw = np.asarray(self._bm25.get_scores(tokens), dtype=float)
            ids = self._ids
        if raw.size == 0 or raw.max() <= 0:
            return {}
        best = float(raw.max())
        order = np.argsort(-raw)[:top_n]
        return {ids[i]: float(raw[i]) / best for i in order if raw[i] > 0}


_keyword_index = KeywordIndex()


def retrieve(
    query: str,
    top_k: int | None = None,
    category: str | None = None,
    min_score: float | None = None,
    rerank: bool = True,
    expand: bool = True,
    hybrid: bool | None = None,
    keyword_weight: float | None = None,
) -> tuple[list[RetrievedChunk], float]:
    """
    Return (relevant chunks, best raw score).
    Chunks below `min_score` are dropped, so an empty list means
    "the knowledge base has nothing relevant for this question".
    `rerank` / `expand` / `hybrid` can be switched off to measure what they add (scripts/evaluate.py).

    Ranking score = semantic similarity + number re-ranking adjustment
                    + keyword_weight x normalised BM25 score (hybrid search).

    Questions that name a semester / unit / module / chapter number skip the keyword
    part: BM25 cannot tell "semester 5" from "semester 4" either, and in the evaluation
    its scores pushed passages about other semesters above the right course table.
    For those questions the number-aware re-ranking alone decides the order.
    """
    top_k = top_k or config.TOP_K
    min_score = config.MIN_SCORE if min_score is None else min_score
    hybrid = config.HYBRID_SEARCH if hybrid is None else hybrid
    weight = config.HYBRID_WEIGHT if keyword_weight is None else keyword_weight
    store = m3_vector_store.get_store()
    if store.count == 0:
        return [], 0.0

    query_vector = m3_vector_store.embed_query(query)
    query_refs = structural_refs(query) if rerank else {}
    # Fetch extra candidates so filtering by category / de-duplication / re-ranking still leaves top_k.
    fetch_k = top_k * (8 if category else 3)
    if query_refs:
        fetch_k = max(fetch_k, 80)
    hits = store.search(query_vector, fetch_k)
    if not hits:
        return [], 0.0
    best_score = hits[0][1]
    semantic = dict(hits)

    keyword: dict[int, float] = {}
    if hybrid and weight > 0 and not query_refs:
        keyword = _keyword_index.scores(query, max(config.HYBRID_KEYWORD_K, top_k * 3))
        # Passages found only by keywords still need a semantic score for the threshold.
        missing = [cid for cid in keyword if cid not in semantic]
        q = np.asarray(query_vector, dtype="float32")
        for cid, vec in store.get_vectors(missing).items():
            semantic[cid] = float(np.dot(vec, q))

    meta = _load_chunks(list(semantic))
    candidates = []
    for chunk_id, score in semantic.items():
        row = meta.get(chunk_id)
        if row is None or score < min_score:
            continue
        if category and row["category"] != category:
            continue
        boost = ref_adjustment(query_refs, row["text"])
        kw = keyword.get(chunk_id, 0.0)
        candidates.append((score + boost + weight * kw, chunk_id, score, boost, kw, row))
    candidates.sort(key=lambda c: c[0], reverse=True)

    results: list[RetrievedChunk] = []
    seen_texts: set[str] = set()
    for _, chunk_id, score, boost, kw, row in candidates:
        fingerprint = row["text"][:200]
        if fingerprint in seen_texts:          # skip duplicate passages
            continue
        seen_texts.add(fingerprint)
        results.append(
            RetrievedChunk(
                chunk_id=chunk_id,
                document_id=row["document_id"],
                title=row["title"],
                category=row["category"],
                filename=row["filename"],
                file_type=row["file_type"],
                page=row["page"],
                text=row["text"],
                score=score,
                chunk_index=row["chunk_index"],
                boost=round(boost, 3),
                keyword=round(kw, 3),
            )
        )
        if len(results) >= top_k:
            break
    return (expand_with_neighbours(results, query_refs) if expand else results), best_score


# A passage that ends on a heading ("Semester – 05 Total Credits:23") has its content in
# the next passage; a table split by the chunker does too. Bring that passage along.
_TRAILING_HEADING = re.compile(
    r"^(#+\s|(section|semester|unit|chapter|module|part|annexure|appendix)\s*[-–—:.]?\s*([0-9]{1,2}|[ivx]{1,5})\b)",
    re.IGNORECASE,
)
MAX_EXPANSIONS = 2


def _continues_in_next(text: str) -> bool:
    lines = [ln.strip() for ln in text.strip().splitlines() if ln.strip()]
    if not lines:
        return False
    last = lines[-1]
    return len(last) <= 90 and (bool(_TRAILING_HEADING.match(last)) or last.endswith(":"))


def expand_with_neighbours(
    results: list[RetrievedChunk], query_refs: dict[str, set[int]] | None = None
) -> list[RetrievedChunk]:
    wanted = [r for r in results if _continues_in_next(r.text)][:MAX_EXPANSIONS]
    if not wanted:
        return results
    have = {r.chunk_id for r in results}
    with get_conn() as conn:
        nexts = {}
        for r in wanted:
            row = conn.execute(
                """SELECT c.id, c.document_id, c.chunk_index, c.page, c.text,
                          d.title, d.category, d.filename, d.file_type
                   FROM chunks c JOIN documents d ON d.id = c.document_id
                   WHERE c.document_id = ? AND c.chunk_index = ?""",
                (r.document_id, r.chunk_index + 1),
            ).fetchone()
            # Skip a next passage about another semester/unit than the one asked
            # ("Semester 5" passage ending on the "Semester 6" heading).
            if row and row["id"] not in have and ref_adjustment(query_refs or {}, row["text"]) >= 0:
                nexts[r.chunk_id] = row
                have.add(row["id"])
    out: list[RetrievedChunk] = []
    for r in results:
        out.append(r)
        row = nexts.get(r.chunk_id)
        if row:
            out.append(RetrievedChunk(
                chunk_id=row["id"], document_id=row["document_id"], title=row["title"],
                category=row["category"], filename=row["filename"], file_type=row["file_type"],
                page=row["page"], text=row["text"], score=r.score,
                chunk_index=row["chunk_index"], expanded=True,
            ))
    return out
