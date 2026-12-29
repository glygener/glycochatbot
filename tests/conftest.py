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

# The tests give the same result with and without a .env file in the project folder. Replaced here,
# before the app's modules import it.
try:
    import dotenv
except ImportError:
    pass
else:
    dotenv.load_dotenv = lambda *args, **kwargs: False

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
