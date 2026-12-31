#!/usr/bin/env bash
# Give an existing database the login of .env (POSTGRES_USER and POSTGRES_PASSWORD). Postgres only
# reads these when it creates a new database. Chats are not touched.
#
#   scripts/set_db_login.sh            set the password
#   scripts/set_db_login.sh OLD_NAME   if you changed POSTGRES_USER too: its last value
#   scripts/set_db_login.sh --check    change nothing; exit code 3 if it is not set yet
#
# Stop the backend first and start it afterwards; scripts/update_server.sh does all of it.
set -euo pipefail
cd "$(dirname "$0")/.."
compose() { docker compose -f docker-compose.base.yml "$@"; }
compose up -d --wait postgres >/dev/null 2>&1 || compose up -d --wait postgres

# Runs in the container. A connection to its own network address needs the password; one through
# the local socket, which only someone inside the container can use, does not.
login_works() {
  compose exec -T postgres sh -c '
    PGPASSWORD=$POSTGRES_PASSWORD psql -X -q -h "$(hostname -i | cut -d" " -f1)" \
      -U "$POSTGRES_USER" -d glycochat -c "SELECT 1"' </dev/null >/dev/null 2>&1
}
if login_works; then echo "The database has the login of .env."; exit 0; fi
if [ "${1:-}" = --check ]; then echo "The database does not have the login of .env yet."; exit 3; fi

compose exec -T -e OLD="${1:-}" postgres sh -s <<'IN_CONTAINER'
set -eu
export PGOPTIONS="-c client_min_messages=warning -c log_statement=none -c log_min_error_statement=panic"
sql() { psql -X -q -v ON_ERROR_STOP=1 -d glycochat -U "$@"; }
if ! sql "$POSTGRES_USER" -c "SELECT 1" >/dev/null 2>&1; then
  if [ -z "$OLD" ]; then
    echo "The database has no user with the POSTGRES_USER of .env. Run scripts/set_db_login.sh OLD_NAME" >&2
    exit 1
  fi
  # A user cannot rename itself: a second one does it and is removed again. It has no
  # password, so nobody can use it from outside of the container.
  sql "$OLD" -c "DROP ROLE IF EXISTS rename_helper" -c "CREATE ROLE rename_helper SUPERUSER LOGIN"
  sql rename_helper <<'SQL'
\getenv old OLD
\getenv new POSTGRES_USER
ALTER ROLE :"old" RENAME TO :"new";
SQL
  sql "$POSTGRES_USER" -c "DROP ROLE rename_helper"
fi
sql "$POSTGRES_USER" <<'SQL'
\getenv user POSTGRES_USER
\getenv password POSTGRES_PASSWORD
ALTER ROLE :"user" PASSWORD :'password';
SQL
IN_CONTAINER
login_works || { echo "The login does not work." >&2; exit 1; }
echo "The database now has the login of .env."
