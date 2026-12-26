# Evaluation summary (version 1.2)

Live run on 11 December 2026: 41 answerable and 9 out-of-scope questions, knowledge base of 23 documents / 170 passages, embedding model all-MiniLM-L6-v2, LLM openai/gpt-oss-120b on Groq, 4 passages per answer, hybrid search with HYBRID_WEIGHT = 0.15 (questions naming a semester/unit number skip the keyword part). Version 1.0 results (22 November 2026) are the 'Semantic + re-ranking + expansion (v1.0)' row.

## Retrieval (41 answerable questions)

| Method | Hit@1 | Hit@3 | Hit@4 | MRR@10 |
|---|---|---|---|---|
| Keyword search (BM25) | 63% | 73% | 80% | 0.701 |
| Semantic search (no re-ranking) | 51% | 80% | 85% | 0.661 |
| Semantic + re-ranking + expansion (v1.0) | 59% | 88% | 98% | 0.744 |
| Full system: hybrid keyword + semantic (v1.2) | 78% | 93% | 100% | 0.864 |

Out-of-scope questions refused at retrieval (nothing above MIN_SCORE): 3/9

## End-to-end answers (openai/gpt-oss-120b)

| Measure | Result |
|---|---|
| Answer accuracy (all expected facts present) | 40/41 (98%) |
| Cited the correct document | 41/41 (100%) |
| Out-of-scope questions refused | 9/9 (100%) |
| Response time per answer, mean | 0.95 s |
| Response time per answer, median | 0.79 s |
| Response time per answer, 95th percentile | 2.20 s |

## Keyword weight sweep

| Weight | Hit@1 | Hit@3 | Hit@4 | MRR@10 |
|---|---|---|---|---|
| 0.00 | 59% | 88% | 98% | 0.744 |
| 0.05 | 71% | 90% | 100% | 0.821 |
| 0.10 | 78% | 90% | 100% | 0.862 |
| 0.15 | 78% | 93% | 100% | 0.864 |
| 0.20 | 78% | 93% | 100% | 0.864 |
| 0.25 | 78% | 90% | 100% | 0.862 |
| 0.30 | 76% | 90% | 100% | 0.850 |
| 0.40 | 76% | 88% | 100% | 0.848 |
| 0.50 | 78% | 88% | 100% | 0.856 |

Manual review: 40/41 answers fully correct; the remaining error is the scanned reporting schedule (OCR reads the table rows out of order).
