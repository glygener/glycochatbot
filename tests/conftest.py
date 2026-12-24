import os
import sys
import types
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
for sub in ("packages", "apps/backend/src", "apps/ingestion/src"):
    path = str(ROOT / sub)
    if path not in sys.path:
        sys.path.insert(0, path)

os.environ.setdefault("AUTH_SECRET", "only-for-the-tests-0123456789abcdef")

# Heavy optional dependencies are stubbed when absent so the logic tests stay fast.
for name, attrs in {
    "chromadb": {"HttpClient": object, "PersistentClient": object},
    "langchain_chroma": {"Chroma": object},
    "langchain_huggingface": {"HuggingFaceEmbeddings": object},
}.items():
    try:
        __import__(name)
    except ImportError:
        sys.modules[name] = types.SimpleNamespace(**attrs)
