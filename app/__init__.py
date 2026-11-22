"""
RAG Academic Query Assistant.

The settings below must run before PyTorch or FAISS are imported. Both libraries
ship their own copy of the OpenMP threading runtime; on macOS (and sometimes
Windows) loading both in one process crashes Python ("Python quit unexpectedly",
segmentation fault in libomp). Running OpenMP single-threaded and allowing the
duplicate runtime avoids the crash; embedding stays fast for documents of this size.
"""
import os

os.environ.setdefault("KMP_DUPLICATE_LIB_OK", "TRUE")
os.environ.setdefault("OMP_NUM_THREADS", "1")
os.environ.setdefault("MKL_NUM_THREADS", "1")
os.environ.setdefault("TOKENIZERS_PARALLELISM", "false")
