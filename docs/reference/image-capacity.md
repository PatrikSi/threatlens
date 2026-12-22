# Measure capacity with the release images

Use `scripts/operations/qualify_image_capacity.py` on an isolated Linux test host with local Docker, Compose, cgroup v2 memory counters, Git, OpenSSL and Python 3.11 or newer. Run each size separately on the same host with the same image IDs and settings. Keep the report for failed attempts as well as successful runs. The [development baseline](capacity-baseline.md) has different fixtures and timing boundaries.

## Before running

Check out the exact revision used to build the candidate. Load all three local images, named `threatlens-backend`, `threatlens-postgres` and `threatlens-web`, with the same tag. Their full OCI revision and version labels must match `git rev-parse HEAD` and `VERSION`. Load the official Redis image pinned in the repository as well. Choose one native architecture throughout. The runner never builds or pulls images.

Confirm the host has free disk and memory for a fresh database and the entire Compose stack, including five worker services. A 200,000 article run also creates 200,000 text bodies, classifications and derived indexes. Allow time for startup, migration, seed, worker settlement and verified removal in addition to the measurement interval. Use a new report path for each run.

```bash
export THREATLENS_DEV_IMAGE_TAG="hardening-$(git rev-parse --short HEAD)"
python3 scripts/operations/qualify_image_capacity.py \
  --items 100000 --seconds 60 --output /tmp/threatlens-images-100k.json
python3 scripts/operations/qualify_image_capacity.py \
  --items 200000 --seconds 60 --output /tmp/threatlens-images-200k.json
python3 scripts/operations/qualify_image_capacity.py \
  --items 200000 --seconds 60 --database-profile large --output /tmp/threatlens-images-200k-large.json
```

The default profile uses the Compose database limits of two CPUs and 2 GiB. The optional `large` profile doubles both limits inside the disposable stack. The runner checks the actual Docker CPU and memory limits before and after the exercise. Compare profiles at the same article count and offered rate. Changing both limits together cannot identify which resource caused a difference.

By default the measurement follows bulk import with ordinary automatic database maintenance. Add `--analyze` to refresh PostgreSQL planner statistics on the six seeded relations before preflight. This uses the migration role inside the isolated database container and records elapsed time separately. Use the same setting throughout a comparison. The explicit refresh models a maintained corpus and adds work before the first read.

Use `--tag` to override the local tag. Measurement mode allows 100,000 through 500,000 retained articles and 30 through 300 seconds. A small end-to-end check can run on a different local image revision with matching labels across the three images. Smoke mode records the image's actual migration and marks an unavailable operator CLI in the report.

```bash
python3 scripts/operations/qualify_image_capacity.py \
  --smoke --items 1000 --seconds 5 --output /tmp/threatlens-images-smoke.json
```

## Isolation and cleanup

The runner uses a local Unix Docker socket, copies the runtime Compose manifest to a private temporary directory and supplies an empty environment file and newly generated credentials. It rejects shared storage, additional services, uncapped resources and published ports except for an ephemeral IPv4 loopback binding on the web service. Only the web service joins the ingress network. API, workers, data services and fixtures use internal networks. No application source is mounted. A temporary certificate and provider key serve the synthetic HTTPS endpoint. Private network access for the fixtures stays within this project.

A random Compose project name and an independent ownership label protect resources. The runner prints these identifiers at startup. On exit, including a handled interrupt, it verifies ownership, removes the project's containers, networks and volumes, and checks for leftovers. If Docker becomes unavailable or the process is killed abruptly, inspect all three resource types after recovery. Substitute the recorded values in these read-only commands.

```bash
docker container ls --all --filter "label=com.docker.compose.project=$project"
docker volume ls --filter "label=com.docker.compose.project=$project"
docker network ls --filter "label=com.docker.compose.project=$project"
```

Repeat with `--filter "label=io.threatlens.image-capacity=$owner"` and compare the IDs. Resolve any mismatch before removing resources. Only remove the individually verified containers first, followed by their networks and volumes. Avoid printing full container configurations, which include disposable credentials. A missing report or unverified cleanup leaves a run incomplete.

## Workload

The migrated database must be empty and at the single Alembic head baked into the image. Measurement mode also checks the latest numbered checkout migration. The seed program runs inside the API container and commits 2,000 articles per batch. It varies article length, timestamps, publication date availability and source frequency across 20 feeds. One feed is restricted by enforced handling policy. A common domain links one in ten articles, including some from the restricted feed.

The runner checks visible totals, cursor continuation, graph membership, source names and edges before timing. Default load offers six authenticated GET requests per second with up to eight in flight through the web proxy. The ten-request mix includes two library pages, two overview requests, one broad search, one detail, one graph and three other statistics requests. The driver rotates analyst credentials. `--rate` accepts 1 through 20 and `--readers` accepts 1 through 16. The interval must fit at least one full mix.

Every 20 seconds, starting immediately, a producer submits a feed refresh, creates a research session and starts a scoped run. Live workers fetch synthetic RSS and HTML, classify articles and call a private two-step model fixture. The fixture asks for stored evidence and returns a cited answer. No paid model or external feed is involved. Broker observations include all four Redis priority lanes. These snapshots count pending broker messages and exclude tasks already reserved by workers.

## Interpret the JSON report

- Check `mode`, `status`, `phase`, `cleanup`, image IDs and the observed schema before comparing runs. Only `measurement` with `completed` and `verified` is a complete large-corpus observation.
- Confirm successful reads equal scheduled reads. Overload, late offers and HTTP or response errors fail the run. Dispatch must start within one request interval of the scheduled time for both producers and readers. This is about 167 ms at the default rate. `read_ms` gives nearest-rank p50, p95, p99 and maximum per successful route, including response parsing and checks. `start_delay_ms` records dispatch delay separately. Keep sample counts with every percentile.
- Each producer batch must yield four fetched and classified articles, one ready research result and exactly two fixture calls. The final visible article count must increase accordingly. Check each feed separately under `workers.by_batch`. The 120-second settlement window starts at the scheduled end of the read interval and includes the time to drain outstanding requests. The report includes acceptance timings, queue samples, final worker counts and settlement time.
- Check `before` and `after` for service state, restart counts, resource caps, cgroup memory peaks and out-of-memory events. Peaks include startup and seeding. Measurements require the private operator metrics command to return credential, work, queue and freshness series. Only series counts are saved.

A successful command confirms completion and the listed invariants. Choose performance objectives before comparing a deployment to this workload. The synthetic corpus, fixed query mix, loopback proxy and fast private provider limit extrapolation. Browser rendering, WAN delays, paid model latency, destructive recovery tests and sustained saturation require separate qualification.
