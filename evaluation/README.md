# Evaluation and regression check

Run this before a change to retrieval, prompts, models or `config/llms.json` ships. It
answers questions through the real `RAGPipeline.ask()` and compares the result with the
previous version.

## What it measures

**Graded study questions** (`study_questions.json`, 15 questions: 5 easy, 5 medium, 5 hard)

- **Book-key grade (main score):** the original answer key was written from general
  knowledge and rewards facts the textbook does not contain. `build_book_key.py` split
  each key into key points and checked every point against the indexed book. Only what
  the book states is graded (see `book_key.md`).
  Grade = 10 × (covered + ½ partly covered) / points, minus 1 per factual error (at most 2).
- **Holistic grade:** a 0–10 grade against the original key, with the rubric used for the
  manual grading, kept for comparison with that grading.

**Broad set** (`../eval_questions.csv`: 348 single questions and 36 conversation turns)

- refusals
- whether an expected chapter is cited
- banned voice phrases ("passages", "the textbook", ...)
- answer length and seconds per answer
- a judge's 1–5 scores for *grounded* (every claim is supported by the passages shown)
  and *answers* (the answer addresses the question)

Both parts are judged by `gpt-6-luna` by default (low cost). `--judge-model` and
`--broad-judge-model` choose another judge; use a costlier model only when its cost is
agreed. Grades from different judges are not comparable, so both versions in a
comparison must use the same judges. The book key in `study_questions.json` was checked
with `gpt-5.5`.

## How to run

Start the app first: `docker compose -f docker-compose.streamlit.app.yml up --build -d`. One run
takes about 15–20 minutes and costs roughly $1–3 in OpenAI usage.

```bash
# 1. Results for the version currently built (run once on the old version, once on the new)
evaluation/run.sh regression_check.py --out /app/evaluation/results/new.json

# 2. Compare: prints each metric and PASS or FAIL
evaluation/run.sh regression_check.py --compare /app/evaluation/results/old.json /app/evaluation/results/new.json
```

To test settings without rebuilding, override LLM options and the system prompt. For
example, the settings before sub-question search:

```bash
evaluation/run.sh regression_check.py --out /app/evaluation/results/before.json \
  --set top_k_rerank=6 --set max_chunks_per_chapter=3 --set sub_queries=0 \
  --system-prompt /app/evaluation/prompts/system_before.txt
```

Other options:

- `--skip-graded` / `--skip-broad`
- `--limit N`: the first N broad questions, for a quick check
- `--workers N`

## FAIL rules

A comparison fails when the new version is worse than the old by more than:

| Metric | Allowed drop |
|---|---|
| Book-key grade, holistic grade | 0.3 (run-to-run noise on 15 questions) |
| Expected chapter cited | 2 percentage points |
| Grounded, answers | 0.1 |
| Refusals | 4 more |
| Answers with banned voice phrases | 2 more |

Check latency (`*_secs`) and length (`*_words`) by eye.

## Changing the book key

Edit `book_key` (what is graded) in `study_questions.json`, then refresh the readable copy:

```bash
python3 evaluation/build_book_key.py --in evaluation/study_questions.json --review-only
```

To rebuild the key from scratch (for example after re-ingesting the book), or for some
questions only, run `evaluation/run.sh build_book_key.py [--only 6 15]`.

## Where missed key points are lost

    evaluation/run.sh key_point_recall.py --out /app/evaluation/results/recall.json

Asks the 15 study questions and checks every answer-key point the book contains twice:
is it in the retrieved passages, and is it in the answer. Points missed but present in
the passages are an answer-writing problem; points not in the passages are a search problem.

The regression gate fails a change if the expected chapter disappears from both Sources
and Related (broad_expected_chapter_listed). Whether it is under Sources is reported only.
