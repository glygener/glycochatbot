#!/usr/bin/env bash
# Update a running server: get the code, back up the database, update its schema, restart.
#
#   scripts/update_server.sh             pull, build, back up and update if needed, restart
#   scripts/update_server.sh --no-pull   use the code that is already here
#   scripts/update_server.sh --check     only say whether the database needs an update
#                                        (uses the image that is already built)
#
#   scripts/update_server.sh --react     use the React interface
#   scripts/update_server.sh --streamlit use the Streamlit interface
#
# Without --react or --streamlit, updates the interface that is running now (none: Streamlit).
# Both use the same port, so naming one stops the other. The chat widget is part of React:
# --react with CHAT_ACCESS_MODE=widget in .env.
#
# The app is stopped only while the schema is updated. If the update fails, the database is
# unchanged and the previous version is started again. Chats and .env are never deleted.
# Backups are kept in backups/ (they contain users' chats: keep them private).
set -Eeuo pipefail  # -E: the restart-on-failure handler also covers functions
cd "$(dirname "$0")/.."

PULL=1
CHECK=0
UI=""
for arg in "$@"; do
  case "$arg" in
    --no-pull) PULL=0 ;;
    --check) CHECK=1 ;;
    --streamlit|--react)
      [ -z "$UI" ] || [ "$UI" = "${arg#--}" ] || { echo "Choose --streamlit or --react, not both." >&2; exit 2; }
      UI="${arg#--}" ;;
    -h|--help) sed -n '2,18p' "$0"; exit 0 ;;
    *) echo "Unknown option: $arg (see --help)" >&2; exit 2 ;;
  esac
done

[ -f .env ] || { echo "No .env file here; run scripts/setup_env.sh first." >&2; exit 1; }
for name in POSTGRES_USER POSTGRES_PASSWORD AUTH_SECRET INTERFACE_TOKEN; do
  grep -q "^$name=." .env || { echo "$name is not set in .env; run scripts/setup_env.sh first." >&2; exit 1; }
done

. scripts/move_to_new_names.sh

# The interface to use: the one named above, otherwise the running one.
container() {  # id of a service's running container, if any
  local project
  for project in "$NEW" "$OLD"; do
    docker ps -q --filter "label=com.docker.compose.project=$project" --filter name=glycochatbot- \
      --filter "label=com.docker.compose.service=$1"
  done
}
if [ -z "$UI" ]; then
  UI="streamlit"
  if [ -n "$(container react)" ]; then
    if [ "$CHECK" = 0 ] && [ -n "$(container streamlit)" ]; then
      echo "Streamlit and React are both running; add --streamlit or --react to keep one." >&2
      exit 2
    fi
    UI="react"
  fi
fi
FILE="docker-compose.$UI.app.yml"
if [ "$UI" = react ]; then OTHER=$(container streamlit); else OTHER=$(container react); fi
export COMPOSE_IGNORE_ORPHANS=1  # no warnings about the other interface and ingestion
SERVICES="backend $UI"
BUILD="migrate backend $UI"

# $SERVICES, $BUILD and $running are lists, so they are used without quotes below.
compose() { docker compose -f "$FILE" "$@"; }
echo "Services: $SERVICES"

if [ "$CHECK" = 0 ]; then
  if [ "$PULL" = 1 ]; then
    echo "== Get the latest code"
    git pull --ff-only
  fi
  echo "== Build the images (the app keeps running)"
  compose build $BUILD
fi

case "$(move_needed)" in
  no) ;;
  yes)
    [ "$CHECK" = 0 ] || { echo "An update will copy the data to the new Docker names (see README)."; exit 0; }
    echo "== Stop the app and copy its data to the new Docker names"
    trap '[ "$MOVED" = 0 ] || move_undo' EXIT  # whatever fails from here on
    move_data
    OTHER="" ;;
  *)
    echo "The app was already started with the new Docker names and has data there: $(move_needed)." >&2
    echo "Nothing was changed. See README, Names in Docker." >&2
    exit 1 ;;
esac

echo "== Check the database schema"
compose up -d --wait postgres
status=0
new_login=0
scripts/set_db_login.sh --check || new_login=1
if [ "$new_login" = 1 ]; then
  # The schema can only be checked with a login that works, so this is an update in any case.
  [ "$CHECK" = 0 ] || { echo "An update will set it."; exit 0; }
  status=3
fi
[ "$new_login" = 1 ] || compose run --rm --no-deps -T migrate python -m session.migrate --check </dev/null || status=$?
case "$status" in
  0) echo "No schema update needed." ;;
  3) echo "Database update needed." ;;
  *) echo "Could not check the database; nothing was changed." >&2; exit "$status" ;;
esac
[ "$CHECK" = 1 ] && exit 0

if [ "$status" = 3 ]; then
  echo "== Stop the app so nobody writes during the update"
  running="$(compose ps -q $SERVICES) $OTHER"
  compose stop $SERVICES
  [ -z "$OTHER" ] || docker stop "$OTHER" >/dev/null
  restart_old() {
    [ "$MOVED" = 0 ] || return 0  # move_undo does it
    if [ "$login_changed" = 1 ]; then
      echo "The update failed. The chats are safe, also in $backup. The app stays stopped, because the" >&2
      echo "previous version does not know the new database login. Run this script again." >&2
      return
    fi
    echo "The update failed. The database is as it was; starting the previous version again." >&2
    # Containers that were only stopped still hold the previous version.
    [ -z "${running// /}" ] || docker start $running >/dev/null
  }
  login_changed=0
  trap restart_old ERR

  echo "== Back up the database"
  umask 077
  mkdir -p backups
  backup="backups/glycochat-$(date +%Y%m%d-%H%M%S).dump"
  # The database may still have the user name of earlier versions.
  compose exec -T postgres sh -c '
    psql -X -q -U "$POSTGRES_USER" -d glycochat -c "SELECT 1" >/dev/null 2>&1 || POSTGRES_USER=glyco
    exec pg_dump -U "$POSTGRES_USER" -d glycochat -Fc' </dev/null > "$backup"
  compose exec -T postgres pg_restore --list < "$backup" >/dev/null  # readable backup?
  echo "Saved $backup ($(du -h "$backup" | cut -f1))"

  if [ "$new_login" = 1 ]; then
    echo "== Set the database login"
    login_changed=1
    scripts/set_db_login.sh
  fi
  echo "== Update the schema"
  compose run --rm --no-deps -T migrate </dev/null
  trap - ERR
fi

echo "== Start the app"
[ -z "$OTHER" ] || docker stop "$OTHER" >/dev/null  # frees the port
compose up -d --wait $SERVICES
[ "$MOVED" = 0 ] || move_finish
echo "Done. Now running: $(git log --oneline -1 2>/dev/null || echo 'unknown version')"
