# Alpine package manager build inputs

The web image uses the reviewed, unmodified Alpine 3.24 package manager pair
for x86_64 and aarch64. The Alpine rolling index can replace both packages
before the next source review. The Docker build verifies these files against
SHA256SUMS and the base image's architecture-specific Alpine signing keys,
installs offline, then upgrades the remaining packages. The original package
selections are restored so a derived image can update the package manager.
The full installed database and license controls remain checked on both
architectures. The archive files are mounted only during runtime image build.

The four original APKs came from the [Alpine 3.24 main repository](https://dl-cdn.alpinelinux.org/alpine/v3.24/main/)
using the paths listed in SHA256SUMS. The aports commit for apk-tools and
libapk 3.0.13-r0 is [ec050a76](https://github.com/alpinelinux/aports/tree/ec050a76f2de9eb905cd6e07905f30b1a6d5cd06/main/apk-tools).
Both are [GPL-2.0-only](../../compliance/licenses/GPL-2.0.txt).
The adjacent source ZIP contains the original source tarball, APKBUILD and
Alpine patch copied byte-for-byte from the [published corresponding source](https://github.com/PatrikSi/threatlens/releases/tag/sources-web-alpine-16bcd7ec822f).
For rebuilding, place the tarball and patch next to APKBUILD and use the
matching Alpine abuild environment. See the [source instructions](../../compliance/SOURCE-ACCESS.md).

On each package refresh, verify signatures and checksums, refresh the exact
source archive and both captured inventories, and repeat the native builds,
source-access verification and scans before publication.
