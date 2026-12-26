"""
Check that the ONNX version of the embedding model gives the same vectors as the
PyTorch version that built the current index.

    python scripts/check_onnx.py

It embeds every passage again with ONNX Runtime and compares the result with the
vector stored in the FAISS index (which was made with Sentence-Transformers/PyTorch).
Then run the evaluation with ONNX to compare retrieval results:
    EMBEDDING_BACKEND=onnx python scripts/evaluate.py
"""
import os
import sys
from pathlib import Path

os.environ["EMBEDDING_BACKEND"] = "onnx"
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import numpy as np  # noqa: E402

from app import config  # noqa: E402
from app.database import get_conn, init_db, rows_to_dicts  # noqa: E402
from app.modules import m3_vector_store as m3  # noqa: E402

init_db()
store = m3.get_store()
if store.count == 0:
    sys.exit("The index is empty: start the app once with the default (PyTorch) backend first.")

with get_conn() as conn:
    rows = rows_to_dicts(conn.execute(
        "SELECT c.id, c.text, d.title FROM chunks c JOIN documents d ON d.id = c.document_id ORDER BY c.id"))
stored = store.get_vectors([r["id"] for r in rows])
rows = [r for r in rows if r["id"] in stored]
onnx = m3.embed_texts([m3.chunk_embedding_text(r["title"], r["text"]) for r in rows])
ref = np.stack([stored[r["id"]] for r in rows])

cos = (onnx * ref).sum(axis=1)
diff = np.abs(onnx - ref).max()
print(f"Passages compared      : {len(rows)}")
print(f"Lowest cosine similarity: {cos.min():.6f}   (1.000000 = identical)")
print(f"Largest difference      : {diff:.2e}")
print("RESULT:", "same vectors" if cos.min() > 0.9999 else "DIFFERENT - do not switch backends")
