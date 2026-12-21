# Web operating system source access

`source-access.json` identifies the separate, publicly downloadable source archive
for the GPL, LGPL and MPL labelled Alpine packages in this image. Its record gives
the exact URL, byte count, SHA256 and source-lock SHA256. Verify those values before
using the archive. `source-coverage.json` and `source-coverage.tsv` identify the
recorded packages for each architecture; the image build checks its actual APK
database against them.

The archive retains complete official aports recipe directories at the installed
package commits, including upstream build patches and configuration, and every
checksum-listed source file. Downloaded recipes are never executed by the source
collector. Git symbolic-link blobs are stored as ordinary link-target text files;
their original modes are recorded in the source lock. Restore recorded executable
modes and recreate only those recorded links within their recipe directory before
rebuilding with the matching Alpine
`abuild` environment.

Full GPL 2, GPL 3, LGPL 2.1, LGPL 3 and MPL 2 texts are in `licenses/` next to this
document. Package-specific copyright, license and APK metadata files remain under
`frontend-os-package-legal/<package>/`. Read the applicable package terms and
exceptions there. The libraries are ordinary operating system packages: you can
modify their supplied source, rebuild the corresponding APKs with their retained
recipes, and install replacement packages in your own derived image. Keep the
matching notices and build instructions when redistributing your changes.

The six nginx packages have separate vendor metadata and copyright notices in
their corresponding `frontend-os-package-legal/` directories. They are recorded as
the separate BSD route and are not represented as aports source coverage when
their installed metadata supplies no aports commit. The nginx copyright and
conditions are also retained in `licenses/NGINX-1.31.11-BSD-2-Clause.txt`.

This source archive covers the recorded operating system package source scope.
Frontend JavaScript package notices, font notices and the ThreatLens license stay
in the existing compliance bundle. Source-byte verification records engineering
evidence; it does not assert legal clearance or qualify runtime performance.
