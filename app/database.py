"""
SQLite metadata database.

Stores everything that is NOT a vector:
  * documents   - one row per uploaded academic document (Module 1)
  * chunks      - the text of every chunk; chunk.id is also its FAISS vector id (Modules 2-3)
  * query_logs  - every student question and whether it could be answered (Module 4/5)
  * staff_users / staff_sessions - staff accounts and their sign-in sessions (app/auth.py)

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

CREATE TABLE IF NOT EXISTS staff_users (
    id                   INTEGER PRIMARY KEY AUTOINCREMENT,
    username             TEXT NOT NULL UNIQUE,
    display_name         TEXT NOT NULL,
    password_hash        TEXT NOT NULL,        -- salted PBKDF2-SHA256, never the password itself
    role                 TEXT NOT NULL DEFAULT 'staff',   -- admin / staff
    active               INTEGER NOT NULL DEFAULT 1,
    must_change_password INTEGER NOT NULL DEFAULT 0,
    created_at           TEXT NOT NULL,
    last_login_at        TEXT
);

CREATE TABLE IF NOT EXISTS staff_sessions (
    token_hash    TEXT PRIMARY KEY,                 -- SHA-256 of the session token
    user_id       INTEGER NOT NULL REFERENCES staff_users(id) ON DELETE CASCADE,
    created_at    TEXT NOT NULL,
    expires_at    TEXT NOT NULL
);
"""

# Columns added after v1.0: (table, column, definition). Added on start-up if missing.
MIGRATIONS = [
    ("query_logs", "feedback", "INTEGER"),               # 1 = helpful, 0 = not helpful (v1.1)
    ("query_logs", "category", "TEXT"),                   # topic the student chose, if any (v1.2)
    ("query_logs", "top_document_id", "INTEGER"),         # best-matching document (v1.2)
    ("query_logs", "top_document", "TEXT"),               # its title, kept if the document is deleted
    ("query_logs", "top_category", "TEXT"),               # its category, for the dashboard's topics
    ("query_logs", "latency_ms", "INTEGER"),              # time to answer (v1.2)
    ("documents", "added_by", "TEXT"),                    # staff member who added the document (v1.2)
]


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
        for table, column, definition in MIGRATIONS:
            cols = {r["name"] for r in conn.execute(f"PRAGMA table_info({table})")}
            if column not in cols:
                conn.execute(f"ALTER TABLE {table} ADD COLUMN {column} {definition}")


def rows_to_dicts(rows) -> list[dict]:
    return [dict(r) for r in rows]
