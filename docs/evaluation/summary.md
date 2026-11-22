# Evaluation summary

Live run on 22 November 2026 against the running app: 41 answerable questions and 9 out-of-scope questions, knowledge base of 23 documents / 170 passages, embedding model all-MiniLM-L6-v2, LLM openai/gpt-oss-120b on Groq, 4 passages per answer. Rate-limit retries during the run: 0.

## Retrieval (41 answerable questions)

| Method | Hit@1 | Hit@3 | Hit@4 | MRR@10 |
|---|---|---|---|---|
| Keyword search (BM25) | 63% | 73% | 80% | 0.701 |
| Semantic search (no re-ranking) | 51% | 80% | 85% | 0.661 |
| Full system (semantic + re-ranking + expansion) | 59% | 88% | 98% | 0.744 |

Out-of-scope questions refused at retrieval (nothing above MIN_SCORE): 3/9

## End-to-end answers (openai/gpt-oss-120b)

| Measure | Result |
|---|---|
| Answer accuracy (all expected facts present) | 39/41 (95%) |
| Cited the correct document | 40/41 (98%) |
| Out-of-scope questions refused | 9/9 (100%) |
| Response time per answer, mean | 0.91 s |
| Response time per answer, median | 0.78 s |
| Response time per answer, 95th percentile | 1.90 s |

## Answer accuracy by question type

| Type | Correct |
|---|---|
| exam rules | 9/9 |
| exam rules (scanned) | 2/2 |
| syllabus (scanned) | 4/5 |
| follow-up | 1/1 |
| calendar | 4/4 |
| calendar / notice | 1/1 |
| fees & scholarships | 7/7 |
| Hinglish | 1/1 |
| campus services | 8/8 |
| regulations | 1/1 |
| notice (scanned) | 1/1 |
| notice (scanned table, hard) | 0/1 |

## Manual review

Every answer was also read and checked against the source documents. Automatic scoring only checks that the expected facts are present, so it can miss a wrong extra statement:

- "How much scholarship can I get with 92% in 12th?" correctly gives 25% for the qualifying exam, but then wrongly says the same 25% applies to entrance-exam percentiles (the table gives 50% for the ≥90–<95 band).

Fully correct answers after manual review: **38/41 (93%)**. No answer contained invented facts that are absent from the documents; the errors are misreadings of tables.

## Failure analysis

| Question | What happened | Cause | Possible fix |
|---|---|---|---|
| What is the total number of credits in the B.Tech CSE programme? | Answered "not found" | The passage with "TOTAL CREDIT OF PROGRAMME 165" ranked 6th, outside the 4 passages given to the LLM (keyword search ranked it 4th) | Hybrid search (semantic + BM25 keyword scores) or a larger k |
| When do newly admitted B.Tech students report to the academic block? | Said 19 July 2026; correct is 1–2 August 2026 (hostel 30–31 July) | The reporting schedule is a scanned table; OCR reads its rows out of order, so the B.Tech row sits next to the Nursing dates | Table-aware OCR, or re-typing scanned tables as text when adding them |
| How much scholarship can I get with 92% in 12th? | Main answer right, extra claim wrong | LLM generalised one column of a wide table to the other rows | Keep passages with large tables smaller, or ask the model to answer only the question asked |

Out-of-scope handling works in two stages: 3 of 9 questions were stopped at retrieval (nothing above the 0.25 similarity threshold); the other 6 were refused by the LLM because the retrieved passages did not contain the answer (including "fee structure at IIT Delhi" and "Google's placement package", which look similar to real university content).
