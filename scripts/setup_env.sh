#!/usr/bin/env bash
# Prepare .env: secrets, and settings that are new since it was made.
#
#   scripts/setup_env.sh
#
# - creates .env from .env.example if there is none (add your API keys to it afterwards)
# - makes random values for POSTGRES_USER, POSTGRES_PASSWORD, AUTH_SECRET and INTERFACE_TOKEN, if
#   they are missing or still the example values of earlier versions, which are public on GitHub
# - sets APP_UID and APP_GID, the user that the backend and ingestion run as:
#     run as root or with sudo: an account of its own on the server, which is created if needed.
#       Nobody can log in with it. Its name, APP_USER, has a random ending and is only in .env
#     run as another user: that user
# - adds settings of .env.example that .env does not have yet
# - makes .env readable for you only
#
# Values you have set are never changed, and no value is shown. Safe to run again. For a
# database that exists already, run scripts/update_server.sh or scripts/set_db_login.sh next.
set -euo pipefail
cd "$(dirname "$0")/.."
umask 077

[ -f .env ] || { cp .env.example .env; echo "Created .env. Add your API keys to it."; }
private() {  # with sudo, .env still belongs to the user who typed it
  chmod 600 .env
  if [ -n "${SUDO_UID:-}" ]; then chown "$SUDO_UID:${SUDO_GID:-$SUDO_UID}" .env; fi
}
trap private EXIT
# Lines added below start on a line of their own.
[ -z "$(tail -c 1 .env)" ] || echo >> .env

random() { od -An -v -tx1 -N"$1" /dev/urandom | tr -d ' \n'; }
get() { sed -n "s/^$1=//p" .env | tail -n 1 | tr -d '\r'; }
put() {  # name value: replaces the line, or adds one
  local new
  new=$(mktemp .env.XXXXXX)
  NAME="$1" VALUE="$2" awk '
    index($0, ENVIRON["NAME"] "=") == 1 { if (!done) print ENVIRON["NAME"] "=" ENVIRON["VALUE"]; done = 1; next }
    { print }
    END { if (!done) print ENVIRON["NAME"] "=" ENVIRON["VALUE"] }' .env > "$new"
  mv "$new" .env
  echo "Set $1"
}

[ -n "$(get POSTGRES_USER)" ] || put POSTGRES_USER "chat_$(random 4)"
[ -n "$(get POSTGRES_PASSWORD)" ] || put POSTGRES_PASSWORD "$(random 24)"
case "$(get AUTH_SECRET)" in
  ""|glycochat-dev-secret-change-me-32b) put AUTH_SECRET "$(random 32)" ;;
esac
[ -n "$(get INTERFACE_TOKEN)" ] || put INTERFACE_TOKEN "$(random 24)"
# For the backend and tools outside of Docker; the containers get their own address.
case "$(get DATABASE_URL)" in
  ""|*://glyco:glyco@*)
    put DATABASE_URL "postgresql://$(get POSTGRES_USER):$(get POSTGRES_PASSWORD)@127.0.0.1:5433/glycochat" ;;
esac

while IFS= read -r line; do
  name=${line%%=*}
  grep -q "^$name=" .env || put "$name" "${line#*=}"
done < <(grep -E '^[A-Z_]+=.' .env.example | tr -d '\r')

user=$(get APP_USER)
if [ "$(id -u)" != 0 ]; then
  if [ -z "$(get APP_UID)" ]; then
    put APP_UID "$(id -u)"
    put APP_GID "$(id -g)"
    echo "The app will run as you. For an account of its own, empty APP_UID in .env and run this with sudo."
  fi
elif [ -n "$user" ] || [ -z "$(get APP_UID)" ]; then
  # Also when .env was copied from another server, where the account had another number.
  user=${user:-glycochatbot_$(random 4)}
  if ! id "$user" >/dev/null 2>&1; then
    command -v useradd >/dev/null || {
      echo "Cannot create an account here (no useradd). Set APP_UID and APP_GID in .env yourself." >&2
      exit 1
    }
    useradd --system --user-group --no-create-home --home-dir /nonexistent --shell /usr/sbin/nologin "$user"
    echo "Created the account named in APP_USER; nobody can log in with it."
  fi
  uid=$(id -u "$user") gid=$(id -g "$user")
  [ "$uid" != 0 ] || { echo "APP_USER must not be root." >&2; exit 1; }
  [ "$(get APP_USER)" = "$user" ] || put APP_USER "$user"
  [ "$(get APP_UID)" = "$uid" ] || put APP_UID "$uid"
  [ "$(get APP_GID)" = "$gid" ] || put APP_GID "$gid"
  # It reads the books. The folders it writes to are handed over when the app starts.
  corpus=$(get CORPUS_PATH)
  corpus=./${corpus:-corpus}
  if [ -e "$corpus" ]; then
    find "$corpus" \( -type d -o -iname '*.pdf' -o -name '*.json' \) ! -perm -o=r \
      -exec chgrp "$gid" {} + -exec chmod g+rX {} +
  fi
fi

echo ".env is ready."
