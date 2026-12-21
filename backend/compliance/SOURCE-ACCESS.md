# Backend Debian source access

`backend-apt-source-access.json` identifies the exact source-only backend
supplement and the separately published PostgreSQL source archive containing
shared exact source versions. Both are required for the recorded source set.
The supplement includes only backend-specific source packages, every indexed
descriptor/archive member, signed repository metadata, both actual platform
inventories and the shared PostgreSQL controls. It does not duplicate that
archive's large payload in the backend image.

The build and default non-root user verify the actual installed Debian
package/source inventory against `backend-apt-source-coverage.json`. Any
package, version or architecture drift changes its hash and fails the build.
The report is retained as `backend-source-verification.json`. Source-only
asset availability is checked anonymously by the separate release gate;
local checks cannot assert that a public URL is available.

Python preferred sources and replacement/build instructions are described in
`psycopg-build.md`. Debian package copyright files remain in
`backend-os-package-legal/`. These materials support the release's engineering
source-delivery checks; they do not grant legal clearance or select terms.
