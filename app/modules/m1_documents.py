"""
MODULE 1 - Academic Document Management
=======================================
Handles uploading, organising, updating, removing and re-indexing the
academic documents that make up the assistant's knowledge base.

Use cases covered (Figure 4.5): Upload documents, Update / remove documents,
Re-index knowledge base.

Every upload goes through the indexing flow of Figure 4.3:
    validate format & size -> Module 2 (extract, clean, chunk)
    -> save metadata + chunks in SQLite -> Module 3 (embed + store in FAISS)
"""
from __future__ import annotations

import hashlib
import logging
import uuid
from pathlib import Path

from app import config
from app.database import get_conn, now_iso, rows_to_dicts
from app.modules import m2_processing, m3_vector_store
from app.modules.m2_processing import ProcessingError

log = logging.getLogger(__name__)


class DocumentError(Exception):
    """Validation or processing problem that should be shown to the user."""

    def __init__(self, message: str, status_code: int = 400):
        super().__init__(message)
        self.status_code = status_code


# --------------------------------------------------------------------------
# Validation
# --------------------------------------------------------------------------
def validate_upload(filename: str, data: bytes, category: str) -> str:
    """Check file type, size and category. Returns the lower-case extension."""
    ext = Path(filename or "").suffix.lower()
    if ext not in config.ALLOWED_EXTENSIONS:
        allowed = ", ".join(sorted(e.lstrip(".").upper() for e in config.ALLOWED_EXTENSIONS))
        raise DocumentError(f"Unsupported file type '{ext or 'none'}'. Allowed: {allowed}.")
    if not data:
        raise DocumentError("The uploaded file is empty.")
    if len(data) > config.MAX_FILE_MB * 1024 * 1024:
        raise DocumentError(f"File is larger than the {config.MAX_FILE_MB} MB limit.")
    if category not in config.CATEGORIES:
        raise DocumentError(f"Unknown category '{category}'.")
    return ext


def _sha256(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def _default_title(filename: str) -> str:
    stem = Path(filename).stem.replace("_", " ").replace("-", " ")
    return " ".join(stem.split()).strip() or "Untitled document"


# --------------------------------------------------------------------------
# Indexing helpers
# Heavy work (text extraction, embedding) happens BEFORE the database write,
# so the SQLite transaction stays short and never blocks student queries.
# --------------------------------------------------------------------------
def _process(path: Path) -> m2_processing.ProcessedDocument:
    """Module 2: extract, clean and chunk a file."""
    try:
        return m2_processing.process_file(path)
    except ProcessingError as exc:
        raise DocumentError(str(exc)) from exc


def _embed(title: str, texts: list[str]):
    """Module 3: embed chunk texts (with the document title as context)."""
    return m3_vector_store.embed_texts(
        [m3_vector_store.chunk_embedding_text(title, t) for t in texts]
    )


def _insert_chunks(conn, doc_id: int, processed: m2_processing.ProcessedDocument) -> list[int]:
    """Write chunks to SQLite and return their ids (= FAISS vector ids)."""
    ids = []
    for ch in processed.chunks:
        cur = conn.execute(
            "INSERT INTO chunks (document_id, chunk_index, page, text) VALUES (?, ?, ?, ?)",
            (doc_id, ch.index, ch.page, ch.text),
        )
        ids.append(cur.lastrowid)
    conn.execute(
        "UPDATE documents SET num_pages = ?, num_chunks = ?, updated_at = ? WHERE id = ?",
        (processed.num_pages, len(ids), now_iso(), doc_id),
    )
    return ids


def _chunk_ids(conn, doc_id: int) -> list[int]:
    return [r["id"] for r in conn.execute("SELECT id FROM chunks WHERE document_id = ?", (doc_id,))]


# --------------------------------------------------------------------------
# Public API
# --------------------------------------------------------------------------
def add_document(
    filename: str,
    data: bytes,
    category: str,
    title: str | None = None,
    description: str = "",
    added_by: str = "",
) -> dict:
    """Validate, store, process and index a new academic document."""
    ext = validate_upload(filename, data, category)
    digest = _sha256(data)

    with get_conn() as conn:
        existing = conn.execute(
            "SELECT id, title FROM documents WHERE sha256 = ?", (digest,)
        ).fetchone()
    if existing:
        raise DocumentError(
            f"This file is already in the knowledge base as '{existing['title']}'.", 409
        )

    doc_title = (title or "").strip() or _default_title(filename)
    stored_name = f"{uuid.uuid4().hex}{ext}"
    path = config.UPLOAD_DIR / stored_name
    config.ensure_dirs()
    path.write_bytes(data)

    chunk_ids: list[int] = []
    try:
        processed = _process(path)                                   # Module 2
        if processed.ocr_pages:
            note = f"Scanned document: text of {processed.ocr_pages} page(s) recognised by OCR ({processed.ocr_engine})."
            description = f"{description.strip()} {note}".strip()
        vectors = _embed(doc_title, [c.text for c in processed.chunks])  # Module 3
        with get_conn() as conn:                                     # short write transaction
            ts = now_iso()
            cur = conn.execute(
                """INSERT INTO documents
                   (title, category, description, filename, stored_name, file_type,
                    sha256, size_bytes, uploaded_at, updated_at, added_by)
                   VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)""",
                (doc_title, category, description.strip(), Path(filename).name, stored_name,
                 ext.lstrip("."), digest, len(data), ts, ts, (added_by or "").strip() or None),
            )
            doc_id = cur.lastrowid
            chunk_ids = _insert_chunks(conn, doc_id, processed)
            # Added inside the transaction: if FAISS fails, the DB rows roll back too.
            m3_vector_store.get_store().add(chunk_ids, vectors)
    except Exception:
        path.unlink(missing_ok=True)
        if chunk_ids:
            m3_vector_store.get_store().remove(chunk_ids)
        raise

    log.info("Indexed '%s' (%d chunks)", filename, len(chunk_ids))
    return get_document(doc_id)


def list_documents() -> list[dict]:
    with get_conn() as conn:
        rows = conn.execute(
            """SELECT id, title, category, description, filename, file_type, size_bytes,
                      num_pages, num_chunks, uploaded_at, updated_at, added_by
               FROM documents ORDER BY uploaded_at DESC, id DESC"""
        ).fetchall()
    return rows_to_dicts(rows)


def get_document(doc_id: int) -> dict:
    with get_conn() as conn:
        row = conn.execute(
            """SELECT id, title, category, description, filename, stored_name, file_type,
                      size_bytes, num_pages, num_chunks, uploaded_at, updated_at, added_by
               FROM documents WHERE id = ?""",
            (doc_id,),
        ).fetchone()
    if not row:
        raise DocumentError("Document not found.", 404)
    return dict(row)


def get_document_path(doc_id: int) -> tuple[Path, str]:
    doc = get_document(doc_id)
    path = config.UPLOAD_DIR / doc["stored_name"]
    if not path.exists():
        raise DocumentError("The original file is missing from storage.", 404)
    return path, doc["filename"]


def delete_document(doc_id: int) -> None:
    doc = get_document(doc_id)
    with get_conn() as conn:
        ids = _chunk_ids(conn, doc_id)
        conn.execute("DELETE FROM chunks WHERE document_id = ?", (doc_id,))
        conn.execute("DELETE FROM documents WHERE id = ?", (doc_id,))
    m3_vector_store.get_store().remove(ids)
    (config.UPLOAD_DIR / doc["stored_name"]).unlink(missing_ok=True)
    log.info("Deleted document %s (%d chunks)", doc_id, len(ids))


def update_document(
    doc_id: int,
    title: str | None = None,
    category: str | None = None,
    description: str | None = None,
    filename: str | None = None,
    data: bytes | None = None,
) -> dict:
    """
    Update a document's details and/or replace its file with a newer version
    (e.g. a revised academic calendar). The document keeps its id.
    """
    doc = get_document(doc_id)
    new_title = (title or "").strip() or doc["title"]
    new_category = category or doc["category"]
    if new_category not in config.CATEGORIES:
        raise DocumentError(f"Unknown category '{new_category}'.")
    new_description = doc["description"] if description is None else description.strip()

    replacing_file = data is not None and filename
    new_path = None
    if replacing_file:
        ext = validate_upload(filename, data, new_category)
        digest = _sha256(data)
        with get_conn() as conn:
            clash = conn.execute(
                "SELECT title FROM documents WHERE sha256 = ? AND id != ?", (digest, doc_id)
            ).fetchone()
        if clash:
            raise DocumentError(f"This file is already uploaded as '{clash['title']}'.", 409)
        new_path = config.UPLOAD_DIR / f"{uuid.uuid4().hex}{ext}"
        new_path.write_bytes(data)

    if not replacing_file and new_title == doc["title"]:
        # Only category/description changed: no re-embedding needed.
        with get_conn() as conn:
            conn.execute(
                "UPDATE documents SET category = ?, description = ?, updated_at = ? WHERE id = ?",
                (new_category, new_description, now_iso(), doc_id),
            )
        return get_document(doc_id)

    store = m3_vector_store.get_store()
    try:
        # Heavy work first, outside the database transaction.
        if replacing_file:
            processed = _process(new_path)
            vectors = _embed(new_title, [c.text for c in processed.chunks])
        else:
            # Title is part of each chunk's embedding text, so re-embed the same chunks.
            with get_conn() as conn:
                existing = rows_to_dicts(
                    conn.execute("SELECT id, text FROM chunks WHERE document_id = ? ORDER BY id", (doc_id,))
                )
            vectors = _embed(new_title, [r["text"] for r in existing])

        with get_conn() as conn:
            old_ids = _chunk_ids(conn, doc_id)
            conn.execute(
                "UPDATE documents SET title = ?, category = ?, description = ?, updated_at = ? WHERE id = ?",
                (new_title, new_category, new_description, now_iso(), doc_id),
            )
            if replacing_file:
                conn.execute(
                    """UPDATE documents SET filename = ?, stored_name = ?, file_type = ?,
                       sha256 = ?, size_bytes = ? WHERE id = ?""",
                    (Path(filename).name, new_path.name, new_path.suffix.lstrip("."),
                     digest, len(data), doc_id),
                )
                conn.execute("DELETE FROM chunks WHERE document_id = ?", (doc_id,))
                new_ids = _insert_chunks(conn, doc_id, processed)
            else:
                new_ids = [r["id"] for r in existing]
        # DB committed -> swap the vectors
        store.remove(old_ids)
        store.add(new_ids, vectors)
    except Exception:
        if new_path:
            new_path.unlink(missing_ok=True)
        raise

    if replacing_file:
        (config.UPLOAD_DIR / doc["stored_name"]).unlink(missing_ok=True)
    return get_document(doc_id)


def reindex_all(reprocess_files: bool = True) -> dict:
    """
    Rebuild the whole vector index.
    reprocess_files=True  -> re-extract and re-chunk every stored file (use after
                             changing CHUNK_SIZE / CHUNK_OVERLAP).
    reprocess_files=False -> only re-embed the chunk texts already in the database
                             (use after changing the embedding model).
    """
    store = m3_vector_store.get_store()
    store.reset()
    total_chunks, failed = 0, []

    for doc in list_documents():
        try:
            if reprocess_files:
                full = get_document(doc["id"])
                processed = _process(config.UPLOAD_DIR / full["stored_name"])
                vectors = _embed(doc["title"], [c.text for c in processed.chunks])
                with get_conn() as conn:
                    conn.execute("DELETE FROM chunks WHERE document_id = ?", (doc["id"],))
                    ids = _insert_chunks(conn, doc["id"], processed)
            else:
                with get_conn() as conn:
                    rows = rows_to_dicts(
                        conn.execute("SELECT id, text FROM chunks WHERE document_id = ? ORDER BY id", (doc["id"],))
                    )
                ids = [r["id"] for r in rows]
                vectors = _embed(doc["title"], [r["text"] for r in rows])
            store.add(ids, vectors)
            total_chunks += len(ids)
        except Exception as exc:  # noqa: BLE001 - keep going, report at the end
            log.exception("Re-index failed for document %s", doc["id"])
            failed.append({"id": doc["id"], "title": doc["title"], "error": str(exc)})

    store.save()
    return {
        "documents": len(list_documents()) - len(failed),
        "chunks": total_chunks,
        "vectors": store.count,
        "failed": failed,
    }


def knowledge_base_stats() -> dict:
    with get_conn() as conn:
        docs = conn.execute("SELECT COUNT(*) AS n FROM documents").fetchone()["n"]
        chunks = conn.execute("SELECT COUNT(*) AS n FROM chunks").fetchone()["n"]
        by_cat = rows_to_dicts(
            conn.execute(
                "SELECT category, COUNT(*) AS count FROM documents GROUP BY category ORDER BY count DESC"
            )
        )
    return {
        "documents": docs,
        "chunks": chunks,
        "vectors": m3_vector_store.get_store().count,
        "by_category": by_cat,
    }


def seed_sample_documents() -> int:
    """Load the demo documents from sample_docs/ on the very first start."""
    marker = config.DATA_DIR / ".samples_seeded"
    if marker.exists() or not config.SAMPLE_DOCS_DIR.exists():
        return 0
    manifest = {   # file stem -> (category, title)
        "btech_cse_semester5_syllabus": ("Syllabus", "B.Tech CSE Semester V Syllabus"),
        "examination_and_evaluation_rules": ("Examination Rules", "Examination and Evaluation Rules"),
        "academic_calendar_2026_27": ("Academic Calendar", "Academic Calendar 2026-27"),
        "academic_regulations_btech": ("Academic Regulations", "B.Tech Academic Regulations"),
        "notice_minor_project_evaluation": ("Notices", "Notice: Minor Project-I Evaluation Schedule"),
        "notice_hackathon_2026": ("Notices", "Notice: Inter-College Hackathon 2026"),
    }
    added = 0
    for path in sorted(config.SAMPLE_DOCS_DIR.iterdir()):
        if path.suffix.lower() not in config.ALLOWED_EXTENSIONS:
            continue
        category, title = manifest.get(path.stem.lower(), ("Other", None))
        try:
            add_document(
                path.name, path.read_bytes(), category, title=title,
                description="Sample document for demonstration",
            )
            added += 1
        except DocumentError as exc:
            log.warning("Skipped sample %s: %s", path.name, exc)
    marker.write_text("Sample documents were loaded once. Delete this file to load them again.\n")
    return added
