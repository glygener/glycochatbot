#!/usr/bin/env bash
# Update a running server: get the code, back up the database, update its schema, restart.
#
#   scripts/update_server.sh             pull, build, back up and update if needed, restart
#   scripts/update_server.sh --no-pull   use the code that is already here
#   scripts/update_server.sh --check     only say whether the database needs an update
#                                        (uses the image that is already built)
#
# The app is stopped only while the schema is updated. If the update fails, the database is
# unchanged and the previous version is started again. Chats and .env are never deleted.
# Backups are kept in backups/ (they contain users' chats: keep them private).
set -Eeuo pipefail  # -E: the restart-on-failure handler also covers functions
cd "$(dirname "$0")/.."

PULL=1
CHECK=0
for arg in "$@"; do
  case "$arg" in
    --no-pull) PULL=0 ;;
    --check) CHECK=1 ;;
    -h|--help) sed -n '2,11p' "$0"; exit 0 ;;
    *) echo "Unknown option: $arg (see --help)" >&2; exit 2 ;;
  esac
done

compose() { docker compose -f docker-compose.app.yml "$@"; }

[ -f .env ] || { echo "No .env file here; copy .env.example to .env first." >&2; exit 1; }

if [ "$CHECK" = 0 ]; then
  if [ "$PULL" = 1 ]; then
    echo "== Get the latest code"
    git pull --ff-only
  fi
  echo "== Build the images (the app keeps running)"
  compose build
fi

echo "== Check the database schema"
compose up -d --wait postgres
status=0
compose run --rm --no-deps -T migrate python -m session.migrate --check </dev/null || status=$?
case "$status" in
  0) echo "No schema update needed." ;;
  3) echo "Schema update needed." ;;
  *) echo "Could not check the database; nothing was changed." >&2; exit "$status" ;;
esac
[ "$CHECK" = 1 ] && exit 0

if [ "$status" = 3 ]; then
  echo "== Stop the app so nobody writes during the update"
  running=$(compose ps -q backend streamlit)
  compose stop streamlit backend
  restart_old() {
    echo "The update failed. The database is as it was; starting the previous version again." >&2
    # Containers that were only stopped still hold the previous version.
    [ -z "$running" ] || docker start $running >/dev/null
  }
  trap restart_old ERR

  echo "== Back up the database"
  umask 077
  mkdir -p backups
  backup="backups/glycochat-$(date +%Y%m%d-%H%M%S).dump"
  compose exec -T postgres pg_dump -U glyco -d glycochat -Fc </dev/null > "$backup"
  compose exec -T postgres pg_restore --list < "$backup" >/dev/null  # readable backup?
  echo "Saved $backup ($(du -h "$backup" | cut -f1))"

  echo "== Update the schema"
  compose run --rm --no-deps -T migrate </dev/null
  trap - ERR
fi

echo "== Start the app"
compose up -d --wait
echo "Done. Now running: $(git log --oneline -1 2>/dev/null || echo 'unknown version')"
