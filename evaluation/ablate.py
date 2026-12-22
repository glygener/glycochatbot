"""Run regression_check.py with one or more Phase 7 code changes switched off.

ABLATE is a comma-separated list of:
  items   - no per-item searches for "list N items" questions
  dedupe  - no near-duplicate removal in the reranker
  trim    - no overlap trimming before the context is built
Example: ABLATE=trim python evaluation/ablate.py --skip-broad --out ...
"""
import os
import runpy
import sys

sys.path[:0] = ["/app/packages", "/app/apps/backend/src"]
off = {name.strip() for name in os.getenv("ABLATE", "").split(",") if name.strip()}

import rag.generator as generator  # noqa: E402
import rag.pipeline as pipeline  # noqa: E402
import rag.reranker as reranker  # noqa: E402

if "items" in off:
    generator.requested_count = lambda question: 0
    pipeline.requested_count = lambda question: 0
if "dedupe" in off:
    reranker.drop_near_duplicates = lambda scored: scored
if "trim" in off:
    pipeline.trim_overlaps = lambda docs: (docs, {id(doc): doc for doc in docs})
print("switched off:", sorted(off) or "nothing", flush=True)

sys.argv = [os.path.join(os.path.dirname(__file__), "regression_check.py")] + sys.argv[1:]
runpy.run_path(sys.argv[0], run_name="__main__")
