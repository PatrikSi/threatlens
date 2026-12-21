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
re-run the selected authenticated regressions and inventory all eight published
backend/web/postgres/redis amd64/arm64 subjects. Regular full quality gates already execute the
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
SPDX inventory for each exact platform digest before promotion, retaining both
as build artifacts and publishing an SBOM attestation. Required secret scanning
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
digest. Native mode requires a local first-party family tag, matching scan
image ID/architecture/OS/component labels, and an SPDX root OCI package binding
that exact image ID and architecture. The four-family collector inspects each
tag once and scans only that observed Docker ID, so concurrent retags cannot
change the scanned bytes. The raw ID scan subject is retained separately from
the observed alias. Registry subjects retain the strict
platform-digest contract. Native evidence never claims registry publication or
an executed test on another architecture.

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

## Four-family release chain and rollback

The published families are `threatlens-backend`, `threatlens-web`,
`threatlens-postgres` and `threatlens-redis`. PostgreSQL/Redis are first-party thin
security-maintenance images, with their own component labels and source bundles;
they are not represented as vendor-built images. App version and server version
are separate fields. Explicit upstream advisory inventory uses
`--upstream-component postgres|redis` with the actual `docker.io/library/...`
platform digest and a distinct upstream subject kind. Upstream findings cannot
borrow a first-party disposition, and no vendor image is attested under our name.

The reusable pre-build security call tests the evidence/privacy/promotion tools
and scans repository secrets. All eight candidate platform builds separately gate
fixable HIGH/CRITICAL findings, retain full JSON/SPDX even on failure, validate
image/architecture/repository identity, and attest only qualified first-party
subjects. Infrastructure source/notice exports are independently checked against
the locked context before their platform digest is made available for promotion.
Weekly/manual inventory resolves all four published families. It cannot resolve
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
architecture and execute the isolated upstream→maintained→rollback persistence
and backup/restore helper. Runtime matrices select native `ubuntu-latest` AMD64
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
before any write, refuses to overwrite different immutable tags, and records the
four exact indexes/platforms in `release-set.json`. Use those immutable references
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
JSON atomically and fsync both the file and containing directory. All four desired
index digests are durable before the first mutable alias write. A checkpoint
failure stops further registry writes, including compensating writes; it requires
manual recovery using the already uploaded snapshot. TERM/INT triggers ordinary
failed-promotion rollback. A second interruption during rollback retains its last
durable intent/status and stops rather than claiming completion.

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
   all eight qualified platform/evidence digests against the failed run artifacts.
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
all server advisories, and source-built Redis is not a versioned apk package.
Vendor patch/support review and Compose/Docker Dependabot updates remain
necessary. All vendor-unfixed findings remain visible, including the current
Debian libxml2 CRITICAL; passing the fixable gate neither waives it nor proves
application exploitability.

## External distribution remains blocked pending owner disposition

Local builds, functional tests and ordinary quality gates remain available.
The publication-only `distribution-readiness` job runs before any platform image
push. Its separate record is
`config/releases/infrastructure-distribution.json`, outside the frozen image
context. The checked-in disposition is honestly `pending`; no owner/reviewer,
license choice or legal approval has been fabricated.

To satisfy this engineering prerequisite, the actual release owner must record
`disposition: resolved`, the exact current `sources_lock_sha256`, distinct owner
and reviewer identities, `delivery_model: public-oci-images-via-ghcr`, the actual
ISO review date, a documented `license_basis`,
nonempty `evidence` references and `source_delivery_references`. Missing, pending,
stale or incomplete records fail closed. Credential-bearing or temporary signed
URLs must not be used as evidence references. A complete record verifies an
engineering prerequisite; the tool does not determine legal rights or accept
terms on someone's behalf. The evidence and source-delivery references must
address that actual public OCI/GHCR delivery model; a private-test review is not
a distribution disposition. The tool does not probe those referenced documents.

Redis retains both exact RSALv2/SSPLv1 alternatives and its contribution/dependency
notices. The exact [Redis7.4.12 license](https://github.com/redis/redis/blob/7.4.12/LICENSE.txt)
contains redistribution and service restrictions/source requirements. Before
external distribution or third-party service use, the owner must resolve the
actual delivery model, corresponding-source/build-material availability and OS
package obligations. An SBOM, source URL or short-lived CI artifact alone does not
discharge those obligations. The source bundle and persistent release assets
prepare the engineering materials; they are not legal clearance or a change to
the project's license. See [infrastructure materials](../../docker/infrastructure/README.md).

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
