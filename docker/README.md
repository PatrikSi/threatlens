# Development image builds

Run these commands from the repository root with Bash and Docker available:

```bash
./docker/build.sh           # Build both custom images
./docker/build.sh backend   # Build only the backend
./docker/build.sh web       # Build only the frontend
```

The helper builds local images without starting services or loading `.env`.
Building requires access to the base-image and dependency registries unless the
needed layers are cached. It resolves paths from its own location, so it also
works as `./build.sh web` from this directory or by absolute path elsewhere.

| Dockerfile | Build context | Default image | Compose services |
| --- | --- | --- | --- |
| [backend.Dockerfile](backend.Dockerfile) | `backend/` | `threatlens-backend:dev` | `migrate`, `api`, `worker`, `worker-ai`, `worker-exports`, `worker-maintenance`, `worker-notifications`, `beat` |
| [web.Dockerfile](web.Dockerfile) | `web/` | `threatlens-web:dev` | `web` |

PostgreSQL uses the maintained `threatlens-postgres` image; its separate
`docker/infrastructure/` build context rebuilds the unchanged gosu helper. Redis
is a digest-pinned official external image. Each build context retains its own
`.dockerignore`; the repository root is not sent as the build context.
Both contexts exclude local `.env` files, their variants and named `*.env`
configuration files, while retaining `.env.example` templates. The backend also
excludes the unused local `uv.lock`; the web context excludes browser output.
Supply release configuration through the documented build arguments and runtime
environment.

Check the resulting images:

```bash
docker image inspect threatlens-backend:dev threatlens-web:dev \
  --format '{{join .RepoTags ", "}} {{.Id}}'
```

## Run the development stack

For a new installation, generate the runtime configuration with `./bootstrap.sh`.
For an existing database volume that predates separate runtime and migration
roles, first follow the [database role cutover](../docs/pages/database-privileges.md#existing-installations-explicit-offline-cutover).
Keep the existing database credentials and encryption keys.
After building the application images, build PostgreSQL and pull official Redis
with the source-build override, then start the complete stack:

```bash
docker compose -f docker-compose.yml -f docker-compose.build.yml build db
docker compose -f docker-compose.yml -f docker-compose.build.yml pull redis
docker compose -f docker-compose.yml -f docker-compose.build.yml \
  up -d --no-build --pull never
```

Alternatively, let Compose build all three maintained images and fetch its
external Redis dependency together:

```bash
docker compose -f docker-compose.yml -f docker-compose.build.yml up -d --build
```

Open `http://localhost:3000` (or your configured `THREATLENS_WEB_PORT`).
Keep including both Compose files for development-stack operations. The base
Compose file alone selects published GHCR images for backend, web and PostgreSQL,
and the pinned official Redis dependency.

After editing only the frontend, rebuild and recreate just that service:

```bash
./docker/build.sh web
docker compose -f docker-compose.yml -f docker-compose.build.yml \
  up -d --no-deps --no-build --pull never web
```

After backend changes, rebuild the shared image and recreate all its services:

```bash
./docker/build.sh backend
docker compose -f docker-compose.yml -f docker-compose.build.yml \
  stop api beat worker worker-ai worker-exports worker-maintenance worker-notifications
docker compose -f docker-compose.yml -f docker-compose.build.yml \
  up -d --no-build --pull never
```

The one-shot `migrate` service applies migrations using the migration role. The
API waits for it to succeed, and workers wait for API readiness. Bundled Compose
keeps `RUN_MIGRATIONS_ON_STARTUP=false`; the API uses limited runtime credentials.
For the first upgrade to lifecycle policies, follow the ordered
[lifecycle queue cutover](../docs/reference/configuration.md#lifecycle-queue-cutover).

If even `docker compose stop` or `down` reports
`POSTGRES_RUNTIME_PASSWORD must be set`, Compose is rejecting incomplete
configuration before executing the command. Add the runtime and migration role
settings through the [existing-installation cutover](../docs/pages/database-privileges.md#existing-installations-explicit-offline-cutover)
while the original database container remains available. Preserve its
`POSTGRES_USER`, `POSTGRES_PASSWORD`, and `POSTGRES_DB`; do not regenerate the
whole `.env` or remove volumes to clear this error. Include both Compose files
in the cutover script's `--file` options and subsequent Compose commands when
using source-built images.

## Build options and metadata

```bash
./docker/build.sh web --no-cache
./docker/build.sh all --pull
./docker/build.sh backend --platform linux/amd64
```

`--platform` accepts a single target supported by your Docker builder. Building
for another CPU architecture may require emulation. Release CI builds and
publishes the multi-architecture images separately.

To use a custom local tag, export it for both the helper and Compose:

```bash
export THREATLENS_DEV_IMAGE_TAG=my-branch
./docker/build.sh
docker compose -f docker-compose.yml -f docker-compose.build.yml \
  up -d --no-build --pull never
```

| Exported variable | Helper default |
| --- | --- |
| `THREATLENS_DEV_IMAGE_TAG` | `dev` |
| `THREATLENS_BUILD_VERSION` | Checked-in `VERSION` |
| `BUILD_DATE` | Current UTC time |
| `VCS_REF` | Checked-out Git commit, or `unknown` without Git metadata |
| `WEB_VITE_API_BASE_URL` | `/api/v1` |

The helper reads exported variables only. Compose also reads `.env`, so export
any customized values that should apply to both workflows. `THREATLENS_IMAGE_TAG`
continues to select published images; it does not select development images.
For direct Compose builds, the version defaults to the checked-in Compose value,
and the build date and revision default to `unknown` unless exported.

## Build directly with Docker

From the repository root:

```bash
docker build -f docker/backend.Dockerfile -t threatlens-backend:dev backend
docker build -f docker/web.Dockerfile -t threatlens-web:dev web
```

These use the same Dockerfiles and contexts as the helper, Compose, and CI.
Use `--build-arg` to set metadata when building directly; the helper fills those
values automatically.
