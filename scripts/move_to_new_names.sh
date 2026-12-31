# Used by update_server.sh, once per server: the Docker project was called "glygen" and is now
# "glygen-chatbot", with volumes glygen_chatbot_... Docker cannot rename volumes, so the users, chats,
# index and models are copied to new ones. The old volumes are only read, and deleted at the very end,
# when the new version runs and a backup is saved. Can be removed once every server has been updated.
OLD=glygen
NEW=glygen-chatbot
NEW_VOLUMES=glygen_chatbot
MOVED=0  # 1 from the moment the app is stopped until move_finish
MOVE_RUNNING=""

old_containers() { docker ps -q "$@" --filter "label=com.docker.compose.project=$OLD" --filter 'name=^/?(old-)?glycochatbot-'; }
new_containers() { docker ps -aq --filter "label=com.docker.compose.project=$NEW"; }
volume_exists() { docker volume inspect "$1" >/dev/null 2>&1; }
is_copy() { [ -n "$(docker volume ls -q --filter "label=copied_from" --filter "name=^$1\$")" ]; }
# Root in a container without network that sees the volumes at /old and /new.
with_volumes() { docker run --rm --network none --user 0 --entrypoint sh "$@"; }

# Prints "no", "yes", or the name of a new volume that already has other data.
move_needed() {
  local part volume
  for part in postgres_data chroma_data hf_cache; do  # these three: it is this app, not another one
    volume_exists "${OLD}_$part" || { echo no; return; }
  done
  volume="${NEW_VOLUMES}_postgres_data"
  if volume_exists "$volume" && is_copy "$volume" \
    && with_volumes -v "$volume:/new" postgres:16-alpine -c '[ ! -e /new/copy_unfinished ]'; then
    echo no; return
  fi
  for part in postgres_data chroma_data chat_data hf_cache; do
    volume="${NEW_VOLUMES}_$part"
    if volume_exists "$volume" && ! is_copy "$volume" \
      && with_volumes -v "$volume:/new" postgres:16-alpine -c '[ -n "$(ls -A /new)" ]'; then
      echo "$volume"; return
    fi
  done
  echo yes
}

remove_copies() {
  local part list
  list=$(new_containers)
  [ -z "$list" ] || docker rm -f $list >/dev/null
  for part in postgres_data chroma_data chat_data hf_cache; do
    ! volume_exists "${NEW_VOLUMES}_$part" || docker volume rm "${NEW_VOLUMES}_$part" >/dev/null
  done
}

move_data() {
  local part container name list
  MOVE_RUNNING=$(old_containers)
  MOVED=1
  [ -z "$MOVE_RUNNING" ] || docker stop -t 60 $MOVE_RUNNING >/dev/null
  remove_copies  # empty ones, or those of a move that was interrupted
  for part in hf_cache chat_data chroma_data postgres_data; do
    volume_exists "${OLD}_$part" || continue
    if [ -n "$(docker ps -q --filter "volume=${OLD}_$part")" ]; then
      echo "Another container still uses ${OLD}_$part." >&2
      return 1
    fi
    echo "Copying ${OLD}_$part to ${NEW_VOLUMES}_$part"
    docker volume create --label "copied_from=${OLD}_$part" \
      --label "com.docker.compose.project=$NEW" --label "com.docker.compose.volume=$part" "${NEW_VOLUMES}_$part" >/dev/null
    with_volumes -v "${OLD}_$part:/old:ro" -v "${NEW_VOLUMES}_$part:/new" postgres:16-alpine -c '
      set -e
      cp -a /old/. /new/
      list() { cd "$1"; find . -type f -exec stat -c "%n %s %u:%g %a" {} + | sort; }
      list /old > /tmp/old; list /new > /tmp/new
      cmp /tmp/old /tmp/new'
  done
  with_volumes -v "${NEW_VOLUMES}_postgres_data:/new" postgres:16-alpine -c 'touch /new/copy_unfinished'
  list=$(old_containers -a)
  for container in $list; do  # the new containers need their names
    name=$(docker inspect -f '{{.Name}}' "$container"); name=${name#/}
    case "$name" in old-*) ;; *) docker rename "$name" "old-$name" ;; esac
  done
}

# The previous version again, with its own volumes.
move_undo() {
  local container name list
  echo "Going back to the previous version; its data was not changed." >&2
  MOVED=0
  remove_copies
  list=$(old_containers -a)
  for container in $list; do
    name=$(docker inspect -f '{{.Name}}' "$container"); name=${name#/}
    case "$name" in old-*) docker rename "$name" "${name#old-}" ;; esac
  done
  [ -z "$MOVE_RUNNING" ] || docker start $MOVE_RUNNING >/dev/null
}

# The new version runs: save a backup, then delete the old containers and volumes.
move_finish() {
  local list part backup
  with_volumes -v "${NEW_VOLUMES}_postgres_data:/new" postgres:16-alpine -c 'rm /new/copy_unfinished'
  MOVED=0
  list=$(old_containers -a)
  [ -z "$list" ] || docker rm $list >/dev/null
  docker network rm "${OLD}_default" >/dev/null 2>&1 || true
  backup="backups/glycochat-$(date +%Y%m%d-%H%M%S)-moved.dump"
  if ! (umask 077; mkdir -p backups; compose exec -T postgres sh -c \
      'pg_dump -U "$POSTGRES_USER" -d glycochat -Fc' </dev/null > "$backup") \
    || ! compose exec -T postgres pg_restore --list < "$backup" >/dev/null; then
    echo "The app runs with the new volumes, but no backup could be saved: the old volumes ${OLD}_... are kept." >&2
    return
  fi
  echo "Saved $backup"
  for part in postgres_data chroma_data chat_data hf_cache; do
    ! volume_exists "${OLD}_$part" || docker volume rm "${OLD}_$part" >/dev/null \
      || echo "${OLD}_$part is still used by another container and was kept." >&2
  done
  echo "The data is now in the volumes ${NEW_VOLUMES}_...; the old ones are deleted."
}
