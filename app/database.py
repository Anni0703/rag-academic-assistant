"""
SQLite metadata database.

Stores everything that is NOT a vector:
  * documents   - one row per uploaded academic document (Module 1)
  * chunks      - the text of every chunk; chunk.id is also its FAISS vector id (Modules 2-3)
  * query_logs  - every student question and whether it could be answered (Module 4/5)

SQLite ships with Python, so there is nothing to install or configure.
"""
import sqlite3
from contextlib import contextmanager
from datetime import datetime, timezone

from app import config

SCHEMA = """
CREATE TABLE IF NOT EXISTS documents (
    id            INTEGER PRIMARY KEY AUTOINCREMENT,
    title         TEXT NOT NULL,
    category      TEXT NOT NULL,
    description   TEXT DEFAULT '',
    filename      TEXT NOT NULL,          -- original file name
    stored_name   TEXT NOT NULL,          -- name on disk inside data/uploads
    file_type     TEXT NOT NULL,          -- pdf / docx / txt / md
    sha256        TEXT NOT NULL UNIQUE,   -- used to reject duplicate uploads
    size_bytes    INTEGER NOT NULL,
    num_pages     INTEGER DEFAULT 0,
    num_chunks    INTEGER DEFAULT 0,
    uploaded_at   TEXT NOT NULL,
    updated_at    TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS chunks (
    id            INTEGER PRIMARY KEY AUTOINCREMENT,   -- also the FAISS vector id
    document_id   INTEGER NOT NULL REFERENCES documents(id) ON DELETE CASCADE,
    chunk_index   INTEGER NOT NULL,
    page          INTEGER,                              -- NULL for formats without pages
    text          TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_chunks_doc ON chunks(document_id);

CREATE TABLE IF NOT EXISTS query_logs (
    id            INTEGER PRIMARY KEY AUTOINCREMENT,
    question      TEXT NOT NULL,
    answered      INTEGER NOT NULL,       -- 1 = grounded answer given, 0 = not found
    top_score     REAL,
    mode          TEXT,                   -- llm / extractive / not_found / small_talk
    created_at    TEXT NOT NULL
);
"""


def now_iso() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


@contextmanager
def get_conn():
    """Open a connection, commit on success, roll back on error."""
    conn = sqlite3.connect(config.DB_PATH, timeout=30)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON")
    try:
        yield conn
        conn.commit()
    except Exception:
        conn.rollback()
        raise
    finally:
        conn.close()


def init_db() -> None:
    config.ensure_dirs()
    with get_conn() as conn:
        # WAL mode lets students' queries read while a document is being written.
        conn.execute("PRAGMA journal_mode=WAL")
        conn.executescript(SCHEMA)
        # migration: answer feedback (1 = helpful, 0 = not helpful) added in v1.1
        cols = {r["name"] for r in conn.execute("PRAGMA table_info(query_logs)")}
        if "feedback" not in cols:
            conn.execute("ALTER TABLE query_logs ADD COLUMN feedback INTEGER")


def rows_to_dicts(rows) -> list[dict]:
    return [dict(r) for r in rows]
