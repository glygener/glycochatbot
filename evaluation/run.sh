#!/usr/bin/env sh
# Run an evaluation script inside the backend image, with ChromaDB from the running app.
#   evaluation/run.sh regression_check.py --out /app/evaluation/results/new.json
#   evaluation/run.sh build_book_key.py
# Start the app first (docker compose -f docker-compose.app.yml up -d); results are
# written to evaluation/results/ on the host.
set -e
cd "$(dirname "$0")/.."
script="$1"; shift
exec docker compose -f docker-compose.app.yml run --rm --no-deps \
  -v "$PWD/evaluation:/app/evaluation" \
  -v "$PWD/eval_questions.csv:/app/eval_questions.csv:ro" \
  backend python "/app/evaluation/$script" "$@"
