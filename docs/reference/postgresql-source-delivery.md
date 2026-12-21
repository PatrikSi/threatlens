# PostgreSQL corresponding-source delivery

The maintained PostgreSQL image rebuilds the unchanged gosu helper on the patched
Go toolchain. It also redistributes the pinned official image's Debian and PGDG
packages. Their notices alone do not supply corresponding source. This document
covers that PostgreSQL layer. The separately verified backend supplement reuses
65 exact source versions from this archive and supplies its three missing source
packages; that does not make this archive alone a complete backend or web source
bundle. None of these engineering checks gives whole-product legal clearance.

## Exact source controls

[postgres-source-packages.json](../../config/releases/postgres-source-packages.json)
binds both actual upstream platform filesystems, the source/version tuples from
their installed dpkg status and signed Debian/PGDG source-index snapshots.
[postgres-source-coverage.json](../../config/releases/postgres-source-coverage.json)
binds their exact sorted package-inventory hashes and the source artifact identity.
Identical small JSON/TSV copies live in the bounded PostgreSQL build context.
The build checks the actual final dpkg inventory and complete source coverage
before any image push; it does not install or change an OS package to make the
comparison pass.

Current inventories contain 145 binary packages on each platform, mapping to the
same 96 unique source/version tuples. The source union has 313 files: each exact
`.dsc`, all its orig/component/Debian/native archives and any listed signatures.
The `postgresql-19` source record supplies the installed libpq client package;
it does not mean the PostgreSQL 16.16 server was upgraded to major 19.

The collector verifies the pinned public keyrings exported from the exact base
images, `gpgv` signatures, signed compressed-index sizes/hashes, exact source
versions/directories, descriptors and every listed member's SHA-256/size. It
never extracts or executes downloaded source. Sources that are absent, newer,
changed or incomplete fail verification. Signature verification authenticates
these repository snapshots; it is not a claim about a package's runtime safety.

The runtime image separately retains its gosu/vendor sources, notices, build
recipes and generator under `/usr/share/doc/threatlens-infrastructure/`.
The separate source ZIP retains its complete controls, source bytes, signed
metadata, pinned public keyrings and verification receipt. It adds about 612 MiB
of source download, without increasing the runtime image by that amount.

## Verification

Use the canonical asset URL and exact archive SHA/size in the
[distribution record](../../config/releases/infrastructure-distribution.json).
Until public availability and independent completion review are recorded, the
publication gate remains closed. A local archive check is not public-access proof.
The publication CLI performs an anonymous full download before any platform push:

```bash
python3 scripts/security/check_distribution_readiness.py \
  --output security-results/distribution-readiness.json
```

To recheck downloaded/extracted source materials, use the matching repository
checkout, Python 3.12 and `gpgv`. `SOURCE_DIRECTORY` below is the directory holding
the source archive's `source-lock.json`, `coverage.json`, `metadata/` and `packages/`:

```bash
python3 scripts/distribution/source_bundle.py --verify-only \
  --source-lock "$SOURCE_DIRECTORY/source-lock.json" \
  --coverage "$SOURCE_DIRECTORY/coverage.json" \
  --metadata "$SOURCE_DIRECTORY/metadata" --output "$SOURCE_DIRECTORY"
```

A failed retry invalidates its prior success receipt. Verification rejects
symlinks, unrelated files, missing source members and substituted metadata.
Source archive packaging uses a closed member set, deterministic timestamps and
an atomic create that refuses to overwrite an existing destination.

## Updating the pinned base

Before changing the PostgreSQL base, export installed package status and public
repository keyrings from owned stopped containers for both exact platform
subjects. Record their immutable identities and verify cleanup. Parse only
installed dpkg records, preserving source versions and Multi-Arch package names;
compare the resulting AMD64 inventory against a real dpkg-query export.

Obtain the exact Debian/PGDG source-index snapshots and signed InRelease files.
Verify signatures with the trusted base keyrings and bind the compressed index
hashes/sizes to those releases. Resolve the union of both platforms' exact source
versions; preserve `.dsc` and every listed source file. Do not execute an APKBUILD,
Debian rules file or downloaded source to inspect it. Missing historical versions
require an authenticated archive/snapshot assessment; never substitute latest.

After preparing and independently reviewing the new lock, coverage controls and
metadata directory, collect and package into a new owned output directory:

```bash
python3 scripts/distribution/source_bundle.py \
  --source-lock config/releases/postgres-source-packages.json \
  --coverage config/releases/postgres-source-coverage.json \
  --metadata "$SOURCE_METADATA_DIRECTORY" --output "$SOURCE_OUTPUT_DIRECTORY" \
  --package "$SOURCE_ARCHIVE_PATH"
```

Publish the manifest-derived source-only release asset before enabling binary
publication. If that asset already exists, anonymously verify and reuse it only
on exact size/hash equality. Never use `--clobber`, delete a referenced asset or
change an immutable source identity. Record the real owner authorization,
independent review, artifact checksum and public download result, then rerun the
publication gate. Keep the source asset available while the binary images remain
available, including historical versions. Hosting loss or altered bytes must
block new pushes until equivalent verified source access is restored.
