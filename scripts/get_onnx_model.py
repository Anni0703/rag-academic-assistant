"""
Download the ONNX version of the embedding model (about 90 MB, once).

    python scripts/get_onnx_model.py

It is used when EMBEDDING_BACKEND=onnx (small servers, no PyTorch). The files go to
data/models/ and are reused afterwards, so the app also works offline.
"""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from app import config  # noqa: E402
from app.modules.m3_vector_store import OnnxEmbedder  # noqa: E402

folder = OnnxEmbedder.model_folder(config.EMBEDDING_MODEL, download=True)
for name in OnnxEmbedder.FILES:
    path = folder / name
    print(f"{'OK ' if path.exists() else 'MISSING'} {path} ({path.stat().st_size / 1e6:.1f} MB)" if path.exists()
          else f"MISSING {path}")
print("Done. The ONNX model is ready.")
