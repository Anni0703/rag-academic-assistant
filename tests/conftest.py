"""
Test configuration: runs everything against a temporary data folder with the
lightweight hashing embedder, so tests are fast and need no model download.
"""
import os
import tempfile

_tmp = tempfile.mkdtemp(prefix="aqa-test-")
os.environ["DATA_DIR"] = _tmp
os.environ["EMBEDDING_BACKEND"] = "hash"
os.environ["LLM_PROVIDER"] = "none"
os.environ["SEED_SAMPLE_DOCS"] = "false"
os.environ["ADMIN_PASSWORD"] = "test-pass"
os.environ["MIN_SCORE"] = "0.2"

import time  # noqa: E402

import pytest  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402


@pytest.fixture(scope="session")
def client():
    from app.main import app, startup_state

    with TestClient(app) as c:
        for _ in range(100):
            if startup_state["ready"]:
                break
            time.sleep(0.1)
        yield c


@pytest.fixture
def admin():
    return {"X-Admin-Key": "test-pass"}
