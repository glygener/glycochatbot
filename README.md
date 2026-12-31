# GlyGen AI Chatbot

A **citation-first Retrieval-Augmented Generation (RAG) chatbot** for glycobiology students, built over *Essentials of Glycobiology, Fourth Edition* and any other books and papers you add. Students ask questions in one of two chat interfaces, **Streamlit** or **React** (GlyGen theme); both talk to a **FastAPI backend** over HTTP. Answers are grounded in these texts with chapter or paper citations — the system prefers refusal over hallucination when evidence is weak.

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
- [Using the Chat](#using-the-chat)
- [How It Works Internally](#how-it-works-internally)
- [Data and Git](#data-and-git)
- [What's Implemented vs Planned](#whats-implemented-vs-planned)
- [Troubleshooting](#troubleshooting)

---

## Overview

GlyGen AI Chatbot answers glycobiology questions using only passages retrieved from *Essentials of Glycobiology, Fourth Edition* (not general LLM knowledge).

| Layer | What runs |
|-------|-----------|
| **UI** | Streamlit or React, both over HTTP (see [Choose the interface](#choose-the-interface)) |
| **Backend** | FastAPI + `ChatOrchestrator` + RAG |
| **Users and chats** | Postgres |
| **Vectors** | ChromaDB (embedded locally, or HTTP server in Docker) |
| **LLM** | Groq (free default) or OpenAI, selected by `LLM_OPTION` |
| **Embeddings / rerank** | HuggingFace MiniLM + MiniLM cross-encoder |

**Main Docker containers (optional):**

| ID | Service | Role |
|----|---------|------|
| C1 | `ingestion` | One-shot PDF indexing |
| C2 | `backend` | FastAPI + RAG + sessions |
| C3 | `chromadb` | Vector database server |
| C4 | `streamlit` | Chat UI (Streamlit) |
| C5 | `react` | Chat UI (React) |
| | `postgres` | Users and chats |

### Choose the interface

Both interfaces use the same backend, database, users, chats and `.env`. They also use the same port, so one of them runs at a time; you can [switch](#switch-between-streamlit-and-react) whenever you like.

| | Streamlit | React |
|---|---|---|
| Address | http://localhost:9980 | http://localhost:9980 |
| Compose file | `docker-compose.streamlit.app.yml` | `docker-compose.react.app.yml` |
| Look | Streamlit | GlyGen theme |
| `login`, `browser_history` and `single_chat` modes (`CHAT_ACCESS_MODE`) | Yes | Yes |
| `widget` mode: chat widget for other web pages, with a sample page as home page | No (shows its `single_chat` page) | Yes, see [`docs/react-frontend.md`](docs/react-frontend.md#chat-widget) |

The React compose file needs Docker Compose 2.24 or newer.

---

## Quick Start

### Option A — Docker (recommended for full stack)

1. Install [Docker Desktop](https://www.docker.com/products/docker-desktop/) and start it.
2. Get API keys ([below](#get-api-keys)).
3. Place the textbook PDF in the `corpus` folder. [More books and papers](#more-books-and-papers) can go there too.
4. Create `.env` and run:

```bash
cp .env.example .env
scripts/setup_env.sh   # makes the database login and secrets in .env
# Edit .env with HF_TOKEN, GROQ_API_KEY, and optionally OPENAI_API_KEY / LLM_OPTION

docker compose -f docker-compose.ingest.yml up --build
```

5. Start the app with the interface you want ([comparison](#choose-the-interface)):

```bash
# Streamlit: http://localhost:9980
docker compose -f docker-compose.streamlit.app.yml up --build

# or React: http://localhost:9980
docker compose -f docker-compose.react.app.yml up --build
```

Instead of step 5 you can run `scripts/update_server.sh --no-pull` (Streamlit) or `scripts/update_server.sh --no-pull --react` (React), which start the app in the background ([details](#alternative-start-or-update-with-the-script)).

### Option B — Local (no Docker)

```bash
pip install -r apps/backend/requirements.txt
pip install -r apps/ingestion/requirements.txt
pip install -r apps/frontend/requirements.txt
cp .env.example .env   # add keys
scripts/setup_env.sh   # makes the database login and secrets
# Place the PDF in corpus/ or text under data/converted/

# Ingest
$env:PYTHONPATH = "$PWD\packages;$PWD\apps\ingestion\src"
python -m ingestion.pipeline

# Terminal 1 — backend
$env:PYTHONPATH = "$PWD\packages;$PWD\apps\backend\src"
python -m session.migrate   # creates or updates the database tables
python -m api.server

# Terminal 2 — Streamlit UI: http://localhost:8501
cd apps/frontend/src
streamlit run app.py

# or React UI (needs Node 22.12 or newer): http://localhost:5173
cd apps/frontend_react
npm install
npm start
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

**Never commit `.env`.** It is listed in `.gitignore`. It also has the database login and the sign-in secret, which `scripts/setup_env.sh` makes.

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
pip install -r apps/frontend/requirements.txt   # only for the Streamlit UI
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

# Then, on all (on Windows in Git Bash or WSL): makes the database login and secrets in .env
scripts/setup_env.sh
```

3. Edit `.env`:

```env
HF_TOKEN=hf_your_token_here
GROQ_API_KEY=gsk_your_groq_key_here
OPENAI_API_KEY=sk_your_openai_key_here
LLM_OPTION=free
GLYGEN_CHATBOT_API_URL=http://127.0.0.1:8000
# How users reach the chat (issue #36). Use the number or the name:
#   0 = login           - sign in with a username; chats follow the username (default)
#   1 = browser_history - no sign-in; chats are kept per browser and shown after a refresh
#   2 = single_chat     - no sign-in and no history; a refresh starts an empty chat (a question
#                         that is still waiting is shown with its answer)
#   3 = widget          - React only: the home page is a sample page with the chat widget, which
#                         works as in single_chat. Not for Streamlit, which then shows its normal
#                         single_chat page.
# Example: CHAT_ACCESS_MODE=1 and CHAT_ACCESS_MODE=browser_history mean the same.
CHAT_ACCESS_MODE=login

# Show answers while they are written: true or false. Without this line: false (the answer is
# shown when it is complete). For Streamlit and React, in all modes.
CHAT_STREAMING=true

# Server log: text files, one per day, for example log/backend-2026-01-31.log.
# LOG_DIR:  the folder. ./log is in the project folder (git ignores it); a full path such as
#           /var/log/glycochatbot puts the files outside of it. Without this line: ./log
# LOG_DAYS: infinite never deletes a file; or how many days to keep one, counted back from
#           today for each file: with 30, a file is deleted when its day is more than 30 days ago.
#           nolog writes no files (and leaves the ones that are there).
#           Without this line: infinite
# Keep the folder private. See docs/server-log.md.
LOG_DIR=./log
LOG_DAYS=infinite

# Pools and concurrency (optional). Remove a line to use the default in
# docker-compose.base.yml (the values below are those defaults).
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
GLYGEN_CHATBOT_API_POOL_SIZE=100
```

`CHAT_ACCESS_MODE` chooses how users reach the chat. Set either the number or the name:

| Number | Name | Sign-in | Past chats |
|--------|------|---------|------------|
| `0` | `login` (default) | Username | Kept per user, shown in the sidebar |
| `1` | `browser_history` | None | Kept per browser, shown after a refresh |
| `2` | `single_chat` | None | None: one conversation; a refresh starts an empty chat, or shows only a question still waiting for its answer |
| `3` | `widget` (React only) | None | As in `single_chat`, inside the chat widget |

`CHAT_ACCESS_MODE=1` and `CHAT_ACCESS_MODE=browser_history` mean the same. An unknown value
falls back to `login`. See [docs/auth-sessions.md](docs/auth-sessions.md).

`widget` is only for the React interface: the home page becomes a sample page
with the [chat widget](docs/react-frontend.md#chat-widget). It has no effect on Streamlit, which then
shows its normal `single_chat` page. After changing the mode, run the start command again so that the
backend reads `.env`.

The pool settings control how many database connections, request threads, CPU search
slots and LLM calls the backend uses at once. The defaults suit one server; a value set in
`.env` overrides the default in `docker-compose.base.yml`. What each one does is listed in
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
docker compose -f docker-compose.base.yml restart backend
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

### Step 8 — Start the UI

**Streamlit:** open a **second** terminal, activate `.venv`, then:

```bash
cd apps/frontend/src
streamlit run app.py
```

Open **http://localhost:8501**

Streamlit calls the backend at `GLYGEN_CHATBOT_API_URL` (default `http://127.0.0.1:8000`).

**React** (needs [Node](https://nodejs.org/) 22.12 or newer): open a **second** terminal, then:

```bash
cd apps/frontend_react
npm install
npm start
```

Open **http://localhost:5173**

It calls the backend at `GLYGEN_CHATBOT_API_URL` (default `http://127.0.0.1:8000`).

---

## Docker Installation and Run

Use this path if you want the full setup in containers, with either interface.

### What gets started

| Compose file | Containers | When to run |
|--------------|------------|-------------|
| `docker-compose.ingest.yml` | C3 ChromaDB + C1 Ingestion | Once (or when PDF changes) |
| `docker-compose.streamlit.app.yml` | C3 ChromaDB + C2 Backend + C4 Streamlit | Every time you use the app with Streamlit |
| `docker-compose.react.app.yml` | C3 ChromaDB + C2 Backend + C5 React | Every time you use the app with React |

All share the named volume `glygen_chatbot_chroma_data` so the app can read the index built by ingest.

Images and containers are named after what they do:

| Service | Container | Image |
|---------|-----------|-------|
| `postgres` | `glycochatbot-postgres` | `postgres:16-alpine` |
| `chromadb` | `glycochatbot-chromadb` | `chromadb/chroma:0.6.3` |
| `ingestion` | `glycochatbot-ingestion` | `glycochatbot-ingestion` |
| `migrate` | `glycochatbot-migrate` | `glycochatbot-migrate` |
| `backend` | `glycochatbot-backend` | `glycochatbot-backend` |
| `streamlit` | `glycochatbot-streamlit` | `glycochatbot-streamlit` |
| `react` | `glycochatbot-frontend` | `glycochatbot-frontend` |

`docker compose` commands use the service name, for example `logs -f backend`; `docker` commands use the container name, for example `docker logs glycochatbot-backend`. The Compose project is called `glygen-chatbot`. The data volumes have fixed names in the compose files (`glygen_chatbot_postgres_data` and so on): with other names the app would start with an empty database.

#### Names in Docker before December 31, 2026

The project and its volumes were called `glygen`. Docker cannot rename volumes, so the first update to the new names copies them and then deletes the old ones. Do it with the script, not with `docker compose up`, which would not copy anything:

```bash
git pull
scripts/update_server.sh --no-pull
```

- The app is stopped while the volumes are copied, usually for less than a minute.
- If something fails, the previous version is started again with its own data.
- The old volumes are deleted only when the new version runs and a backup of the database is saved in `backups/`.
- Later updates skip this step.
- If `.env` has `GLYGEN_API_URL` or `GLYGEN_API_POOL_SIZE` with a value of your own, rename them to `GLYGEN_CHATBOT_API_URL` and `GLYGEN_CHATBOT_API_POOL_SIZE`.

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
scripts/setup_env.sh     # makes the database login and secrets; on Windows in Git Bash or WSL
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
- Writes embeddings into volume `glygen_chatbot_chroma_data`
- Ingestion container exits when finished (`restart: "no"`)

> **Re-ingest after upgrading to this version.** Older setups indexed `data/converted/glycobiology.txt`, which only contains chapters 1–6, so chapters 7–60 (for example Chapter 9 N-Glycans, Chapter 10 O-GalNAc Glycans and Chapter 23 Fungi) were never searchable. See [`docs/response-quality.md`](docs/response-quality.md).

First run may take a long time (image build + model download + ~1300 pages).

### Step 4 — Build and run the app (C2 + C3 + C4 or C5)

Run the command for the interface you want. Add `-d` to run it in the background.

```bash
# Streamlit
docker compose -f docker-compose.streamlit.app.yml up --build

# React
docker compose -f docker-compose.react.app.yml up --build
```

| URL | Service |
|-----|---------|
| http://localhost:9980 | The chatbot: Streamlit or React |
| http://localhost:8000 | FastAPI backend |
| http://localhost:8000/docs | Interactive API docs |
| http://localhost:8001 | ChromaDB (debug); like the API and Postgres, only from the server itself, see [docs/server-access.md](docs/server-access.md) |

Inside Docker, Streamlit and React both find the backend at `GLYGEN_CHATBOT_API_URL=http://backend:8000`. Both files include `docker-compose.base.yml`, so they share the backend, the database and all data.

#### Switch between Streamlit and React

Users and chats stay as they are. The script stops one interface and starts the other:

```bash
scripts/update_server.sh --no-pull --react      # from Streamlit to React
scripts/update_server.sh --no-pull --streamlit  # from React to Streamlit
```

With Docker commands, add `--remove-orphans`, which removes the container of the other interface; without it, the start fails with `port is already allocated`:

```bash
# From Streamlit to React
docker compose -f docker-compose.react.app.yml up --build -d --remove-orphans

# From React to Streamlit
docker compose -f docker-compose.streamlit.app.yml up --build -d --remove-orphans
```

For the chat widget, see [`docs/react-frontend.md`](docs/react-frontend.md#chat-widget).

The one-time `migrate` container creates or updates the database tables before the backend starts, then exits.

To run this step with a script instead, see [below](#alternative-start-or-update-with-the-script).

### Step 5 — Re-ingest after PDF updates

Needed only when the PDF or the ingestion code changes. For other code changes, [the script](#alternative-start-or-update-with-the-script) is enough and the app is offline only briefly.

Run these one at a time, and continue only if the previous one succeeded. Users and chats are kept; the app is offline until the last command finishes.

```bash
git pull
docker compose -f docker-compose.base.yml down --remove-orphans
docker compose -f docker-compose.ingest.yml up --build --exit-code-from ingestion ingestion
```

Then start the app again:

```bash
# Streamlit
docker compose -f docker-compose.streamlit.app.yml up --build -d

# or React
docker compose -f docker-compose.react.app.yml up --build -d
```

- `--remove-orphans` also removes the React container, and the stopped ingestion container of the previous run. Without it, ingestion can fail with `network ... not found`.
- The last command also updates the database tables if needed, but makes no backup. On a server with real users, run `scripts/update_server.sh --no-pull` (with `--react` for React) instead of it: that saves a backup before updating the tables.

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
| `scripts/update_server.sh --react` | The same with the React interface; stops Streamlit if it is running. `--streamlit` does the opposite |
| `scripts/update_server.sh --help` | Shows the options |

Without `--react` or `--streamlit`, the script updates the interface that is running; if none is running, it starts Streamlit. So the option is only needed the first time, after `down`, or to switch. It can be combined with `--no-pull`.

What it does, in order:

1. Gets the latest code of the current branch.
2. Builds the images while the app keeps running.
3. Checks whether the database tables match this version.
4. Only if they need an update, or the database does not have the login of `.env` yet: stops the app, saves a backup in `backups/`, and updates the database.
5. Starts the app in the background and waits until it is ready.

How it compares with the Docker commands:

| | `docker compose ... up --build` | `scripts/update_server.sh` |
|---|---|---|
| Gets the latest code | No, run `git pull` first | Yes |
| Updates the database tables | Yes | Yes |
| Backs up the database before updating it | No | Yes |
| Starts the previous version again if the database update fails | No | Yes |
| Runs in the background | Only with `-d` | Yes |

- It needs Docker running and a `.env` file prepared with `scripts/setup_env.sh`. On Windows, run it in Git Bash or WSL.
- It never changes `.env` or deletes chats.
- Backups contain users' chats, so keep them private. Git ignores the `backups/` folder; delete old backups yourself.
- To see the logs, with either interface: `docker compose -f docker-compose.base.yml logs -f backend`
- The backend's log is also kept as text files, one per day, in the folder `LOG_DIR` of `.env` (default
  `log/` in the project folder), kept for good or for `LOG_DAYS` days (default `infinite`); `nolog` turns the files off. Unlike `docker logs`,
  they stay when the containers are replaced. See [docs/server-log.md](docs/server-log.md).
- To go back to an earlier version, see [docs/auth-sessions.md](docs/auth-sessions.md#updating-a-server).

### Step 6 — Stop containers

```bash
docker compose -f docker-compose.base.yml down --remove-orphans
```

This stops everything, also React. It keeps the Docker volumes: users and chats (`glygen_chatbot_postgres_data`), the book index (`glygen_chatbot_chroma_data`), downloaded models (`glygen_chatbot_hf_cache`) and `glygen_chatbot_chat_data`.

> **Warning:** adding `-v` permanently deletes all of these, including every user account and chat, and makes no backup. Never use it on a server with real users.

To delete everything on a test server and start again from [Step 3](#step-3--build-and-run-ingestion-c1--c3):

```bash
docker compose -f docker-compose.base.yml down -v --remove-orphans
```

### Docker file map

| File | Purpose |
|------|---------|
| `docker-compose.ingest.yml` | ChromaDB + ingestion job |
| `docker-compose.base.yml` | What both interfaces need: Postgres + ChromaDB + database update + backend. Also used to stop everything and to read logs |
| `docker-compose.streamlit.app.yml` | The base plus Streamlit |
| `docker-compose.react.app.yml` | The base plus the React frontend (and its chat widget) — see [`docs/react-frontend.md`](docs/react-frontend.md) |
| `scripts/update_server.sh` | Starts or updates the app, with a database backup |
| `scripts/setup_env.sh` | Prepares `.env`: random database login and secrets, the user the app runs as, new settings |
| `scripts/move_to_new_names.sh` | Used by `update_server.sh` to copy data from the volumes with the earlier names |
| `scripts/set_db_login.sh` | Gives an existing database the login of `.env`; `update_server.sh` runs it when needed |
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
│ Streamlit or React UI│  apps/frontend, apps/frontend_react
│   - Chat input       │
│   - Session sidebar  │
└──────────┬───────────┘
           │  HTTP (GLYGEN_CHATBOT_API_URL)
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
│Pipeline │  │(Postgres)    │
└────┬────┘  └──────────────┘
     │
     ▼
┌─────────┐
│ChromaDB │
│(vectors)│
└─────────┘
```

Each chat message: UI → `POST /chatbot_api/chat` → classify → RAG or local handler → save to Postgres → return answer with chapter references.

### How a question is answered

```mermaid
flowchart TD
    Q["Question"] --> K{"Which kind?"}
    K -->|"question in English"| S["Search the book by meaning and by keyword,<br/>rank the passages"]
    K -->|"follow-up, unknown word<br/>or another language"| P1["Planner first: full question in English,<br/>spelling, language of the answer"]
    P1 --> S
    S --> G{"Good match?"}
    G -->|"no"| R["Say so, or ask for context,<br/>in the language of the question"]
    G -->|"yes"| P2["Planned searches, one per part<br/>(paid option only)"]
    P2 --> A["Model writes the answer from the passages,<br/>in the language of the question"]
    A --> C["Chapter references and links"]
```

For an English question the planner works while the book is searched, so it adds little waiting time. Later in a chat it
also says whether a message is a follow-up.

**Free option:** the same steps with a smaller model and fewer passages. The planner only reads the question; its searches
are not run. See [docs/choose-llm.md](docs/choose-llm.md#what-differs-between-the-free-and-the-paid-option). Details of
every step: [docs/response-quality.md](docs/response-quality.md).

---

## Features

- Two interfaces over HTTP to FastAPI: Streamlit, and React in GlyGen style
- Chat widget for other web pages (React)
- PDF ingest → Chroma (`glyco_corpus`)
- Search by meaning and by keyword → MiniLM reranking → confidence gate
- Answers only from the book, with chapter references (Groq, or OpenAI when `LLM_OPTION=openai`)
- Questions in 31 languages, answered in the language of the question ([docs/response-quality.md](docs/response-quality.md))
- Session memory (name, recap, follow-ups) in Postgres
- Preferences for the answers of a chat ("Keep answers short", "Answer in Spanish"), kept with the chat
- Sign-in with a username, or none at all, set with `CHAT_ACCESS_MODE`
- Answers shown while they are written, or when they are complete, set with `CHAT_STREAMING`
- Copy button on every question and answer; answers keep their formatting in programs such as Word
- A question goes on being answered while another chat is open
- A page refresh opens the chat that was open; an answer that was still being made goes on there
- Question routing: textbook / name / recap / out-of-scope
- Docker Compose files for ingestion, the Streamlit app and the React app
- Chroma HTTP mode (Docker) or embedded mode (local)

---

## Architecture

| Component | File | Role |
|-----------|------|------|
| Streamlit UI | `apps/frontend/src/app.py` | Chat + sidebar |
| Streamlit's HTTP client | `apps/frontend/src/client.py` | Calls backend REST API |
| Streamlit's waiting for answers | `apps/frontend/src/pending_answer.py` | Asks in the background, so other chats can be opened meanwhile |
| React UI | `apps/frontend_react/src/App.js` | Chat + sidebar, GlyGen theme |
| React's HTTP client | `apps/frontend_react/src/data/chatbotApi.js` | Calls backend REST API (axios) |
| Chat widget | `apps/frontend_react/src/components/ChatbotWidget.js`, `public/widget.js` | Chat tab for other web pages |
| FastAPI | `apps/backend/src/api/server.py` | REST entry point |
| Orchestrator | `apps/backend/src/api/orchestrator.py` | Route + persist |
| RAG | `apps/backend/src/rag/pipeline.py` | Retrieve → rerank → gate → generate |
| Chat LLM | `packages/llm/` + `config/llms.json` | Groq or OpenAI from `LLM_OPTION` |
| Chroma client | `packages/glyco_chroma/` | HTTP or embedded (shared) |
| Ingestion | `apps/ingestion/src/ingestion/pipeline.py` | PDF/txt → Chroma |
| Sessions | `apps/backend/src/session/store.py` | Postgres |
| Access modes | `apps/backend/src/api/access.py` | `CHAT_ACCESS_MODE` |
| Answers shown while written | `apps/backend/src/api/answer_stream.py`, `rag/partial_answer.py` | `CHAT_STREAMING` |
| Server log files | `apps/backend/src/api/log_file.py` | `LOG_DIR`, `LOG_DAYS` |

### API endpoints

| Method | Path | Purpose |
|--------|------|---------|
| `GET` | `/health` | Chroma + DB readiness (only on the server itself) |
| `GET` | `/status` | Models and collection in use (only on the server itself) |
| `POST` | `/chatbot_api/sessions/create` | Create a chat |
| `GET` | `/chatbot_api/sessions/list` | List the chats |
| `GET` | `/chatbot_api/sessions/{id}/messages` | History |
| `DELETE` | `/chatbot_api/sessions/{id}/delete` | Delete a chat |
| `POST` | `/chatbot_api/chat` | Ask a question |
| `POST` | `/chatbot_api/chat/stream` | The same, sent while the answer is written (`CHAT_STREAMING`) |

The chat endpoints need a sign-in token; see [`docs/auth-sessions.md`](docs/auth-sessions.md#api).

---

## Tech Stack

| Layer | Technology |
|-------|------------|
| UI | Streamlit, or React + React-Bootstrap + MUI (built with Vite, served by nginx) |
| API | FastAPI + Uvicorn |
| LLM | Groq `openai/gpt-oss-20b` (default) or OpenAI `gpt-6-luna` |
| Embeddings | `sentence-transformers/all-MiniLM-L6-v2` |
| Reranker | `cross-encoder/ms-marco-MiniLM-L-6-v2` |
| Vector DB | ChromaDB |
| Users and chats | Postgres 16 |
| PDF | PyPDF / LangChain |
| Containers | Docker Compose |

---

## Project Structure

```
glycochatbot/
├── apps/
│   ├── frontend/                 # C4 Streamlit (HTTP client only)
│   ├── frontend_react/           # C5 React UI in GlyGen style, and the chat widget
│   ├── backend/                  # C2 FastAPI + RAG + sessions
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
│   ├── auth-sessions.md          # access modes, sign-in, database, updating a server
│   ├── choose-llm.md             # how to switch models
│   ├── pools.md                  # sizing for more users
│   └── react-frontend.md         # React UI and chat widget
├── scripts/
│   ├── setup_env.sh              # random logins and secrets in .env
│   ├── set_db_login.sh           # give an existing database that login
│   └── update_server.sh          # start or update the Docker app, with a database backup
├── docker-compose.ingest.yml
├── docker-compose.base.yml           # database, ChromaDB and backend, for both interfaces
├── docker-compose.streamlit.app.yml  # app with Streamlit
├── docker-compose.react.app.yml      # app with React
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
| `GLYGEN_CHATBOT_API_URL` | Streamlit, React | Both interfaces | Backend URL (`http://127.0.0.1:8000` local; `http://backend:8000` in Docker) |
| `REACT_PORT` | No (default `9980`, as Streamlit) | React UI | Port of the React UI in Docker. More settings, also for the widget: [`docs/react-frontend.md`](docs/react-frontend.md) |
| `CHROMA_HOST` / `CHROMA_PORT` | Docker | Ingest, Backend | Set by compose; omit for local embedded Chroma |
| `CORPUS_PATH` | No | Ingestion | Folder of PDFs, or a single PDF, in the project root (default `corpus`). Replaces `CORPUS_FILE`, which is no longer read |
| `PDF_PATH` | Set by compose | Ingestion | Corpus path inside the container (derived from `CORPUS_PATH`) |
| `DATA_DIR` | Docker app | Backend | Data directory (`/app/data` in Docker) |
| `POSTGRES_USER`, `POSTGRES_PASSWORD` | Yes | Postgres, backend | Database login; made by `scripts/setup_env.sh`. No default. See [`docs/server-access.md`](docs/server-access.md) |
| `DATABASE_URL` | Set by compose | Backend | Postgres connection URL; in `.env` for running the backend without Docker |
| `APP_UID`, `APP_GID`, `APP_USER` | Yes | Backend, ingestion | User and group of the server that they run as, and the name of the account if `scripts/setup_env.sh` created one; the user owns the log files. Set by that script. See [`docs/server-access.md`](docs/server-access.md#users-inside-the-containers) |
| `AUTH_SECRET` | Yes | Backend | Secret that signs sign-in tokens; made by `scripts/setup_env.sh`. No default |
| Page token | Yes | Backend, React, Streamlit | Sent by the chatbot's pages, so that programs cannot call the API directly ([details](docs/auth-sessions.md#page-token)); made by `scripts/setup_env.sh`. No default |
| `RATE_LIMIT_VISITOR` | No | Backend | Questions per minute of one username or browser ([details](docs/auth-sessions.md#request-limit)). Default 10; 0 = no limit |
| `RATE_LIMIT_ADDRESS` | No | Backend | Questions per minute from one network address, and as many sign-ins. Default 60; 0 = no limit |
| `TRUSTED_PROXIES` | No | Backend | Address of a reverse proxy on another computer; empty if there is none or it is on the same server ([details](docs/auth-sessions.md#web-server-in-front-of-the-chatbot)) |
| `CHAT_ACCESS_MODE` | No (default `login`) | Backend | `0` / `login`, `1` / `browser_history`, `2` / `single_chat` or `3` / `widget` (React only) (number or name) — see [`docs/auth-sessions.md`](docs/auth-sessions.md) |
| `CHAT_STREAMING` | No (default `false`) | Backend | `true` shows answers while they are written, `false` when they are complete; both interfaces, all modes |
| `LOG_DIR` | No (default `./log`) | Backend | Folder for the server log, one text file per day: a full path, or `./` from the project folder. See [`docs/server-log.md`](docs/server-log.md) |
| `LOG_DAYS` | No (default `infinite`) | Backend | `infinite` never deletes a log file; a number is the days to keep each, counted back from today; `nolog` writes no files |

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
| `GLYGEN_CHATBOT_API_POOL_SIZE` | `100` | Keep-alive connections from the Streamlit UI to the backend |

See [`docs/choose-llm.md`](docs/choose-llm.md) for the JSON catalog and prompt folders.

---

## Choosing the LLM

Set `LLM_OPTION` in `.env`. If it is missing, the app uses **`free`**.

| `LLM_OPTION` | Chat model | Used for |
|--------------|------------|----------|
| `free` | Groq `openai/gpt-oss-20b` | Response generation |
| `openai` | OpenAI `gpt-6-luna` | Response generation |

The free option is a lighter version. What differs, and its limits: [docs/choose-llm.md](docs/choose-llm.md#what-differs-between-the-free-and-the-paid-option).

Ingest embeddings always use MiniLM, even when `LLM_OPTION=openai`. Ranking uses a small cross-encoder (`reranker.model` in `config/llms.json`), not an LLM.

Change models, temperatures, or prompt paths in `config/llms.json` without editing Python.

---

## Using the Chat

The same in both interfaces:

- **Chat input** — ask glycobiology questions
- **New chat** — starts an empty chat
- **Sidebar** — switch between recent chats; a question still being answered goes on, and its answer is there when you come back
- **Delete** (next to a chat) — asks first
- **Copy icon** — above every question and answer

In `single_chat` and `widget` mode there is one conversation, without a sidebar.

| You say | Behavior |
|---------|----------|
| "My name is Alex" | Saves name (no LLM) |
| "Who are you?", "What can you do?" | Introduces the tutor (no LLM) |
| "What languages do you support?", "Do you speak Spanish?" | Lists the languages (no LLM) |
| "¿Qué es la quitina?", "什么是N-聚糖？", "¿Qué idiomas hablas?" | Searches in English, answers in the language of the question |
| "What is glycosylation?" | Full RAG + page citation |
| "Tell me more about that" | Follow-up with prior context |
| "What did I ask?" | Session recap |
| "Keep answers short from now on", "Always answer in Spanish", "I am a high-school student" | Kept for all later answers of this chat; can also be added to a question |
| "No more Spanish", "Answers can be long again", "Forget my preferences" | Changes or removes them |
| "What are my preferences?", "What styles can I use?" | Lists them and says how to set, use once and clear them |
| "Clear my last preference" | Removes the newest one, also one for the next answer, and lists what is left |
| "Clear all my preferences" | Removes all of them |
| "Give that in a table", "Put your first answer in bullet points", "What is chitin? In two sentences." | For that answer only; goes before the preferences of the chat |
| "Answer my next question in a table" | For the next answer only |
| "Tell me about what I mentioned first" | Answers about the first question of the chat |
| "Why not?" as the first message | Asks for more context |
| "What's the weather?" | Out-of-scope refusal |

---

## How It Works Internally

### Ingestion

Load PDF → chunk (1000/200) → embed → store in `glyco_corpus`.

### RAG

Normalize → similarity k=20 plus keyword search (10) → MiniLM cross-encoder, best 12 (free option: 6) → gate (min score -5.0) → selected LLM JSON → validate citations.

### Question types

`textbook_rag` | `session_name` | `session_recap` | `session_preferences` | `out_of_scope`

### Default models

| Setting | Value |
|---------|-------|
| Embedding | `all-MiniLM-L6-v2` (always; not switched by `LLM_OPTION`) |
| Reranker | `ms-marco-MiniLM-L-6-v2` (`reranker.model` in `config/llms.json`; not switched by `LLM_OPTION`) |
| LLM (default) | Groq `openai/gpt-oss-20b` when `LLM_OPTION` is unset or `free` |
| LLM (paid) | OpenAI `gpt-6-luna` when `LLM_OPTION=openai` |
| Temperature | `0.0` with the free option; not set for `gpt-6-luna` |

---

## Data and Git

These are **not** committed to GitHub (see `.gitignore`):

- `.env` (secrets)
- `*.pdf` (textbook)
- `data/` contents (Chroma index, converted text)

Only `data/.gitkeep` is kept so the folder exists after clone. You must add the PDF and run ingest yourself (local or Docker).

---

## What's Implemented vs Planned

### Done

- FastAPI + Streamlit or React (HTTP)
- RAG with gate and citations
- Users and chats in Postgres
- Access modes: sign-in, per browser, single chat, widget
- Docker setup for both interfaces
- Chroma HTTP + embedded modes
- Configurable chat LLM (`LLM_OPTION` + `config/llms.json` + `prompts/`)
- README for local and Docker run

### Local vs Docker

| Mode | Chroma | Backend | UI |
|------|--------|---------|-----|
| Local | `data/chroma/` embedded | `uvicorn` | `streamlit`, or `npm start` for React |
| Docker | Chroma container | `backend` | `streamlit` or `react` container |

### Still planned

- SSE streaming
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
| Streamlit can't reach backend | Local: start uvicorn first; set `GLYGEN_CHATBOT_API_URL=http://127.0.0.1:8000` |
| React shows "The chatbot is not available right now" | The backend is not running or still loading: check `docker compose -f docker-compose.base.yml logs backend`. Local: start it on port 8000 first |
| `port is already allocated` on 9980 | Streamlit and React use the same port: stop the one that is running first ([switch](#switch-between-streamlit-and-react)) |
| React compose file gives an error about `include` | Update Docker; it needs Docker Compose 2.24 or newer |
| Chroma empty in Docker app | Run `docker-compose.ingest.yml` before starting the app |
| First Docker build is slow | Normal — downloads base image + HF models into `hf_cache` |

---

## Acknowledgments

Built for glycomics education using *Essentials of Glycobiology*. Powered by Groq, OpenAI, HuggingFace, LangChain, ChromaDB, FastAPI, Streamlit, React, and Docker.
