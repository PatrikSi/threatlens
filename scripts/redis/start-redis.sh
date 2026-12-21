#!/bin/sh
# Embedded in paste-only Compose; re-enter the official Redis entrypoint below.
# Expand the secret into a private tmpfs config, then preserve the upstream
# entrypoint's normal redis-server privilege-drop and signal behavior.
set -eu
test "$#" -eq 0
if test -z "${REDIS_PASSWORD:-}"; then
  echo 'Redis password must be configured.' >&2
  exit 1
fi
umask 077
config=$(mktemp /tmp/threatlens-redis.XXXXXX)
{
  printf 'appendonly yes\nrequirepass "'
  # Redis quoted config strings decode \xHH bytes. Encode every byte so spaces,
  # quotes, backslashes, newlines and UTF-8 retain their original AUTH semantics.
  printf '%s' "$REDIS_PASSWORD" | od -An -v -tx1 | awk '{for(i=1;i<=NF;i++)printf "\\x%s",$i}'
  printf '"\n'
} > "$config"
if test "$(id -u)" -eq 0; then
  chown redis:redis "$config"
fi
chmod 0600 "$config"
exec /usr/local/bin/docker-entrypoint.sh redis-server "$config"
