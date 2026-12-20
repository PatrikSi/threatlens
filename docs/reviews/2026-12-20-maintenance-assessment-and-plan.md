# Maintenance, security and performance assessment — 2026-12-20

Implementation progress and current qualification are tracked in the
[implementation ledger](2026-12-20-maintenance-implementation.md). This document
preserves the original assessment and proposed acceptance criteria.

## Decision summary

Plan the next push around four workstreams: dependency hygiene, security
assurance, measured loading/query improvements, and targeted technical-debt
reduction. Start with reproducible environments and current security findings;
establish performance baselines before changing caching or query contracts.

Reviewed application: **2.2.0**, `f7e1f5897e7ef3dc5f665bd191aedf7fdd647eda`.
Read-only GitHub checks confirm that remote `main` matches this revision. Its
[December 3 publication workflow](https://github.com/PatrikSi/threatlens/actions/runs/47156799733)
passed. That historical pass does not replace today's advisory checks or qualify
future changes. This assessment changes documentation only; implementation,
repository settings, version changes and deployment remain future work.

Three separate reviewers assessed dependencies, security, and performance. The
coordinator assessed maintainability and reconciled the plan. No managed-SOC
product profile applies to ThreatLens. Team features and new intelligence
features remain separate from this maintenance push.

## Current evidence

| Area | Observed result | Qualification |
|---|---|---|
| Python runtime lock | Strict audit of all 96 pinned packages: zero known vulnerabilities, exit 0. | Lockfile audit, not a fresh image/OS scan. |
| Frontend production dependency graph | `npm audit --package-lock-only --omit=dev`: zero findings, exit 0. | Registry advisory check, not a browser or application penetration test. |
| Complete frontend dependency graph | One LOW development-only finding: locked `minimatch` 11.0.8; audit exit 1. | Patched from 11.0.10; [GHSA-3924-r96c-gp9w](https://github.com/advisories/GHSA-3924-r96c-gp9w). Current audit policy gates HIGH and above. |
| Existing local Python environment | 178 advisory/package findings across 20 installed packages; materially different from tracked pins. | Development-environment drift; these findings do not describe the published runtime. Preserve it until a replacement is verified. |
| Pending upgrades | Backend PR #54 proposes 47 updates; frontend PR #50 proposes 20. Both fail dependency installation. | Verified conflicts, not failing application tests: see below. |
| Repository security settings | Secret scanning, push protection, validity checks and Dependabot security updates report disabled. | Read-only live repository metadata. The vulnerability-alert endpoint separately returned HTTP 403; complete hosted alert visibility is unavailable. |
| CodeQL backlog | Ten open high-labeled alerts on the reviewed revision; every number has an existing recorded disposition. | Existing reviewed flows/test fixtures, not ten newly established vulnerabilities. Revalidation and GitHub disposition reconciliation remain work. |
| Maintainability | Source-size gate passes for 1,057 production files; Python Ruff checks pass. There are 27 backend modules of at least 1,000 lines. | Static checks and AST inventory only. Large size is a prioritization signal, not proof of a defect. |
| Loading/capacity | Concrete query, polling and transfer opportunities; no current browser-vitals baseline. | Existing local `web/dist` is from November 15 and cannot qualify 2.2.0. Production traffic/hardware targets remain unknown. |

Exact commands, input hashes, outcomes and limitations are retained in the
[assessment summary](evidence/2026-12-20-maintenance-assessment/summary.json).

## Workstream A — dependencies and reproducibility

**A1 — P1: replace the drifted review environment.** Create an isolated development
environment from the tracked runtime/development/SDK requirements. Audit both the
resolved environment and runtime lock, record interpreter/tool versions and input
hashes, and use that environment for subsequent test evidence. Preserve the old
environment and the user's untracked `backend/uv.lock`; it is not the project's
runtime dependency authority. Add a diagnostic that reports pin/environment
drift before a review rather than silently testing a different graph.

**A2 — P2: clear the confirmed frontend advisory.** Refresh the compatible
`minimatch` resolution, run lint/types/unit/build/bundle smoke and the full npm
audit, and regenerate affected dependency/legal inventories. The override in
[`web/package.json:54`](../../web/package.json#L54) already allows patched 11.x
versions; investigate resolution before adding another override.

**A3 — P2: update compatible dependency families in coherent increments.** Split
patch/minor updates, coupled framework/toolchain updates, and major migrations.
Resolve the current failures first:

- [Backend PR #54](https://github.com/PatrikSi/threatlens/pull/54): proposed
  `python-dateutil` 4.0.0 conflicts with Celery 5.7.0's 2.9.0.post0 requirement.
  [Failing installation job](https://github.com/PatrikSi/threatlens/actions/runs/50487206635/job/155781733895).
- [Frontend PR #50](https://github.com/PatrikSi/threatlens/pull/50): TypeScript
  7.0.2 exceeds typescript-eslint 8.75.0's `>=4.8.4 <6.1.0` peer range.
  [Failing installation job](https://github.com/PatrikSi/threatlens/actions/runs/48973840034/job/150630566470).

Re-resolve against current registries at implementation time: available patches
already exceed some PR proposals. Keep resolver constraints intact; forced or
legacy peer resolution would hide these compatibility problems. Update
Dependabot grouping to keep incompatible major upgrades out of routine batches.

**A4 — P2: refresh images and assess runtime migrations separately.** Review the
[nginx patch proposal #53](https://github.com/PatrikSi/threatlens/pull/53), current
same-line Python/Node patches, database/Redis images and scanner/action pins.
Qualify optional [Node 26 #52](https://github.com/PatrikSi/threatlens/pull/52) and
[Python 3.15 #48](https://github.com/PatrikSi/threatlens/pull/48) as distinct
compatibility changes. Node 22 remains LTS according to the
[official release table](https://nodejs.org/en/about/previous-releases), checked
December 20; a major jump is not required merely because a newer major exists.
Python migration must also update installer-removal paths and dependency/runtime
inventory checks in `docker/backend.Dockerfile`, not just its `FROM` line.

**Acceptance:** reproducible clean installation; strict runtime, development and
SDK audits; no unresolved confirmed HIGH/CRITICAL finding; explicit owner,
rationale and review date for any accepted lower-severity or unfixed advisory;
matching inventories/licenses and real amd64/arm64 image checks. Keep clean
runtime findings separate from development and operating-system findings.

## Workstream B — security assurance and hardening

No newly confirmed high-severity application vulnerability was established by
this bounded source review. The highest-value work improves recurring assurance
and closes specific policy inconsistencies.

**B1 — P1: improve repository security signal.** Enable available secret scanning,
push protection and security-update automation through repository settings.
Add a pinned secret-scanning check for changes and a separately scoped historical
review; findings must not copy secret values into artifacts. Revalidate the ten
open CodeQL alerts against current source and reconcile their GitHub dispositions
using the [existing triage record](2026-10-09-codeql-triage.md). Reviewers must
confirm each flow before closing it. Retain the current full-language analyses
and gate new actionable fingerprints.

**B2 — P2: make authenticated HTTP cache policy explicit.** Ordinary item,
research and report responses generally lack explicit cache policy, while auth,
MCP and exports already set `no-store`. The
[`/api/v1` proxy](../../web/nginx/default.conf.template#L66) passes upstream
headers unchanged. Define a central sensitive-response default, with documented
exceptions for public immutable assets. Test success, denial, validation error,
redirect, download and conditional-response paths through the actual proxy.
This is a source-verified consistency gap; no cache leak was reproduced.

**B3 — P2: retain full supply-chain evidence.** Current
[image scans](../../.github/workflows/publish-images.yml#L128) gate fixable
HIGH/CRITICAL findings with `ignore-unfixed: true`. Keep that gate and add
machine-readable all-severity/unfixed inventories with expiring triage entries.
Generate SPDX or CycloneDX SBOMs per exact platform digest; the build currently
sets `sbom: false`, while separate provenance attestations already exist. Reuse
existing runtime/legal inventories and verify agreement rather than create a
competing package authority. Schedule advisory/image rechecks independently of
application commits.

**B4 — P2: create an authenticated security test lane.** Map applicable
[OWASP ASVS 5.0.0](https://asvs.owasp.org/) requirements to existing tests, then
fill missing end-to-end coverage. Existing negative tests are extensive; reuse
them instead of duplicating assertions. Run any active scanner only in a
disposable synthetic deployment with explicit hosts, actors, rate limits and
cleanup. Evaluate a pinned ZAP automation job after confirming its authentication
and OpenAPI coverage; treat it as supplementary to application-specific tests.

| Test group | Required outcomes |
|---|---|
| Authentication/session | CSRF, cookie, OIDC replay, MFA/recovery, rate limiting, CORS/Host and trusted-proxy cases remain enforced through the real proxy. |
| Authorization | Owner/non-owner, viewer/analyst/admin/custom role, token/service account/MCP delegation, revoked/expired credential and original scope-ceiling cases deny unauthorized reads/actions. |
| Access changes and caching | Logout/login as another principal, multiple tabs, browser history, delayed responses, permission withdrawal/reclassification and failed/304 reads cannot reuse authority from old results. |
| AI and outbound MCP | Controlled HTTPS/tool fixtures cover private-network resolution, redirects, schema/approval changes, oversized/slow responses and malicious source/tool instructions; no unapproved I/O or credential forwarding. |
| Deployment/privacy | Request limits, sanitized errors/logs, security headers, private artifacts and least-privilege runtime behavior survive image and proxy changes. |

Existing anchors include `test_research_api.py`, `test_research_connectors.py`,
`test_mcp_auth_lifecycle.py`, `test_report_command_authority.py`, and
`test_security_surface_api.py`. Map each planned case to existing coverage before
deciding which new test is necessary.

**Acceptance:** no unresolved confirmed critical/high issue; every scanner
finding has current evidence and disposition; authorization/session/cache
regressions pass against final images; evidence identifies the tested revision,
digests and synthetic environment. Obtain independent final security review.

## Workstream C — loading, queries and safe caching

Existing optimizations are real: routes use `React.lazy`; hashed assets have
one-year immutable caching; HTML is `no-store`; session-specific React Query
clients have a 30-second freshness default and are retired on session change.
Feed fetches already send conditional ETag/Last-Modified requests. Preserve these
controls and the browser read-authority protections.

**C1 — P2: establish a repeatable baseline and budgets.** Build the exact baseline
revision in disposable infrastructure. Measure cold login/dashboard, warm
navigation, reporting library/detail, research history/detail and statistics.
Include ordinary and maximum 12-panel dashboards. Extend the existing
[capacity comparison tooling](../reference/capacity-baseline.md) with browser
measurements, not a second unrelated load framework.

Proposed synthetic scenarios are 10,000 and 100,000 retained articles, realistic
text/source skew, and 1/5/20 simultaneous readers, plus background ingestion and
export/AI contention. These are test scenarios, not supported product limits.
Record CPU/network profiles, hardware, cgroups, topology, corpus and source/image
hashes. Start with the small scenario and resource checks before larger runs.

Capture navigation/API p50/p95, request waterfall/count, compressed bytes, JS
execution/long tasks, SQL statement counts and `EXPLAIN (ANALYZE, BUFFERS)` on
synthetic data, database pool/lock wait, worker age/drain rate, memory and error
outcomes. Report insufficient sample counts as inconclusive. Proposed browser
objectives are p75 LCP <=2.5 seconds, INP <=200 ms and CLS <=0.1, segmented by
device class, following [Web Vitals guidance](https://web.dev/articles/vitals).
Lab workflow timings are separate from field Web Vitals qualification. Set API,
bundle and regression budgets after the first baseline; none are measured today.

**C2 — P2: reduce transfer and unnecessary requests.** The bundled
[`nginx.conf`](../../web/nginx/nginx.conf#L11) has no gzip/Brotli configuration.
Evaluate build-time precompression or conservative gzip for public hashed
JS/CSS/SVG assets, verifying `Content-Encoding`, `Vary`, bytes saved and CPU.
Keep private API compression outside this initial change. Add compressed bundle
budgets to the existing production-bundle smoke lane before further chunking.

The [report library](../../web/src/pages/useReportLibrary.ts#L44) polls every
10 seconds even for settled historical lists. Use active-job-aware intervals and
visible/focus/manual refresh behavior. Preserve the existing access-withdrawal
and action-authority guarantees; default query focus refetch is currently off,
so a polling reduction needs an explicit replacement freshness policy.

**C3 — P2: optimize proven database hot paths.**

- [`items.py:256`](../../backend/app/api/routes/items.py#L256) performs exact
  count plus offset pagination on every list request. Measure count/deep-page
  costs; implement an additive cursor/count-free path if justified, preserving
  legacy filtering and pagination contracts.
- [`stats.py:95`](../../backend/app/api/routes/stats.py#L95) overview executes
  six direct queries plus a seventh top-domain aggregate when enabled, excluding
  authorization/dependency queries. These include broad aggregates and all
  accessible feed rows.
  [`StatsPage`](../../web/src/pages/StatsPage.tsx#L100) launches a feed catalogue
  and four statistics reads. Consolidate repeated scans, bound per-feed response
  size and share equivalent reads where measurements justify it.
- Existing trigram and published/first-seen expression indexes are present in
  [`item.py:84`](../../backend/app/models/item.py#L84). Add or change indexes only
  after inspecting plans and measuring write/migration cost.

**C4 — P2, dependent on B2/C1/C3: introduce selective result caching only where
query work remains expensive.** Statistics have no application result cache
today. Define authenticated actor/authority and policy revision, normalized
filters and relevant data revision/freshness in the cache contract. Authorize
before lookup and preserve current read fences. Bound TTL, entry count, bytes
and compute concurrency; add stampede protection and hit/miss/compute metrics.
Test deletion, reclassification, grant withdrawal, ingest/update invalidation,
stale completion, Redis failure and multiple API replicas. TTL alone does not
authorize stale results. A cache outage may fall back to bounded authorized
computation; unavailable mandatory authorization must fail closed.

**Acceptance:** comparable baseline/candidate measurements show the intended
improvement without moving work into memory, lock waits or worker backlog;
compressed asset and agreed API/bundle budgets pass; policy/cross-principal
regressions pass; overload remains bounded. Preserve the previous immutable
images and a safe cache-disable/bypass rollback path. Obtain independent
performance and security review of final caching changes.

## Workstream D — technical debt and engineering feedback

**D1 — P2: refactor high-change orchestration boundaries.** The 1,200-line source
cap and complexity limit 25 currently pass, but several modules approach the
cap. AST inspection identifies the 400-line `run_ai_json_request` at
[`ai_request_runtime.py:81`](../../backend/app/services/ai_request_runtime.py#L81)
and the 227-line report orchestration function at
[`report_generation.py:74`](../../backend/app/services/report_generation.py#L74).
Extract cohesive state transitions, typed request/results and provider/execution
adapters without changing receipt, transaction, authorization or retry semantics.
Then address `integration_processors.py` and `integration_maintenance.py` using
the same evidence-driven process. File splitting alone is not the acceptance
criterion; reduce responsibilities and make ordering invariants explicit.

**D2 — P2: strengthen boundary typing incrementally.** Python currently has Ruff
and runtime tests, with no configured mypy/pyright gate found. Pilot one checker
on shared provider, research/MCP and report command contracts; replace opaque
callback shapes with explicit protocols where useful. Establish a bounded new
code gate, then expand by module. Preserve intentional public compatibility
re-exports until callers and regression coverage establish safe removal.

**D3 — P2: shorten reliable test feedback.** The December 3 hosted backend run
reported 5,210 passed and five skipped in 22m53s; the current pytest step has a
25-minute timeout. Capture slow-test durations in the clean environment and
separate deterministic fast checks from service/integration lanes with the same
overall selection and coverage guarantees. Any parallel shards need independent
PostgreSQL/Redis state and bounded aggregate resource use. Preserve the prior
full-suite PostgreSQL OOM regression and avoid hiding order dependence by only
running isolated tests. Compare counts/collection IDs and combine coverage.

**D4 — P2: reconcile release evidence and ownership.** Some source documents
still say hosted release gates are pending although the December 3 publication
passed. Preserve historical checkpoints and add an explicit current closure
pointer. Keep a single source/revision/evidence ledger, dependency authority and
operator procedure. Add owners/review dates for scanner exceptions and cache
contracts so the next review can distinguish current state from history.

**Acceptance:** unchanged API/worker/provider behavior under characterization
and negative tests; no weakening of size/complexity/coverage gates; scoped type
checks pass; full test selection remains represented; new feedback times and
resource use are recorded. Review final security-sensitive refactors with an
independent reviewer and keep them separate from optimization commits.

## Delivery order and release gates

| Stage | Work | Prerequisites / reviewable result |
|---|---|---|
| 0 | A1 plus C1 test/environment definition | Clean audited environment; frozen baseline inputs and approved synthetic workload. |
| 1 | A2/A3 compatible security/patch updates; B1/B2 | Resolved dependency PR conflicts; current scanner dispositions; explicit HTTP cache policy and regressions. |
| 2 | A4 image refresh, B3/B4, C1 measurements | Refreshed inventories/SBOM/scan evidence, authenticated security matrix, actual loading/query baseline. Runtime major migrations remain separate increments. |
| 3 | C2/C3, then justified C4 | Measured transfer/poll/query changes; cache design reviewed before implementation; paired before/after results. |
| 4 | D1–D4 | Behavior-preserving refactors, scoped typing, reliable CI improvements and current documentation. |
| 5 | Final integrated qualification | Independent final security/performance/test reviews, clean audits, full backend/frontend/browser/MCP/migration checks, native image inventory and both-platform exact-digest smoke gates. |

Security/dependency and frontend/query work can proceed in parallel after stage 0
with explicit file ownership. Serialize shared manifests, authorization/cache
contracts and release changes. Keep each tested increment in a plain imperative
commit authored and committed by `Patrik <patrik@local>`.

Routine correctness tests remain required throughout. Any active security or
sustained performance campaign needs a specified isolated environment, target
allowlist, resource ceiling and cleanup plan; this assessment has not executed
one. Real external MCP/provider, production ingress/hardware and independent
disaster-recovery qualification remain distinct from controlled local fixtures.

Choose the release version after scope settles: **2.2.1** fits compatible fixes,
dependency refreshes and internal performance work; **2.3.0** fits new supported
user-facing capabilities or additive public contracts. Apply the existing
[release process](../reference/release-process.md), and bump only after final
gate evidence is available. The next executable step is A1: establish the clean
review environment, then resolve the compatible frontend advisory and the two
dependency batch conflicts.

## Boundaries

This is an assessment and implementation plan, not a production-readiness or
zero-vulnerability claim. No fresh OS/image scan, clean resolved development/SDK
audit, browser timing run, live provider evaluation, active security campaign or
sustained load test was performed today. Production workload, hardware and
latency objectives remain unknown. Existing untracked files, environments,
running deployments, remote settings and authentication were preserved.
