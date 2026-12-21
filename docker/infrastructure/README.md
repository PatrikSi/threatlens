# ThreatLens PostgreSQL image materials

This narrow context builds `threatlens-postgres`. PostgreSQL 16.16, Debian Trixie,
the official entrypoint, accounts, volumes and stop signal remain unchanged.
Only the existing gosu 1.20 helper is rebuilt from its exact unchanged source
with the pinned Go 1.27.5 toolchain.

The image retains `/usr/share/doc/threatlens-infrastructure/`:

- `metadata.json`, `sources.lock.json`: app/build identity, actual server/helper
  hashes, immutable base/builder and upstream source/checksum references.
- `sources/`, `licenses/`, `upstream/`: exact helper/module sources, available
  notices and the official PostgreSQL build/entrypoint source references.
- `os-packages.tsv`, `os-package-legal/`: final installed binary/source versions
  and available package notices.
- `postgres-source-coverage.json`, `.tsv`, `source-coverage-report.json`: the
  canonical source-asset reference, exact platform inventory hashes and verified
  source-package coverage. The build rejects uncovered tuples or inventory drift.
- `build/recipes/` and build scripts: the reviewed image recipe, metadata
  generator and source-coverage checker. `MODIFICATIONS.txt` describes the change.

The complete PostgreSQL OS source asset is published separately at the URL in the
coverage manifest and OCI source-materials label. Its large source archives stay
outside the runtime image. The repository's canonical coverage JSON and both
context copies must agree before release.

Redis is consumed directly from the official image pinned in
[`config/runtime-images.json`](../../config/runtime-images.json). Its configuration
is embedded in the production Compose manifest from the reviewed launcher under
`scripts/redis/`; it has no ThreatLens Dockerfile or infrastructure material bundle.
Historical Alpine recipe/notices remain under `docker/external/` for the retained
state/rollback fixture.

These are engineering provenance and source-delivery materials, not legal
clearance. The release owner must assess the actual PostgreSQL/helper/OS
distribution obligations and bind the separate source asset to the exact released
inventory. Capturing notices or an SBOM alone does not establish that disposition.
