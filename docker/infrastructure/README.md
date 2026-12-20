# ThreatLens infrastructure image materials

This context builds the `threatlens-postgres` and `threatlens-redis` image families.
It contains no application, deployment environment, database or credentials.
The upstream server binary, entrypoint, UID/GID behavior, volume paths and stop
signal are inherited. PostgreSQL replaces only gosu 1.20 with the same verified
source rebuilt on Go 1.27.5. Redis updates packages from the stable Alpine 3.22
repositories; its server and entrypoint hashes must remain unchanged.

Each image retains `/usr/share/doc/threatlens-infrastructure/`:

- `metadata.json`: first-party component/app version, actual server/helper and
  entrypoint hashes, and build identity. App and server versions are distinct.
- `sources.lock.json`: exact multi-platform base/builder and upstream source
  references/checksums. Observed archive hashes are not represented as upstream
  signatures. Go main-module build metadata remains honestly `(devel)`.
- `os-packages.tsv`, `os-package-legal/`: actual installed versions and source
  package/origin records, plus available copyright/license materials. Alpine
  records include source commits; metadata alone is not complete source delivery.
- `licenses/`, `sources/`: exact helper/dependency notices and source archives;
  Redis includes its complete release archive, both upstream license alternatives,
  contribution notice and bundled dependency licenses.
- `build/recipes/`, `build/generate-metadata.sh`: the local image recipes and
  metadata generation source. `MODIFICATIONS.txt` describes the packaging changes.

## Distribution obligations

This is an engineering provenance bundle, not legal clearance. PostgreSQL/Go/
gosu and their dependencies retain their respective notices. Redis 7.4.12 offers
RSALv2 **or** SSPLv1; both exact texts are retained, and this work selects neither
commercial terms nor a license basis for someone else's external distribution or
hosted service. `LicenseRef-Redis-RSALv2` refers to the attached text, not a
registered SPDX identifier.

Before external distribution, the release owner must assess the applicable
Redis terms and publish/retain the required corresponding source, installation
and build materials or valid source offers for Redis and OS/dependency licenses.
SSPL's service provisions and RSAL's functionality/service restrictions require
separate review for the actual delivery model. Archive/source URLs, notices and
an SBOM do not by themselves discharge those obligations. The lock records this
as `obligations pending`; local preparation and functional tests do not clear it.

The source bundle for a release must include the exact local recipes, generator,
lock and modifications, together with the upstream archives and OS source/build
materials required by the chosen licenses. Pin the source revision and image
digests together. Never substitute a version tag for an immutable provenance or
source-delivery record.
