# ThreatLens 2.3.0 publication check — 2026-12-21

The initial source/CI snapshots below are historical. The release owner selected
official external Redis, and main publication subsequently passed at `80ba431a`.
The preserved 2.3.0 tag stopped in read-only immutable-image preflight; the final
section tracks the independently reviewed 2.3.1 recovery. New 2.3.1 hosted gates
remain required before its application release can be announced.

Source `a90a6e28` was pushed to `maintenance/2026-12-20` and
[draft PR #56](https://github.com/PatrikSi/threatlens/pull/56) opened for hosted
qualification. Remote main was `f7e1f589` at the check. No main merge, release tag,
image publication or deployment has occurred. User `backend/uv.lock`, backups,
deployment and global configuration remain untouched.

## Final source and advisory refresh

Independent review verified all approved release/scanner and documentation blobs,
all 25 private evidence identities, version 2.3.0 consistency and unchanged
backend/web/infrastructure image build inputs versus qualified `7c85d552`.
The existing complete backend/browser/native qualifications retain their exact
recorded scope; local AMD64 results do not establish another architecture.

Today's fresh advisory database is updated 2026-12-21T01:14:49Z and downloaded
04:20 UTC. All four exact saved AMD64 subjects pass the zero-fixable-HIGH/CRITICAL
policy. Backend has 211 raw matches, web 0, PostgreSQL 415 and Redis 0. The backend
has 211 unfixed matches; PostgreSQL has 414 unfixed matches plus one fixable LOW
module match. The [sanitized refresh](evidence/2026-12-21-publication-check/security-refresh.json)
records immutable Docker identities, complete scan/SPDX hashes and audit receipts.
Its scan/SPDX/inventory hashes refer to the private maintenance state directory
`dec21-security-refresh/image-inventory-fresh-db/<family>/`; image identity is
in the parent directory. Raw Docker inspection metadata is not published here.

The LOW `CVE-2026-39824` / `GO-2026-5024` match concerns
`golang.org/x/sys/windows.NewNTUnicodeString` on Windows. The exact gosu binary
is built for Linux and its retained source/vendor archives use the Unix package;
the affected Windows symbol is absent. This is a platform-specific source
assessment, without exploit testing or a scanner-policy waiver. The raw match
remains. See the [official Go advisory](https://vuln.go.dev/ID/GO-2026-5024.json).
Earlier shorthand describing every PostgreSQL match as vendor-unfixed was too
broad; the original raw inventories remain unchanged. The vendor-unfixed
libxml2 CRITICAL remains visible and is not waived by a successful fixable gate.

Fresh strict package audits cover 92 runtime, 106 development and 114 SDK packages
with zero skipped packages/known vulnerabilities; npm audit covers 470 dependencies
with zero findings. Existing dependency pins and image contents were unchanged.

## Hosted results and corrections

The initial [quality run 50727494123](https://github.com/PatrikSi/threatlens/actions/runs/50727494123)
uses PR source `a90a6e28`. Its completed frontend/build, Chromium/Firefox/WebKit,
Python/JavaScript CodeQL, OpenSearch contract, PostgreSQL migration and complete
AMD64 stack/material/proxy/research/image-scan jobs pass. At the 04:32 UTC initial snapshot, the three backend lanes
were still running; the linked run records subsequent outcomes. The separate
[security run 50727494255](https://github.com/PatrikSi/threatlens/actions/runs/50727494255)
passes 103 evidence-control tests, project-configured lint, the actual four-canary
check and zero-finding PR changes scan. Scheduled-only jobs correctly skip on PR;
this is not a published-image or scheduled-regression pass.

Two concrete failures require a new hosted run:

- The thin recovery job omitted locked `httpx`, causing the frozen topology CLI
  to fail import before its negative-argument test. The actual literal install
  snippet reproduces the failure in a clean environment. Adding the existing
  pin passes 309 of 310 selected operations cases, with one explicit host-loss skip;
  the affected guard and workflow lint also pass independently. No assertion,
  harness or dependency version was weakened.
- QEMU ARM64 Redis startup fails its `ARM64-COW-BUG` protection test; PostgreSQL
  reaches readiness. This is not evidence that native ARM hardware is unsafe,
  and the guard must not be bypassed. The reviewed correction moves runtime smoke lanes to
  GitHub's native `ubuntu-24.04-arm` runner, preserving all four image families,
  all 11 roles and persistence/backup/rollback gates. Its actual hosted execution
  remains unverified until the new run succeeds. The existing context helper
  records caller configuration separately from executed transition evidence.
  [GitHub runner reference](https://docs.github.com/en/actions/reference/runners/github-hosted-runners).

CodeQL alert #35 was independently source-traced and dismissed as a false positive.
Its sink `item_library.py:63` hashes navigation filters/actor/policy/authority/page
size. The reported `items.py:176` value is `ApiToken.id`, a UUID primary key
returned by `deps.py:628` and assigned at 823–828, separate from token/verifier
material. Session/service-account branches also use credential row IDs. Existing
request authentication, current read fences and changed/revoked-credential tests
remain. The specific alert is triaged; the query remains enabled and no product
hashing behavior changed.

## Publication prerequisite

The source-lock-bound distribution record remains `pending`. It intentionally
blocks every main/tag platform push until actual release-owner/reviewer decisions
and source-delivery evidence are recorded. Current source push and PR testing do
not distribute the new Redis binary image or choose terms on anyone's behalf.

Redis 7.4.12 offers RSALv2 or SSPLv1. Its public standalone server image needs an
actual delivery-model/license determination and sufficient corresponding-source,
notice and OS-package delivery arrangements. Existing source/notice archives are
engineering preparation, rather than legal clearance. See the
[exact license](https://raw.githubusercontent.com/redis/redis/7.4.12/LICENSE.txt),
[SSPL text](https://www.mongodb.com/legal/licensing/server-side-public-license),
[existing gate](../../config/releases/infrastructure-distribution.json) and
[operator instructions](../reference/security-assurance.md#infrastructure-distribution-and-corresponding-source-gate).
The release owner asked why Redis is being republished and whether it should
remain an upstream dependency. The derivative was a security-maintenance choice,
not an application requirement. A current official-image alternative is under
read-only assessment. The official same-patch Bookworm index
`sha256:19f8c410eb398a34e767a57c9fd37cb9fb6e8c7b34439db8e8b856d861c10669`
has zero fixable findings on both architectures in today's complete inventories.
It retains vendor-unfixed matches, including a MiniZip source-package match that
[Debian identifies as absent from Bookworm binaries](https://security-tracker.debian.org/tracker/CVE-2023-45853).
It is a candidate, not runtime-qualified: changing Alpine to Debian changes libc
and group ownership, and requires actual authentication, AOF migration/rollback
and native ARM execution checks. Consuming the upstream image would remove our
Redis-image publication step; it would not remove Redis use/service terms or
source-delivery obligations of other redistributed components. No license basis or owner/reviewer approval has been
invented. Next: push the independently reviewed CI corrections and require green
hosted quality; settle the actual delivery model and distribution prerequisite
before any main merge or release publication.


## Approved external Redis and source-delivery work

The release owner explicitly chose the official Redis image directly, with
ThreatLens configuration in Compose. [ADR 0011](../architecture/0011-use-upstream-redis.md)
records this change to ADR 0010. The runtime cohort still has four dependencies;
only backend, web and PostgreSQL are published/attested by ThreatLens. Both
architectures retain real runtime and full vendor scan/SPDX gates. Source and
release-chain authors are testing the actual final change; earlier four-family
qualifications remain historical rather than being relabeled.

The independently reviewed source-delivery controls are committed at `994fce9d`.
Both exact PostgreSQL base platforms have 145 installed packages mapping to 96
source versions. All four repository signatures, exact source-index bindings,
96 descriptors and all 313 source files pass actual independent verification.
The [source-only release](https://github.com/PatrikSi/threatlens/releases/tag/sources-postgres-16.16-9385cb218b40)
is published at that source tag, with a deterministic 642,043,937-byte archive.
An actual anonymous download verifies its complete SHA-256, controls, metadata
and every member. This is now real public-source evidence, not a local-access
claim. The [sanitized receipt](evidence/2026-12-21-publication-check/pg-source-delivery.json)
and [operator procedure](../reference/postgresql-source-delivery.md) preserve
scope, source identities and reproduction commands. No application image was
published by this source-only release.

The existing backend/web source-access review is separate. Backend APT source
versions substantially overlap the verified PostgreSQL bundle; that does not
establish coverage of its compiled Python wheel or the web image's Alpine
packages. Exact shipped source requirements and existing mechanisms are being
checked without a blanket licensing assertion. The distribution record stays
pending until actual scoped source evidence/reviews and final runtime/release
gates are complete. No legal-clearance claim or license change is being made.


## Same-version system-linked database driver

The source-built `psycopg-c` candidate retains version 3.3.10 and uses system
`libpq` 17.12. The previous binary wheel bundled native dependencies with incomplete
exact-source provenance. The source-built route removes that bundle and makes
native dependencies visible to ordinary OS maintenance and inventory. The
preferred upstream source, generated C, exact build tools and notices are retained.
Actual default-user/read-only/cap-drop checks verify source readability and 18
dpkg-owned native libraries. The compiler, build tools and pip are absent from
runtime. A root-only source permission mistake was found independently and fixed;
its earlier candidate is not the final proof.

The independently reviewed AMD64 candidate passes five actual research scenarios,
zero paid model calls, current SDK2.4 auto/legacy, proxy/OAuth/revocation and owned
cleanup. Its exact source controls, candidate identity and scoped checks are in
[c-driver-qualification.json](evidence/2026-12-21-publication-check/c-driver-qualification.json).
All92 actual Python runtime versions match the refreshed audited pins; runtime,
development, SDK and build-tool audits have zero skips/known vulnerabilities.
The candidate's full inventory retains268 raw matches with zero fixable/blocking
findings; newly tracked native packages increase visible unfixed matches. No
exception was added and no package-level result establishes exploitability.

These are local working-tree/nativeAMD64 results. Final committed source and
nativeARM qualification still run in hosted CI. New stopped-image capture jobs
retain actual backend/web package databases before startup, without executing the
images, to bind the complete source-package union on both architectures. Application
source assets/coverage remain a separate unfinished unit before publication.


## Complete application source controls before public delivery

Actual native package captures from both architecture jobs on `0f79dc15` have
matching expected labels and verified owned cleanup. GitHub executed synthetic
merge `f05403dd`; its tree `dd496f19` is byte-identical to the branch tree. This
is package-image evidence, not an inference that a stopped container executed.
Both actual container runtime lanes independently passed on that committed C-driver
source; the newly added source controls still require their final rebuild.

Backend has 100 packages/68 source versions per platform: 65 exact versions in
the existing PostgreSQL archive and three supplemental source packages/eight
files. The full supplement and signed snapshots verify against both inventories.
Its baked drift guard runs as the non-root application user and rejects changed
packages/source versions. Web has 72 packages per platform, including 21 declared
source-required packages across 14 exact aports groups. All 181 recipe files and
172 checksum members verify. Git link blobs/modes are retained without creating
active links. Twelve nginx notice records cover the six separate vendor packages;
they are not fabricated aports provenance. Web build checks actual package,
license and notice state against its controls. Source archives remain outside
runtime images; tiny access/coverage data and full notices remain in-image.

The independently reviewed combined gate verifies the real shared PostgreSQL
asset once, then both component-specific application assets anonymously. It
rejects a backend dependency pointing at another individually valid PG source
archive, malformed URL values, incomplete coverage, modified bytes and private/
unavailable source. The 15-minute source job remains bounded for all three assets.
Source policy exceptions and project-token forwarding were not added. The
[sanitized preparation receipt](evidence/2026-12-21-publication-check/application-source-delivery.json)
records exact frozen source and artifact identities. Backend/web source assets
are ready for source-only publication; their public availability is not yet a
pass. The release-owner record remains pending until actual anonymous delivery.


## Actual public source delivery and final release gate

The two immutable application source-only releases are public at
[backend sources](https://github.com/PatrikSi/threatlens/releases/tag/sources-backend-apt-d7ce9158a3e9)
and [web sources](https://github.com/PatrikSi/threatlens/releases/tag/sources-web-alpine-16bcd7ec822f).
Both tags target `df4571d9`; neither is an application release or publishes an
image. The actual combined anonymous check completed at 06:47 UTC on December 21.
It downloaded and fully verified all three archives, including 313 PostgreSQL
source members, complete backend/web coverage and the exact backend shared-PG
dependency. The [public receipt](evidence/2026-12-21-publication-check/combined-public-source-verification.json)
retains exact bytes, hashes, source manifests, verification revision and scope.
No project credentials were forwarded.

The engineering distribution record now records the release owner's existing
authorization and the independent engineering source/notice reviews. It is
resolved for the actual three-owned-image GHCR delivery, with official Redis
remaining external. This is mechanical source/notice fulfillment under retained
component licenses, not legal clearance or acceptance of commercial terms. Every
publication must still repeat the actual anonymous check before any image push;
all native runtime, vulnerability, evidence and promotion gates remain required.

The exact `df4571d9` staged snapshot passed 426 operations tests with one explicit
opt-in skip, the production source-size gate and a zero-finding Gitleaks scan.
The earlier `0f79dc15` hosted quality and security runs passed, including both
native runtime lanes. Final committed source controls still require fresh full
hosted CI before main/version publication. No main merge, application tag,
application image publication or production deployment has occurred at this
checkpoint.


## Immutable tag failure and independently reviewed 2.3.1 recovery

The full [main publication50751228272](https://github.com/PatrikSi/threatlens/actions/runs/50751228272)
passed at80ba431a. Anonymous checks verified all three indexes and their six
platform manifests/configurations. The [tag run50757158903](https://github.com/PatrikSi/threatlens/actions/runs/50757158903)
passed all quality, security, source and both native runtime lanes, but its two
backend rebuilds changed OCI history timestamps. Independent manifest/config
comparison verifies23 identical compressed filesystem layers and identical runtime
settings per architecture; only history22/23.created differ. Web/PostgreSQL match.
The immutable guard rejected the changed backend digests in read-only preflight,
before recovery upload or promotion writes. Candidate subjects/attestations were
already uploaded; no immutable or channel-alias change occurred. The [sanitized failure receipt](evidence/2026-12-21-publication-check/immutable-tag-failure.json)
retains exact subjects and scope. No immutable tag, existing alias or history was
rewritten. The source-only assets remain public and unchanged.

The preserved tag cannot acquire newer workflow logic through dispatch/rerun.
Version2.3.1 therefore carries the normal forward recovery. Main builds only
when all three full-commit indexes are truly absent. Reuse requires the complete
three-index/six-platform set, exact configs/version/revision and nine original
main SLSA statements verified by checksum-pinned GitHub CLI2.108.0. Exact
certificate/source/signer/issuer/repository/owner/hosted-runner bindings prevent
metadata labels or a custom qualification statement from substituting for genuine
build provenance. Missing/partial/conflicting or uncertain state fails closed.

One effective digest drives all fresh scans/SPDX/source exports/native runtime/
promotion gates. Genuine original build attestations remain; fresh SBOM and
explicit release-qualification attestations describe reuse. Their predicates
require actual fresh inventory or complete hash-bound recovery/terminal journal/
verified-alias/canonical-Redis evidence, without asserting a new build. Existing
immutable collision checks and promotion/recovery code are unchanged.

Independent eight-path review approves aggregate
d8561a6b3eadfaa34df4e1d2d8862e5fa974b516760349f27a69aa8d7d9fc862. The
reviewer's38 focused tests, Ruff/actionlint, actual official CLI archive/binary/
MIT verification and nine actual-main predicate integrations pass. The original
nine main build statements and all six selectors pass actual read-only
interoperability. Full working-tree operations:451passes/one explicit skip.
These results establish the code/evidence contract; new2.3.1 main and tag hosted
quality/build/scan/native/reuse/attestation/publication gates remain required.
No 2.3.1 release or production deployment is claimed at this checkpoint.
