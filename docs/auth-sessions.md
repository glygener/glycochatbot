# Auth and per-user chat sessions

Username-only login, or no sign-in at all (see Access modes), with Postgres-backed sessions.

## Flow

1. **Login** (`/`) — username only (no password). Register is **not** shown here.  
2. **Register** (`/register`) — open manually; first name, last name, email, unique username. Creates user with `is_enabled=true`.  
3. Login fails if `is_enabled=false` (Contact Administrator message).  
4. Browser **localStorage** keeps the username (never the token) until **Log out**; reopening the app signs in again with it.  
5. Chat UI shows **Hello, {first_name}!**  
6. Sidebar lists **only that user’s** sessions  
7. **New chat** / **Delete** per session  
8. Session memory (“My name is XYZ”) stays on that session only  

Same username on another browser loads the same sessions (owned by `user_id` in Postgres). `browser_uuids` tracks browser ids from localStorage.

## Access modes (`CHAT_ACCESS_MODE`)

Set in `.env` for the backend; the UI asks the backend (`GET /api/v1/auth/mode`) which mode is on.

| Value | Sign-in | Past chats | Log out / New chat | Chats belong to |
|---|---|---|---|---|
| `login` (or `0`, default) | Username | Yes, in any browser | Both shown | The username |
| `browser_history` (or `1`) | None | Yes, in this browser after a refresh | New chat only | This browser's id |
| `single_chat` (or `2`) | None | No; a refresh starts an empty chat | Neither | This browser's id |

The browser id is the random `glyco_browser_id` kept in localStorage. In the two browser modes the
backend keeps one account per browser id (`users.account_type = 'browser'`, username
`browser_<id>`), so chats are still stored and linked to the browser; `single_chat` only hides them.
`/login` and `/register` are refused in the browser modes, and `/api/v1/auth/browser` is refused in
`login` mode.

## Turning access off

New usernames are enabled when they register (`is_enabled = TRUE`). An administrator can turn
access off in Postgres; it takes effect on the user's next request, not only at the next login:

```sql
-- a username
UPDATE users SET is_enabled = FALSE WHERE username = 'alice';
-- a browser (the id is shown to the user on the blocked screen)
UPDATE browser_uuids SET is_active = FALSE WHERE browser_id = '3f2b8c1e-9d4a-4e6b-8a1f-2c3d4e5f6a7b';
```

Blocked requests return 403 with `detail = {"code": ..., "message": ...}` and the UI shows the
message instead of the chat:

| Code | Shown when | UI |
|---|---|---|
| `user_disabled` | Username has `is_enabled = FALSE` | "Your username is not enabled"; offers to sign in with a different username. The stored username is kept, so a refresh signs in once it is enabled again. |
| `browser_blocked` | Browser id has `is_active = FALSE` (any mode) | "This browser is blocked", with the browser id to quote to the administrator |
| `user_not_found` | Unknown username | Error under the login form |

## Docker Postgres

`docker-compose.app.yml` runs `postgres:16-alpine`.

- Inside Compose: `DATABASE_URL=postgresql://glyco:glyco@postgres:5432/glycochat`  
- From the host (local backend): `DATABASE_URL=postgresql://glyco:glyco@127.0.0.1:5433/glycochat`  
  (host port **5433** avoids clashing with a local Postgres on 5432)

```powershell
$env:Path = "$env:LOCALAPPDATA\Programs\DockerDesktop\resources\bin;$env:Path"
docker compose -f docker-compose.app.yml up -d postgres
```

## API

| Method | Path | Auth |
|--------|------|------|
| POST | `/api/v1/auth/register` | no |
| POST | `/api/v1/auth/login` | no (login mode) |
| POST | `/api/v1/auth/browser` | no (browser modes) |
| GET | `/api/v1/auth/mode` | no |
| GET | `/api/v1/auth/me` | Bearer JWT |
| POST/GET/DELETE | `/api/v1/sessions` | Bearer JWT |
| POST | `/api/v1/chat` | Bearer JWT |

## Local run

```powershell
# Terminal 1 — Postgres (Docker)
docker compose -f docker-compose.app.yml up -d postgres

# Terminal 2 — API
$env:PYTHONPATH = "$PWD\packages;$PWD\apps\backend\src"
$env:DATABASE_URL = "postgresql://glyco:glyco@127.0.0.1:5433/glycochat"
.\.venv\Scripts\python.exe -m api.server

# Terminal 3 — UI
cd apps\frontend\src
..\..\..\.venv\Scripts\streamlit.exe run app.py
```
