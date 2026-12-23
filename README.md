# GlyGen AI Chatbot

A **citation-first Retrieval-Augmented Generation (RAG) chatbot** for glycobiology students, built over *Essentials of Glycobiology, Fourth Edition* and any other books and papers you add. Students ask questions in a **Streamlit chat UI**; the UI talks to a **FastAPI backend** over HTTP. Answers are grounded in these texts with chapter or paper citations — the system prefers refusal over hallucination when evidence is weak.

**Version:** 0.2.0 (Dockerized prototype)

---

## Table of Contents

- [Overview](#overview)
- [Quick Start](#quick-start)
- [Get API Keys](#get-api-keys)
- [Prerequisites](#prerequisites)
- [Install From Scratch (Local)](#install-from-scratch-local)
- [Docker Installation and Run](#docker-installation-and-run)
- [How the Application Works](#how-the-application-works)
- [Features](#features)
- [Architecture](#architecture)
- [Tech Stack](#tech-stack)
- [Project Structure](#project-structure)
- [Configuration Reference](#configuration-reference)
- [Choosing the LLM](#choosing-the-llm)
- [Using the Streamlit UI](#using-the-streamlit-ui)
- [How It Works Internally](#how-it-works-internally)
- [Data and Git](#data-and-git)
- [What's Implemented vs Planned](#whats-implemented-vs-planned)
- [Troubleshooting](#troubleshooting)

---

## Overview

GlyGen AI Chatbot answers glycobiology questions using only passages retrieved from its books and papers (not general LLM knowledge).

| Layer | What runs |
|-------|-----------|
| **UI** | Streamlit → HTTP client (`GLYGEN_API_URL`) |
| **Backend** | FastAPI + `ChatOrchestrator` + RAG + SQLite |
| **Vectors** | ChromaDB (embedded locally, or HTTP server in Docker) |
| **LLM** | Groq (free default) or OpenAI, selected by `LLM_OPTION` |
| **Embeddings / rerank** | HuggingFace MiniLM + BGE reranker |

**Four Docker containers (optional):**

| ID | Service | Role |
|----|---------|------|
| C1 | `ingestion` | One-shot PDF indexing |
| C2 | `backend` | FastAPI + RAG + sessions |
| C3 | `chromadb` | Vector database server |
| C4 | `streamlit` | Chat UI |

---

## Quick Start

### Option A — Docker (recommended for full stack)

1. Install [Docker Desktop](https://www.docker.com/products/docker-desktop/) and start it.
2. Get API keys ([below](#get-api-keys)).
3. Place the textbook PDF in the `corpus` folder. [More books and papers](#more-books-and-papers) can go there too.
4. Create `.env` and run:

```bash
cp .env.example .env
# Edit .env with HF_TOKEN, GROQ_API_KEY, and optionally OPENAI_API_KEY / LLM_OPTION

docker compose -f docker-compose.ingest.yml up --build
docker compose -f docker-compose.app.yml up --build
```

Instead of the last command you can run `scripts/update_server.sh --no-pull`, which starts the app in the background ([details](#alternative-start-or-update-with-the-script)).

Open **http://localhost:9980**

### Option B — Local (no Docker)

```bash
pip install -r apps/backend/requirements.txt
pip install -r apps/ingestion/requirements.txt
pip install -r apps/frontend/requirements.txt
cp .env.example .env   # add keys
# Place the PDF in corpus/ or text under data/converted/

# Ingest
$env:PYTHONPATH = "$PWD\packages;$PWD\apps\ingestion\src"
python -m ingestion.pipeline

# Terminal 1 — backend
$env:PYTHONPATH = "$PWD\packages;$PWD\apps\backend\src"
python -m session.migrate   # creates or updates the database tables
python -m api.server

# Terminal 2 — UI
cd apps/frontend/src
streamlit run app.py
```

---

## Get API Keys

You need a **HuggingFace** token and a **chat LLM** key. The default chat model is Groq (`LLM_OPTION=free`). OpenAI is optional.

### 1. HuggingFace token (`HF_TOKEN`)

Used to download embedding and reranker models.

| Step | Link / action |
|------|----------------|
| Sign up / log in | [https://huggingface.co/join](https://huggingface.co/join) |
| Create access token | [https://huggingface.co/settings/tokens](https://huggingface.co/settings/tokens) |
| Token type | **Read** access is enough for model download |
| Put in `.env` | `HF_TOKEN=hf_...` |

### 2. Groq API key (`GROQ_API_KEY`)

Used for the default (free) LLM answer generation (`openai/gpt-oss-20b`).

| Step | Link / action |
|------|----------------|
| Sign up / log in | [https://console.groq.com/](https://console.groq.com/) |
| Create API key | [https://console.groq.com/keys](https://console.groq.com/keys) |
| Put in `.env` | `GROQ_API_KEY=gsk_...` |

**Never commit `.env`.** It is listed in `.gitignore`.

### 3. OpenAI API key (`OPENAI_API_KEY`) — only if `LLM_OPTION=openai`

| Step | Link / action |
|------|----------------|
| Sign up / log in | [https://platform.openai.com/](https://platform.openai.com/) |
| Create API key | [https://platform.openai.com/api-keys](https://platform.openai.com/api-keys) |
| Put in `.env` | `OPENAI_API_KEY=sk-...` |
| Select model | `LLM_OPTION=openai` |

---

## Prerequisites

### Local run

- **Python 3.11+**
- **Git**
- **HF_TOKEN** and **GROQ_API_KEY** (see above). Add **OPENAI_API_KEY** only if you set `LLM_OPTION=openai`.
- Textbook PDF in the `corpus` folder:  
  `corpus/Essential_of_Glycobiology_4E_EPUB_V5_InterVenn.pdf`  
  (not in the GitHub repo — you must add it yourself)

### Docker run

- Everything above, plus:
- **[Docker Desktop](https://www.docker.com/products/docker-desktop/)** installed and running
- Enough disk/RAM for model downloads (first build can take several minutes)

Verify Docker:

```bash
docker --version
docker compose version
```

---

## Install From Scratch (Local)

Follow these steps on a clean machine.

### Step 1 — Clone the repository

```bash
git clone <your-repo-url>
cd Glygen-AI-CHatbot
```

### Step 2 — Create a virtual environment

```bash
python -m venv .venv

# Windows (PowerShell / CMD)
.venv\Scripts\activate

# macOS / Linux
source .venv/bin/activate
```

### Step 3 — Install Python dependencies

```bash
pip install -r apps/backend/requirements.txt
pip install -r apps/ingestion/requirements.txt
pip install -r apps/frontend/requirements.txt
```

### Step 4 — Get API keys and create `.env`

1. Create tokens at:
   - HuggingFace: [https://huggingface.co/settings/tokens](https://huggingface.co/settings/tokens)
   - Groq: [https://console.groq.com/keys](https://console.groq.com/keys)
2. Copy the example env file:

```bash
# Windows
copy .env.example .env

# macOS / Linux
cp .env.example .env
```

3. Edit `.env`:

```env
HF_TOKEN=hf_your_token_here
GROQ_API_KEY=gsk_your_groq_key_here
OPENAI_API_KEY=sk_your_openai_key_here
LLM_OPTION=free
GLYGEN_API_URL=http://127.0.0.1:8000
# How users reach the chat (issue #36). Use the number or the name:
#   0 = login           - sign in with a username; chats follow the username (default)
#   1 = browser_history - no sign-in; chats are kept per browser and shown after a refresh
#   2 = single_chat     - no sign-in and no history; a refresh starts an empty chat
# Example: CHAT_ACCESS_MODE=1 and CHAT_ACCESS_MODE=browser_history mean the same.
CHAT_ACCESS_MODE=login

# Pools and concurrency (optional). Remove a line to use the default in
# docker-compose.app.yml (the values below are those defaults).
API_THREADS=100
DATABASE_POOL_SIZE=20
DATABASE_POOL_TIMEOUT=10
DATABASE_POOL_MAX_LIFETIME=1800
RAG_CPU_SLOTS=4
RAG_SEARCH_THREADS=16
LLM_MAX_CONCURRENCY=32
LLM_SLOT_TIMEOUT=60
LLM_MAX_CONNECTIONS=100
BACKEND_WORKERS=1
POSTGRES_MAX_CONNECTIONS=200
GLYGEN_API_POOL_SIZE=100
```

`CHAT_ACCESS_MODE` chooses how users reach the chat. Set either the number or the name:

| Number | Name | Sign-in | Past chats |
|--------|------|---------|------------|
| `0` | `login` (default) | Username | Kept per user, shown in the sidebar |
| `1` | `browser_history` | None | Kept per browser, shown after a refresh |
| `2` | `single_chat` | None | None: one conversation; a refresh starts an empty chat |

`CHAT_ACCESS_MODE=1` and `CHAT_ACCESS_MODE=browser_history` mean the same. An unknown value
falls back to `login`. See [docs/auth-sessions.md](docs/auth-sessions.md).

The pool settings control how many database connections, request threads, CPU search
slots and LLM calls the backend uses at once. The defaults suit one server; a value set in
`.env` overrides the default in `docker-compose.app.yml`. What each one does is listed in
[Configuration Reference](#configuration-reference); how to size them for more users is in
[docs/pools.md](docs/pools.md).

### Step 5 — Add the textbook PDF

Place this file in the **`corpus`** folder of the project:

```text
Glygen-AI-CHatbot/corpus/Essential_of_Glycobiology_4E_EPUB_V5_InterVenn.pdf
```

PDFs and `data/` are gitignored and are **not** pushed to GitHub.

### More books and papers

The app can answer from any number of PDFs. Put them in the `corpus`
folder (subfolders are fine):

```text
corpus/
  Essential_of_Glycobiology_4E_EPUB_V5_InterVenn.pdf
  another_book.pdf
  papers/smith_2025.pdf
  books.json          (names, types and links; optional)
```

Then run ingestion and restart the backend. Do this each time you add or remove a file; the
index is rebuilt from everything in the folder, so keep the textbook in it too:

```bash
docker compose -f docker-compose.ingest.yml up --build
```

```bash
docker compose -f docker-compose.app.yml restart backend
```

- The textbook is recognised by its content, not its file name.
- A PDF of 60 pages or more counts as a book, a shorter one as a paper. To override this, add
  `"type": "book"` or `"type": "paper"` in `books.json`.
- An answer that uses one book cites chapters: "(Ch. 9)". An answer that uses several sources
  numbers them, "(Book 1, Ch. 9; Paper 1)", and the Sources list shows the same numbers. The
  textbook is always Book 1 when it is cited; other numbers can differ from answer to answer.
- A book with PDF bookmarks is cited by its own chapters. A paper is cited as a whole, and its
  reference list is left out.
- Names, types and links can be set in `corpus/books.json`, by file name (without the
  subfolder, same capital letters). Every field is optional; without a title the app uses the
  PDF's own title, then the file name:

  ```json
  {
    "smith_2025.pdf": {
      "title": "Paper title",
      "type": "paper",
      "url": "https://doi.org/..."
    }
  }
  ```

  The entry for the textbook is only an example: its name and links come from
  `config/chapter_urls.json`.
- Files that cannot be read, scanned PDFs without text, and second copies are skipped and
  listed at the end of the ingestion output.

### Step 6 — Ingest the textbook (one-time)

From the project root, with the venv active:

```bash
# Windows PowerShell
$env:PYTHONPATH = "$PWD\packages;$PWD\apps\ingestion\src"
python -m ingestion.pipeline
```

This loads the PDF or `data/converted/` text, chunks it (~1000 chars / 200 overlap), embeds with MiniLM, and stores vectors in `data/chroma/` (collection `glyco_corpus`). First run downloads HuggingFace models.

### Step 7 — Start the backend

```bash
$env:PYTHONPATH = "$PWD\packages;$PWD\apps\backend\src"
python -m session.migrate   # creates or updates the database tables
python -m api.server
```

- API: http://127.0.0.1:8000  
- Docs: http://127.0.0.1:8000/docs  
- Health: http://127.0.0.1:8000/health  

### Step 8 — Start the Streamlit UI

Open a **second** terminal, activate `.venv`, then:

```bash
cd apps/frontend/src
streamlit run app.py
```

Open **http://localhost:8501**

Streamlit calls the backend at `GLYGEN_API_URL` (default `http://127.0.0.1:8000`).

---

## Docker Installation and Run

Use this path if you want the full 4-container setup.

### What gets started

| Compose file | Containers | When to run |
|--------------|------------|-------------|
| `docker-compose.ingest.yml` | C3 ChromaDB + C1 Ingestion | Once (or when PDF changes) |
| `docker-compose.app.yml` | C3 ChromaDB + C2 Backend + C4 Streamlit | Every time you use the app |

Both share the named volume `glygen_chroma_data` so the app can read the index built by ingest.

### Step 1 — Install and start Docker Desktop

1. Download: [https://www.docker.com/products/docker-desktop/](https://www.docker.com/products/docker-desktop/)
2. Install and open Docker Desktop
3. Wait until it says Docker is running
4. Open a **new** terminal and confirm:

```bash
docker --version
docker compose version
```

### Step 2 — Clone, keys, PDF

```bash
git clone <your-repo-url>
cd Glygen-AI-CHatbot
copy .env.example .env   # or: cp .env.example .env
```

Edit `.env` with keys from:

- [HuggingFace tokens](https://huggingface.co/settings/tokens)
- [Groq API keys](https://console.groq.com/keys)

The access mode and the pool settings in `.env` are optional: compose uses its own defaults
for any that are missing (see [Step 4](#step-4--get-api-keys-and-create-env) and
[Configuration Reference](#configuration-reference)).

Place the PDF in the `corpus` folder:

```text
corpus/Essential_of_Glycobiology_4E_EPUB_V5_InterVenn.pdf
```

### Step 3 — Build and run ingestion (C1 + C3)

From the project root:

```bash
docker compose -f docker-compose.ingest.yml up --build
```

What this does:

- Starts ChromaDB on host port **8001**
- Mounts the `corpus` folder into the ingestion container and reads [every PDF in it](#more-books-and-papers)
- Runs `python -m ingestion.pipeline` once
- Detects all 60 chapters plus the glossary and study guide, and drops the table of contents and index
- Prints `chapter coverage: N/60`. **If N is below 60, the corpus is incomplete** and questions on the missing chapters cannot be answered or cited
- Writes embeddings into volume `glygen_chroma_data`
- Ingestion container exits when finished (`restart: "no"`)

> **Re-ingest after upgrading to this version.** Older setups indexed `data/converted/glycobiology.txt`, which only contains chapters 1–6, so chapters 7–60 (for example Chapter 9 N-Glycans, Chapter 10 O-GalNAc Glycans and Chapter 23 Fungi) were never searchable. See [`docs/response-quality.md`](docs/response-quality.md).

First run may take a long time (image build + model download + ~1300 pages).

### Step 4 — Build and run the app (C2 + C3 + C4)

```bash
docker compose -f docker-compose.app.yml up --build
```

| URL | Service |
|-----|---------|
| http://localhost:9980 | Streamlit UI |
| http://localhost:8000 | FastAPI backend |
| http://localhost:8000/docs | Interactive API docs |
| http://localhost:8001 | ChromaDB (debug) |

Streamlit is configured with `GLYGEN_API_URL=http://backend:8000` inside Docker.

The one-time `migrate` container creates or updates the database tables before the backend starts, then exits.

To run this step with a script instead, see [below](#alternative-start-or-update-with-the-script).

### Step 5 — Re-ingest after PDF updates

Needed only when the PDF or the ingestion code changes. For other code changes, [the script](#alternative-start-or-update-with-the-script) is enough and the app is offline only briefly.

Run these one at a time, and continue only if the previous one succeeded. Users and chats are kept; the app is offline until the last command finishes.

```bash
git pull
docker compose -f docker-compose.app.yml down --remove-orphans
docker compose -f docker-compose.ingest.yml up --build --exit-code-from ingestion ingestion
docker compose -f docker-compose.app.yml up --build -d
```

- `--remove-orphans` also removes the stopped ingestion container of the previous run. Without it, ingestion can fail with `network ... not found`.
- The last command also updates the database tables if needed, but makes no backup. On a server with real users, run `scripts/update_server.sh --no-pull` instead of it: that saves a backup before updating the tables.

### Alternative: start or update with the script

`scripts/update_server.sh` replaces the Docker commands of Step 4, both for the first start and for every later update. Ingestion (Steps 3 and 5) and stopping (Step 6) still use the Docker commands.

```bash
scripts/update_server.sh
```

| Command | What it does |
|---------|--------------|
| `scripts/update_server.sh` | Gets the latest code (`git pull`), then builds, updates the database and starts the app |
| `scripts/update_server.sh --no-pull` | The same, with the code already in the folder |
| `scripts/update_server.sh --check` | Only reports whether the database needs an update; run it after the images have been built |
| `scripts/update_server.sh --help` | Shows the options |

What it does, in order:

1. Gets the latest code of the current branch.
2. Builds the images while the app keeps running.
3. Checks whether the database tables match this version.
4. Only if they need an update: stops the app, saves a backup in `backups/`, and updates the tables.
5. Starts the app in the background and waits until it is ready.

How it compares with the Docker commands:

| | `docker compose ... up --build` | `scripts/update_server.sh` |
|---|---|---|
| Gets the latest code | No, run `git pull` first | Yes |
| Updates the database tables | Yes | Yes |
| Backs up the database before updating it | No | Yes |
| Starts the previous version again if the database update fails | No | Yes |
| Runs in the background | Only with `-d` | Yes |

- It needs Docker running and a `.env` file. On Windows, run it in Git Bash or WSL.
- It never changes `.env` or deletes chats.
- Backups contain users' chats, so keep them private. Git ignores the `backups/` folder; delete old backups yourself.
- To see the logs: `docker compose -f docker-compose.app.yml logs -f backend`
- To go back to an earlier version, see [docs/auth-sessions.md](docs/auth-sessions.md#updating-a-server).

### Step 6 — Stop containers

```bash
docker compose -f docker-compose.app.yml down --remove-orphans
```

This keeps the Docker volumes: users and chats (`glygen_postgres_data`), the book index (`glygen_chroma_data`), downloaded models (`glygen_hf_cache`) and `glygen_chat_data`.

> **Warning:** adding `-v` permanently deletes all of these, including every user account and chat, and makes no backup. Never use it on a server with real users.

To delete everything on a test server and start again from [Step 3](#step-3--build-and-run-ingestion-c1--c3):

```bash
docker compose -f docker-compose.app.yml down -v
```

### Docker file map

| File | Purpose |
|------|---------|
| `docker-compose.ingest.yml` | ChromaDB + ingestion job |
| `docker-compose.app.yml` | Postgres + ChromaDB + database update + backend + Streamlit |
| `docker-compose.react.app.yml` | The app above plus the React frontend and chat widget — see [`docs/react-frontend.md`](docs/react-frontend.md) |
| `scripts/update_server.sh` | Starts or updates the app, with a database backup |
| `apps/ingestion/Dockerfile` | Ingest image (load → embed → Chroma) |
| `apps/backend/Dockerfile` | FastAPI + RAG image |
| `apps/frontend/Dockerfile` | Streamlit UI image |
| `apps/frontend_react/Dockerfile` | React UI image (GlyGen theme, chat widget) |
| `.dockerignore` | Keeps builds smaller |

---

## How the Application Works

```
Student (Browser)
       │
       ▼
┌──────────────────────┐
│   Streamlit UI       │  streamlit_app.py
│   - Chat input       │
│   - Session sidebar  │
└──────────┬───────────┘
           │  HTTP (GLYGEN_API_URL)
           ▼
┌──────────────────────┐
│  FastAPI Backend     │  api/server.py
│  ChatOrchestrator    │
└──────────┬───────────┘
           │
     ┌─────┴─────┐
     ▼           ▼
┌─────────┐  ┌──────────────┐
│RAG      │  │SessionStore  │
│Pipeline │  │(SQLite)      │
└────┬────┘  └──────────────┘
     │
     ▼
┌─────────┐
│ChromaDB │
│(vectors)│
└─────────┘
```

Each chat message: Streamlit → `POST /api/v1/chat` → classify → RAG or local handler → save to SQLite → return answer with page citation.

---

## Features

- Streamlit UI over HTTP to FastAPI
- PDF ingest → Chroma (`glyco_corpus`)
- Retrieve top-20 → BGE rerank top-5 → confidence gate
- Groq grounded JSON answers + page citations (or OpenAI when `LLM_OPTION=openai`)
- Session memory (name, recap, follow-ups) in SQLite
- Question routing: textbook / name / recap / out-of-scope
- Docker: 4 containers, 2 compose files
- Chroma HTTP mode (Docker) or embedded mode (local)

---

## Architecture

| Component | File | Role |
|-----------|------|------|
| Streamlit UI | `apps/frontend/src/app.py` | Chat + sidebar |
| HTTP client | `apps/frontend/src/client.py` | Calls backend REST API |
| FastAPI | `apps/backend/src/api/server.py` | REST entry point |
| Orchestrator | `apps/backend/src/api/orchestrator.py` | Route + persist |
| RAG | `apps/backend/src/rag/pipeline.py` | Retrieve → rerank → gate → generate |
| Chat LLM | `packages/llm/` + `config/llms.json` | Groq or OpenAI from `LLM_OPTION` |
| Chroma client | `packages/glyco_chroma/` | HTTP or embedded (shared) |
| Ingestion | `apps/ingestion/src/ingestion/pipeline.py` | PDF/txt → Chroma |
| Sessions | `apps/backend/src/session/store.py` | SQLite |

### API endpoints

| Method | Path | Purpose |
|--------|------|---------|
| `GET` | `/health` | Chroma + DB readiness |
| `GET` | `/api/v1/status` | Model / collection info |
| `POST` | `/api/v1/sessions` | Create session |
| `GET` | `/api/v1/sessions` | List sessions |
| `GET` | `/api/v1/sessions/{id}/messages` | History |
| `POST` | `/api/v1/chat` | Ask a question |

---

## Tech Stack

| Layer | Technology |
|-------|------------|
| UI | Streamlit |
| API | FastAPI + Uvicorn |
| LLM | Groq `openai/gpt-oss-20b` (default) or OpenAI `gpt-6-luna` |
| Embeddings | `sentence-transformers/all-MiniLM-L6-v2` |
| Reranker | `BAAI/bge-reranker-base` |
| Vector DB | ChromaDB |
| Sessions | SQLite |
| PDF | PyPDF / LangChain |
| Containers | Docker Compose |

---

## Project Structure

```
glycochatbot/
├── apps/
│   ├── frontend/                 # C4 Streamlit (HTTP client only)
│   ├── frontend_react/           # React UI in GlyGen style, and the chat widget
│   ├── backend/                  # C2 FastAPI + RAG + SQLite
│   └── ingestion/                # C1 one-shot corpus indexer
├── packages/
│   ├── glyco_chroma/             # shared Chroma HTTP/embedded client
│   └── llm/                      # Groq / OpenAI chat clients + JSON loader
├── config/
│   └── llms.json                 # LLM options selected by LLM_OPTION
├── prompts/
│   ├── free/                     # Groq system/human prompts
│   └── openai/                   # OpenAI system/human prompts
├── docs/
│   └── choose-llm.md             # how to switch models
├── scripts/
│   └── update_server.sh          # start or update the Docker app, with a database backup
├── docker-compose.ingest.yml
├── docker-compose.app.yml
├── data/                         # local only (gitignored except .gitkeep)
├── .env.example
└── README.md
```

---

## Configuration Reference

| Variable | Required | Used by | Description |
|----------|----------|---------|-------------|
| `HF_TOKEN` | Yes | Ingest, Backend | HuggingFace — [create token](https://huggingface.co/settings/tokens) |
| `GROQ_API_KEY` | Yes for `LLM_OPTION=free` | Backend | Groq — [create key](https://console.groq.com/keys) |
| `OPENAI_API_KEY` | Yes for `LLM_OPTION=openai` | Backend | OpenAI — [create key](https://platform.openai.com/api-keys) |
| `LLM_OPTION` | No (default `free`) | Backend | Key in `config/llms.json`: `free` or `openai` |
| `GLYGEN_API_URL` | Streamlit | UI | Backend URL (`http://127.0.0.1:8000` local; `http://backend:8000` in Docker) |
| `CHROMA_HOST` / `CHROMA_PORT` | Docker | Ingest, Backend | Set by compose; omit for local embedded Chroma |
| `CORPUS_PATH` | No | Ingestion | Folder of PDFs, or a single PDF, in the project root (default `corpus`). Replaces `CORPUS_FILE`, which is no longer read |
| `PDF_PATH` | Set by compose | Ingestion | Corpus path inside the container (derived from `CORPUS_PATH`) |
| `DATA_DIR` | Docker app | Backend | SQLite / data directory |
| `DATABASE_URL` | Set by compose | Backend | Postgres connection URL (local default `postgresql://glyco:glyco@127.0.0.1:5433/glycochat`) |
| `AUTH_SECRET` | Yes in production | Backend | Secret that signs sign-in tokens; set a long random value |
| `CHAT_ACCESS_MODE` | No (default `login`) | Backend | `0` / `login`, `1` / `browser_history` or `2` / `single_chat` (number or name) — see [`docs/auth-sessions.md`](docs/auth-sessions.md) |

**Pools and concurrency** (all optional; a value in `.env` overrides the compose default — see [`docs/pools.md`](docs/pools.md)):

| Variable | Default | Description |
|----------|---------|-------------|
| `API_THREADS` | `100` | Threads that run API requests; a chat holds one while it waits for the LLM |
| `DATABASE_POOL_SIZE` | `20` | Postgres connections kept open and reused, per backend process |
| `DATABASE_POOL_TIMEOUT` | `10` | Seconds a request waits for a free connection before HTTP 503 ("very busy") |
| `DATABASE_POOL_MAX_LIFETIME` | `1800` | Seconds before a pooled connection is closed and replaced |
| `RAG_CPU_SLOTS` | `4` | Questions searched/reranked at once; others wait their turn (CPU-bound) |
| `RAG_SEARCH_THREADS` | `16` | Threads for sub-question searches |
| `LLM_MAX_CONCURRENCY` | `32` | LLM calls running at once; keep under your provider's rate limit |
| `LLM_SLOT_TIMEOUT` | `60` | Seconds a call waits for a free LLM slot before HTTP 503 |
| `LLM_MAX_CONNECTIONS` | `100` | Keep-alive HTTPS connections to OpenAI, shared by all model clients |
| `BACKEND_WORKERS` | `1` | uvicorn processes; each loads its own models (~1.3 GB) and pools |
| `POSTGRES_MAX_CONNECTIONS` | `200` | Postgres connection limit; keep above `BACKEND_WORKERS` × `DATABASE_POOL_SIZE` + 10 |
| `GLYGEN_API_POOL_SIZE` | `100` | Keep-alive connections from the Streamlit UI to the backend |

See [`docs/choose-llm.md`](docs/choose-llm.md) for the JSON catalog and prompt folders.

---

## Choosing the LLM

Set `LLM_OPTION` in `.env`. If it is missing, the app uses **`free`**.

| `LLM_OPTION` | Chat model | Used for |
|--------------|------------|----------|
| `free` | Groq `openai/gpt-oss-20b` | Response generation |
| `openai` | OpenAI `gpt-6-luna` | Response generation |

Ingest embeddings always use MiniLM, even when `LLM_OPTION=openai`. Ranking uses a small cross-encoder (`reranker.model` in `config/llms.json`), not an LLM.

Change models, temperatures, or prompt paths in `config/llms.json` without editing Python.

---

## Using the Streamlit UI

- **Chat input** — ask glycobiology questions
- **New chat** — new SQLite session
- **Sidebar** — switch between recent chats

| You say | Behavior |
|---------|----------|
| "My name is Alex" | Saves name (no LLM) |
| "Who are you?", "What can you do?" | Introduces the tutor (no LLM) |
| "What is glycosylation?" | Full RAG + page citation |
| "Tell me more about that" | Follow-up with prior context |
| "What did I ask?" | Session recap |
| "What's the weather?" | Out-of-scope refusal |

---

## How It Works Internally

### Ingestion

Load PDF → chunk (1000/200) → embed → store in `glyco_corpus`.

### RAG

Normalize → similarity k=20 → BGE top-5 → gate (min score -2.0) → selected LLM JSON → validate citations.

### Question types

`textbook_rag` | `session_name` | `session_recap` | `out_of_scope`

### Default models

| Setting | Value |
|---------|-------|
| Embedding | `all-MiniLM-L6-v2` (always; not switched by `LLM_OPTION`) |
| Reranker | `bge-reranker-base` (always BGE) |
| LLM (default) | Groq `openai/gpt-oss-20b` when `LLM_OPTION` is unset or `free` |
| LLM (paid) | OpenAI `gpt-6-luna` when `LLM_OPTION=openai` |
| Temperature | `0.0` |

---

## Data and Git

These are **not** committed to GitHub (see `.gitignore`):

- `.env` (secrets)
- `*.pdf` (textbook)
- `data/` contents (Chroma index, `chat.db`, converted text)

Only `data/.gitkeep` is kept so the folder exists after clone. You must add the PDF and run ingest yourself (local or Docker).

---

## What's Implemented vs Planned

### Done

- FastAPI + Streamlit (HTTP)
- RAG with gate and citations
- SQLite sessions
- Docker 4-container / 2-compose setup
- Chroma HTTP + embedded modes
- Configurable chat LLM (`LLM_OPTION` + `config/llms.json` + `prompts/`)
- README for local and Docker run

### Local vs Docker

| Mode | Chroma | Backend | UI |
|------|--------|---------|-----|
| Local | `data/chroma/` embedded | `uvicorn` | `streamlit` |
| Docker | Chroma container | `backend` | `streamlit` container |

### Still planned

- React UI + SSE streaming
- NCBI chapter/section metadata
- Evaluation question bank
- Rate limiting / CI/CD / cloud pilot

---

## Troubleshooting

| Problem | Fix |
|---------|-----|
| `docker` not recognized | Install/start [Docker Desktop](https://www.docker.com/products/docker-desktop/), open a new terminal |
| Missing `HF_TOKEN` / `GROQ_API_KEY` | Create keys at HuggingFace and Groq links above; put them in `.env` |
| Missing `OPENAI_API_KEY` with `LLM_OPTION=openai` | Set `OPENAI_API_KEY` or switch back to `LLM_OPTION=free` |
| PDF not found | Place `Essential_of_Glycobiology_4E_EPUB_V5_InterVenn.pdf` in the `corpus` folder |
| Streamlit can't reach backend | Local: start uvicorn first; set `GLYGEN_API_URL=http://127.0.0.1:8000` |
| Chroma empty in Docker app | Run `docker-compose.ingest.yml` before `docker-compose.app.yml` |
| First Docker build is slow | Normal — downloads base image + HF models into `hf_cache` |

---

## Acknowledgments

Built for glycomics education using *Essentials of Glycobiology*. Powered by Groq, OpenAI, HuggingFace, LangChain, ChromaDB, FastAPI, Streamlit, and Docker.
