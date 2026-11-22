"""
Central configuration for the RAG Academic Query Assistant.

Every setting can be changed from the `.env` file in the project root
(copy `.env.example` to `.env` and edit it). Nothing else in the code
needs to change when you switch LLM provider, embedding model, etc.
"""
import os
from pathlib import Path

from dotenv import load_dotenv

BASE_DIR = Path(__file__).resolve().parent.parent
load_dotenv(BASE_DIR / ".env")


def _get_int(name: str, default: int) -> int:
    try:
        return int(os.getenv(name, default))
    except ValueError:
        return default


def _get_float(name: str, default: float) -> float:
    try:
        return float(os.getenv(name, default))
    except ValueError:
        return default


def _get_bool(name: str, default: bool) -> bool:
    return os.getenv(name, str(default)).strip().lower() in {"1", "true", "yes", "on"}


# ---------------------------------------------------------------- General
INSTITUTION_NAME = os.getenv("INSTITUTION_NAME", "Dev Bhoomi Uttarakhand University")
ADMIN_PASSWORD = os.getenv("ADMIN_PASSWORD", "admin123")
HOST = os.getenv("HOST", "127.0.0.1")
PORT = _get_int("PORT", 8000)
# Development: restart the server automatically when Python code changes.
RELOAD = os.getenv("RELOAD", "false").strip().lower() in {"1", "true", "yes"}

# ---------------------------------------------------------------- Storage
DATA_DIR = Path(os.getenv("DATA_DIR", str(BASE_DIR / "data")))
UPLOAD_DIR = DATA_DIR / "uploads"          # original uploaded files
INDEX_DIR = DATA_DIR / "index"             # FAISS index files
DB_PATH = DATA_DIR / "app.db"              # SQLite metadata database
SAMPLE_DOCS_DIR = BASE_DIR / "sample_docs"
KNOWLEDGE_BASE_DIR = Path(os.getenv("KNOWLEDGE_BASE_DIR", str(BASE_DIR / "knowledge_base")))  # "Import folder"
SEED_SAMPLE_DOCS = _get_bool("SEED_SAMPLE_DOCS", False)

# ---------------------------------------------------------------- Module 1: documents
ALLOWED_EXTENSIONS = {".pdf", ".docx", ".txt", ".md"}
MAX_FILE_MB = _get_int("MAX_FILE_MB", 25)
CATEGORIES = [
    "Syllabus",
    "Examination Rules",
    "Academic Calendar",
    "Notices",
    "Academic Regulations",
    "Fees & Scholarships",
    "Campus & Student Services",
    "Course Material",
    "Other",
]
IMPORT_TIMEOUT = _get_int("IMPORT_TIMEOUT", 60)   # seconds, for "Add from a link"

# ---------------------------------------------------------------- Module 2: chunking
CHUNK_SIZE = _get_int("CHUNK_SIZE", 900)          # characters per chunk
CHUNK_OVERLAP = _get_int("CHUNK_OVERLAP", 150)    # characters shared between chunks
# OCR for scanned (image-only) PDF pages: Apple Vision on macOS, Tesseract elsewhere.
OCR_ENABLED = _get_bool("OCR_ENABLED", True)
OCR_MAX_PAGES = _get_int("OCR_MAX_PAGES", 40)

# ---------------------------------------------------------------- Module 3: embeddings
# "sentence-transformers" = real semantic embeddings (default).
# "hash" = tiny keyword-hashing embedder used only for automated tests / offline checks.
EMBEDDING_BACKEND = os.getenv("EMBEDDING_BACKEND", "sentence-transformers")
EMBEDDING_MODEL = os.getenv("EMBEDDING_MODEL", "sentence-transformers/all-MiniLM-L6-v2")

# ---------------------------------------------------------------- Module 4: retrieval
TOP_K = _get_int("TOP_K", 4)                      # chunks passed to the LLM
MIN_SCORE = _get_float("MIN_SCORE", 0.25)         # cosine similarity threshold (0-1)
MAX_QUERY_CHARS = 1000

# ---------------------------------------------------------------- Module 5: LLM
# Supported: groq | gemini | openai | ollama | none
LLM_PROVIDER = os.getenv("LLM_PROVIDER", "groq").strip().lower()
LLM_API_KEY = os.getenv("LLM_API_KEY", "").strip()
LLM_MODEL = os.getenv("LLM_MODEL", "").strip()
LLM_BASE_URL = os.getenv("LLM_BASE_URL", "").strip()
LLM_TEMPERATURE = _get_float("LLM_TEMPERATURE", 0.2)
LLM_MAX_TOKENS = _get_int("LLM_MAX_TOKENS", 1500)   # reasoning models spend part of this thinking
# For reasoning models (gpt-oss, qwen3): how hard to think. low keeps answers fast.
LLM_REASONING_EFFORT = os.getenv("LLM_REASONING_EFFORT", "low").strip().lower()
LLM_TIMEOUT = _get_int("LLM_TIMEOUT", 60)

# All four providers expose an OpenAI-compatible API, so one LangChain
# class (ChatOpenAI) talks to any of them; only the URL and model differ.
PROVIDER_PRESETS = {
    "groq": {
        "base_url": "https://api.groq.com/openai/v1",
        "model": "openai/gpt-oss-120b",   # llama-3.3-70b-versatile was shut down on 16 Aug 2026
        "needs_key": True,
    },
    "gemini": {
        "base_url": "https://generativelanguage.googleapis.com/v1beta/openai/",
        "model": "gemini-3.8-flash",
        "needs_key": True,
    },
    "openai": {
        "base_url": "https://api.openai.com/v1",
        "model": "gpt-4.1-mini",
        "needs_key": True,
    },
    "ollama": {
        "base_url": "http://localhost:11434/v1",
        "model": "llama3.2",
        "needs_key": False,
    },
}


def ensure_dirs() -> None:
    for d in (DATA_DIR, UPLOAD_DIR, INDEX_DIR):
        d.mkdir(parents=True, exist_ok=True)
