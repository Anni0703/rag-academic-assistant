"""
RAG pipeline - connects Module 4 (retrieval) and Module 5 (generation).

    student question
      -> validate (M4)
      -> small talk? reply directly
      -> semantic retrieval (M4)
      -> nothing relevant?  -> "not in knowledge base" (no LLM call, no guessing)
      -> grounded LLM answer with citations (M5)
      -> log the query (for the staff dashboard)
"""
from __future__ import annotations

import time

from app.database import get_conn, now_iso, rows_to_dicts
from app.modules import m3_vector_store, m4_retrieval, m5_generation


def _log_query(question: str, answered: bool, top_score: float | None, mode: str,
               category: str | None = None, top_chunk=None, started: float | None = None) -> int:
    """Save every question for the staff dashboard (no student identity is stored)."""
    latency = int((time.perf_counter() - started) * 1000) if started else None
    with get_conn() as conn:
        cur = conn.execute(
            """INSERT INTO query_logs (question, answered, top_score, mode, created_at, category,
                                       top_document_id, top_document, top_category, latency_ms)
               VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)""",
            (question, int(answered), top_score, mode, now_iso(), category,
             top_chunk.document_id if top_chunk else None, top_chunk.title if top_chunk else None,
             top_chunk.category if top_chunk else None, latency),
        )
        return cur.lastrowid


def save_feedback(query_id: int, helpful: bool) -> bool:
    """Store a student's thumbs up / down for an answer. Returns False if the query is unknown."""
    with get_conn() as conn:
        cur = conn.execute("UPDATE query_logs SET feedback = ? WHERE id = ?", (int(helpful), query_id))
        return cur.rowcount > 0


def answer_question(
    question: str, history: list[dict] | None = None, category: str | None = None
) -> dict:
    started = time.perf_counter()
    question = m4_retrieval.validate_query(question)

    reply = m4_retrieval.small_talk_reply(question)
    if reply:
        qid = _log_query(question, True, None, "small_talk", category, None, started)
        return _response(reply, [], "small_talk", started, grounded=False, query_id=qid)

    search_query = m4_retrieval.build_search_query(question, history)
    chunks, top_score = m4_retrieval.retrieve(search_query, category=category)

    if not chunks:
        qid = _log_query(question, False, top_score, "not_found", category, None, started)
        return _response(
            m5_generation.NOT_FOUND_MESSAGE, [], "not_found", started,
            grounded=False, top_score=top_score, query_id=qid,
        )

    result = m5_generation.generate_answer(question, chunks, history)
    answered = result.answer.strip() != m5_generation.NOT_FOUND_MESSAGE
    qid = _log_query(question, answered, top_score, result.mode if answered else "not_found",
                     category, chunks[0] if answered else None, started)

    cited = m5_generation.cited_numbers(result.answer)
    sources = []
    for i, ch in enumerate(chunks, start=1):
        d = ch.to_dict()
        d["ref"] = i
        d["cited"] = i in cited
        sources.append(d)
    if not answered:
        sources = []

    return _response(
        result.answer, sources, result.mode if answered else "not_found", started,
        grounded=answered, top_score=top_score, model=result.model, warning=result.warning,
        query_id=qid, searched=m3_vector_store.get_store().count,
    )


def _response(answer, sources, mode, started, grounded, top_score=None, model=None, warning=None,
              query_id=None, searched=None):
    return {
        "query_id": query_id,
        "searched": searched,
        "answer": answer,
        "sources": sources,
        "mode": mode,
        "grounded": grounded,
        "top_score": round(top_score, 4) if top_score is not None else None,
        "model": model,
        "warning": warning,
        "latency_ms": int((time.perf_counter() - started) * 1000),
    }


def recent_queries(limit: int = 50) -> list[dict]:
    with get_conn() as conn:
        rows = conn.execute(
            "SELECT * FROM query_logs ORDER BY id DESC LIMIT ?", (limit,)
        ).fetchall()
    return rows_to_dicts(rows)


def query_stats() -> dict:
    with get_conn() as conn:
        row = conn.execute(
            """SELECT COUNT(*) AS total,
                      COALESCE(SUM(CASE WHEN answered = 1 THEN 1 ELSE 0 END), 0) AS answered,
                      COALESCE(SUM(CASE WHEN mode = 'not_found' THEN 1 ELSE 0 END), 0) AS not_found,
                      COALESCE(SUM(CASE WHEN feedback = 1 THEN 1 ELSE 0 END), 0) AS helpful,
                      COALESCE(SUM(CASE WHEN feedback = 0 THEN 1 ELSE 0 END), 0) AS not_helpful
               FROM query_logs WHERE mode != 'small_talk'"""
        ).fetchone()
    return dict(row)
