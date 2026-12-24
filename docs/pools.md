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
| Frontend → backend | Keep-alive HTTP connections shared by all browser tabs | `GLYGEN_API_POOL_SIZE` | 100 | Calls queue for a connection |
| Processes | uvicorn worker processes | `BACKEND_WORKERS` | 1 | — |
| Postgres server | Connection limit | `POSTGRES_MAX_CONNECTIONS` | 200 | — |

## Sizing

- **`DATABASE_POOL_SIZE`**: a request holds a connection only for one short database step
  (never while waiting for the LLM), so 20 serves far more than 20 users. Keep
  `BACKEND_WORKERS × DATABASE_POOL_SIZE` + 10 below `POSTGRES_MAX_CONNECTIONS`.
- **`RAG_CPU_SLOTS`**: one question's search already uses every CPU core, so more slots
  do not answer more questions per second; they only make each one slower. Measured on 16
  cores: ~5 questions/s whether 4 or 32 run at once. Raise it only on a machine with many
  more cores, and measure with `evaluation/loadtest/bench_retrieval.py`.
- **`LLM_MAX_CONCURRENCY`**: keep it under your provider's rate limit (requests per minute
  ÷ 60 × seconds per answer). Each question makes up to two calls (planner + answer).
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
