"""
Staff analytics dashboard (v1.2).

Summarises the question log for a period: how many questions were asked and answered,
questions per day, popular topics and documents, questions the knowledge base could not
answer (grouped, most frequent first), answers students rated "not helpful", busiest hours
and response times. Small talk ("hi", "thanks") is left out. No student identity is stored.
"""
from __future__ import annotations

import re
import statistics
from collections import Counter, defaultdict
from datetime import datetime, timedelta, timezone

from app.database import get_conn


def _local(iso: str, offset: timedelta) -> datetime:
    dt = datetime.fromisoformat(iso)
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=timezone.utc)
    return dt.astimezone(timezone(offset))


def _key(question: str) -> str:
    """Group the same question asked with different capitals / punctuation."""
    return re.sub(r"[^a-z0-9]+", " ", question.lower()).strip()


def dashboard(days: int = 30, tz_minutes: int = 330) -> dict:
    days = max(1, min(int(days), 365))
    offset = timedelta(minutes=max(-720, min(int(tz_minutes), 840)))
    now_local = datetime.now(timezone(offset))
    first_day = (now_local - timedelta(days=days - 1)).date()
    cutoff = datetime.combine(first_day, datetime.min.time(), tzinfo=timezone(offset)).astimezone(timezone.utc)

    with get_conn() as conn:
        rows = [dict(r) for r in conn.execute(
            """SELECT question, answered, mode, created_at, feedback, top_document, top_category, latency_ms, top_score
               FROM query_logs WHERE mode != 'small_talk' AND created_at >= ? ORDER BY created_at""",
            (cutoff.isoformat(timespec="seconds"),),
        )]
        all_time = conn.execute("SELECT COUNT(*) AS n FROM query_logs WHERE mode != 'small_talk'").fetchone()["n"]

    answered = [r for r in rows if r["answered"]]
    not_found = [r for r in rows if not r["answered"]]
    latencies = [r["latency_ms"] for r in answered if r["latency_ms"] is not None]

    daily = {first_day + timedelta(days=i): {"answered": 0, "not_found": 0} for i in range(days)}
    hours = [0] * 24
    for r in rows:
        local = _local(r["created_at"], offset)
        bucket = daily.get(local.date())
        if bucket is not None:
            bucket["answered" if r["answered"] else "not_found"] += 1
        hours[local.hour] += 1

    unanswered: dict[str, dict] = {}
    for r in not_found:
        entry = unanswered.setdefault(_key(r["question"]), {"question": r["question"], "count": 0, "last_asked": ""})
        entry["count"] += 1
        entry["last_asked"] = max(entry["last_asked"], r["created_at"])
        entry["question"] = r["question"]          # most recent wording

    by_doc_rating: dict[str, list[int]] = defaultdict(list)
    for r in answered:
        if r["feedback"] is not None and r["top_document"]:
            by_doc_rating[r["top_document"]].append(r["feedback"])

    rated = [r["feedback"] for r in rows if r["feedback"] is not None]
    total = len(rows)
    return {
        "days": days,
        "from": first_day.isoformat(),
        "to": now_local.date().isoformat(),
        "all_time_questions": all_time,
        "totals": {
            "questions": total,
            "answered": len(answered),
            "not_found": len(not_found),
            "answer_rate": round(len(answered) / total, 3) if total else None,
            "helpful": sum(1 for f in rated if f == 1),
            "not_helpful": sum(1 for f in rated if f == 0),
            "median_latency_ms": int(statistics.median(latencies)) if latencies else None,
            "average_latency_ms": int(statistics.mean(latencies)) if latencies else None,
        },
        "daily": [{"date": d.isoformat(), **v} for d, v in sorted(daily.items())],
        "topics": [{"category": c, "count": n}
                   for c, n in Counter(r["top_category"] for r in answered if r["top_category"]).most_common()],
        "top_documents": [{"title": t, "count": n}
                          for t, n in Counter(r["top_document"] for r in answered if r["top_document"]).most_common(6)],
        "unanswered": sorted(unanswered.values(), key=lambda e: (e["count"], e["last_asked"]), reverse=True)[:10],
        "not_helpful": [
            {"question": r["question"], "document": r["top_document"], "created_at": r["created_at"]}
            for r in reversed(rows) if r["feedback"] == 0
        ][:8],
        "document_ratings": [
            {"title": t, "helpful": v.count(1), "not_helpful": v.count(0)}
            for t, v in sorted(by_doc_rating.items(), key=lambda kv: -len(kv[1]))
        ][:6],
        "hours": hours,
    }
