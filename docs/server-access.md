# Access to the server: ports, logins, users

## What can be reached from where

| Port | What | From |
|---|---|---|
| 9980 | The chatbot (Streamlit or React) | Everywhere the server can be reached, for example the VPN |
| 5433 | Postgres | Only the server itself |
| 8000 | The backend's API (React passes on what the page needs, on port 9980) | Only the server itself |
| 8001 | ChromaDB | Only the server itself |

The last three are published as `127.0.0.1:...` in the compose files. From another computer they are
reached through SSH, so only people with an account on the server get to them.

## pgAdmin from another computer

You need the VPN (if the server is only in the VPN), your SSH login for the server, and the database
login: `POSTGRES_USER` and `POSTGRES_PASSWORD` in `.env` on the server.

pgAdmin opens the SSH connection itself. *Register > Server*, or *Properties* of a server you have:

| Tab | Field | Value |
|---|---|---|
| General | Name | Any, for example `GlyGen Chatbot` |
| Connection | Host name/address | `127.0.0.1` (as seen from the server, not the server's name) |
| Connection | Port | `5433` |
| Connection | Maintenance database | `glycochat` |
| Connection | Username, Password | `POSTGRES_USER`, `POSTGRES_PASSWORD` |
| SSH Tunnel | Use SSH tunneling | On |
| SSH Tunnel | Tunnel host | The server's name or address |
| SSH Tunnel | Tunnel port | `22` |
| SSH Tunnel | Username | Your user name on the server |
| SSH Tunnel | Authentication | Password, or Identity file with your private SSH key |

If it does not connect that way, open the tunnel in a terminal and leave that window open:

```bash
ssh -N -L 15433:127.0.0.1:5433 YOUR_NAME@SERVER
```

Then connect pgAdmin without its SSH tunnel to host `127.0.0.1`, port `15433`. Other tools (`psql`,
DBeaver) work in the same way, and so do the other ports, for example
`ssh -N -L 8000:127.0.0.1:8000 YOUR_NAME@SERVER` for the API's pages at http://localhost:8000/docs.

The server's SSH service has to allow forwarding (`AllowTcpForwarding`, on by default).

## Logins and secrets

They are in `.env` on the server only. Git ignores that file, and the compose files have no default for
them: without a value the chatbot does not start.

```bash
scripts/setup_env.sh
```

makes random values for `POSTGRES_USER`, `POSTGRES_PASSWORD`, `AUTH_SECRET` and
[`INTERFACE_TOKEN`](auth-sessions.md#page-token-interface_token) (it replaces the ones of
earlier versions, which were public), adds new settings, and lets only you read the file (`chmod 600`).
It shows no values and changes none that you have set. Keep a copy of `.env` in a safe place.

### A server from before this change

```bash
git pull
scripts/setup_env.sh
scripts/update_server.sh --no-pull
```

`update_server.sh` stops the app, saves a backup, gives the database the new login, and starts the app.
Users and chats stay. Everyone's page signs in again by itself, because `AUTH_SECRET` is new.

### Changing them later

- `AUTH_SECRET`: write a new value in `.env`, for example from `openssl rand -hex 32`, and start the
  backend again.
- `POSTGRES_PASSWORD`: use letters and digits only, because it becomes part of an address. Then run
  `scripts/update_server.sh --no-pull`. Postgres reads these settings only for a new database, so
  changing `.env` alone is not enough. Change `DATABASE_URL` in `.env` too if you use it.
- `POSTGRES_USER`: the same, but stop the backend and run `scripts/set_db_login.sh OLD_NAME` before.

## Users inside the containers

| Container | User | Can write to |
|---|---|---|
| Backend | `APP_UID` of `.env` | Its volumes (`chat_data`, `hf_cache`) and `LOG_DIR` |
| Ingestion | `APP_UID` of `.env` | `hf_cache` |
| Streamlit | `app` | Nothing on the server |
| React | `nginx` | Nothing on the server |
| Postgres | `postgres` | Its volume |
| ChromaDB | root | Its volume |

- The first four have no system rights (`cap_drop: ALL`).
- `setup_env.sh` sets `APP_UID` and `APP_GID`, once. This user then owns the log files:

| `scripts/setup_env.sh` is run | The app runs as |
|---|---|
| As root, or with `sudo` | An account of its own, which the script creates: no password, no login, no home folder |
| As another user | That user, because only root can create accounts |

- The name of the account is `glycochatbot_` and a random ending. It is only in `.env`, as `APP_USER`.
  To use an account that exists, write its name there and run the script as root.
- To change from your own user to an account later: remove the value of `APP_UID` in `.env`, run
  `sudo scripts/setup_env.sh`, then `scripts/update_server.sh --no-pull`. The files are handed over.
- After moving to another server with the same `.env`, run the script there as root: it creates the
  account again and corrects the numbers.
- Before the backend starts, the short-lived container `glycochatbot-folders` gives this user the volumes
  and the log folder, also those that an earlier version made as root. Nothing needs to be done by hand.
- It leaves a `LOG_DIR` that holds other files as it is. Use a folder of its own, or allow it yourself:

```bash
sudo mkdir -p /var/log/glycochatbot
sudo chown "$(id -u):$(id -g)" /var/log/glycochatbot
```

- The ingestion reads the PDFs as this user, so they must be readable for it. Run as root, the script
  sees to that; run it again if you add PDFs that only root can read.

Whoever may run Docker commands on the server can read everything, `.env` included: add only people you
trust to the `docker` group.
