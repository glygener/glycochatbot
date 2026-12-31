# Pools and concurrency settings

The backend reuses connections and threads instead of creating them per request, and
puts requests in a queue where a resource is limited. All settings are environment
variables (defaults in `docker-compose.base.yml`); none needs changing for a small server.

| Layer | What is pooled | Setting | Default | When everything is busy |
|---|---|---|---|---|
| Request threads | Threads that run the API's endpoints | `API_THREADS` | 100 | Requests queue for a thread |
| Postgres | Open database connections, lent per database step | `DATABASE_POOL_SIZE` | 20 | Wait up to `DATABASE_POOL_TIMEOUT` (10 s), then HTTP 503 |
| Search (CPU) | Slots for embedding + reranking | `RAG_CPU_SLOTS` | 4 | Questions wait their turn, in order |
| Search threads | Threads for sub-question searches | `RAG_SEARCH_THREADS` | 16 | Searches queue |
| LLM calls | Calls running at once to OpenAI/Groq | `LLM_MAX_CONCURRENCY` | 32 | Wait up to `LLM_SLOT_TIMEOUT` (60 s), then HTTP 503 |
| OpenAI HTTP | Keep-alive TLS connections to the API, shared by the answer model and planner | `LLM_MAX_CONNECTIONS` | 100 | Calls queue for a connection |
| Frontend → backend | Keep-alive HTTP connections shared by all browser tabs | `GLYGEN_CHATBOT_API_POOL_SIZE` | 100 | Calls queue for a connection |
| Processes | uvicorn worker processes | `BACKEND_WORKERS` | 1 | — |
| Postgres server | Connection limit | `POSTGRES_MAX_CONNECTIONS` | 200 | — |

Connections to OpenAI or Groq are opened when a call needs one, not in advance, and used again by later calls. One that
was not used for 60 s (`packages/llm/pool.py`) is closed the next time the pool is used; the provider may close it
earlier. After a quiet time the next question simply opens a new one.

The search models, word lists and index are loaded in the background when the backend starts (about 10 s on the server). A
question that arrives meanwhile waits for them.

## How many users at the same time

There is no fixed number of users: people read and type most of the time. What counts is how many
questions are being answered at one moment.

| Limit | Value | When it is reached |
|---|---|---|
| LLM calls at once | 32 (`LLM_MAX_CONCURRENCY`) | More wait, up to 60 s; after that the chatbot says that it is very busy |
| Search in the book (CPU) | About 5 questions a second on 16 cores | Questions wait their turn |
| Open pages | 3,000 Streamlit sessions opened without a failure | - |

If 40 people send a question together, about 32 are worked on right away and the others wait a few
seconds. Nobody is refused.

In the load test (`evaluation/loadtest`), 20 questions sent together gave about one answer a second, with
a typical wait of 14 s. From that, roughly:

| Each person asks | Active users |
|---|---|
| Once a minute | About 60 |
| Every 2 minutes | About 120 |
| Every 5 minutes | About 300 |

These are estimates. Real questions were tested with up to 20 at a time, once, on a computer with 16
cores. A server with fewer cores searches more slowly, the LLM's speed varies, and answers have become
longer since.

For more users:

1. Raise `LLM_MAX_CONCURRENCY`, for example to 64, if the rate limit of your LLM account allows it.
2. Use a machine with more cores when the search is what questions wait for.

The [request limit](auth-sessions.md#request-limit) of 60 questions a minute from one address is also one
a second, so one address can use most of the capacity measured here. Lower `RATE_LIMIT_ADDRESS`, for
example to 30, if that is a concern, and raise it for a class or workshop.

### What the changes brought

Measured before and after each change; more in the [feature log](../evaluation/FEATURE_LOG.md).

| Change | Measured | Before | After | Difference |
|---|---|---|---|---|
| Connection pools and 100 request threads ([34cf934](https://github.com/glygener/glycochatbot/commit/34cf934)) | Requests without LLM per second, 40 at a time | 107 | 319 | **+198%** |
| | The same, 160 at a time | 58 | 288 | **+396%** |
| | Typical (median) time of such a request, 40 at a time | 0.36 s | 0.11 s | **-70%** |
| | Slowest 5% take longer than, 160 at a time | 6.5 s | 0.86 s | **-87%** |
| | Full answers per second, 20 at a time | 0.89 | 1.08 | +21%* |
| | Typical (median) time of a full answer, 20 at a time | 15.8 s | 13.7 s | -13%* |
| Refusal check before planning ([34cf934](https://github.com/glygener/glycochatbot/commit/34cf934)) | LLM calls for a question that is refused (1 short call again since December 28, 2026, to tell off-topic questions from unclear ones) | 1 | 0 | **-100%** |
| Planning during the first search ([7a5d873](https://github.com/glygener/glycochatbot/commit/7a5d873)) | Time before the answer is written, 4 cores | 7.7 s | 5.5 s | **-29%** |
| No quoted excerpts in the model's reply ([1a068fc](https://github.com/glygener/glycochatbot/commit/1a068fc)) | Typical (median) time of an answer, same grades | 10.1 s | 7.7 s | **-24%** |

\* 20 questions, asked once per version. The LLM takes most of this time and its speed varies: with 5 at a
time the version with pools was slower (14.7 s against 10.5 s). So the pools clearly help sign-in, chat lists and saving, and
for full answers there is no certain gain.

The percentages are for different steps and must not be added up. Streaming (`CHAT_STREAMING`,
[422a175](https://github.com/glygener/glycochatbot/commit/422a175)) does not make answers faster, but the reader sees the first words after about 80% of the
time (13.1 of 16.3 s on average, 15 questions in one chat). Until then, status lines show the progress.

## Sizing

- **`DATABASE_POOL_SIZE`**: a request holds a connection only for one short database step
  (never while waiting for the LLM), so 20 serves far more than 20 users. Keep
  `BACKEND_WORKERS × DATABASE_POOL_SIZE` + 10 below `POSTGRES_MAX_CONNECTIONS`.
- **`RAG_CPU_SLOTS`**: one question's search already uses every CPU core, so more slots
  do not answer more questions per second; they only make each one slower. Measured on 16
  cores: ~5 questions/s whether 4 or 32 run at once. Raise it only on a machine with many
  more cores, and measure with `evaluation/loadtest/bench_retrieval.py`.
- **`LLM_MAX_CONCURRENCY`**: keep it under your provider's rate limit (requests per minute
  ÷ 60 × seconds per answer). Each question makes up to two calls (planner + answer), and some follow-ups three.
- **`BACKEND_WORKERS`**: each process loads its own models (~1.3 GB RAM) and has its own
  pools. Extra processes help the quick, Python-bound requests (sign-in, chat lists);
  they do not add search capacity on the same CPU.

## Watching the pools

`GET /health` and `GET /health/ready` include current usage:

```json
"database_pool": {"size": 6, "idle": 4, "in_use": 2, "waiting": 0, "max_size": 20},
"llm_slots": {"max_concurrency": 32, "in_use": 3, "waiting": 0}
```

A non-zero `waiting` that stays up means the setting is too small for the traffic (or,
for search, that the CPU is the limit). Busy pools never fail the Docker health check:
a busy server is not a broken one.

## Behaviour

- Pooled Postgres connections are checked with `SELECT 1` after 30 s idle and replaced if
  Postgres restarted; a connection whose transaction failed and could not be rolled back
  is closed; every connection is replaced after `DATABASE_POOL_MAX_LIFETIME` (1800 s).
- The health check opens its own Postgres connection, so it tests Postgres itself and
  still answers when every pooled connection is in use.
- A 503 from a full pool carries `Retry-After: 5` and the message "The chatbot is very
  busy right now. Please try again in a moment."
