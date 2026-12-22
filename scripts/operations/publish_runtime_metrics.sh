#!/usr/bin/env bash
# Run from the deployment directory as a trusted Docker operator.
set -euo pipefail
umask 077
project="${1:?Compose project required}"
deployment="${2:?Deployment label required}"
directory="${3:?Textfile collector directory required}"
[[ "$project" =~ ^[a-z0-9][a-z0-9_-]*$ && "$deployment" =~ ^[a-zA-Z0-9._-]{1,64}$ ]]
temporary=$(mktemp -- "$directory/.threatlens-runtime.XXXXXX")
trap 'rm -f -- "$temporary"' EXIT
docker compose -p "$project" exec -T api python -m scripts.operational_metrics \
  --deployment "$deployment" >"$temporary"
grep -q '^threatlens_runtime_observed_seconds{' "$temporary"
chmod 0640 "$temporary"
mv -T -- "$temporary" "$directory/threatlens-runtime-$deployment.prom"
