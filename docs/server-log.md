# Server log

What the backend does, and what goes wrong, is written as text to two places:

| Where | Kept |
|---|---|
| Text files in the folder `LOG_DIR`, one per day: `backend-2026-01-31.log` | For good, or `LOG_DAYS` days; also when containers are replaced |
| Docker: `docker compose -f docker-compose.base.yml logs -f backend` | Until the container is replaced, for example by an update |

Only the backend writes to the files. Streamlit, the React web server, Postgres and ChromaDB have
their log in Docker only.

## Settings

In `.env`; restart the backend after a change.

| Setting | Default | |
|---|---|---|
| `LOG_DIR` | `./log` | The folder. `./` starts from the project folder; use a full path, such as `/var/log/glycochatbot`, for a place outside of it. It is created if it does not exist |
| `LOG_DAYS` | `infinite` | `infinite` (also `0`) never deletes a file; or how many days to keep one, such as `30` |

- **How the days are counted:** back from today, for each file by the date in its name, not from the
  first log file. With `LOG_DAYS=30`, a file is deleted when its day is more than 30 days ago, so there
  are always about the last 30 days.
- Old files are deleted when the backend starts and with the first line of a new day. Only files named
  `backend-<date>.log` are deleted; anything else in the folder stays.
- With `infinite`, the default, check the size of the folder from time to time.
- Git ignores `log/` in the project folder. If you choose another folder inside the project, add it to
  `.gitignore`. A folder outside the project needs nothing.
- If the folder cannot be written, the chatbot runs all the same, and its log is in Docker only.
- Without Docker, there are files only if `LOG_DIR` is set in the environment of the backend.

## What is in it

```
2026-01-31 16:23:03,164 INFO rag.pipeline: answered after 19.6s (search 2.1s, planning 3.0s, ...)
```

Time (UTC in Docker), level, part of the program, and text; an error is followed by its details over
several lines. To see only problems:

```bash
grep -E " (WARNING|ERROR) " log/backend-*.log
```

The log contains users' questions, so keep the folder private. Text files are used rather than a
database because the log is needed most when the database has a problem. Chats, token counts, times per
step and failed answers can be looked up in the database: see
[auth-sessions.md](auth-sessions.md#tables).
