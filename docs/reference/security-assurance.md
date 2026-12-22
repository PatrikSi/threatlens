# Recurring security assurance

Security assurance combines current dependency/image inventories, repository
secret detection, the existing application-specific authorization/transport
regressions and a synthetic authenticated proxy matrix. A clean scanner is not
a penetration-test or production-security certification.

## HTTP cache contract

Every backend HTTP response has one canonical `Cache-Control: no-store` header.
This includes ordinary authenticated reads, anonymous denials, validation and
authorization failures, redirects, preflight responses, streaming downloads and
MCP admission responses. Unhandled 500 responses set the same policy in the
outer error handler. The middleware changes only response headers; it does not
buffer bodies or extend streaming deadlines.

Public hashed frontend assets remain independently cacheable under nginx's
immutable-asset policy. HTML remains `no-store`. Application-managed query state
still uses the existing session-specific clients and read-authority rules; HTTP
cache headers do not replace authorization or revoke already downloaded data.
Server-side result caches must authorize before lookup and preserve current
policy/source revisions independently of this HTTP policy.

## Workflow and evidence

`.github/workflows/security-assurance.yml` runs secret detection for PR/push
changes, plus weekly/manual historical scanning. Weekly/manual runs additionally
re-run the selected authenticated regressions and inventory six owned platform
subjects (backend/web/PostgreSQL on amd64/arm64), plus both canonical official
Redis platform subjects. The external Redis selector uses its configured vendor
index, independently of the project image tag. Regular full quality gates execute the
same backend regression cases, so the recurring matrix does not duplicate that
job on every PR.

Image tags are restricted to the repository's published `main`, `latest`,
`sha-<commit>` and numeric version formats. Resolve each manifest's unique Linux
platform digest before scanning. The full Trivy JSON retains UNKNOWN through
CRITICAL findings, including unfixed findings. SPDX inventory and raw scan hashes
are recorded alongside that exact image/platform identity. Do not describe the
policy checkout revision as the image's application source revision; use the
image's provenance/OCI metadata for that separate claim.

`scripts/security/image_inventory.py` rejects missing or mismatched subjects,
missing result lists, malformed findings, unsupported/empty SBOMs and expired or
overly long exceptions. Fixable HIGH/CRITICAL findings remain blocking. A risk
acceptance cannot silently waive that gate; an independently reviewed
`not_affected` or `false_positive` disposition can resolve a scanner finding.
Every severity and unfixed finding remains in the output. Manual
`require_triage=true` additionally requires a current disposition for every
finding before the job passes.

Every publication also captures and validates the full vulnerability JSON and
SPDX inventory for all eight exact platform subjects before promotion, retaining
both as build artifacts. Fresh owned builds receive six SBOM and six original
build-provenance attestations, plus three manifest-build attestations. Version
publication verifies that complete original main provenance and reuses the exact
subjects. Reuse creates fresh SBOM attestations for the six leaves, plus explicit
release-qualification attestations for those leaves and the three indexes, without
claiming a new build. The pinned
verifier checks certificate-derived source/signer/repository/owner/runner identity;
the new predicates bind fresh inventories or complete acknowledged promotion
journals and the canonical Redis dependency. Official Redis retains vendor provenance. Required secret scanning
and real-proxy actor checks run before promotion. Vulnerability evidence selects
only the vulnerability scanner; secret findings use the separate sanitizing
wrapper. Native pre-merge image qualification is a distinct subject kind:

```bash
python3 scripts/security/image_inventory.py \
  --image threatlens-backend:review --local-image-id sha256:DOCKER_IMAGE_ID \
  --platform linux/amd64 --scan scan.json --sbom sbom.spdx.json \
  --policy config/security/vulnerability-exceptions.json --output inventory.json
```

Supply the independently inspected Docker image ID, not a registry manifest
digest. Native mode requires a local owned-family tag and matching scan image
ID/architecture/OS/component labels. The SPDX root must bind either the exact
OCI image ID and architecture, or the independently observed native ImageID and
complete rootfs DiffIDs. This native-only format does not relax remote
registry subject binding. The collector inspects the three owned tags once and
scans their observed Docker IDs, so concurrent retags cannot change their scanned
bytes. The raw ID subject is retained separately from its observed alias. External
Redis is scanned at its resolved vendor platform digest; a typed local-storage
identity check binds the actual runtime image to that vendor subject. Registry
subjects retain the strict platform-digest contract. Native evidence never claims
registry publication or execution on another architecture.

`config/security/vulnerability-exceptions.json` starts with no exceptions.
Entries require `id`, `package`, exact `installed_version`, explicit `platforms`,
`image_component` (`backend`, `web`, `postgres` or `redis`) and the exact scanner `target`. A disposition
cannot cross image components, environments or package targets. Entries also need
`owner`, `reviewer`, `reason`, `evidence`, `disposition`, `reviewed` and `expires`.
Use ISO dates and an expiry no more than 90 days after review. Evidence should
identify the upstream advisory and the applicable runtime/source constraints.
Version/platform changes do not inherit an older exception.

Example validation, after creating the two complete artifacts from the same
immutable subject:

```bash
python3 scripts/security/image_inventory.py \
  --image ghcr.io/patriksi/threatlens-backend@sha256:ACTUAL_PLATFORM_DIGEST \
  --platform linux/amd64 --scan scan.json --sbom sbom.spdx.json \
  --policy config/security/vulnerability-exceptions.json --output inventory.json
```

The placeholder above must be replaced with a real 64-character digest. A fresh
OS vulnerability assessment requires a current actual-image scan; a Python/npm
lockfile audit alone cannot supply it.

## Four runtime dependencies and three published image families

ThreatLens publishes `threatlens-backend`, `threatlens-web` and
`threatlens-postgres`. PostgreSQL is a first-party maintenance layer with its
own component labels and source materials; app and server versions are separate.
Redis is consumed directly from the official Bookworm index and platform subjects
in [runtime-images.json](../../config/runtime-images.json). It is not copied into
GHCR, assigned ThreatLens app labels or attested as our build. Its license still
governs its use. See [ADR 0011](../architecture/0011-use-upstream-redis.md).

The runtime and recovery cohort still has four members. Redis has a distinct
upstream subject kind, exact index→platform→config linkage, full scan/SPDX and
policy evidence. Upstream findings cannot borrow first-party dispositions.
Explicit upstream advisory inventory also accepts `--upstream-component postgres|redis`
with actual `docker.io/library/...` platform subjects.

The reusable pre-build security call tests the evidence/privacy/promotion tools
and scans repository secrets. All six first-party platform builds and two vendor Redis platform inventories gate
fixable HIGH/CRITICAL findings, retain full JSON/SPDX even on failure, validate
image/architecture/repository identity, and attest only qualified first-party
subjects. Infrastructure source/notice exports are independently checked against
the locked context before their platform digest is made available for promotion.
Weekly/manual inventory resolves all three published families and both pinned
vendor Redis platform subjects. It cannot resolve
yet-unpublished candidates before their first build; candidate gates belong to the
publication build matrix, avoiding a bootstrap dependency on nonexistent tags.
Published/recurring capture uses `capture_image_evidence.py` with the pinned
scanner, an environment stripped of inherited `TRIVY_*`, an explicit empty config
and `/dev/null` ignore file. Both full JSON and SPDX runs explicitly retain all
severities, unfixed findings and package inventory, independently of action
defaults or repository scanner configuration. Registry configuration/platform
linkage and both raw artifacts are verified before the separate policy gate.
The existing blocking publication scan remains in place.

Both smoke lanes run all roles, including PostgreSQL and Redis, on the selected
architecture and execute the isolated retained-state transitions and backup/restore
helper. PostgreSQL retains its pinned same-binary comparison; Redis exercises
actual Alpine→Bookworm→restart→Alpine AOF/queue/authentication/ownership behavior
using its real Compose launcher. Different libc builds are not required to have
identical Redis binary hashes. Runtime matrices select native `ubuntu-latest` AMD64
and `ubuntu-24.04-arm` ARM64 hosts, using the supported
[GitHub runner labels](https://docs.github.com/en/actions/reference/runners/github-hosted-runners)
(verified 2026-12-21). The execution-context helper rejects a mismatch between the
requested platform and observed runner architecture. It records `native-amd64`
or `native-arm64` while leaving hardware qualification false: actual image,
transition and restore checks must pass separately. Redis's ARM64 COW startup
guard remains enabled. Historical QEMU records retain their original scope;
they do not become native execution evidence. Material export alone never
establishes server execution on an architecture.

Promotion revalidates the eight scan/SPDX/policy hashes and build identities
before any write, refuses to overwrite different immutable tags, and records
three owned indexes/platforms plus the immutable external Redis dependency in
`release-set.json`. Vendor evidence is part of the pre-write recovery plan;
promotion never writes an upstream Redis alias. Use those immutable references
as one deployable set. Mutable tags cannot provide a cross-repository atomic
snapshot. Previous aliases for every family are read before writes; uncertain
registry/authentication failures abort instead of being treated as absence. A
read-only preparation step saves every previous alias (including verified
absence), qualified platform digest, evidence hash and intended immutable tag in
`recovery-plan.json`. The pinned artifact action must acknowledge its remote
upload before the mutating step can run. Promotion revalidates the unchanged plan
against current registry state and source evidence; a stale plan aborts before
writes. The acknowledged artifact ID and plan hash are recorded in the journal.

Every potentially mutating request has a local `promotion.json` intent checkpoint
before it executes and a verification checkpoint afterward. Checkpoints replace
JSON atomically and fsync both the file and containing directory. All three owned
index digests and the pinned external dependency are durable before the first
mutable alias write. A checkpoint
failure stops further registry writes, including compensating writes; it requires
manual recovery using the already uploaded snapshot. TERM/INT triggers ordinary
failed-promotion rollback. A second interruption during rollback retains its last
durable intent/status and stops rather than claiming completion.

After a successful alias write or restore, promotion reads the digest
immediately. A previous digest, a missing tag or a transient read failure
allows up to three more reads after delays of one, two and four seconds.
The verifier never repeats the write. It requires the exact target digest
and stops immediately on a third digest, rejected credentials or malformed
content. The journal separates precondition, write and readback failures.
`alias_readbacks` contains only the intended target and observation category.
If rollback still sees the previous value after an attempted write that
could not be verified, `previous_state_unconfirmed` requires manual recovery
using the procedure below.

On partial alias failure, every known previous alias is restored and checked.
Detected concurrent third-party changes are not clobbered. A newly created alias has no
previous digest and cannot safely be removed by deleting a shared manifest;
that incomplete rollback is recorded and publication fails. No shared registry
manifest is deleted. Both successful and failed promotion/rollback records are
retained. Release assets include the verified platform material archives, their
checksums and the immutable release set. Registry reads and tag writes have no
compare-and-swap transaction: external concurrent writers can race between a
precheck and write. Client checks cannot make those operations atomic. The shared
workflow concurrency group coordinates this repository's release runs only.

### Recovery after interrupted promotion

A hard kill, job timeout, host loss or detached registry request can occur after
the server accepts a write but before its verification checkpoint. The latest
local journal/final artifact may then be unavailable. The acknowledged
`four-family-recovery-<run_id>-<run_attempt>` artifact remains the pre-write recovery
source for its configured 30-day retention; archive it durably with release
records if longer recovery retention is required. Never infer that a tag is
unchanged from an absent completion record.

1. Stop release runs and coordinate any other registry writers. Download that
   run's recovery artifact and any retained promotion journal/release set. Check
   the recorded commit/version, repository names, plan hash when available, and
   all six owned platform/evidence subjects and both external Redis subjects against
   the failed run artifacts.
2. Read every live alias and each recorded `:sha-<full commit>` index using
   authenticated registry reads. Verify each candidate index contains exactly the
   plan's two platform digests. If `release-set.json` survived, also require its
   exact index digests. Keep the four immutable references together for deployment;
   an incomplete mutable alias cohort is not a deployable release set.
3. For each alias, compare live digest with its recorded previous digest and the
   verified candidate index. If already previous, leave it unchanged. If it equals
   the candidate and a previous digest exists, record a durable recovery intent,
   reread the alias immediately, then restore only that recorded reference with
   `docker buildx imagetools create --tag <repository>:<alias> <repository>@<previous-digest>`.
   Read the alias again and durably record whether its digest equals previous.
   Stop if any checkpoint fails or a digest differs from both known values;
   investigate the competing change instead of overwriting it.
4. If the previous alias was absent, retain the new alias and report incomplete
   rollback; do not delete the shared manifest. Record unknown/network outcomes
   as uncertain and repeat authenticated reads after requests settle. Archive the
   actual before/after/recovery results before permitting another release.

This procedure requires an operator with registry write authority and the same
external-distribution prerequisites as publication. It does not authorize writes
in a local review session. A repeated read narrows concurrency uncertainty but
cannot remove the registry's lack of conditional writes.

Scanner coverage has limits: Trivy may inventory PGDG packages without mapping
all server advisories, and upstream source-built Redis is not necessarily a
versioned OS package.
Vendor patch/support review and Compose/Docker Dependabot updates remain
necessary. All vendor-unfixed findings remain visible, including the current
Debian libxml2 CRITICAL; passing the fixable gate neither waives it nor proves
application exploitability.

## Infrastructure distribution and corresponding-source gate

Local builds, functional tests and ordinary quality gates remain available. The
publication-only `distribution-readiness` job runs before every platform image
push. Its record is [infrastructure-distribution.json](../../config/releases/infrastructure-distribution.json),
outside the image context. Missing, pending, stale or incomplete records fail
closed; removing Redis publication does not create source-delivery evidence.

The record binds the current infrastructure source lock, the actual public
OCI/GHCR model, distinct release owner and independent reviewer, review date,
license basis, review references and source-delivery references. Owner public-
release authorization and an actual engineering review are recorded as such;
they are not a legal-clearance claim or acceptance of commercial terms.

The PostgreSQL layer retains unchanged gosu/vendor sources, package notices and
build recipes in-image. Its exact APT package sources are delivered separately to
avoid adding about 612 MiB to runtime pulls. Both actual platform package
inventories bind a small build-time coverage manifest; any missing or changed
source tuple/inventory fails the image build. The source bundle contains all
required descriptors/archive members and signed repository snapshots. See
[PostgreSQL source delivery](postgresql-source-delivery.md) for its exact scope,
verification and maintenance procedure. The backend supplement explicitly reuses 65 exact source versions from this
PG archive and supplies its three additional source packages. That relation is
validated against both actual backend inventories; the PG archive alone does not
cover the backend or web image.

A resolved record must also pin the canonical public source asset URL, complete
ZIP SHA-256, byte count and source-manifest identity. Before permitting any binary
push, the gate downloads that asset and both component-specific application
source assets anonymously, verifies complete checksums, exact controls,
signed-metadata/recipe bytes and every source member. The backend shared-PG
identity must equal the PG asset actually verified by that combined gate; two
individually valid but different dependencies cannot substitute for each other. A private,
unavailable, changed or incomplete artifact fails closed. Temporary signed CDN
redirect URLs and credentials are neither recorded nor sent as project tokens.
Do not overwrite or delete a source asset referenced by published binaries;
retain equivalent source access while those binaries remain available.

Backend preferred Python sources and rebuild/replacement instructions are kept
in-image. Its separate APT supplement is identified by
`config/releases/backend-apt-source-access.json`; the web Alpine source archive
is identified by `web/compliance/source-access.json`. Complete source archives,
raw two-platform package evidence and tiny build-time coverage controls are
separate from public-access proof. Build and CI gates reject the relevant package/version, source-origin/commit,
license or required-notice drift instead of silently reusing an older source
set. Backend builds directly bind package/source inventory; the web build also
binds its license and notice controls, with legal-artifact parity checked in CI. Web aports symbolic links are preserved as inert exact Git
link blobs with original modes and reconstruction instructions; archives never
create active links. The six nginx vendor packages retain their separate BSD
notices and are not represented as aports source coverage.

Redis is an upstream dependency. ThreatLens does not select SSPLv1 as a new Redis
redistribution basis or publish a Redis derivative image. The exact
[Redis 7.4.12 license](https://github.com/redis/redis/blob/7.4.12/LICENSE.txt)
still applies to its use/service model. No application license has changed.

## Secret scanning and finding privacy

Gitleaks 8.30.1 is pinned by release archive SHA-256 in the workflow. It is an
MIT-licensed build/review tool, not a shipped application dependency. Trivy is
the existing Apache-2.0 scanner. Review new scanner/tool versions and their
licenses before changing these pins.

The wrapper clears environment-provided scanner configuration, ignores inline
`gitleaks:allow` comments, captures scanner output privately and uploads only
finding coordinates. Secret/Match/commit Message/description values are never
copied into the public artifact. Scanner crashes, missing reports and mismatched
exit statuses are failures, not empty successful scans.

`.gitleaks.toml` extends the complete built-in rule set. Its generic-api-key
exceptions are limited to public generated contract/source hashes and exact
reviewed synthetic values or identifier expressions in specific paths. It does
not exclude the tests/docs trees or turn off a rule. Re-review these exceptions
when scanner rules or source flows change. A synthetic canary must still be
detected after any configuration change.

```bash
python3 scripts/security/secret_scan.py --gitleaks /path/to/verified/gitleaks \
  --base BASE_COMMIT --output /private/evidence/secret-changes.json
python3 scripts/security/secret_scan.py --gitleaks /path/to/verified/gitleaks \
  --history --output /private/evidence/secret-history.json
```

Never paste candidate secret values into issues, CI output or exception files.
Determine whether a finding is real using its source coordinates. Confirmed
credentials need revocation/rotation and owner notification through authorized
channels; hiding a scanner finding does not remediate a disclosed credential.

## Authenticated proxy matrix

`scripts/security/verify_authenticated_proxy.py` operates only on a numeric
loopback HTTP origin with an explicit port and an explicit disposable-fixture
acknowledgment. It ignores proxy environment variables and does not follow
redirects. Use an owned synthetic stack with the default session-cookie names;
the normal deployment teardown must remove that stack even if the probe fails.

Set `ADMIN_EMAIL` and `ADMIN_PASSWORD` from the generated disposable environment
without logging them. The probe creates analyst/viewer accounts and disables
them during cleanup, checks identities and current roles through actual login
cookies, and records only case names/status/header outcomes. No response bodies,
credentials, user IDs or cookie values are written to the evidence file.

```bash
python3 scripts/security/verify_authenticated_proxy.py \
  --base-url http://127.0.0.1:DISPOSABLE_PORT \
  --output /private/evidence/authenticated-proxy.json --disposable-fixture
```

Attach the output to the deployment manifest containing actual image digests,
source revision, proxy configuration and fixture resource/cleanup evidence.
The probe alone does not establish those identities. It must not be pointed at
an existing installation or real provider service.

## Selected verification matrix

The following categories organize selected OWASP ASVS 5.0 requirements; this is a
coverage map, not an ASVS conformance claim. Review the current standard when
adding requirement IDs or changing the intended assurance level.

| Category | Existing/new verification | Scope |
|---|---|---|
| Authentication/session/CSRF | Real proxy matrix, `test_security_surface_api.py`, existing session/OIDC/MFA regressions | Anonymous denial, HttpOnly cookie, missing/wrong CSRF, logout, withdrawn session and new principal. |
| Authorization and source handling | `test_research_api.py`, `test_report_command_authority.py`, `test_mcp_auth_lifecycle.py`, real proxy actors | Owner/current authority/original credential ceilings, actor-role denials, revoked credentials. |
| Sensitive response caching | `test_api_cache_policy.py`, `test_response_cache_policy.py`, real proxy matrix | Success, failures, duplicate headers, conditional denials and stream transfer. Browser query-isolation cases remain in the frontend suite. |
| External tools/untrusted content | `test_research_connectors.py`, HTTPS peer tests, existing MCP/preview tests | Exact HTTPS/schema approval, network/byte/deadline limits and untrusted instructions. Controlled fixtures do not qualify arbitrary remote services. |
| Supply chain/repository privacy | Full scan/SBOM policy and secret-scanner checks | Exact immutable image subjects, all severities, bounded dispositions, sanitized secret findings. |

Generic DAST tooling is supplementary. An unauthenticated spider cannot substitute
for actor, credential, policy and worker-boundary checks. Any future ZAP job must
demonstrate authenticated route coverage and retain only sanitized findings in
the same bounded disposable environment before it becomes a required gate.

## ZAP evaluation — December 20, 2026

The evaluated supplementary route is ZAP's Automation Framework, with JSON or
browser authentication, cookie/session handling and a scoped OpenAPI import.
The current official [authentication guidance](https://www.zaproxy.org/docs/desktop/addons/automation-framework/authentication/)
requires correctly configured authentication verification; its statistics can
prove the scan stayed logged in. [OpenAPI support](https://www.zaproxy.org/docs/desktop/addons/openapi-support/)
allows a target/context/user override and respects excluded endpoints, but its
message limit is soft when redirects occur. The
[session header integration](https://www.zaproxy.org/docs/desktop/addons/authentication-helper/session-header/)
can derive headers from login JSON, which could model ThreatLens's CSRF header.

Decision: require the actual actor/proxy regression lane in this increment;
do not add an unauthenticated spider and label it authenticated coverage. A
supplementary ZAP job would need a digest-pinned reviewed image/add-on set, a
verified logged-in identity before and after each read-only import, an explicit
route/method allowlist, owned synthetic IDs and no outbound provider/connector
access. Mutation and worker-triggering endpoints need separate bounded fixtures;
all raw messages/cookies must remain private and public findings sanitized.
These tool capabilities were evaluated from primary documentation; no ZAP scan
or exhaustive ASVS/penetration-test certification is claimed. Existing negative
security tests and the synthetic proxy matrix remain the implemented recurring
gates, with their actual scope and independent review recorded separately.
