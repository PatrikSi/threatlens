# Credential review and application metrics

After migration 0132, run these read-only commands from the Compose directory
as a trusted deployment operator. Use the same Compose project and overrides
as the running installation.

```bash
docker compose exec -T api python -m scripts.operational_metrics --deployment site-a
docker compose exec -T api python -m scripts.operational_metrics --deployment site-a --attention
```

The first command produces Prometheus text for the node exporter textfile
collector. It reports credential counts, waiting work by type, oldest age and
queue lengths including all four Redis priority levels. Prefetched tasks are
absent from Redis lists. A failed database or Redis observation fails the
command. The second command produces private JSON with IDs and timestamps for
review. Follow `next_offset` with `--offset N` while it is non-null. Pages are
live and can change. Keep ID-bearing results off shared dashboards.

Review expired, expiring (14 days), unknown-age and rotation-due (90 days)
records. Adjust thresholds with `--warning-days` and `--rotation-days`.
Unrevoked personal and delegated API tokens, service credentials, receivers and
publication consumers use their expiry. Webhook profiles, integration secrets,
research credentials, OIDC client secrets and AI provider keys are inventoried
even when their configuration is disabled. Pre-migration mutable credentials
have unknown age until changed. Webhook authentication and signing secrets have separate timestamps.
Adopting a destination preserves each timestamp including unknown ages.
Ordinary profile edits do not reset that clock.
A ciphertext replacement counts as a change and does not prove upstream rotation.
Independent credentials created by rotation have their own issuance time.
A disabled principal or expired token can still have a retained record.

Use the corresponding settings page to replace credentials, test the new
connection, then revoke the old grant. Check the upstream service separately.
This monitor does not issue, renew or revoke secrets. It cannot infer vendor
expiry for opaque credentials. Inventory deployment secrets, environment-only
API keys, session credentials and user authenticators separately.

## Scheduled collection

Under `scripts/operations/examples`, adapt the runtime metrics service and
timer to the project name, deployment label, directory and operator account.
The operator needs privileged Docker access and read permission for the
deployment configuration. Give the node exporter group read access to the
0640 output via a shared group on its private setgid directory. Validate the
wrapper once, install the two reviewed units and enable the timer. Existing
host and recovery monitoring stays independent. Replace the example deployment
in `runtime-alerts.yml`, review the local delay thresholds and load the rules in
Prometheus. Import `runtime-dashboard.json` in Grafana, select the Prometheus
data source and set Deployment. No application HTTP metrics endpoint is exposed.

Keep the wrapper and its sibling `validate_runtime_metrics.py` together. The
collector host needs Bash and Python 3.11 or newer. The validator expects each
of the 69 current series exactly once, their five type declarations and a
complete final timestamp. A timestamp over a minute ahead of the collector
clock fails validation. Update the collector with the producer if the schema
changes. The wrapper publishes with atomic rename. Failure preserves the
previous file so a stale timestamp alerts. Review the service journal, verify the project
name and check API, database and Redis health before retrying. To retire it,
stop and disable the timer and remove the associated collector file and rules.
A schema downgrade drops stored change times. Export reviewed records privately
before rollback if those dates are required.
