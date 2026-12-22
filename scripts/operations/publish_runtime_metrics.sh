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
# A successful but truncated response must not refresh the evidence timer.
# Reject unexpected stdout such as application logs or private JSON output.
awk -v site="$deployment" '
  /^# TYPE threatlens_[a-z_]+ gauge$/ { next }
  {
    if (NF != 2 || $2 !~ /^[0-9]+$/) exit 1
    if (split($1, parts, /[{]/) != 2 || index(parts[2], "deployment=\"" site "\"") != 1) exit 1
    name = parts[1]
    if (!sub(/^threatlens_/, "", name)) exit 1
    sub(/^deployment="[^"]+"/, "", parts[2])
    if (name == "credentials" && parts[2] ~ /^,kind="[a-z_]+",state="[a-z_]+"}$/) creds++
    else if (name == "work_pending" && parts[2] ~ /^,kind="[a-z_]+"}$/) pending++
    else if (name == "work_oldest_seconds" && parts[2] ~ /^,kind="[a-z_]+"}$/) age++
    else if (name == "redis_queue_depth" && parts[2] ~ /^,queue="[a-z0-9_-]+"}$/) broker++
    else if (name == "runtime_observed_seconds" && parts[2] == "}") observed++
    else exit 1
  }
  END { if (!creds || !pending || !age || !broker || observed != 1) exit 1 }
' "$temporary"
chmod 0640 "$temporary"
mv -T -- "$temporary" "$directory/threatlens-runtime-$deployment.prom"
