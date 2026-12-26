"""
Make the data for the online demo on Vercel:

    python scripts/make_vercel_demo_data.py      -> deploy/vercel/data/

Copies the documents and passages from data/ and leaves out everything private:
staff accounts, sign-in sessions and the question log. (The search index is built
on Vercel itself, with the ONNX engine.)
The result is committed to Git, so Vercel can bundle it (the documents are
public university documents). Run it again after changing the knowledge base.
"""
import shutil
import sqlite3
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
SRC = ROOT / "data"
DST = ROOT / "deploy" / "vercel" / "data"


def main() -> None:
    if not (SRC / "app.db").exists():
        sys.exit("data/app.db not found: start the app once and add documents first.")
    if DST.exists():
        shutil.rmtree(DST)
    DST.mkdir(parents=True)
    src = sqlite3.connect(f"file:{SRC / 'app.db'}?mode=ro", uri=True)
    dst = sqlite3.connect(DST / "app.db")
    src.backup(dst)
    src.close()
    for table in ("staff_sessions", "staff_users", "query_logs"):
        dst.execute(f"DELETE FROM {table}")
    dst.execute("UPDATE documents SET added_by = ''")
    dst.commit()
    dst.execute("PRAGMA journal_mode=DELETE")
    dst.execute("VACUUM")
    docs = dst.execute("SELECT COUNT(*) FROM documents").fetchone()[0]
    chunks = dst.execute("SELECT COUNT(*) FROM chunks").fetchone()[0]
    dst.close()
    for sub in ("uploads",):
        if (SRC / sub).exists():
            shutil.copytree(SRC / sub, DST / sub)
    print(f"Demo data written to {DST}: {docs} documents, {chunks} passages, no accounts or question log.")


if __name__ == "__main__":
    main()
