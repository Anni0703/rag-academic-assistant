# RAG-Powered Intelligent Academic Query Assistant Using LLM

Minor Project, B.Tech CSE, Dev Bhoomi Uttarakhand University
Ananya Mishra (24BTCSE0196) and Praneet Sahay (24BTCSE0203), supervised by Mr. Abhishek Sharma

Students ask academic questions in plain language. The system finds the relevant passages in
the institution's own documents (syllabi, examination rules, academic calendar, notices,
regulations) and an LLM writes an answer grounded **only** in those passages, with numbered
citations. If the documents don't contain the answer, the assistant says so instead of guessing.

```
INDEXING (Module 1 -> 2 -> 3)                         QUERY (Module 6 -> 4 -> 5)
upload PDF/DOCX/TXT/MD                                 student question (React UI)
  -> validate type, size, duplicates                     -> validate, handle follow-ups
  -> extract text, clean, split into chunks              -> embed question (same model)
  -> embed chunks (Sentence-Transformers)                -> FAISS + BM25 hybrid search, top-k
  -> store vectors in FAISS, text in SQLite              -> number-aware re-ranking (semester/unit)
                                                         -> below MIN_SCORE? "not in knowledge base"
                                                         -> prompt = rules + passages + question
                                                         -> LLM answer with [1][2] citations
```

## Project documents

| Document | Where |
| --- | --- |
| Project report (PDF) and its LaTeX source | [`docs/report/`](docs/report/) |
| Review II presentation | [`docs/Review_II_Presentation.pdf`](docs/Review_II_Presentation.pdf) (and `.pptx`) |
| Evaluation results: summary, per-question results, all generated answers | [`docs/evaluation/`](docs/evaluation/) |
| Deployment guide (small Linux server) | [`deploy/README.md`](deploy/README.md) |

---

## 1. Quick start

### Getting the code from GitHub

```bash
git clone https://github.com/<github-account>/rag-academic-assistant.git
cd rag-academic-assistant
```

Your `.env` file (Groq key, staff password) and the `data/` folder (database, search index,
uploaded files) are **not** on GitHub, on purpose. Every computer creates its own: follow the
steps below, put your own Groq key in `.env`, then load the documents with **Import folder**
(see "First start" below).

### Installing

You need **Python 3.10 or newer** (3.12 recommended). Node.js is **not** needed to run the
app, because the React UI is already built into `app/static/`.

**Windows (PowerShell / CMD)**

```bat
cd rag-academic-assistant
python -m venv venv
venv\Scripts\activate
pip install -r requirements.txt
copy .env.example .env
python run.py
```

**macOS / Linux**

```bash
cd rag-academic-assistant
python3 -m venv venv
source venv/bin/activate
# Linux only, optional: install the small CPU version of PyTorch first (avoids a 2 GB GPU download)
pip install torch --index-url https://download.pytorch.org/whl/cpu
pip install -r requirements.txt
cp .env.example .env
python run.py
```

Open **http://127.0.0.1:8000**.

### First start

The first start downloads the embedding model (about 90 MB; later starts load it from disk and
work offline). The knowledge base starts empty: open the **Documents** tab, sign in with the staff
password from `.env`, and click **Import folder**. This adds the official DBUU documents in
`knowledge_base/` and downloads the links listed in `knowledge_base/manifest.json` (needs internet;
1-2 minutes, because scanned PDFs are read with OCR). On Windows/Linux, scanned PDFs need
Tesseract installed (see Troubleshooting).

### Working in VS Code

The project includes VS Code settings in `.vscode/`:

1. **File > Open Folder…** and choose `rag-academic-assistant`. Install the recommended extensions when VS Code asks (Python, Pylance, Python Debugger).
2. **Terminal > Run Task… > "Setup: install everything (first time)"**. This creates `venv/`, installs all packages and creates `.env`.
3. Open `.env` and paste your Groq key after `LLM_API_KEY=`.
4. Press **F5** ("Run Academic Assistant"). The browser opens at http://127.0.0.1:8000 when the server is ready. Breakpoints in `app/` work.

Other configurations in the Run and Debug panel (Cmd/Ctrl+Shift+D):

| Configuration | Use it for |
|---|---|
| Run Academic Assistant | Normal run with the debugger |
| Run with auto-reload | Restarts the server automatically when you edit Python files |
| Run tests (pytest) | Runs the test suite (you can also use the Testing panel, the beaker icon) |
| Evaluate retrieval | Prints the Hit@1 / Hit@3 / MRR table for the report |
| Full stack: backend + React dev server | Edit the React UI with live reload at http://localhost:5173 (needs Node.js) |

On Windows, run the Setup task the same way, then pick `venv\Scripts\python.exe` once with **Python: Select Interpreter**.

### Connect an LLM (2 minutes, free)

1. Create a free API key at **https://console.groq.com/keys**.
2. Open `.env` and set `LLM_API_KEY=your-key` (keep `LLM_PROVIDER=groq`).
3. Restart `python run.py`.

Without a key the app still works: it shows the matching passages instead of a written answer
(the top bar says "Passages only"). The same happens if Groq's free daily limit is used up; answers
come back when the limit resets. The free plan is never charged.

| Provider | `.env` settings | Notes |
|---|---|---|
| Groq (default) | `LLM_PROVIDER=groq`, `LLM_API_KEY=...` | Free tier, very fast, GPT-OSS 120B |
| Google Gemini | `LLM_PROVIDER=gemini`, `LLM_API_KEY=...` | Free key from aistudio.google.com/apikey |
| Ollama (offline) | `LLM_PROVIDER=ollama` | Install Ollama, run `ollama pull llama3.2`. No internet needed. Needs 8 GB+ RAM |
| OpenAI | `LLM_PROVIDER=openai`, `LLM_API_KEY=...` | Paid |
| None | `LLM_PROVIDER=none` | Retrieval only |

All providers use the OpenAI-compatible API, so the code uses one LangChain class (`ChatOpenAI`)
for all of them. Model names change over time; if you get a "model not found" error, set
`LLM_MODEL` to a current model from your provider's model list.

---

## 2. Where each module lives

| Synopsis module | Code | What it does |
|---|---|---|
| **Module 1** Academic Document Management | `app/modules/m1_documents.py`, `m1_web_import.py` | Upload a file or **add from a link** (university website, Google Drive share link, any web page), list, update (metadata or a newer file), delete, re-index. Validates file type (PDF/DOCX/TXT/MD), size (25 MB) and duplicates (SHA-256). Metadata in SQLite, originals in `data/uploads/` |
| **Module 2** Document Processing and Chunking | `app/modules/m2_processing.py` | Extracts text (pypdf, python-docx incl. tables; **OCR for scanned PDFs** with Apple Vision on macOS or Tesseract), removes repeated headers/footers, cleans it (unicode, hyphenation, page numbers, broken lines), splits into ~900-character chunks with 150-character overlap (LangChain `RecursiveCharacterTextSplitter`). Keeps page numbers and adds the section heading to each chunk |
| **Module 3** Embedding and Vector Database | `app/modules/m3_vector_store.py` | `all-MiniLM-L6-v2` (384-dim) embeddings, normalised so inner product = cosine similarity. FAISS `IndexIDMap(IndexFlatIP)`; each vector id equals the chunk's SQLite id. Saved to `data/index/` |
| **Module 4** Query Processing and Retrieval | `app/modules/m4_retrieval.py` | Validates the query, answers greetings, rewrites short follow-ups ("what about its credits?"), embeds the query, top-k search, relevance threshold (`MIN_SCORE`), optional category filter, de-duplication. **Number-aware re-ranking**: "5th sem", "Semester V" and "Semester – 05" are normalised to "semester 5", and passages about the asked semester/unit move up. **Next-passage expansion**: a passage that ends on a heading brings the following passage along |
| **Module 5** LLM-Based Response Generation | `app/modules/m5_generation.py` | Grounded system prompt (answer only from context, cite `[n]`, say "not found" otherwise), last two chat turns for context, LangChain `ChatOpenAI`. Reasoning models (GPT-OSS) think at low effort with the reasoning hidden; their `【1】` citations are normalised to `[1]`. Falls back to showing passages if the LLM is missing or fails |
| **Module 6** User Interface | `frontend/src/` (React + Vite) | Chat with topic tiles, live progress of the four pipeline steps, typed-out answers, clickable citations, source cards with relevance bars, voice input, copy, thumbs up/down feedback, follow-up suggestions. Staff: sign-in, upload/add from link/edit/delete, import folder, re-index, query log with feedback |
| Pipeline (connects 4 + 5) | `app/pipeline.py` | Implements the Figure 4.4 flowchart and logs every question |
| REST API | `app/main.py` | FastAPI endpoints, serves the UI, startup checks |
| Config / database | `app/config.py`, `app/database.py` | All settings come from `.env`; SQLite schema |

---

## 3. Using the app

**Students:** "Ask a question" tab. Click a yellow citation number to jump to the passage it came
from; "Open document" opens the original file. Use "Search in" to limit the search to one category.

**Faculty / staff:** "Documents" tab, then sign in with a staff account. On the first start the app
creates the account `admin` with the password `ADMIN_PASSWORD` from `.env` (default `admin123`); at the
first sign-in it asks for a new password. Admins add more staff accounts on the **Dashboard** tab.
From the Documents tab staff can:

- **Add a document:** upload a file, or switch to **Add from a link** and paste a DBUU page, PDF link or Google Drive link. Pick a category; it is indexed immediately.
- **Edit:** change the title, category or description, or upload a newer version of the file (for example a revised calendar).
- **Delete:** removes the file, its chunks and its vectors.
- **Import folder:** adds every file in the project's `knowledge_base/` folder and downloads the links listed in `knowledge_base/manifest.json` (official DBUU syllabus, calendar, notices...). Already-loaded documents are skipped, so it is safe to click again.
- **Re-index knowledge base:** rebuilds everything. Use this after changing `CHUNK_SIZE`/`CHUNK_OVERLAP`.

**Dashboard tab (staff, v1.2):** questions per day, share answered from the documents, popular topics
and documents, questions the documents could not answer (grouped, most frequent first), answers rated
"not helpful", busiest hours, typical answer time, and the full list of recent questions.

**Staff accounts (v1.2):** every staff member has their own username and password (stored only as a
salted PBKDF2-SHA256 hash). Roles: **admin** (everything, including accounts) and **staff** (documents
and dashboard). New accounts get a temporary password that must be changed at first sign-in; five wrong
passwords lock an account for 15 minutes; sessions expire after 12 hours. Each document records which
staff member added it.

**Hybrid search (v1.2):** a BM25 keyword index over the same passages is combined with semantic search,
so passages that share the question's exact words (for example "total credits", "165") rank higher. Set
`HYBRID_WEIGHT` in `.env` (0 = semantic only). Questions that name a semester, unit, module or chapter number
skip the keyword part, because keyword scores cannot tell "semester 5" from "semester 4"; for those the
number-aware re-ranking decides the order.

**Deployment:** the app can run on a free 1 GB Linux server (for example Azure for Students):
`requirements-deploy.txt` installs it without PyTorch, using ONNX Runtime for the same embedding
model (`EMBEDDING_BACKEND=onnx`), and `deploy/setup.sh` sets up HTTPS, the service and per-visitor
question limits. See [`deploy/README.md`](deploy/README.md).
An **online demo** can also run on Vercel for free (`vercel_app.py`, `pyproject.toml`): students can
ask questions there, while staff features are read-only because Vercel cannot store files.

The real knowledge base is `knowledge_base/` (23 official DBUU documents: programme grid, examination
rules, academic calendar, notices, scholarships, hostel, transport, library, placement, grievance and
anti-ragging). The files in `sample_docs/` are **made-up demo content** (each says so at the top) and
are only loaded if you set `SEED_SAMPLE_DOCS=true`.

---

## 4. API

Interactive documentation: **http://127.0.0.1:8000/docs**

| Method | Endpoint | Who | Purpose |
|---|---|---|---|
| GET | `/api/health` | all | Status, LLM, knowledge base counts |
| GET | `/api/meta` | all | Categories, limits and starter questions for the UI |
| POST | `/api/chat` | all | `{question, history[], category?}` returns the answer, sources, mode and scores |
| POST | `/api/feedback` | all | `{query_id, helpful}` thumbs up/down on an answer |
| GET | `/api/documents` | all | List documents |
| GET | `/api/documents/{id}/file` | all | Download / view the original |
| POST | `/api/documents` | staff | Upload (multipart: file, category, title, description) |
| PATCH | `/api/documents/{id}` | staff | Update metadata and/or replace the file |
| DELETE | `/api/documents/{id}` | staff | Delete |
| POST | `/api/auth/login` | all | `{username, password}` returns a session token and the staff member |
| POST | `/api/auth/logout` | staff | Ends the session |
| GET | `/api/auth/me` | staff | The signed-in staff member |
| POST | `/api/auth/change-password` | staff | `{current_password, new_password}` |
| GET / POST | `/api/admin/staff` | admin | List / add staff accounts `{username, display_name, password, role}` |
| PATCH / DELETE | `/api/admin/staff/{id}` | admin | Change role, (de)activate, set a temporary password, delete |
| GET | `/api/admin/analytics` | staff | `?days=30&tz=330` dashboard data |
| GET | `/api/admin/search` | staff | `?q=...&k=8&rerank=true&expand=true&hybrid=true` shows which passages retrieval picks, with scores (search inspector) |
| POST | `/api/admin/import-folder` | staff | Adds every file in `knowledge_base/` plus the links in its `manifest.json` (skips duplicates) |
| POST | `/api/admin/import-url` | staff | `{url, category, title?, description?}` downloads a file/Drive link/web page and indexes it |
| POST | `/api/admin/reindex` | staff | Rebuild the index |
| GET | `/api/admin/queries` | staff | Query log and statistics |

Staff endpoints need the header `Authorization: Bearer <token>` from `/api/auth/login`. For scripts,
`X-Admin-Key: <ADMIN_PASSWORD>` also works while `ALLOW_ADMIN_KEY_HEADER=true` (turn it off when deployed).

---

## 5. Testing and evaluation

```bash
python -m pytest -q                    # 59 automated tests (processing, retrieval, accounts, dashboard, full API)
python scripts/evaluate.py             # retrieval evaluation, about 1 minute, no LLM calls
python scripts/evaluate.py --sweep     # hybrid search with different keyword weights
python scripts/evaluate.py --answers   # also full answers: ~17 min and ~100K Groq tokens (half the free daily limit)
```

The test set `scripts/eval_questions.json` has **41 questions with known answers** from the real
knowledge base (including a follow-up, a Hinglish question and a scanned table) and **9 out-of-scope
questions** that must be refused. `evaluate.py` compares four retrieval methods and scores the answers.

Results of the live run on 11 December 2026 (version 1.2; full report, per-question results and all answers in
[`docs/evaluation/`](docs/evaluation/)):

| Retrieval method | Hit@1 | Hit@3 | Hit@4 (passages given to the LLM) | MRR@10 |
|---|---|---|---|---|
| Keyword search (BM25) | 63% | 73% | 80% | 0.701 |
| Semantic search (FAISS), no re-ranking | 51% | 80% | 85% | 0.661 |
| Version 1.0 (semantic + number-aware re-ranking + next-passage expansion) | 59% | 88% | 98% | 0.744 |
| **Version 1.2** (hybrid keyword + semantic, with re-ranking) | **78%** | **93%** | **100%** | **0.864** |

| Answers (GPT-OSS 120B on Groq) | Version 1.0 | Version 1.2 |
|---|---|---|
| All expected facts present | 39/41 (95%) | 40/41 (98%) |
| Cited the correct document | 40/41 (98%) | 41/41 (100%) |
| Out-of-scope questions refused | 9/9 (100%) | 9/9 (100%) |
| Response time per answer | median 0.78 s, 95th pct 1.90 s | median 0.79 s, 95th pct 2.20 s |

Metrics: **Hit@k** is the share of questions whose correct passage is in the top k; **MRR** is the mean
reciprocal rank of the first correct passage. If real questions come back "not found", lower
`MIN_SCORE` in `.env` (e.g. 0.20); if off-topic questions get answered, raise it (e.g. 0.30).
The staff search inspector (`/api/admin/search`) shows the scores to choose from.

---

## 6. Changing the user interface

Needs Node.js 20.19+ or 22.12+.

```bash
cd frontend
npm install
npm run dev      # http://localhost:5173 with live reload (keep python run.py running too)
npm run build    # writes the production build to app/static/
```

Starter questions are at the top of `frontend/src/components/ChatView.jsx`; colours and fonts are
in `frontend/src/styles.css`.

---

## 7. Project structure

```
rag-academic-assistant/
├── run.py                      start the app
├── requirements.txt
├── .env.example                copy to .env
├── app/
│   ├── main.py                 FastAPI app + REST API
│   ├── pipeline.py             RAG flow (Modules 4 + 5)
│   ├── config.py               settings from .env
│   ├── database.py             SQLite schema
│   ├── modules/
│   │   ├── m1_documents.py     Module 1
│   │   ├── m2_processing.py    Module 2
│   │   ├── m3_vector_store.py  Module 3
│   │   ├── m4_retrieval.py     Module 4
│   │   └── m5_generation.py    Module 5
│   └── static/                 built React UI (Module 6)
├── frontend/                   React source (Module 6)
├── knowledge_base/             official DBUU documents + manifest.json (Import folder)
├── sample_docs/                demo documents (PDF, DOCX, TXT, MD)
├── docs/evaluation/            evaluation results (summary, per-question CSV, all answers)
├── scripts/
│   ├── evaluate.py             retrieval + answer evaluation
│   └── eval_questions.json     labelled test questions
├── tests/                      pytest suite
└── data/                       created at runtime: uploads, FAISS index, app.db
```

---

## 8. Troubleshooting

| Problem | Fix |
|---|---|
| `pip install` fails on torch | Use Python 3.11 or 3.12. On Linux install the CPU wheel first (see Quick start) |
| First start stuck on "Loading the embedding model" | It's downloading ~90 MB from Hugging Face; check your internet. On a college network/proxy, download once at home |
| Answers suddenly show only passages, later in the day | Groq's free daily limit is used up (429 in the terminal). It resets automatically; nothing is charged |
| "Passages only, no LLM connected" | `LLM_API_KEY` is empty or `LLM_PROVIDER=none`; restart after editing `.env` |
| Answer shows "The language model couldn't be reached" | Wrong key (401), wrong model name (404), no internet, or Ollama not running. The exact error is printed in the terminal |
| "No text could be extracted" / "no OCR engine is installed" | The PDF is a scan. Run `venv/bin/pip install -r requirements.txt` (installs Apple Vision OCR on Mac). On Windows/Linux also install Tesseract |
| Port 8000 already in use | Set `PORT=8001` in `.env` |
| You changed `EMBEDDING_MODEL` | The index is rebuilt automatically on the next start |
| Start over with an empty knowledge base | Stop the app and delete the `data/` folder, start it again and click **Import folder** |

---

## 9. Working together with Git

The repository is the shared copy of the code. A simple routine for two people:

1. Before you start working: `git pull` (or **Sync** in VS Code's Source Control panel).
2. After a change that works: commit with a short message saying what changed, then `git push`.
3. Never commit `.env` (it holds your API key); `.gitignore` already excludes it, together with
   `data/`, `venv/` and `node_modules/`.
4. Each computer keeps its own knowledge base in `data/`. After pulling new files into
   `knowledge_base/`, click **Import folder** to add them (documents already loaded are skipped).
