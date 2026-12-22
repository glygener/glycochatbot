# Load test: limits before and after pooling (2026-12-20)

## After pooling (same machine, same tests)

Added: Postgres connection pool (20), 100 request threads, 4 CPU search slots, shared
keep-alive HTTP clients for OpenAI and for the frontend, a cap of 32 LLM calls at once.
Settings: `docs/pools.md`.

**No-LLM requests** (sign-in check, chat lookup, two saves; "My name is Sam…"):

| Concurrent | p50 before → after | p95 before → after | Throughput before → after | Errors |
|---|---|---|---|---|
| 1 | 0.038 s → 0.004 s | 0.045 s → 0.007 s | 25 → 210 req/s | 0 |
| 10 | 0.093 s → 0.028 s | 0.133 s → 0.075 s | 100 → 272 req/s | 0 |
| 40 | 0.358 s → 0.109 s | 0.440 s → 0.183 s | 107 → 319 req/s | 0 |
| 80 | 0.668 s → 0.212 s | 0.955 s → 0.761 s | 107 → 254 req/s | 0 |
| 160 | 1.71 s → 0.43 s | 6.51 s → 0.86 s | 58 → 288 req/s | 0 |

Postgres connections peaked at 21 (pool 20 + the health check), against 27 before.

**Real questions** (36 study-guide questions, 72 OpenAI calls both times):

| Concurrent | p50 before → after | p95 before → after | Finished/s before → after | Errors |
|---|---|---|---|---|
| 1 | 6.6 s → 11.6 s* | — | 0.15 → 0.09 | 0 |
| 5 | 10.5 s → 14.7 s | 11.1 s → 17.9 s | 0.45 → 0.28 | 0 |
| 10 | 10.0 s → 10.4 s | 29.8 s → 19.9 s | 0.34 → 0.50 | 0 |
| 20 | 15.8 s → 13.7 s | 21.6 s → 18.2 s | 0.89 → 1.08 | 0 |

\* The first question after the restart loaded the search models (~4 s). Answer times are
dominated by the LLM and vary by question and by OpenAI's load, so small runs are noisy;
at 20 concurrent, typical and slowest waits both improved. Search capacity (~5 questions/s
on 16 cores) is unchanged: it is CPU-bound, and only more cores raise it.

**Streamlit**: 500 sessions, 0 failures, first screen p50 0.94 s (0.91 s before).

---

# Before pooling

Measured on the local Docker stack (MacBook, Docker Desktop VM with 16 CPUs and 7.7 GB RAM),
backend in `login` mode, `LLM_OPTION=openai` (gpt-6-luna, high effort). No code was changed to
run these tests. Raw numbers: `results/*.json`. Scripts: `loadtest.py`, `bench_retrieval.py`.

## Summary

| Layer | Limit found | What it means |
|---|---|---|
| Retrieval + reranking (CPU) | **~5 questions/s** total, whatever the concurrency | The real ceiling for textbook questions on this machine |
| Full answers (with LLM) | 20 at once: typical wait 16 s (6.6 s alone), no errors | Waits grow with load; ~1 answer/s finished at 20 concurrent |
| API thread pool + Postgres (no LLM) | ~107 requests/s, flat from 40 to 80 concurrent | Not a bottleneck for chat; degrades at 160 concurrent |
| Postgres connections | Peak 27 of 100 | No pool needed to stay under the limit today |
| Streamlit sessions | 3,000 open sessions, 0 failures | Sockets are not a limit; first paint slows under bursts |

## 1. API thread pool and Postgres (no LLM)

Full `/chat` requests whose message is a name ("My name is Sam…"): sign-in check, chat lookup,
two message saves, name update. Each step opens its own Postgres connection (no pool).

| Concurrent | Requests | Errors | p50 | p95 | Throughput | Postgres conns (peak) |
|---|---|---|---|---|---|---|
| 1 | 60 | 0 | 0.04 s | 0.05 s | 25 req/s | 2 |
| 10 | 60 | 0 | 0.09 s | 0.13 s | 100 req/s | 5 |
| 40 | 160 | 0 | 0.36 s | 0.44 s | 107 req/s | 23 |
| 80 | 320 | 0 | 0.67 s | 0.96 s | 107 req/s | 23 |
| 160 | 640 | 0 | 1.71 s | 6.51 s | 58 req/s | 27 |

- Throughput stops rising at 40 concurrent: the backend runs synchronous endpoints in a 40-thread
  pool, so extra requests queue. At 160 the queue itself slows things down.
- Opening a Postgres connection takes ~6 ms. A pool would save a few ms per database step and
  cap connections, but it is not what limits chat today.

## 2. Retrieval + reranking (no LLM), inside the backend container

| Threads | p50 per question | p95 | Questions/s |
|---|---|---|---|
| 1 | 0.27 s | 0.31 s | 3.6 |
| 2 | 0.46 s | 0.50 s | 4.3 |
| 4 | 0.84 s | 0.93 s | 4.7 |
| 8 | 1.41 s | 1.63 s | 5.3 |
| 16 | 2.92 s | 4.02 s | 5.0 |
| 32 | 5.93 s | 10.36 s | 4.8 |

- The CPU saturates at ~5 questions/s. Each question embeds the query and scores 20 candidates
  with the cross-encoder; PyTorch already uses all 16 cores for one question.
- Limiting PyTorch threads (`OMP_NUM_THREADS` = 1, 2 or 4) made single questions slower and did
  not raise the ceiling (best 5.2/s). The default is right.
- More capacity needs more CPU: a bigger machine, or more backend replicas on more machines.
  More uvicorn workers on the same machine would not help (same cores).

## 3. Full answers (real textbook questions, LLM calls)

36 study-guide questions, each in its own chat; 72 OpenAI calls (planner + answer per question).

| Concurrent | Errors | p50 | p95 | Finished/s |
|---|---|---|---|---|
| 1 | 0 | 6.6 s | 6.6 s | 0.15 |
| 5 | 0 | 10.5 s | 11.1 s | 0.45 |
| 10 | 0 | 10.0 s | 29.8 s (one slow answer) | 0.34 |
| 20 | 0 | 15.8 s | 21.6 s | 0.89 |

- Most of each answer is the LLM (~6 s). Under load, waits also grow from CPU retrieval and from
  the pipeline's shared pool of 8 helper threads (planner calls and sub-question searches for all
  users go through it).
- No OpenAI rate-limit errors at 20 concurrent.

## 4. Streamlit sessions

Browser-like sessions: WebSocket connect, request a script run, wait for the first screen, keep
the socket open. (They stop at the "Loading…" step because no real browser answers the storage
component, so signed-in sessions with chat history will use more memory than this.)

| Sessions | Opened | Failed | First screen p50 | p95 | Streamlit memory |
|---|---|---|---|---|---|
| 50 | 50 | 0 | 0.55 s | 0.55 s | 67 → 82 MB |
| 200 | 200 | 0 | 0.66 s | 0.78 s | 82 → 102 MB |
| 500 | 500 | 0 | 0.91 s | 1.19 s | 101 → 142 MB |
| 1,500 | 1,500 | 0 | 1.94 s | 3.44 s | 137 → 270 MB |
| 3,000 | 3,000 | 0 | 3.56 s | 6.95 s | 258 → 468 MB |

- Sockets are not a limit (container allows ~1 million open files). Each waiting session costs
  ~0.07 MB. First paint slows when many people arrive at once, because one Python process runs
  every session's script.
- Memory was not fully returned after sessions closed (137 → 258 MB between runs); Streamlit keeps
  closed sessions for a while.

## Findings worth acting on

1. **Fixed: refused questions paid for an LLM call.** The planner call starts before the refusal
   check and is not cancelled, so every refused question costs one planner call (seen in this
   test: 1,389 refused requests made 1,389 planner calls, which kept running for minutes after the
   requests finished). Now the planner starts only after the refusal check; refused questions
   make 0 OpenAI calls (checked live). Answered questions wait ~0.3 s longer, because the planner
   (~2.5 s) no longer overlaps the search (~0.3 s).
2. **Fixed: names with digits were not recognised.** "My name is Tester5" goes to the textbook path (and
   the LLM) instead of the name handler, because the name rule accepted letters only. Names may now
   contain digits after the first letter; "I am 25" is still not a name.
3. **The pipeline's 8 helper threads are shared by all users.** Under load, planner calls and
   sub-question searches queue behind each other. Sizing it with the API thread pool would remove
   that queue (CPU is still the ceiling).
4. **A Postgres pool is a small win, not the fix.** Peak 27 connections at 160 concurrent; a pool
   would save ~6 ms per database step and guarantee the limit.

## Cost of this test

- Real-question test: 72 OpenAI calls (36 planner, 36 answers).
- An earlier run of the no-LLM test used names with digits by mistake (finding 2), so ~1,440
  requests went to the textbook path: ~1,440 low-effort planner calls and 51 full answers.
  Rough estimate under $0.50 at list prices; not checked against billing.
