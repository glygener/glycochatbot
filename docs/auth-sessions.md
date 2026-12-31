# Auth and per-user chat sessions

Username-only login, or no sign-in at all (see Access modes), with Postgres-backed sessions.

## Flow

1. **Login** (`/`) — username only (no password). Register is **not** shown here.  
2. **Register** (`/register`) — open manually; first name, last name, email, unique username. Creates user with `is_enabled=true`.  
3. Login fails if `is_enabled=false` (Contact Administrator message).  
4. Browser **localStorage** keeps the username (never the token) until **Log out**; reopening the app signs in again with it. Each tab also remembers the id of its open chat (sessionStorage), so a refresh opens the same chat; **Log out** forgets it.  
5. Chat UI shows **Hello, {first_name}!**  
6. Sidebar lists **only that user’s** sessions, the one they last asked a question in first (a chat without questions counts from when it was created). It shows the latest 100 (`limit` in `list_sessions`, `apps/backend/src/session/store.py`); older ones stay in the database  
7. **New chat** / **Delete** (asks first) per session. A question goes on being answered while another chat is open  
8. Session memory (“My name is XYZ”) stays on that session only  

Same username on another browser loads the same sessions (owned by `user_id` in Postgres). `browser_uuids` tracks browser ids from localStorage.

## Access modes (`CHAT_ACCESS_MODE`)

Set in `.env` for the backend; the UI asks the backend (`GET /chatbot_api/auth/mode`) which mode is on.

| Value | Sign-in | Past chats | Log out / New chat | Chats belong to |
|---|---|---|---|---|
| `login` (or `0`, default) | Username | Yes, in any browser | Both shown | The username |
| `browser_history` (or `1`) | None | Yes, in this browser after a refresh | New chat only | This browser's id |
| `single_chat` (or `2`) | None | No; a refresh starts an empty chat, except for a question still waiting for its answer | Neither | This browser's id |
| `widget` (or `3`), React only | None | As `single_chat` | As `single_chat` | As `single_chat` |

`widget` is `single_chat` with another home page in React: a sample page with the
[chat widget](react-frontend.md#chat-widget). `GET /chatbot_api/auth/mode` then answers
`{"mode": "single_chat", "show_history": false, "widget": true}`, and tokens and chats are stored as
`single_chat`. Streamlit does not use it and shows its normal `single_chat` page.

The browser id is the random `glyco_browser_id` kept in localStorage. In the two browser modes chats
belong to the browser id itself; no user is created. `single_chat` chats are stored but never shown,
not even after switching to `browser_history`. `/login` and `/register` are refused in the browser
modes, and `/chatbot_api/auth/browser` is refused in `login` mode. A token works only in the mode it was
issued in, so open pages sign in again after the server's mode changes.

## The two bearer tokens

The API knows two tokens. Each request sends one of them, as `Authorization: Bearer <token>`:

| | [Page token](#page-token) | [Sign-in token](#sign-in-token) |
|---|---|---|
| Shows | That the request comes from the chatbot's page | Which user or browser is asking |
| Value | One random value for the server, the same for all visitors and modes | Made by the backend for each visitor, signed with `AUTH_SECRET` |
| Looks like (made-up examples) | `4f9a1c...`, 48 random characters | `eyJhbGci...`, a longer text (JWT) in three parts with dots between them |
| Changes | Only when it is changed on the server | With each sign-in, also after a page refresh |
| Kept on the server | In the server's settings | Nowhere; the backend only checks the signature |
| Sent with | The requests up to sign-in: `/auth/mode`, `/auth/login`, `/auth/register`, `/auth/browser` | All others: `/chat`, `/chat/stream`, `/sessions`, `/auth/me` |
| Checked | Is it the value of the server? | Signature, expiry date, access mode, and whether the user or browser exists and is not turned off |
| If it is wrong | 403 `page_outdated` | 401, and the page signs in again; 403 if turned off |

In order: the page sends the page token and the username (or browser id), gets a sign-in token, and sends
only that from then on. `/health`, `/health/ready` and `/status` need no token; they can only be reached on the server itself.

The two never have the same value, and one is refused in place of the other. For example, Anna and Ben
both open the chatbot:

1. Both pages send the same page token.
2. After signing in, Anna gets one sign-in token and Ben another. By these the backend knows whose chats
   to show.

Both are not sent together, because the page token is needed to get a sign-in token in the first place. A
second check would add almost nothing: whoever has one of the tokens can read the page token in the page.

## Page token

One token for all visitors, in every mode, so that the API answers the chatbot's pages and not
programs that call it directly. `scripts/setup_env.sh` makes a random value.

- The page sends it as bearer token with the requests before sign-in: `mode`, `login`, `register`
  and `browser`. Without it the API answers 403 (`page_outdated`).
- These requests give out the visitor's own [sign-in token](#sign-in-token), which all others need. So
  without the page token nobody can ask a question.
- React: the web server writes it into the page when it sends it, so it is not in the code or the built
  files. Streamlit: the Streamlit server sends it, and it never reaches the browser. There it only
  matters to programs on the server itself, because the API is not reachable from elsewhere.

**It is not a secret.** Anyone who opens the React page can read it there and use it in a program. It
stops simple bots, not somebody who wants to get in. The [request limit](#request-limit) and a spending
limit with the LLM provider do the rest.

To change it, empty its value in the server's settings, run `scripts/setup_env.sh` and start the app again
(`docker compose -f docker-compose.react.app.yml up -d`). Open pages go on until they have to sign in
again; then they ask for a refresh. To make everybody sign in again at once, change `AUTH_SECRET` too.
Outside of Docker, a backend without the setting does not check, and says so in its log.

## Request limit

So that one visitor or program cannot use up the LLM credit. Per minute, in every mode; settings in `.env`:

| Setting | Default | Counts |
|---|---|---|
| `RATE_LIMIT_VISITOR` | 10 | Questions of one username, or of one browser in the modes without sign-in |
| `RATE_LIMIT_ADDRESS` | 60 | Questions from one network address; also as many sign-ins, counted separately |

- The limit per address is needed because a program can make up a new browser id for each question. It
  is higher because the people of a university or class may share one address. Raise it for a workshop.
  How many users the server can handle: [pools.md](pools.md#how-many-users-at-the-same-time).
- Over the limit, the API answers 429 (`too_many_requests`) and the chatbot says how many seconds to
  wait. No LLM is called. The question and this message stay in the chat, saved like a failed answer (at
  most 10 a minute per visitor and 60 per address), and the question is in the input box to send again.
- 0 turns a limit off, for example for `evaluation/loadtest`.
- The counts are in memory: a restart clears them, and with `BACKEND_WORKERS` above 1 each process
  counts for itself.

How the two limits work together:

| | `RATE_LIMIT_VISITOR` | `RATE_LIMIT_ADDRESS` |
|---|---|---|
| Stops | One person or browser that asks too much | A program that makes up new usernames or browser ids |
| Example | The 11th question within a minute waits | 30 people behind one address: 10 each, but 60 together |
| Needs the visitor's real address | No | Yes, see below |

### Web server in front of the chatbot

With a reverse proxy, for example the web server with the HTTPS address, the chatbot only sees that
server. The proxy adds the visitor's address in the header `X-Forwarded-For`. Because a program can send
this header too, the chatbot only believes it from a proxy it knows:

| Where the chatbot runs | `TRUSTED_PROXIES` in `.env` |
|---|---|
| Your own computer, or no proxy | Empty |
| Proxy on the same server | Empty: the chatbot knows it by the address of Docker's gateway |
| Proxy on another computer | The address of that computer |
| Several proxies, or one whose address changes | All of them, or their network, if no visitors have addresses in it |

```bash
TRUSTED_PROXIES=198.51.100.5                  # one proxy (all addresses here are examples)
TRUSTED_PROXIES=198.51.100.5, 198.51.100.6    # two
TRUSTED_PROXIES=198.51.100.0/28               # a network
```

It is different for each server, so it is in `.env` and has no default. Use addresses, not names, and
the one that the proxy uses to reach the chatbot server (`hostname -I` on the proxy lists its
addresses).

What it changes when the proxy is on another computer:

| | With `TRUSTED_PROXIES` | Without it |
|---|---|---|
| 60 questions a minute | For each visitor's address | For all visitors together |
| A program that asks all the time | Only the program is stopped | Everybody may have to wait |
| Limit per username or browser | Works | Works |

- Private networks are not trusted as a whole: visitors on a campus have such addresses too.
- The proxy has to send the header. Apache's `ProxyPass` does so by itself, unless `ProxyAddHeaders` is
  off; nginx needs this next to `proxy_pass`:

  ```nginx
  proxy_set_header X-Forwarded-For $proxy_add_x_forwarded_for;
  ```

- When the proxy's address changes, change it here and start the app again
  (`docker compose -f docker-compose.react.app.yml up -d`). Until then the chatbot works, with one limit
  for all.
- Without the setting on such a server, `RATE_LIMIT_ADDRESS=0` keeps visitors from sharing a limit. The
  limit per username or browser stays, but does not stop a program that makes up browser ids.

## Sign-in token

After sign-in (or, in the browser modes, when the page opens) the backend issues a token that the UI
sends with every request. It is signed with `AUTH_SECRET` and valid for 14 days (`TOKEN_HOURS` in
`apps/backend/src/api/auth.py`). The backend keeps no copy: on each request it checks the signature,
the expiry date, the access mode, and whether the user or browser has been turned off.

It has the same format (JWT) in all modes, but stands for somebody else:

| | `login` | `browser_history`, `single_chat`, `widget` |
|---|---|---|
| Issued | After the username is entered | By itself, when the page opens |
| Stands for | The user | The browser |
| Contains | User id, username, name, mode; the browser id if known | Browser id and mode |
| Opens the chats of | That user, in any browser | That browser |
| Turned off with | The username or the browser id | The browser id |

There is no password, so in `login` mode the token shows which username was entered, not who entered it.

| | Streamlit | React |
|---|---|---|
| Token is held in | The Streamlit server's memory, per browser tab | The open page's memory |
| After a page refresh | A new token, from the stored username or browser id | The same |
| Token expired or refused | Signs in again by itself | The same |

So users stay signed in because the browser remembers the username, not because of the token. Set
`AUTH_SECRET` to a long random value, as `scripts/setup_env.sh` does: whoever knows it could make a
valid token. The backend does not start without it. Changing it makes all current tokens invalid; open
pages sign in again.

## How a chat is kept between requests

HTTP remembers nothing from one request to the next, and no connection stays open for a chat. Each request brings
its own [sign-in token](#sign-in-token) (who is asking) and the `session_id` (which chat); the backend loads the
earlier messages from Postgres. So a chat goes on after a page refresh or a restart of the backend.

The backend makes the `session_id`: with **New chat**, or with the first question if no chat is open. In
`single_chat` always with the first question.

What the browser keeps, with Streamlit and React:

| Name | Storage | Lasts | Used for |
|---|---|---|---|
| `glyco_username` | localStorage: all tabs of the browser | Until **Log out** | Signing in again after a refresh (`login`) |
| `glyco_browser_id` | localStorage | Until the browser data is cleared | The browser id |
| `glyco_open_chat` | sessionStorage: one tab | Until the tab is closed | The chat to open after a refresh (`login`, `browser_history`) |
| `glyco_waiting_chat` | sessionStorage | Until the answer is there, or the tab is closed | The chat whose question is waiting (`single_chat`, widget) |

### Answers that are not finished yet

An answer is finished and saved also when the page is closed. Meanwhile the backend keeps in memory which chats have
a question in work (`api/in_progress.py`), and `GET /sessions/{id}/messages` returns it as `pending`. A page that
loads such a chat asks again every second until the answer is there. What differs is how the page finds the chat:

| While an answer is being made | `login` | `browser_history` | `single_chat`, widget |
|---|---|---|---|
| The tab is refreshed | Shown | Shown | Shown: only this question and its answer |
| The tab or browser is closed, and the page opened again | Shown, from the chat list | Shown, from the chat list | Not shown: an empty chat |
| Another browser | Shown, with the same username | Not shown | Not shown |

A browser that restores a closed tab may bring back its sessionStorage, and with it the waiting question.

**Several tabs.** In every mode, each tab can have a chat of its own, and several questions can be answered at the same
time. In `login` and `browser_history` all these chats are in the list, so each tab can open any of them; there one
tab can also have several chats waiting. In `single_chat` a tab knows only its own chat.

## Tables

```
browser_uuids --< browser_users >-- users
      |                               |
      +--------< chat_sessions >------+
                      |
                      +--< messages
```

**`users`**: people who registered. `user_id` (key), `username`, `first_name`, `last_name`, `email`,
`is_enabled`, `created_at`.

**`browser_uuids`**: one row per browser, in every mode.

| Column | Type | Notes |
|---|---|---|
| `browser_id` | UUID, key | |
| `browser_info` | VARCHAR(500) | Browser, system, device type and User-Agent, e.g. `Chrome 143, macOS, computer \| Mozilla/5.0 ...`. Updated on each page load; empty for browsers not seen since this was added. An iPad may appear as a Mac. |
| `is_active` | BOOLEAN | `FALSE` blocks the browser in every mode |
| `created_at`, `last_seen_at` | TIMESTAMPTZ | See [When the time columns change](#when-the-time-columns-change) |

**`browser_users`**: who signed in from which browser (login mode only). Key: `browser_id` +
`user_id`; also `first_seen_at`, `last_seen_at`.

**`chat_sessions`**: one row per chat.

| Column | Type | Notes |
|---|---|---|
| `session_id` | UUID, key | |
| `access_mode` | VARCHAR(16) | `login`, `browser_history` or `single_chat` |
| `user_id` | UUID | Owner in `login` mode; empty in the browser modes |
| `browser_id` | UUID | Owner in the browser modes. In `login` mode, the browser the chat was started in (empty for chats from before this column) |
| `title` | VARCHAR(500) | |
| `is_active`, `ended_at` | | `FALSE` and the time, once the user deletes the chat |
| `created_at` | TIMESTAMPTZ | Needed to place a new chat that has no messages yet |
| `preferences` | JSONB | What the user asked of all answers in this chat, as a list of short instructions (`["Keep answers short."]`); `[]` if nothing. One that starts with "Next answer only: " is removed after that answer. See [response-quality.md](response-quality.md) |

A check (`chat_sessions_owner`) makes sure every chat has the owner its mode needs. Because of it a
browser with chats from the browser modes cannot be deleted; block it instead.

**`messages`**: one row per question or answer. `message_id` (key), `session_id`, `role`, `content`,
`created_at`, and:

| Column | Type | Notes |
|---|---|---|
| `citations_json` | TEXT | Sources of an answer, put together by the app. The model only says which passages it used; chapter, page, link and excerpt come from the book index and `config/chapter_urls.json` |
| `token_count` | INTEGER | Size of the saved row: `content` + `citations_json`, counted with `o200k_base`. Always filled |
| `input_tokens` | INTEGER | On the user's row: tokens the model read to answer it (instructions, book passages, earlier messages and the question) |
| `output_tokens` | INTEGER | On the assistant's row: tokens the model wrote, including its reasoning |
| `total_tokens` | INTEGER | On the assistant's row: input + output for this question and answer |
| `step_seconds` | JSONB | On the assistant's row, for answers from the book: how long each step took, see below. Never sent to the page |
| `failed` | BOOLEAN | `TRUE` on the assistant's row when there is no answer: `content` is then the error message that the user saw. The model does not get it as earlier conversation |
| `names_topic` | BOOLEAN | On the user's row, for textbook questions after the first: `FALSE` when the message names no topic itself ("Why not?"). Such messages are left out of the older questions that the planner gets. Empty otherwise |
| `searched_question` | TEXT | On the user's row: the question as it was searched, only if that differs from `content` (hyphens restored, spelling corrected, follow-up completed). `content` always keeps what the user typed. Never shown. Later planner and answer calls in the chat get this wording |
| `corrected_question` | TEXT | On the user's row: `content` with only its spelling and hyphens corrected, if that was needed. Shown as "Understood as: ..." below the question |

The three token columns are the numbers reported by the provider (OpenAI or Groq), added up over every model
call for the answer: follow-up rewrite, search planning and the answer itself. They are 0 when the
message did not reach the model, for example "Who are you?", and empty (NULL) where they do not apply
to the role, for messages saved before these columns, and when answering failed before failed answers were saved. A failed answer has the tokens of the model
calls that did work, 0 if there were none.

```sql
-- Tokens per chat
SELECT session_id, SUM(input_tokens) AS input, SUM(output_tokens) AS output, SUM(total_tokens) AS total
FROM messages GROUP BY session_id;
```

`step_seconds` looks like `{"search": 2.1, "planning": 3.0, "more_search": 1.5, "first_words": 9.6,
"writing": 3.4, "total": 19.6}`:

| Step | |
|---|---|
| `follow_up` | Only for follow-ups: reading the message with the chat, making it a full question, choosing the past answers it needs and splitting it into parts; if a first call had to find out that it is a follow-up, that wait is included. There is then no `planning` step |
| `search` | Searching the book and ranking what was found |
| `planning` | Splitting the question into parts. It starts during `search`, so this is only the time still needed after it. Meanwhile the whole question is searched once more |
| `more_search` | Searching for each part |
| `first_words`, `writing` | With streaming: until the model's first words, and until its last |
| `answer` | Without streaming: both together |

```sql
-- Average seconds per step
SELECT step, ROUND(AVG(seconds::numeric), 1) AS average, COUNT(*) AS answers
FROM messages, jsonb_each_text(step_seconds) AS s(step, seconds) GROUP BY step ORDER BY 2 DESC;
```

**`schema_migrations`**: which schema updates this database has.

### When the time columns change

Every time column stores an exact moment. Postgres shows it in US Eastern time with its difference from
UTC, for example `2026-12-24 20:05:16-05` (`-04` in summer), also for rows from before this was set. The
API gives the difference too.

| Column | Set |
|---|---|
| `browser_uuids.last_seen_at` | Each time the browser opens or refreshes the chatbot (in `login` mode, when a user is signed in), and when a token is renewed |
| `browser_users.last_seen_at` | Each time that user signs in from that browser, also automatically after a refresh |
| `browser_users.first_seen_at` | Once, at that user's first sign-in from that browser |
| `chat_sessions.ended_at` | When the user deletes the chat. Always empty for `single_chat` chats (and the widget), which users cannot delete |
| `created_at` (in every table that has it) | Once, when the row is added |

Closing the tab and logging out are not recorded, and asking a question does not change
`last_seen_at`: it is the last time the chatbot was opened, not the last activity. For that, use the
time of the newest message:

```sql
-- When each chat was last used
SELECT s.session_id, s.title, MAX(m.created_at) AS last_used
FROM chat_sessions s JOIN messages m ON m.session_id = s.session_id
GROUP BY s.session_id, s.title ORDER BY last_used DESC;
```

## Updating a server

```bash
scripts/update_server.sh            # pull, build, back up, update the schema if needed, restart
scripts/update_server.sh --check    # only report whether the schema needs an update
```

A version may need new settings. Get it first, let `setup_env.sh` add what is missing in `.env` (it keeps
the values that are there), then update:

```bash
git pull --ff-only
bash scripts/setup_env.sh           # with sudo if it was run so before
scripts/update_server.sh --no-pull
```

If a reverse proxy on another computer passes requests on, set
[`TRUSTED_PROXIES`](#web-server-in-front-of-the-chatbot) before the last step.

It updates the interface that is running. To switch to the other one, add `--react` or `--streamlit`.

The backup goes to `backups/` (it contains users' chats: keep it private). If the update fails, the
database is unchanged and the previous version starts again. A plain
`docker compose -f docker-compose.streamlit.app.yml up --build -d` (or `react`) also updates the schema, through the
`migrate` service, but makes no backup.

To change the schema, add a function to the end of `MIGRATIONS` in
`apps/backend/src/session/migrations.py`. Never edit one that has been released.

To go back to the version before an update, restore its backup and start the old code. To go back to
a version from before the database login was in `.env`, first give the database its old login again: such a
version has it in `docker-compose.base.yml`.

```bash
docker stop glycochatbot-streamlit glycochatbot-backend   # with React: glycochatbot-frontend
docker compose -f docker-compose.base.yml exec -T postgres sh -c 'psql -U "$POSTGRES_USER" -d postgres -c "DROP DATABASE glycochat WITH (FORCE)" -c "CREATE DATABASE glycochat"'
docker compose -f docker-compose.base.yml exec -T postgres sh -c 'pg_restore --no-owner -U "$POSTGRES_USER" -d glycochat' < backups/NAME.dump
git checkout PREVIOUS_COMMIT
docker compose -f docker-compose.streamlit.app.yml up --build -d   # with React: docker-compose.react.app.yml
```

In versions before the compose files were split, the Streamlit file is called `docker-compose.app.yml`,
and the React command needs `react` at the end.

Chats written after the backup are lost. Without Docker, run `python -m session.migrate` before
starting the API.

## Turning access off

New usernames are enabled when they register (`is_enabled = TRUE`). An administrator can turn
access off in Postgres; it takes effect on the user's next request, not only at the next login:

```sql
-- a username
UPDATE users SET is_enabled = FALSE WHERE username = 'alice';
-- a browser (the id is shown to the user on the blocked screen)
UPDATE browser_uuids SET is_active = FALSE WHERE browser_id = '3f2b8c1e-9d4a-4e6b-8a1f-2c3d4e5f6a7b';
```

A blocked browser can neither sign in nor register a new account, in any mode.

Blocked requests return 403 with `detail = {"code": ..., "message": ...}` and the UI shows the
message instead of the chat:

| Code | Shown when | UI |
|---|---|---|
| `user_disabled` | Username has `is_enabled = FALSE` | "Your username is not enabled"; offers to sign in with a different username. The stored username is kept, so a refresh signs in once it is enabled again. |
| `browser_blocked` | Browser id has `is_active = FALSE` (any mode) | "This browser is blocked", with the browser id to quote to the administrator |
| `user_not_found` | Unknown username | "We could not find that username. Please check the spelling." under the login form, which also links to GlyGen's contact page for new accounts |

## Docker Postgres

`docker-compose.base.yml` runs `postgres:16-alpine`.

The login is `POSTGRES_USER` and `POSTGRES_PASSWORD` in `.env`, made by `scripts/setup_env.sh`.

- Inside Compose, the address is `postgres:5432`; compose puts `DATABASE_URL` together.
- From the server itself (local backend): `DATABASE_URL` in `.env`, with `127.0.0.1:5433`  
  (host port **5433** avoids clashing with a local Postgres on 5432)
- From another computer, for example with pgAdmin: through SSH, see
  [server-access.md](server-access.md#pgadmin-from-another-computer)

```powershell
$env:Path = "$env:LOCALAPPDATA\Programs\DockerDesktop\resources\bin;$env:Path"
docker compose -f docker-compose.base.yml up -d postgres
```

## API

| Method | Path | Token | Purpose |
|--------|------|------|---------|
| GET, POST | `/chatbot_api/auth/mode` | Page token | Access mode, and whether answers are streamed |
| POST | `/chatbot_api/auth/login` | Page token | Sign in with a username (`login` mode) |
| POST | `/chatbot_api/auth/register` | Page token | Create a user (`login` mode) |
| POST | `/chatbot_api/auth/browser` | Page token | Sign-in token for this browser (browser modes) |
| GET, POST | `/chatbot_api/auth/me` | Sign-in token | Who is signed in |
| GET, POST | `/chatbot_api/sessions/list` | Sign-in token | The list of chats, each with id, time and preview; empty in `single_chat` |
| POST | `/chatbot_api/sessions/create` | Sign-in token | Creates a chat; returns only its id and time |
| GET, POST | `/chatbot_api/sessions/{id}/messages` | Sign-in token | The messages of a chat, and `pending` |
| DELETE, POST | `/chatbot_api/sessions/{id}/delete` | Sign-in token | Delete a chat |
| POST | `/chatbot_api/chat` | Sign-in token | Ask a question; the reply comes when the answer is complete |
| POST | `/chatbot_api/chat/stream` | Sign-in token | The same, [sent while it is written](react-frontend.md#answers-while-they-are-written) |
| GET | `/health`, `/health/ready` | None, only on the server itself | Health checks |
| GET | `/status` | None, only on the server itself | Models and search index in use |

Each address has one purpose, whichever of its methods is used. The interfaces use the first one. Signing in, creating a
chat and asking a question take only POST: with GET, usernames and questions could end up in addresses and so in logs, and a browser may
repeat a GET request by itself.

`/health` and `/status` stay inside the server in two ways: Docker opens the backend's port only for the server
itself (`127.0.0.1:8000`), and React's web server passes on only what begins with `/chatbot_api/`. From outside, these two
addresses show the chatbot's page. With Streamlit the whole API stays inside.

The addresses used to begin with `/api/v1`. After the update, pages that are still open have to be refreshed once. A web
server in front that has a rule for `/api/` needs one for `/chatbot_api/`; one that passes on everything under the
app's path needs no change.

## Local run

```powershell
# Terminal 1 — Postgres (Docker)
docker compose -f docker-compose.base.yml up -d postgres

# Terminal 2 — API (session.migrate creates or updates the tables)
$env:PYTHONPATH = "$PWD\packages;$PWD\apps\backend\src"
$env:DATABASE_URL = "..."   # the value in .env
$env:AUTH_SECRET = "..."    # the value in .env
.\.venv\Scripts\python.exe -m session.migrate
.\.venv\Scripts\python.exe -m api.server

# Terminal 3 — UI
cd apps\frontend\src
..\..\..\.venv\Scripts\streamlit.exe run app.py
```
