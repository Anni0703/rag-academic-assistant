"""
Entry point for the online demo on Vercel.

Vercel runs the app as a serverless function: the disk is read-only (except /tmp),
instances start and stop on their own, and nothing written survives. So this file:

  * copies the bundled demo data (deploy/vercel/data: the documents and passages -
    no staff accounts, no question log) to /tmp,
  * uses the light ONNX engine for the same embedding model (no PyTorch) and builds
    the search index with it on start (170 passages take a few seconds),
  * makes staff features read-only and limits questions per visitor,
  * loads the model and index before the first request.

Normal use (laptop, university server) starts the app with run.py instead.
The Groq key is set as the LLM_API_KEY environment variable in the Vercel project.
"""
import os
import shutil
from pathlib import Path

ROOT = Path(__file__).resolve().parent
DEMO_DATA = ROOT / "deploy" / "vercel" / "data"
RUN_DATA = Path("/tmp/rag-data")

for key, value in {
    "DATA_DIR": str(RUN_DATA),
    "MODEL_DIR": "/tmp/rag-models",
    "HF_HOME": "/tmp/hf-home",              # the model download needs a writable cache
    "EMBEDDING_BACKEND": "onnx",
    "DEMO_READ_ONLY": "true",
    "TRUST_PROXY_HEADERS": "true",
    "ALLOW_ADMIN_KEY_HEADER": "false",
    "SEED_SAMPLE_DOCS": "false",
    "OCR_ENABLED": "false",
    "QUESTIONS_PER_MINUTE": "6",
    "QUESTIONS_PER_DAY": "40",
}.items():
    os.environ.setdefault(key, value)

if not (RUN_DATA / "app.db").exists():
    shutil.copytree(DEMO_DATA, RUN_DATA, dirs_exist_ok=True, ignore=shutil.ignore_patterns("index"))

from app.database import init_db  # noqa: E402
from app.main import _startup_tasks, app  # noqa: E402,F401  (Vercel serves `app`)

init_db()
_startup_tasks()          # load the model and build the index now; a function has no background thread
