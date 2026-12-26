"""
Evaluation of the Academic Query Assistant (for the "Testing and Evaluation" chapter).

1. Retrieval: four methods on the same labelled questions (scripts/eval_questions.json)
     * Keyword search (BM25)                    - classic baseline
     * Semantic search (Sentence-Transformers + FAISS), no re-ranking
     * Semantic + number-aware re-ranking + next-passage expansion   (v1.0 system)
     * Hybrid: the above + BM25 keyword score (HYBRID_WEIGHT)        (v1.2 system)
   Metrics: Hit@1, Hit@3, Hit@k (k = TOP_K passages given to the LLM) and MRR@10.
   A passage is correct when it comes from the expected document AND contains the
   expected text. A passage added by next-passage expansion counts at the rank of the
   passage that brought it in.

2. Out-of-scope questions: share refused at the retrieval stage (nothing above MIN_SCORE).

3. End-to-end answers (--answers, uses the LLM):
     * Answer accuracy  - the answer contains every expected fact
     * Correct citation - at least one cited passage is from the expected document
     * Refusal rate     - out-of-scope questions answered with "not found"/"not covered"
     * Response time    - mean, median and 95th percentile (seconds) over the answerable questions

Usage, from the project root:
    python scripts/evaluate.py                # retrieval only (no LLM calls, ~1 minute)
    python scripts/evaluate.py --answers      # also full answers (paced for Groq's free tier)
    python scripts/evaluate.py --sweep        # retrieval with different keyword weights
Results: data/eval_summary.md, data/eval_results.csv and (with --answers) data/eval_answers.md.
"""
from __future__ import annotations

import argparse
import csv
import json
import re
import statistics
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

MRR_DEPTH = 10
REFUSAL_PHRASES = (
    "couldn't find", "could not find", "not covered", "does not contain", "do not contain",
    "doesn't contain", "don't contain", "not mentioned", "no information", "not provided",
    "not in the knowledge base", "not specified", "not available in", "isn't covered",
    "is not covered", "aren't covered", "not include", "doesn't include", "don't include",
)


# ------------------------------------------------------------------ scoring helpers
def _ws(text: str) -> str:
    return re.sub(r"\s+", " ", text or "").lower()


def docs_of(item: dict) -> list[str]:
    return item["doc"] if isinstance(item["doc"], list) else [item["doc"]]


def is_correct(title: str, text: str, item: dict) -> bool:
    return any(d.lower() in title.lower() for d in docs_of(item)) and _ws(item["expect"]) in _ws(text)


def rank_of_first_correct(ranked: list[dict], item: dict, depth: int = MRR_DEPTH) -> int | None:
    """ranked: [{title, text, expanded}] in retrieval order. Expanded passages share their parent's rank."""
    rank = 0
    for ch in ranked:
        if not ch.get("expanded"):
            rank += 1
        if rank > depth:
            break
        if is_correct(ch["title"], ch["text"], item):
            return max(rank, 1)
    return None


def retrieval_metrics(ranks: list[int | None], k: int) -> dict:
    n = len(ranks) or 1
    return {
        "hit@1": sum(1 for r in ranks if r == 1) / n,
        "hit@3": sum(1 for r in ranks if r and r <= 3) / n,
        f"hit@{k}": sum(1 for r in ranks if r and r <= k) / n,
        "mrr": sum(1 / r for r in ranks if r) / n,
    }


def norm_answer(text: str) -> str:
    text = (text or "").lower()
    text = re.sub(r"[‐‑‒–—−]", "-", text)   # unicode dashes -> "-"
    text = re.sub(r"\*\*|__", "", text)                                   # markdown bold
    return re.sub(r"[\s,   ₹]", "", text)


def answer_matches(answer: str, spec: list) -> bool:
    """Every entry of spec must appear; an entry may be a list of alternatives."""
    a = norm_answer(answer)
    for entry in spec:
        options = entry if isinstance(entry, list) else [entry]
        if not any(norm_answer(o) in a for o in options):
            return False
    return True


def is_refusal(answer: str, mode: str) -> bool:
    return mode == "not_found" or any(p in (answer or "").lower() for p in REFUSAL_PHRASES)


def percentile(values: list[float], p: float) -> float:
    if not values:
        return 0.0
    s = sorted(values)
    idx = min(len(s) - 1, max(0, round(p / 100 * (len(s) - 1))))
    return s[idx]


def summary_tables(ret: dict, k: int, n: int, out_rejected: int, n_out: int, answers: dict | None) -> str:
    lines = [
        f"## Retrieval ({n} answerable questions)", "",
        f"| Method | Hit@1 | Hit@3 | Hit@{k} | MRR@{MRR_DEPTH} |", "|---|---|---|---|---|",
    ]
    for name, m in ret.items():
        lines.append(f"| {name} | {m['hit@1']:.0%} | {m['hit@3']:.0%} | {m[f'hit@{k}']:.0%} | {m['mrr']:.3f} |")
    lines += ["", f"Out-of-scope questions refused at retrieval (nothing above MIN_SCORE): {out_rejected}/{n_out}"]
    if answers:
        lines += [
            "", f"## End-to-end answers ({answers['model']})", "",
            "| Measure | Result |", "|---|---|",
            f"| Answer accuracy (all expected facts present) | {answers['correct']}/{answers['n']} ({answers['correct'] / answers['n']:.0%}) |",
            f"| Cited the correct document | {answers['cited_ok']}/{answers['n']} ({answers['cited_ok'] / answers['n']:.0%}) |",
            f"| Out-of-scope questions refused | {answers['refused']}/{answers['n_out']} ({answers['refused'] / answers['n_out']:.0%}) |",
            f"| Response time per answer, mean | {answers['lat_mean']:.2f} s |",
            f"| Response time per answer, median | {answers['lat_median']:.2f} s |",
            f"| Response time per answer, 95th percentile | {answers['lat_p95']:.2f} s |",
        ]
    return "\n".join(lines) + "\n"


def tokenize(text: str) -> list[str]:
    from app.modules.m3_vector_store import normalize_for_embedding

    return re.findall(r"[a-z0-9]+", normalize_for_embedding(text).lower())


# ------------------------------------------------------------------ main
def main() -> None:
    from rank_bm25 import BM25Okapi

    from app import config
    from app.database import get_conn, init_db, rows_to_dicts
    from app.modules import m3_vector_store, m4_retrieval, m5_generation

    parser = argparse.ArgumentParser()
    parser.add_argument("--answers", action="store_true", help="also generate answers with the LLM")
    parser.add_argument("--delay", type=float, default=15.0,
                        help="seconds between LLM questions (Groq free tier: 8K tokens/minute)")
    parser.add_argument("--questions", default=str(Path(__file__).with_name("eval_questions.json")))
    parser.add_argument("--sweep", action="store_true", help="compare keyword weights for hybrid search")
    args = parser.parse_args()

    init_db()
    data = json.loads(Path(args.questions).read_text(encoding="utf-8"))
    items, out_of_scope = data["answerable"], data["out_of_scope"]
    store = m3_vector_store.get_store()
    if store.count == 0:
        sys.exit("The knowledge base is empty. Start the app once (python run.py) so documents get indexed.")
    k = config.TOP_K

    with get_conn() as conn:
        chunks = rows_to_dicts(conn.execute(
            "SELECT c.id, c.text, d.title FROM chunks c JOIN documents d ON d.id = c.document_id"))
    bm25 = BM25Okapi([tokenize(f"{c['title']} {c['text']}") for c in chunks])

    print(f"\nEmbedding model : {m3_vector_store.VectorStore._model_id()}")
    print(f"Passages        : {store.count}   MIN_SCORE: {config.MIN_SCORE}   passages per answer (k): {k}\n")
    if args.sweep:
        lines = [f"# Hybrid search, keyword weight sweep (current HYBRID_WEIGHT = {config.HYBRID_WEIGHT})", "",
                 f"| Weight | Hit@1 | Hit@3 | Hit@{k} | MRR@{MRR_DEPTH} |", "|---|---|---|---|---|"]
        print("\n".join(lines))
        for w in (0.0, 0.05, 0.10, 0.15, 0.20, 0.25, 0.30, 0.40, 0.50):
            wr = []
            for item in items:
                query = m4_retrieval.build_search_query(item["q"], item.get("history"))
                res, _ = m4_retrieval.retrieve(query, top_k=MRR_DEPTH, min_score=-1.0, hybrid=True, keyword_weight=w)
                wr.append(rank_of_first_correct([{"title": c.title, "text": c.text, "expanded": c.expanded} for c in res], item))
            m = retrieval_metrics(wr, k)
            lines.append(f"| {w:.2f} | {m['hit@1']:.0%} | {m['hit@3']:.0%} | {m[f'hit@{k}']:.0%} | {m['mrr']:.3f} |")
            print(lines[-1])
        (config.DATA_DIR / "eval_sweep.md").write_text("\n".join(lines) + "\n", encoding="utf-8")
        print("Saved data/eval_sweep.md")
        return

    print(" BM25 | Sem. | S+RR | Hyb. | question")

    ranks = {"Keyword search (BM25)": [], "Semantic search (no re-ranking)": [],
             "Semantic + re-ranking + expansion (v1.0)": [],
             "Full system: hybrid keyword + semantic (v1.2)": []}
    rows = []
    for item in items:
        query = m4_retrieval.build_search_query(item["q"], item.get("history"))
        scores = bm25.get_scores(tokenize(query))
        top = sorted(range(len(chunks)), key=lambda i: scores[i], reverse=True)[:MRR_DEPTH]
        bm = [{"title": chunks[i]["title"], "text": chunks[i]["text"]} for i in top]
        sem, _ = m4_retrieval.retrieve(query, top_k=MRR_DEPTH, min_score=-1.0, rerank=False, expand=False,
                                         hybrid=False)
        full, _ = m4_retrieval.retrieve(query, top_k=MRR_DEPTH, min_score=-1.0, hybrid=False)
        hyb, _ = m4_retrieval.retrieve(query, top_k=MRR_DEPTH, min_score=-1.0, hybrid=True)
        as_dicts = lambda lst: [{"title": c.title, "text": c.text, "expanded": c.expanded} for c in lst]
        r = [rank_of_first_correct(bm, item), rank_of_first_correct(as_dicts(sem), item),
             rank_of_first_correct(as_dicts(full), item), rank_of_first_correct(as_dicts(hyb), item)]
        for name, value in zip(ranks, r):
            ranks[name].append(value)
        print(" " + " | ".join(f"{str(v or '-'):>4}" for v in r) + f" | {item['q']}")
        rows.append({"question": item["q"], "type": item.get("type", ""), "expected_doc": " / ".join(docs_of(item)),
                     "rank_bm25": r[0] or "-", "rank_semantic": r[1] or "-", "rank_full": r[2] or "-",
                     "rank_hybrid": r[3] or "-"})

    out_rejected = 0
    for q in out_of_scope:
        found, best = m4_retrieval.retrieve(q)
        out_rejected += not found
        rows.append({"question": q, "type": "out of scope", "expected_doc": "(refuse)",
                     "rank_bm25": "-", "rank_semantic": "-", "rank_full": "-", "rank_hybrid": "-",
                     "retrieval_refused": "yes" if not found else f"no (best {best:.2f})"})

    ret = {name: retrieval_metrics(v, k) for name, v in ranks.items()}

    answers = None
    if args.answers:
        from app.pipeline import answer_question

        status = m5_generation.llm_status()
        if not status["ready"]:
            sys.exit(f"The LLM is not ready: {status['reason']}")
        md, latencies, correct, cited_ok, refused = ["# Generated answers\n"], [], 0, 0, 0
        all_q = [(it, False) for it in items] + [({"q": q}, True) for q in out_of_scope]
        print(f"\nGenerating {len(all_q)} answers with {status['model']} ({args.delay:.0f} s apart)...")
        for n, (item, oos) in enumerate(all_q, start=1):
            for attempt in range(3):
                res = answer_question(item["q"], history=item.get("history"))
                if res["mode"] != "extractive" or "rate" not in (res.get("warning") or "").lower():
                    break
                time.sleep(30)                      # rate limited: wait and retry
            if not oos:
                latencies.append(res["latency_ms"] / 1000)   # time to a real answer
            cited_titles = [s["title"] for s in res["sources"] if s.get("cited")]
            row = rows[n - 1]
            if oos:
                ok = is_refusal(res["answer"], res["mode"])
                refused += ok
                row["answer_ok"] = "refused" if ok else "ANSWERED"
            else:
                ok = answer_matches(res["answer"], item["answer"])
                cit = any(any(d.lower() in t.lower() for d in docs_of(item)) for t in cited_titles)
                correct += ok
                cited_ok += cit
                row["answer_ok"] = "yes" if ok else "no"
                row["cited_correct_doc"] = "yes" if cit else "no"
            row["mode"] = res["mode"]
            row["latency_s"] = round(res["latency_ms"] / 1000, 2)
            md.append(f"## {item['q']}\n\n_mode: {res['mode']}, {row['latency_s']} s_\n\n{res['answer']}\n")
            md.append("Cited: " + ("; ".join(cited_titles) or "none") + "\n")
            print(f"  {n:>2}/{len(all_q)} {row.get('answer_ok')} | {item['q']}")
            if n < len(all_q):
                time.sleep(args.delay)
        answers = {"model": status["model"], "n": len(items), "n_out": len(out_of_scope), "correct": correct,
                   "cited_ok": cited_ok, "refused": refused, "lat_mean": statistics.mean(latencies),
                   "lat_median": statistics.median(latencies), "lat_p95": percentile(latencies, 95)}
        (config.DATA_DIR / "eval_answers.md").write_text("\n".join(md), encoding="utf-8")

    summary = summary_tables(ret, k, len(items), out_rejected, len(out_of_scope), answers)
    print("\n" + summary)
    (config.DATA_DIR / "eval_summary.md").write_text("# Evaluation summary\n\n" + summary, encoding="utf-8")
    fields = list(dict.fromkeys(key for r in rows for key in r))
    with (config.DATA_DIR / "eval_results.csv").open("w", newline="", encoding="utf-8") as f:
        writer = csv.DictWriter(f, fieldnames=fields)
        writer.writeheader()
        writer.writerows(rows)
    print(f"Saved data/eval_summary.md and data/eval_results.csv{' and data/eval_answers.md' if answers else ''}")


if __name__ == "__main__":
    main()
