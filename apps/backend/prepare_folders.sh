#!/bin/sh
# Gives the backend's user (APP_UID) the folders it writes to. Runs as root, once, before the
# backend starts (service "folders" in docker-compose.base.yml); the backend itself is not root.
set -eu
owner="$APP_UID:$APP_GID"
for folder in /app/data /app/cache; do
  find "$folder" ! -user "$APP_UID" -exec chown -h "$owner" {} +
done
# LOG_DIR is a folder of the server. It is only taken over if it holds nothing but these logs,
# so a wrong setting such as LOG_DIR=/var/log does no harm.
if [ -z "$(find /app/logs -mindepth 1 -maxdepth 1 ! -name 'backend-????-??-??.log' | head -n 1)" ]; then
  chown "$owner" /app/logs
else
  echo "LOG_DIR has other files in it: its owner stays as it is."
fi
find /app/logs -maxdepth 1 -type f -name 'backend-????-??-??.log' ! -user "$APP_UID" -exec chown "$owner" {} +
