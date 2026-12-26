"""
Pack the app and its current data into one file for a server:

    python scripts/make_deploy_bundle.py            -> rag-assistant-deploy.tgz

Contains the code, the knowledge-base folder, the settings (.env, including the LLM
key, so keep the file private) and a consistent copy of data/ (database, uploaded
documents, FAISS index). Evaluation output and the local model cache are left out.
On the server:  tar xzf rag-assistant-deploy.tgz && cd rag-assistant && sudo bash deploy/setup.sh <web address>
"""
import argparse
import sqlite3
import sys
import tarfile
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
INCLUDE = ["app", "scripts", "knowledge_base", "deploy", "run.py", "requirements-deploy.txt",
           "requirements.txt", "README.md", ".env.example", ".env"]
SKIP_PARTS = {"__pycache__", ".pytest_cache", ".DS_Store"}


def keep(path: Path) -> bool:
    return not (set(path.parts) & SKIP_PARTS) and path.suffix not in {".pyc", ".tgz", ".log"}


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--out", default=str(ROOT / "rag-assistant-deploy.tgz"))
    args = parser.parse_args()
    out = Path(args.out)
    data = ROOT / "data"
    with tempfile.TemporaryDirectory() as tmp:
        db_copy = Path(tmp) / "app.db"
        if (data / "app.db").exists():               # consistent copy even while the app runs
            src = sqlite3.connect(f"file:{data / 'app.db'}?mode=ro", uri=True)
            dst = sqlite3.connect(db_copy)
            src.backup(dst)
            dst.close()
            src.close()
        tmp_out = Path(tmp) / out.name
        with tarfile.open(tmp_out, "w:gz") as tar:
            for name in INCLUDE:
                path = ROOT / name
                if path.exists():
                    tar.add(path, arcname=f"rag-assistant/{name}", filter=lambda ti: ti if keep(Path(ti.name)) else None)
            if db_copy.exists():
                tar.add(db_copy, arcname="rag-assistant/data/app.db")
            for sub in ("uploads", "index"):
                if (data / sub).exists():
                    tar.add(data / sub, arcname=f"rag-assistant/data/{sub}")
        out.write_bytes(tmp_out.read_bytes())
    print(f"Created {out} ({out.stat().st_size / 1e6:.1f} MB). It contains your LLM key: keep it private.")


if __name__ == "__main__":
    sys.exit(main())
