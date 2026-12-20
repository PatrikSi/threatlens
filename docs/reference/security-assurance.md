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
re-run the selected authenticated regressions and inventory all four published
backend/web amd64/arm64 subjects. Regular full quality gates already execute the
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
digest. Native mode requires a local ThreatLens backend/web tag, matching scan
image ID/architecture/OS/component label, and an SPDX root OCI package binding
that exact image ID and architecture. Registry subjects retain the strict
platform-digest contract. Native evidence never claims registry publication or
an executed test on another architecture.

`config/security/vulnerability-exceptions.json` starts with no exceptions.
Entries require `id`, `package`, exact `installed_version`, explicit `platforms`,
`image_component` (`backend` or `web`) and the exact scanner `target`. A disposition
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
