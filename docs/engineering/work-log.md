# Engineering work log

## 2026-12-02 — AI research and expanded MCP

Base: `845f37b2`; working branch: `expand-ai-research`.

The user authorized the complete staged implementation: expanded research reads,
permissioned report-draft commands, native research assistant and approved
outbound MCP integrations, with tested commits and independent final reviews.
ADR 0009 records scope, ownership, trust and recovery contracts. The broader
source-ingestion roadmap is separate from this MCP/research implementation.

Source inspection identified reusable report evidence/library services, durable
AI dispatch/attempt receipts, source-policy fences and provider accounting.
Current MCP grants and dispatch are read-only; mutations need explicit new
authority and a separate transaction path. Existing provider binding, lineage,
recovery and restore quarantine must recognize research explicitly.

Parallel ownership: one agent implements MCP research reads; another extracts
shared report commands and credential-bound draft authority; a frontend agent
implements the native research workspace. The main agent owns research models,
runtime, outbound integrations and shared wiring. Final reviews must be done
by agents who did not author the reviewed unit.

No new runtime checks have passed at this checkpoint. Existing untracked
`backend/uv.lock`, `backups/`, deployment environment, running product containers,
remotes and global Git configuration are preserved. No push or deployment has
been performed for this feature branch.

Next: land and verify the additive read catalogue, implement the durable native
research contract and draft authority, then qualify all four stages together.

### Stage 1 — additive report research reads

Implemented report search, retained source-evidence pagination and complete
section pagination in the MCP schema/dispatch/read adapters. Existing nine
tools and v1 cursors remain compatible; new report cursors bind tool scope,
credential, policy, filters and editorial/content revisions. Source, publication
state, freshness and truncation remain explicit. Changed paths are the four
existing MCP schema/read/dispatch modules, new `mcp_report_reads.py`, and
`tests/integration/test_mcp_research_reads.py`.

The private Python environment ran `pytest` on the new integration file plus
`test_mcp_read_service.py`, `test_mcp_read_contracts.py` and
`test_mcp_evidence_cursor_contracts.py`: **83 passed, zero failed/errors/skips**,
11.47 seconds, exit 0. Ruff, compilation and diff checks pass. Logs/JUnit are in
private evidence directory `research-20261202-845f37b2`. Ordinary fixture
teardown completed; Docker state was not independently inspected. This is
focused service/contract validation, not a hosted-client qualification.

Main-agent source review found no blocking issue in this increment. A separate
final review remains required; internal report-library cursor coupling and
remote database maximum-page latency remain explicit limitations. Next: finish
HTTP/SDK catalogue regressions and docs, then validate credential-bound report
commands and the native research runtime. Other stages remain incomplete.

### Stage 2 — credential-bound report commands and transport qualification

Added the explicit `write:mcp` consent/scope and default-off command gate,
shared report acceptance and sealed originating credential authority, forced
review/no-delivery policy, idempotent draft acceptance and credential-scoped
job status. OAuth write consent is explicit; existing read consent stays read
only. MCP command acceptance commits separately from its freshly authorized
response transaction. Shared article filters and the trusted native read adapter
are additive. Changed MCP routes, schemas, dispatch/read/access/OAuth services,
configuration, Compose forwarding, MCP documentation and focused tests; added
`mcp_commands.py`, `report_commands.py`, `report_command_authority.py` and tests.

Focused SDK environment (MCP SDK 2.3.0): **201 passed, no skips**, exit 0.
A real disposable nginx/Uvicorn proxy passed both protocol versions, OAuth
consent/PKCE/replay/audience, official SDK auto/legacy, revocation and cleanup.
The initial proxy attempt failed before provisioning because its default local
image was unavailable; retry used explicitly existing reviewed backend/web
images with current source mounted read only. Evidence: private
`research-20261202-845f37b2/mcp-stage2-*`. Shared report-command tests separately
passed **62 tests**. Reporting configuration is synthetic in command tests;
these checks do not claim paid provider execution or hosted-client generation.

### Stages 3–4 — implementation and integrated qualification in progress

Native models/migration, owner API, encrypted bounded source/authority/artifact
stores, explicit research provider lineage, durable planner receipts/outbox,
worker/cancellation/recovery integration and UI are implemented but not yet
fully qualified. Approved outbound MCP administration/client/tool-schema grants
are also being integrated. Session history is paged; terminal owner history can
be deleted. AI history pruning retains referenced research task rows. Restore
quarantine blocks active research, completes workflow dispatches and removes
outbound connector credentials/approvals. Key inventory includes research and
sealed report-command credentials; ordinary AI projections redact the latter.

First integrated backend run: **55 passed, 3 failed**, no skips. Two failures
were test-owned committed AI rows surviving fixture cleanup; teardown is fixed.
The third test injected revocation at a hardcoded commit count; it now waits
for an actual durable reservation. No result has been relabeled a pass before
rerunning. A prior collection attempt failed route attestation; explicit raw
UUID route paths are now recorded. Root API acceptance checks passed in that
integrated run. Native provider behavior uses controlled fixtures, not a paid
service. Source review additionally bounded acceptance metadata/storage, made
report source selection occur in SQL before limits, and made cancellation
return only owner status after evidence withdrawal.

Remaining gates: focused reruns including migration parity, connector tests,
full affected backend/frontend suites, browser/API/worker integration,
independent review of the final combined revision, verified operator/API docs
and coherent commits. No push, version release or deployment occurred.

The next coherent commit contains the shared bounded article filters, compatible
v1 cursor binding, trusted native read adapter and reserved research/MCP command
permission catalogue. Its seven MCP source/test files are covered by the 201-test
SDK run above and the native helper's positive/revoked-credential regressions.
This commit does not expose the unfinished native workspace or command routes;
their implementation remains in the working tree for integrated validation.

### Integrated qualification checkpoint

The grouped backend follow-up passed **179 tests, zero skips/failures/errors**
(`research-final-focused5.log/xml`, 56.472 seconds pytest, exit 0). This includes
native/provider/source/credential boundaries, known paid completion settlement
across cancellation/deadline expiry, original personal/delegated report grants,
prepared planner slots, external-only research, returned-evidence classification,
cross-tool label ceilings, exact approval revisions, real TLS for both MCP eras,
migration parity/downgrade guard and packaged restore SQL. The preceding group
had 173 passes with test-fixture/import/teardown failures; those logs are retained.
Independent reviews identified and verified fixes for baseline live-feed fencing,
post-commit credential reauthorization and partially missing encrypted state.

Frontend evidence: 12 new browser scenarios passed across Chromium, Firefox and
WebKit with synthetic API controls, including accessibility, mobile overflow,
citations, explicit approvals and owner cancellation after source withdrawal.
The full frontend suite passed **1,804 tests across 216 files** after updating
catalogue expectations for the new modules. Small capability-refresh/label UI
follow-ups still need their final checks. These are browser fixture results,
not real-provider or real-worker claims.

The first isolated real API/Redis/Celery research smoke accepted and dispatched
work but stopped at the worker authorization boundary before any provider call.
Its owned containers/networks were cleaned and verified. That integration failure
is being investigated; the overall feature is not release-ready at this checkpoint.

The next commit isolates tested MCP draft consent/commands, shared report
acceptance/authority, ordinary report compatibility, response fencing and consent
copy. Native/outbound runtime and UI stay uncommitted until their complete final
gates, including the actual-stack smoke, pass.

### Research interface qualification

The native research workspace and administrator MCP approval interface are now
verified against the final frontend source manifest (43 files; manifest SHA-256
`91852b397bb7dd748ee9f03c56a100c45b8e7bfda5fd57eecd4f3cf6038dedde`).
Full Vitest: **1,806 passed in 216 files**. Application/browser TypeScript,
full source lint, production build and compiled-bundle login smoke passed.
**12 browser scenarios** passed across Chromium, Firefox and WebKit with
synthetic API controls, zero scoped accessibility violations and no mobile
horizontal overflow. Desktop/mobile evidence and explicit tool approval were
also visually inspected. The existing shared bundle size warning remains.
An independent boundary review matched current source and found no unresolved
material issue (`research-ui-boundary-independent-review.md`, private evidence).

The actual API/Redis/Celery source-mounted smoke subsequently passed article
reads/cited answers, retry and consumed duplicate delivery, in-flight cancellation
and source withdrawal with four controlled HTTPS model requests. The worker
startup failure exposed by earlier attempts is fixed; a subsequent shared router
registry extraction preserves the no-worker-to-HTTP-composition invariant and
passed **64 focused tests**, independently reviewed. A freshly built image still
requires its final smoke; source-mounted execution is not image qualification.

The first complete backend coverage gate finished: **5,085 passed, 32 failed,
5 skipped**, coverage **87.05%** against the 79% floor. Fixture isolation, changed
contract expectations and startup boundaries are being corrected; this is not a
release-ready checkpoint. A further review identified that current external
result classifications must also constrain retained AI provider exchanges and
usage artifacts; the shared access fix and regressions are under validation.
Routine recovery unit gate: **127 tests, 4 explicit opt-in skips**, exit 0;
operations unit gate: **159 tests, 1 opt-in source-loss reconstruction skip**,
exit 0. No skipped container recovery scenario is claimed as executed.

The next commit isolates the fully tested frontend interface. Native runtime,
connector services, migration, final version metadata and operator qualification
remain in progress. No push or deployment has occurred.

### Native execution and external-source boundary checkpoint

The full-suite failures were traced to committed fixture state (two orphaned AI
runs, handling labels and policy revisions), changed route/workspace/RBAC
catalogues, cached test settings and the worker composition dependency boundary.
The original assertions were preserved wherever failure came from fixture state.
Ordered fixture-to-legacy regression: **153 passed**. Shared canonical router
bootstrap/Beat/dependency tests: **64 passed**. Final route/workspace/RBAC and
real HTTP connector lock-order group: **41 passed**, zero skips/failures.
The first concurrent reclassification assertion encountered a safe post-commit
response withdrawal; the final regression checks classification revision advance
separately and barrier-aligns independent updates to expose lock upgrades.

External task lineage now records the connector identity as `research_mcp_result`.
Shared envelope predicates and egress evaluation apply captured and current active
result labels, including inherited usage artifacts and retained provider exchanges.
Malformed source identifiers fail closed via a guarded UUID conversion; connector
primary keys remain usable for indexed lookup. Classification writes acquire IAM
then an exclusive policy fence before the ordinary HTTP context's shared fence,
and advance the policy revision to invalidate stale responses. Focused artifact
and existing data-policy/telemetry regression: **41 passed**. The first independent
review found a dependency-time lock upgrade; the final wrapper fixes it, verified
by actual HTTP concurrency. Final independent source manifest:
`f35b7a4529c4ace22ce57ce76daa1b07e8d46ff1b6c4986d0b85b48689b27617`.

Fixture cleanup, canonical registry bootstrap and the new UI operational-history
disclosure received separate independent source reviews with no unresolved material
finding. A final full backend coverage run is underway on frozen source. Native
feature code is committed as a tested increment; that commit is not a release claim.

Additional actual checks: **121 official MCP SDK/protocol/authenticated HTTP tests
passed, zero skips** in the isolated SDK environment. Runtime lock regeneration
matched exactly. Runtime and installed backend/SDK package audits found no known
vulnerabilities. The frontend audit exposed GHSA-ghv9-86vm-4v8m; the development-only
cross-spawn lock entry is updated to **7.1.2**, with a clean repeat audit. Its exact
MIT license was inspected (SHA-256 `aaa78451b6fecd1b9c4594c796c133c0e90cad100372ff8bc6de615e9ef9adf1`).
The runtime inventory's 114 package/version entries remain unchanged (generator
headers and ordering differ). No Windows execution or broad legal clearance is
claimed. Final frontend regression/build/browser checks are rerunning after this
update. Private tool-only ShellCheck 0.9.0 passed all recovery scripts and bootstrap;
previous incorrect-path and undersized-memory attempts remain recorded as failures.

Next: complete full backend/frontend gates, qualify the exact newly built backend
image with real API/outbox/Redis/Celery execution, verify generated/operator docs,
review the final committed revision and record remaining environment limitations.

### Prepare the 2.2.0 candidate

The new capabilities are additive, gated features, so the candidate advances from
2.1.1 to **2.2.0**. All application/package/build defaults agree. No release tag,
remote push, image promotion or deployment is performed by this preparation.
After the cross-spawn 7.1.2 update and administrator-history disclosure, the full
frontend suite again passed **1,806 tests in 216 files**. Strict CI lint,
application/browser TypeScript, a fresh private production build and compiled
login smoke all passed; the existing shared bundle size warning remains.
The final three-engine research browser rerun is in progress. Full backend pass2
is also in progress on frozen backend source. The next step is exact-image
qualification and final review, not publication.

### Final artifact findings and follow-up

The final frontend run on `6c23a90e` passed all **12 research browser scenarios**
across three engines after correcting only the private harness process allowance.
The earlier WebKit failures are retained. The corrected run reached **284 tasks**
(above the prior 256 limit), with zero process-limit/OOM events and normal browser
exits under the 512 limit. Product source and assertions were unchanged. Final
frontend source manifest: `cf502dac2920c8c9bfd5319ed2ff117ef63a25f693fc6afdd5e3b49409f29802`.
The final mobile screenshot was visually inspected again. Narrative/operator docs
received an independent review, with local link/anchor checks.

The first freshly built 2.2.0 backend image passed exact baked-source verification
(**825 files**, source `1dee6d9c76c8f2bb46ecbc85a571e2dfa411c2b0c50380c2130c8eeee9bd0f2b`),
API version and all five real API/outbox/Redis/Celery scenarios. Four synthetic
HTTPS model requests, zero paid calls. Seven owned containers/two networks were
removed and absence verified. This functional pass is **not final qualification**:
a fresh Trivy 0.76.2 database scan failed on six fixable high OS-package findings:
PAM (four packages), zstd and zlib. Debian's security tracker confirms the fixed
Bookworm versions ([PAM](https://security-tracker.debian.org/tracker/CVE-2025-6020),
[zstd](https://security-tracker.debian.org/tracker/CVE-2026-124851),
[zlib](https://security-tracker.debian.org/tracker/CVE-2026-85091)). The Dockerfile now refreshes installed packages and checks
minimum patched versions; the replacement image still needs build/smoke/scan.

Independent final lifecycle review also identified a downgrade compatibility gap:
deleted native sessions leave operational research task/usage history that the
older app cannot parse. The migration now refuses downgrade while either kind
remains. **Four migration tests passed**, including isolated retained task and
usage regressions. These two new cases were added after full pass2 collection;
they are separate final migration evidence, not invented full-suite coverage.
The normal app/runtime source remains frozen. New image qualification and checked-in
OS/legal artifacts must incorporate this final migration and security refresh.

### Exact-image gate and final source review

The new operator/CI harness requires an explicit expected version in image mode,
pins actual image IDs, verifies OCI/application/API versions and a deterministic
runtime-source fingerprint, and rejects application source overlays. Functional
checks use real local API, PostgreSQL, Redis and Celery with a controlled HTTPS
provider. Cleanup targets only the unique run label and verifies absence. Review
found that a sole cleanup failure could leave a misleading overall pass summary;
the harness now records failure and preserves original errors when both fail.
Operations gate: **160 cases, 159 passed and one explicit opt-in reconstruction
skip**, zero failures. This includes the negative artifact/cleanup regressions.
The root independently reviewed this harness and the final correction.

Final independent native intake/lifecycle review matched the actual final sources,
including the retained-AI-history downgrade guard, with no unresolved finding:
18-file manifest `f96b31af315dd0176fa64d643ffa9f673ba5a26ed3a66b887f10266d075f39c1`.
The final full backend runtime suite and replacement image qualification remain
in progress. The two added migration regressions already passed separately.

### Complete backend runtime gate and read-only web startup

Full backend pass2 completed: **5,125 passed, five explicit skips**, zero failures
or errors, 1,253.90 seconds pytest / 21m12.95s wall. Coverage **87.09%**, reporting
**87.31%**, and every critical module floor passed. The five skips comprise three
optional SDK cases (separately qualified in the 121-test SDK gate) and two harness-only
capacity/recovery workload cases. The final four migration checks passed separately;
two were added after collection. A small final metadata encryption correction is
still being tested and will have separately named final-source evidence.

Fresh web image build and high/critical fixable-vulnerability scan passed. Actual
read-only startup then failed creating `/var/cache/nginx/client_temp`: server-only
temp directives did not override nginx's HTTP-level initialization defaults.
The supported Compose/CI filesystem only grants `/tmp` and generated config tmpfs.
HTTP-level temp paths now use `/tmp`; existing server routing/directives remain.
The actual nginx 1.31.7 image with only this config mounted read-only passed `nginx -t`
under that supported profile (128MiB container). The root independently reviewed
the six-line config change. The replacement web image still needs its two-mode
startup/restart and SPA/proxy/bundle checks; the first image's failed startup is
preserved and is not qualified as production-ready.

### Final research metadata correction

A final self-audit found that an invalid model-proposed tool name could be copied
into the unencrypted step tool identifier before allowlist rejection. Plaintext
metadata now contains only trusted internal names, exact accepted external IDs,
or server constants `answer`/`rejected_tool`. Original proposals/completions stay
encrypted, including rejected names; provider receipt settlement behavior is
unchanged. A regression checks every persisted step column for a sensitive marker,
recovers the original from encrypted state, and verifies exactly one request and
one succeeded receipt. Positive metadata cases cover internal/answer/external tools.

The final affected batch passed **204 tests, zero skips/failures/errors**, pytest
174.812 seconds, on frozen final source. It includes whole native research,
shared request runtime/provider receipt/result contracts/AI integration and MCP
research reads. Whole-backend Ruff passed. Separate independent final patch review
is clear, manifest `00bfe0447e851f8f275dce419505c83909fef407cc9c055ef0dc826a322124be`.
This final batch supplements the preceding full 5,125-pass runtime gate; it is not
reported as a second full-suite run. The hardened backend image must now be rebuilt
from this committed runtime and the final migration guard, then smoked/scanned.

### Final artifact qualification in progress

The replacement web image includes the committed HTTP-level tmpfs fix and passed
both supported filesystem modes in the existing startup verifier: non-root HTTP,
`nginx -t`, and restart. Its pinned image ID is
`sha256:13ec39c29ba769d021f60db5245a41f3a527439282b7e720e7bf47d9bbcfa6dd`.
Fresh Trivy high/critical fixable-vulnerability scan passed with zero findings.
A Docker 29.2.1 diagnostic using a manifest-list SHA plus explicit platform timed
out before assertions; a late owned container was found and removed. The formal
retry used the unique tag with its immutable ID verified before and after.

The first standard CI concurrent smoke completed its semantic workload without
budget/task errors, but **failed teardown** because removal of its owned PostgreSQL
container timed out after 20 seconds. The command exited 1, despite producer metrics
containing `status=passed`; this is not a successful qualification. Its exact owned
scope was verified empty afterward. Other Docker image operations were concurrent;
a serial rerun is planned once build/smoke/scan windows are idle. No production
resource was used or removed. The failed command/metrics remain in private evidence.

### Final secure images and dependency artifacts

The replacement backend built from `3c436562` includes the final runtime/migration
and patched PAM/zstd/zlib versions. Its image ID is
`sha256:9e2b897158770a47c8abc14970c823d56723c7af69a798ccc443c81233c34dcb`.
Exact-image smoke passed all five scenarios with **825 matching runtime files**,
source fingerprint `a22651ee6b9cf487e64a65c12dca17a9ccc9224c84ea4326e6577e86fc4b18c4`,
OCI/application/API version 2.2.0 and zero application source overlays. Four controlled
provider requests, zero paid calls. Seven owned containers/two networks were removed
and absence verified. Fresh Trivy 0.76.2 scans of **both final image IDs** passed:
zero high/critical fixable findings under the unchanged CI policy. This does not
claim no vulnerabilities of any severity or vendor/provider qualification.

The corrected baked web image passed actual SPA/login/research/deep-link serving,
module asset hashes/cache policy, security headers, nginx proxy to an isolated
constant-response upstream, UID 101/config syntax/restart, and JSDOM login against
the extracted production bundle. The separate standard verifier passed both
legacy-writable and supported read-only/tmpfs modes. Earlier private upstream and
port-lookup harness failures were corrected without changing product assertions;
all exact owned containers/networks were cleaned.

Generated references now match the actual image pair: one backend OS inventory
(six package updates) and 12 web OS inventory/metadata records (ten package updates).
Runtime JS/Python package sets and other bundled notice texts remain unchanged;
web package license expressions also remain unchanged. Actual artifact export
read232 backend files and218 web files without starting the application for export.
`python3 scripts/verify_image_dependency_artifacts.py --backend-image <9e2b...> --web-image <13ec...>`
passed every category. The root inspected the exact generated diffs; source notice
text and whitespace were preserved. No new license clearance claim is made.

Next: finish four disposable Docker recovery scenarios, rerun the standard CI
concurrent smoke serially after Docker image operations finish, and execute the
additional direct native-tool evidence tests before final review/checkpoint.

### Final recovery, concurrent smoke and direct-tool evidence

All **four disposable Docker recovery scenarios passed with zero skips** against
final backend image 9e2b897: backup/drill/destructive restore, both offline upgrade
preservation cases, and split-role migration round trip. Actual unittest 181.666s,
exit 0. The image identity was unchanged. Exact owned Compose/drill containers,
networks and volumes were verified absent; no existing deployment was touched.

The serialized standard CI concurrent smoke rerun passed, actual supervisor
**exit 0**, wall 27.52s, with complete synthetic workloads and no task or budget
violations. This is the repository's routine smoke profile, not a production
capacity/campaign claim. The first teardown-timeout failure remains recorded as
failed despite its producer measurement status. No broad performance campaign ran.

Nine additional tests now directly exercise frozen search without scope expansion,
strict arguments and response budgets; selected baseline summary/section evidence,
canonical citations, clipping and editorial revision withdrawal; and bundled
ATT&CK lookup citations, duplicate evidence and retained-source bounds. These use
real database/adapters and no paid model calls. The new tests plus the whole native
runtime passed **38 tests, zero skips/failures/errors** (pytest 33.470s). The unchanged
research-tools module's branch-inclusive coverage measured **86.46%**, closing the
previously missing native bridge positives. No production code change was required.
The root independently reviewed all nine cases; source SHA-256
`4a8e848c49a38db4c624a1eba4c61e051db07cb10bf768e338955771057193ae`.

All four ADR0009 implementation stages and their local functional/security gates
are now complete within the recorded environments. The final source-review ledger
still needs its closing committed-revision check. Hosted CI/ARM64 builds, paid
vendor/hosted MCP-client qualification and production rollout have not been run
for this branch; local controlled-service checks do not substitute for them.
New execution flags remain disabled by default, and no release tag/push/deploy
has occurred. The next step is the final source/evidence consistency check and
checkpoint commit; no required product implementation is being deferred.

### Closing local qualification checkpoint

**Verified in scope:** all four ADR0009 stages are implemented and locally
qualified. The final independent QA audit reviewed committed revision`976affb0`;
production backend bytes remain those built from`3c436562`, and web bytes from
`1767fe53`. All subsequent changes are tests, generated image inventories or
engineering evidence. No material unfinished approved scope, uncovered product
source drift, missing required local gate or overclaimed pass remained.

Final independent ledger SHA-256:
`5f5259391228113b00d658f9a886ff8a98da0e4048ff3414d3f7515e8fe2094f`;
machine drift audit SHA-256:
`e2d57834196d64c82e2b2f58527ec82c12fd4e3a365ebf552f07d6eae217a3e9`.
Private files: `research-20261202-845f37b2/final-qa-evidence-ledger.md` and the
associated command logs/XML/source manifests. The ledger preserves failed attempts
and overlapping test scopes separately. Backend full baseline5,125/5skips;
final metadata204; migration4; native tool/runtime38; official SDK121;
frontend1,806; three-engine research browsers12; Docker recovery4 are not summed.
Final Ruff, compile-only/source-size checks and regenerated API/preview fixture
consistency passed. Both image vulnerability policies and exact packaged
inventory/notice verification passed as recorded above.

Version **2.2.0** is prepared on `expand-ai-research`. Commits use plain imperative
subjects and effective author/committer`Patrik <patrik@local>`. Existing untracked
`backend/uv.lock` and `backups/` were preserved. No production env, deployment,
remote, global configuration or published image tag was changed. No branch push,
release tag, merge, hosted CI/ARM64 qualification or production deployment is
claimed. Paid-provider/hosted MCP-client qualification remains outside the actual
controlled-service evidence. Review the release/enablement guide before rollout;
new execution gates default to disabled. The implementation and local qualification
work is complete; publication/rollout requires separately authorized release work.

## Fresh production-readiness review — 2026-12-03

The new review starts at `89be9b79` on `expand-ai-research`, with three fresh agents
reviewing security/data handling, backend resilience/scalability and UI/API workflows.
The root reviews dependencies, deployment, integration and evidence. Primary skill:
feature-gap-analysis; no SOC product profile applies. Scope and findings are in
[the review report](../reviews/2026-12-03-production-readiness-review.md). Existing
untracked `backend/uv.lock`/`backups/` and production environment/resources are preserved.
Author and committer again resolve to `Patrik <patrik@local>`.

Fresh findings: normal maintenance omits research and its shared stale grace
consumes the maximum accepted research deadline; imported plaintext/faux wrappers
can pass mandatory encryption checks; executable step readers remain permissive;
statistics misattributes research to `other`. Realistic recovery/deadline and strict
worker-state corrections are being implemented with before/after regressions.
A report-permission UI candidate was rejected because canonical write permission
already implies read; only the experimental edits were removed, with failed
hypothesis evidence preserved.

### R05 — Patched HTML-cleaning dependency

The runtime audit failed on lxml-html-clean 0.4.6 for
[GHSA-vfhw-gfwp-vxfj](https://github.com/advisories/GHSA-vfhw-gfwp-vxfj), published to
the advisory database on 2026-12-03. No direct vulnerable application configuration
was established. The exact transitive lock pin is updated to 0.4.7; resolver validation
reproduces the lock byte-for-byte, with no other pin change. A new isolated backend
environment was installed from the complete updated development requirements;
shared earlier review environments remain unchanged. The fixed strict runtime
audit passed. Preview/URL sanitization, article extraction and IoC regressions:
**76 passed, zero skips/failures**, in that new environment. The first attempted
regression command referenced two nonexistent test paths and is recorded as a
collection failure, not a product failure.

The actual 0.4.7 BSD-3-Clause license was read and matches the prior bundled text
byte-for-byte. Packaged inventories/notices will be regenerated from the final
built image before readiness. npm audit is clean. This is a tested dependency
increment, not the overall production-ready conclusion; combined source fixes,
full gates and final independent reviews remain pending.

### R02 — Research statistics attribution

The recognized usage/queue feature tuple now includes `research`; unknown future
features remain `other`. Two new tests failed before the one-line correction.
Afterward **40 tests passed, zero skips/failures/errors**, covering the new cases
and existing provider-usage/telemetry policy integration. The regression checks
research requests/tokens and queue counts separately from unknown types, and
retains current active-label and missing-provenance filtering. The UI already
accepts string feature keys and formats the label correctly; no UI change is
required. The root independently reviewed the exact source/tests. Final combined
source qualification remains pending while R01/R03/R04 are being completed.

### R03/R04 — Mandatory encrypted research state

The positive encryption predicate now requires the versioned ciphertext marker;
legacy wrapper decoding remains separately supported for existing generic stores.
New connector credentials reject raw/faux wrappers before use. Native/report seals
and inventory share the accurate positive predicate; cryptographic decryption still
rejects malformed or wrong-key tokens. Admission regressions: **33 passed**, with
seven failures reproduced before correction. These tests explicitly distinguish
format admission from current-grant authorization; grant sentinels are not reported
as live authorization proofs. The root independently reviewed all three initial
source/test files and legacy behavior preservation.

Every executable research step read now uses a shared strict encrypted-object
reader, including reservation, replay/load/store, native execution, fingerprint
inspection and external-I/O recovery. Nonretryable domain errors block new I/O;
terminal bookkeeping updates status metadata while preserving unreadable original
bytes instead of promoting plaintext into trusted state. Existing paid-result,
cancel and deadline settlement behavior is retained. Before: **22 failures and
two passing controls**. Final affected step/runtime/recovery suite: **69 passed,
zero skips/failures/errors**, with malformed-token and nonobject ciphertext cases.
The separate security reviewer independently checked final source/tests and
inspected actual passing evidence. No UI source change remains from the rejected
report-permission hypothesis.

These are coherent tested security increments; the fresh combined backend gate
is now running in the exact updated dependency environment, alongside expanded
three-engine UI interaction validation. No readiness conclusion is made before
those gates and the final packaged application checks complete.

### R01 — Research deadlines and interrupted delivery

Research now has its own bounded maintenance reconciliation instead of waiting
for the generic 10-minute/one-hour stale grace. Complete worker liveness evidence
can recover a delivery absent for 60 seconds while its original accepted deadline
remains. Missing liveness evidence never authorizes speculative replay. Expired
queued/running work and missing deadlines settle without an AI consumer, releasing
intake limits. Unsafe retained provider outcomes remain blocked. Maintenance skips
task/native rows held by active transactions; a known paid result can finish
settling before expiry blocks further work. Terminal cleanup preserves unreadable
encrypted run/step bytes and original receipts, deadlines and delivery identity.

Changed production files: `ai_ops.py`, `ai_task_settlement.py`, the research model
and new `research_reconciliation.py`; additive migration `0127_research_deadlines`
indexes only active deadlines. Existing migration 0126 remains unchanged. New
reconciliation/migration tests and the current-model parity test cover the chain.
The final affected suite passed **87 tests, zero skips/failures/errors**. Four
realistic interrupted-delivery/deadline cases fail against the original source;
separate-session row-lock tests verify prompt skips and later settlement. The
separate security reviewer independently approved final source/test hashes and
provider receipt lock ownership. Root reviewed the integration and migration.
The full backend branch-coverage gate is running on these frozen bytes in the
updated dependency environment; packaged application checks remain next.

### R06 — Current upgrade and operating instructions

Updated `docs/pages/research.md`, `docs/pages/ai-workflow-recovery.md`,
`docs/reference/data-models.md` and `docs/releases/2.2.0.md` for migration head
`0127_research_deadlines`, original-budget maintenance, strict encrypted checkpoints
and retained unreadable bytes. Existing preview databases at 0126 must also upgrade.
Updated `docs/reference/release-process.md`: the actual backend Dockerfile upgrades
all installed Debian packages and enforces PAM/Zstandard/zlib/PCRE2/Perl minimums;
its previous narrow-upgrade description was obsolete. Root cross-checked these
statements against the final source and Dockerfile; `git diff --check` passes.
No additional automated tests are warranted for these prose corrections.

The frozen full backend gate and expanded browser matrix continue. Operations
unit checks passed **160 tests with one explicit opt-in source-loss test skipped**;
that skip is not a real reconstruction pass. The fresh browser run found an
accessibility-scan timeout under measured container memory reclamation; its trace
and full-engine rerun will determine disposition before readiness. Checked-in
test-fixture network/resource defaults are also being reviewed separately.

### R05 — Final packaged dependency verification

Rebuilt the normal backend Dockerfile with `--pull --no-cache`, version 2.2.0 and
source revision `03729948`. Image ID:
`sha256:6c5942d0918c979d23127ffade07fb24fbdcad0ffb293624164eacaf16c71b98`.
Its 827-file executable/migration/runtime-input fingerprint is
`98a4d70c190815482f897076267485484b086c174870883258103d9c2e1a316b`.
The build's actual API/worker/beat imports pass with runtime dependencies only;
pip/ensurepip are absent. Build elapsed 86.8 seconds. No existing image alias was
replaced. The web image remains the unchanged qualified image
`sha256:13ec39c29ba769d021f60db5245a41f3a527439282b7e720e7bf47d9bbcfa6dd`.

Exported actual packaged artifacts using an owned stopped container and refreshed
only the lxml-html-clean inventory/metadata and versioned license path. Its BSD
notice is byte-identical to the previous version; no OS artifact changed. Both
actual image IDs pass Trivy 0.76.2's fixable HIGH/CRITICAL policy with a freshly
downloaded database. `scripts/verify_image_dependency_artifacts.py` passes for
the exact image pair, including all bundled legal files. These checks are not
legal clearance or a claim that every lower-severity/unfixed advisory is absent.

Fresh frontend full unit gate: **1,806 passed in 216 files**, zero failures;
strict lint, TypeScript app/build-config checks and production build also pass.
Build outputs remain private; the existing distribution was preserved. Fresh
MCP SDK: **119 protocol + two authenticated route cases pass**, no skips, using
MCP 2.3.0 and the updated runtime lock. Strict installed audits of 105 backend
and 113 SDK distributions pass with zero vulnerable or skipped dependencies.
All 165 unique browser interaction cases now pass across three engines; the
initial Firefox accessibility timeout remains recorded separately and was
resolved by a full unchanged-assertion engine rerun under a measured suitable
test-container memory cap. All-product real-server workflows and final image
startup/recovery checks remain in progress.

### R07 — Isolated automatic test services

Changed `backend/tests/conftest.py`: automatic PostgreSQL/Redis services now publish
only ephemeral `127.0.0.1` ports, with 512/128 MiB memory and equal swap limits,
0.5 CPU each, and 128/64 PID limits. Previously these synthetic services exposed
known/default authentication on all IPv4/IPv6 interfaces without resource caps.
Explicitly supplied test URLs retain their existing contract. No deployment
configuration changed. Separate security review approved the candidate and actual
file SHA `c65127bf45b916846b31ab86b2351c179fb220ff8017e06dd50ca890ba1bb499`.

The original frozen full backend gate completed first: **5,210 passed, five
skipped, zero failures/errors**, with all 1,304 source hashes unchanged. Its old
daemon fixture cap/binding limitations are explicitly retained in the evidence.
After the fixture-only correction, **two real SDK HTTP cases passed, zero skips**.
A private observer forwarded the source Docker arguments unchanged, checked
actual localhost bindings and every configured limit, and recorded the two full
container IDs. Root and the separate reviewer independently verified both IDs
absent after cleanup. Backend-config Ruff and diff checks pass. Runtime source
and the full suite's assertions remain unchanged; the full gate is not relabeled
as a run under the later fixture limits.

The coverage gate passed at **87.1863% combined statement/branch coverage** with
branch collection enabled, including every critical floor (reporting 87.38%).
Branch-only coverage is **75.9276%**; it must not be reported as 87.19%. The five
full-suite skips are three optional SDK cases covered in the dedicated SDK gates
and two opt-in workload profiles. The canonical concurrent smoke ran separately
and passed in 27.8 seconds; the worker-death/recovery profile is not claimed run.
Actual full-test client scope peak was 1,131,397,120 bytes under a 1.5 GiB hard cap
with swap disabled and zero OOM/limit events. Original owned fixtures were removed.

### R08 — Restrictive-umask image qualification

The first current-image functional smoke failed before scenarios: migration
could not read the explicitly mounted empty `.env`, and the synthetic provider
could not read its generated Python file under inherited `umask 077`. All owned
resources were removed; the failure is retained, not counted as a migration or
workflow pass. Changed only `scripts/verify_research_workflow.py` to make its
empty env, provider source and disposable certificate/key readable by the
nonroot container UID. The host temporary parent remains 0700 and every mount
remains read-only. No application key, production env or application source
changed. The separate security reviewer cleared script SHA
`f5c0991122a3d144233b17d89f144b03de7cf3c8f545486a6224bc613f4b54f5`.

Rerunning the exact same backend image with `--image-source --expected-version
2.2.0` and the same restrictive umask passed in 34.6 seconds. Its 827-file baked
source fingerprint matches the checkout. All five scenarios pass: source/tool
retrieval with cited answer, idempotent acceptance, duplicate delivery, inflight
cancellation and source withdrawal. Four synthetic provider calls, zero paid
vendor calls; complete owned cleanup verified. The backend runtime fingerprint
is unchanged, so another image build is unnecessary. Operations checks rerun:
**159 passed, one explicit opt-in skip**, zero failures/errors. Backend-config
Ruff and diff checks pass. An earlier optional lint command outside the backend
configuration picked unrelated global lint rules; it is not reported as the
repository's canonical lint gate.

## Comprehensive review closure — 2026-12-03

All eight confirmed findings are fixed in the eight coherent review increments
through functional revision `743b04ef`. Final independent security, backend and
UI/evidence reviews are clear within their recorded scope. No unfinished approved
ADR 0009 capability was established; separate ingestion-roadmap proposals remain
future work. Version 2.2.0 remains the prepared release candidate for this branch;
this review does not warrant another version increment.

Final local gates, with actual commands and raw receipts retained privately:

| Work unit | Command/evidence | Outcome |
| --- | --- | --- |
| Backend | Exact candidate venv, `pytest --cov=app --cov-branch --cov-report=json:... --cov-fail-under=79`; `scripts/check_coverage.py` | 5,210 passed, five explicit skips; combined coverage 87.1863%, branch-only 75.9276%; every critical floor passes. |
| Frontend | `vitest run --maxWorkers=1`; strict ESLint; app/node TypeScript projects; private Vite build and `smoke_production_bundle.mjs` | 1,806 passed/216 files; all static/build/bundle checks pass. Existing dist preserved. |
| Browsers | Pinned Playwright 1.64.1, unchanged checked-in assertions/timeouts | 165 interaction + 63 real-server engine/case checks pass across Chromium, Firefox and WebKit; no final skips/failures. All 715 tracked web inputs unchanged. |
| SDK | Canonical protocol/SDK and authenticated HTTP selectors in fresh SDK environment | 119 protocol + two route cases pass; corrected fixture-only proof separately passes two route cases without Docker argument rewriting. |
| Units/operations | `unittest discover` under `tests/operations` and `tests/recovery`; `bash -n`; ShellCheck | 159 passed/one skip and 123 passed/four skips; syntax/lint pass. Dedicated opt-in outcomes below do not rewrite these original skips. |
| Populated migrations | Exact 14-stage CI sequence, fresh bounded PostgreSQL16 | 0042/0100 retained seeds upgrade to 0127, both verifiers/guards pass, no metadata drift, downgrade base/upgrade head pass. Owned container and anonymous volume removed. |
| Compose | Actual canonical manifest with generated private bootstrap env, exact image pair, unique project | All 11 roles pass; readiness, login/logout, version, nonroot/resource fences, limited runtime DB role, baked source, notices, upload proxy and log privacy pass. All owned resources removed. |
| Baked research | `verify_research_workflow.py --image-source --expected-version 2.2.0`, current immutable image | Five scenarios pass; four synthetic model calls, zero paid calls. Source/image match and owned cleanup verified. |
| OpenSearch | Unchanged `run_opensearch_qualification.py` / `qualify_opensearch.py`, exact CI 3.8.0 server | Real synthetic vendor contract passes, effective resource/loopback configuration observed and owned cleanup verified. No production TLS/auth/capacity claim. |
| Docker recovery | Four unchanged `RecoveryDockerEndToEndTests`, exact final backend image | Four passed, zero skips/failures/errors, 181.5 seconds; image identity unchanged and project/drill resource queries empty. |
| Source-loss integration | One unchanged `test_host_loss_drill.py` case, same exact image | One passed, zero skips/failures/errors, corrected full run 76.3 seconds. Original owned source volumes removed; copied synthetic archive/key reconstructs with new credentials, quarantine and runtime-role checks pass. All project/drill/smoke resources and private key/archive scratch removed. Same-host simulation explicitly remains `production_qualified: false`. |
| Dependencies/artifacts | Strict runtime/installed audits, npm audit, exact-image Trivy and paired packaged inventory/legal verifier | Runtime 96, backend 105 and SDK 113 distributions collect cleanly; npm all-severity known findings zero. Both image fixable HIGH/CRITICAL policies and exact packaged artifact comparison pass. No legal-clearance claim. |

The source-loss test's first canonical run passed, but its private post-validator
used string path sorting instead of the canonical Path ordering and failed. That
record remains untouched. A fresh same-test run passed the corrected validator
and all cleanup checks. Other retained failures and their bounded corrections are
listed in [the final review](../reviews/2026-12-03-production-readiness-review.md).
No assertion, timeout or product behavior was weakened to obtain passing gates.

The [sanitized ledger](../reviews/evidence/2026-12-03-production-readiness/summary.json)
records exact counts, immutable images/runtime source fingerprints and frozen
receipt hashes. Private raw evidence is under
`/home/patrik/.local/state/threatlens/review-20261203-89be9b79/`. Closure changes are
the review report, this work log, ADR 0009 status and that ledger; executable
application source remains unchanged from its qualified fingerprint.

Implementation and local qualification are verified in scope. No established
material source findings remain. Production promotion still requires the actual
hosted final-revision quality workflow (including CodeQL), both architecture
build/scans and exact per-digest smoke gates before gated publication. ARM64,
paid/third-party targets, real production ingress/capacity and an independently
administered disaster-recovery target were not qualified here. The next executable
release step is authorized final-revision CI/publication; rollout must migrate
through 0127. No push, merge, tag or deployment occurred. Effective Git identity
remains `Patrik <patrik@local>`; original `backend/uv.lock`, `backups/`, environment,
deployment resources, remotes/authentication and global configuration are preserved.

## Main publication and hosted TLS fixture finding — 2026-12-03

The user explicitly authorized a local merge to `main`, push and hosted CI
qualification. `main` fast-forwarded from `845f37b2` to reviewed `eba4339d`, and
the non-forced push started [publication run 47149386736](https://github.com/PatrikSi/threatlens/actions/runs/47149386736).
Version 2.2.0 was already consistently prepared; no new version increment or tag
was needed. Existing untracked `backend/uv.lock` and `backups/` remain preserved.

Both hosted CodeQL jobs succeeded, but their results introduced one new
[Python alert, #34](https://github.com/PatrikSi/threatlens/security/code-scanning/34).
It concerns the loopback-only synthetic TLS peer in
`backend/tests/integration/test_research_connector_https.py`, not a confirmed
production transport vulnerability. The fixture now explicitly requires TLS 1.2
or newer. Certificate trust, hostname rejection, DNS pinning, both MCP protocol
sequences and bearer assertions remain unchanged. No alert was manually dismissed.

Exact candidate-environment `pytest tests/integration/test_research_connector_https.py`:
**three passed, zero skips/failures/errors**; backend-config Ruff and diff checks
pass. A separate security reviewer approved the actual one-line delta and checked
the retained XML/logs. The 827-file packaged runtime fingerprint remains
`98a4d70c190815482f897076267485484b086c174870883258103d9c2e1a316b`.
Only the fixture and this checkpoint change. The original run is superseded by
the follow-up commit; fresh full hosted quality, CodeQL alert resolution,
architecture builds/scans, exact-digest smoke and promotion must still complete
before publication is called successful. Private run receipts are retained under
`/home/patrik/.local/state/threatlens/push-20261203-eba4339d/`.

The cancelled first backend job contained an early `FEEE` sequence, but no final
traceback before cancellation. Four mapped oversized-export cases pass in a
fresh local fixture, so no application root cause is claimed yet. Backend CI now
uses `--maxfail=1` to emit the first actual traceback immediately. Passing runs
still execute the full suite with identical coverage flags and the 79% floor;
any failed test still blocks publication. The 25-minute test limit is unchanged.
This diagnostic change is validated by parsing the workflow and checking that
the required suite/coverage invocation remains intact; no tests are disabled.

### Correct the full-suite PostgreSQL fixture allocation

The exact ordered collection prefix ending at oversized CSV export reproduced
the first hosted failure: 634 passed, one failed, three expected skips. The
request returned `database_busy`/HTTP 503. Captured PostgreSQL cgroup events show
one OOM and one OOM kill at the 512 MiB limit; the server log identifies a query
backend killed by signal 9 followed by postmaster recovery. The same export
family passed in isolation, explaining why the earlier short capped-fixture
proof did not expose accumulated full-suite state.

`backend/tests/conftest.py` now gives only its automatically created PostgreSQL
fixture 1 GiB memory with the same combined memory/swap bound (no swap). CPU 0.5,
PID 128, ephemeral localhost binding, ownership/cleanup and Redis limits are
unchanged. No application, test assertion, selector or timeout changes.

The identical prefix with CI-style branch coverage now passes **635 tests,
three expected skips**, in 260.63 seconds. Actual PostgreSQL peak was
783,978,496 bytes, above the old cap and below 1 GiB, with zero memory-limit/OOM
events. This is measured test-fixture sizing, not a production-capacity claim.
The separate security reviewer approved the exact memory-only delta; Ruff and
diff checks pass. All six export formats additionally pass with branch coverage
in a fresh bounded fixture (22.14 seconds, zero skips/failures/errors). The full hosted suite, image scans/smoke and promotion remain
required on the follow-up commit. Raw before/after, server logs, cgroup samples
and XML remain under the publication evidence directory above.

## 2026-12-20 — Maintenance assessment and next-push plan

Reviewed application `f7e1f5897e7ef3dc5f665bd191aedf7fdd647eda`, version 2.2.0;
read-only GitHub checks confirm matching remote `main` and the successful
December 3 publication run `47156799733`. This supplies the current closure
pointer for the historical pending-hosted-gate checkpoints above.

Added `docs/reviews/2026-12-20-maintenance-assessment-and-plan.md` and its
`docs/reviews/evidence/2026-12-20-maintenance-assessment/summary.json` ledger.
Separate agents assessed dependencies, security and performance; the coordinator
assessed technical debt and assembled the four-workstream implementation plan.
The final plan hash is
`4d3878c738f25dd9018d1ab10557aed215747846103cb9b2be3c5e31ac0ef0e2`.
Independent final security/performance plan reviews confirm that exact file;
dependency review also found no factual errors. These are assessment/plan
reviews, not implementation or release approvals.

Actual checks: strict tracked Python runtime audit passed for 96 packages with
zero findings; frontend production lock audit passed with zero findings; full
frontend lock audit exited 1 for one LOW, development-only minimatch advisory.
The existing drifted Python environment audit exited 1 with 178 advisory/package
findings across 20 packages; it does not describe published images. Both grouped
dependency PRs fail installation due to verified compatibility conflicts.
Repository secret scanning/push protection/security-update settings are disabled;
the ten open CodeQL alerts all have existing triage dispositions. Current image
OS vulnerability state remains unmeasured.

Source-size checks pass for 1,057 production files; Ruff checks pass. JSON,
15 local document links/line anchors, 13 source/input hashes and diff whitespace
checks pass. No application/full-suite tests, active security campaign or new
performance measurements were run. The plan records source-verified query,
polling, compression and cache-policy opportunities separately from unmeasured
benefits and proposed targets. Raw audit/metadata evidence is retained privately
under `/home/patrik/.local/state/threatlens/assessment-20261220-f7e1f589/`.

No product package, application version, repository setting or deployment changed.
Existing `backend/uv.lock`, `backups/`, environments and remotes are preserved.
Next executable step: A1, create and audit a clean isolated pinned development/
test environment; then address the frontend advisory and dependency batch
conflicts before the planned security and measured performance increments.


## 2026-12-20 — Start the maintenance implementation

Working branch `maintenance/2026-12-20`, base `7c89d076`. Preserved user files,
existing environments and deployments. Frozen baseline worktree and a new pinned
review environment live under the private maintenance evidence directory. Clean
installation and pip check pass. Added a non-mutating dependency-drift diagnostic,
its operator guide and six meaningful include/conflict/missing-version tests;
all six tests and pinned Ruff pass. Baseline development pin diagnostic passes.
Dependabot now groups only compatible patch/minor updates, leaving majors
separate. Separate agents own backend query measurements, frontend loading and
security hardening; shared manifests/workflows and commits are serialized here.
Next: refresh compatible dependency graphs, audit isolated candidate environments
and complete the measured security/performance increments. No release claim.


## 2026-12-20 — Apply explicit private API cache policy

Added pure ASGI response-start middleware and the outer unhandled-error fallback
so backend HTTP responses consistently carry `Cache-Control: no-store`, without
buffering streaming bodies or changing transfer deadlines. nginx-served public
immutable assets remain separate. Changed `app/main.py`, `core/api_errors.py`,
new `core/response_cache_policy.py` and focused unit/integration regressions.
The exact combined command for `test_response_cache_policy.py`,
`test_api_cache_policy.py` and `test_api_errors.py` passes 29 tests against an
owned disposable PostgreSQL fixture; pinned Ruff passes. Full integrated gates
remain pending. Read-only verification also confirms enabled repository secret
scanning, push protection, Dependabot alerts/security updates after authorized
settings updates; validity/non-provider settings remain disabled and need API
capability investigation. Next: finish dependency graphs and measured probes.


## 2026-12-20 — Refresh compatible dependency graphs and native inventories

Updated 13 direct runtime families within existing major lines, development/SDK
patches and the official SDK to 2.4.0. Normal pip resolution produces 92 runtime
packages; clean installation, pip check and strict lock/environment audits pass
with zero findings. Focused dependency/AI/report regressions pass 65 cases.
The current-line Node 22.24.0 and nginx 1.31.11 native images build; Python remains
3.12.16 with pip 26.3.1 build tooling. Optional runtime-major migrations remain
separate from compatible maintenance; no active advisory requires those jumps.

Refreshed frontend resolution normally using pinned npm 11.21.3 after reproducing
an npm 10 Arborist optional-peer resolution crash. No forced/legacy peer resolution
was used. minimatch 11.0.19 clears its LOW advisory; full npm ci and audit pass
with zero findings. Playwright 1.66.1, router 7.18.8 and tabbable 6.5.3 are pinned;
types/lint/build and 24 focused frontend cases pass. Strict peer/install-script
policies approve only the exact reviewed esbuild 0.28.2 installer. npm 12 was
investigated but not adopted. Full final SDK/browser/application gates remain pending.

Copied actual runtime/OS inventories and upstream package legal files from frozen,
dependency-only native image builds; these are not final application qualification.
Exact Rollup 4.71.1 and nginx 1.31.11 notices and all compliance mirrors are updated;
nginx notice bytes are unchanged. Package-source/legal metadata remain review
inputs, not legal clearance. Full final image scans, paired inventory comparison
and both-platform qualification remain pending. Evidence is under the private
`maintenance-20261220/` directory; no existing deployment was changed.

Runtime package license labels are unchanged and no new runtime packages were
introduced. Updated the existing exact-notice whitespace attributes to the new
Rollup filename, preserving upstream bytes and all other hygiene checks.


## 2026-12-20 — Backend navigation, index and orchestration qualification

C3 now has an additive count-free item library API, shared legacy filters,
current credential/policy-bound cursors, consolidated statistics aggregates and
an optional honest feed-breakdown cap. The measured composite index is migration
0128; stopped writers and index-build disk/I/O headroom are documented. Actual
100k-item PostgreSQL comparisons record overview 7→4 queries, median 811→614–661ms;
indexed cursor first/deep page reads are about 3–4ms on that bounded fixture.
These are route SQL measurements, not HTTP/production latency guarantees.
The proposed snapshot result cache has zero eligible hits after required policy
locks assign an XID, so those locks are preserved and no ineffective cache added.

D1 extracts typed durable AI settlement, report preparation/failure phases, SMTP
preparation and atomic metric-cohort persistence. Existing receipt/commit/I/O
ordering remains; 182 focused cases pass including real concurrency. Separate
security review of 16 actual source files found no material regression, then
requested additional cursor credential/policy negatives; the added cases and
related legacy/service-account/CI scan-contract checks pass 34 cases. Actual SDK
2.4 qualification passes 119 protocol and two HTTP cases without skips. SDK tests now use
the tracked pin and fail an installed wrong version instead of silently skipping.

The first full unit lane exposed an obsolete scan-contract assumption; adapted
it to require full-inventory policy validation while retaining every blocking
image scan. The second exposed the expected canonical route count/hash update;
the exact reviewed manifest contract is updated to 405 operations (185 request-context operations).
These failed/interrupted initial runs are retained, not counted as passes.
Complete unit/services coverage lanes and final images remain pending.


## 2026-12-20 — Extract durable orchestration phases

Committed the five-file D1 refactor after 182 focused regressions and an
independent security review of the actual source. The new AI settlement helper
retains an explicit 85% critical-module coverage floor and is included in the
reporting aggregate, so moving code cannot evade existing gates. Existing
exception identities, receipt accounting, policy/commit order, SMTP preparation
and atomic metric persistence remain covered. A trailing blank line in the
previous query-helper increment is removed without changing behavior. Full
backend lanes and final source/image review are still in progress.


## 2026-12-20 — Enforce scoped Python boundary typing and real SDK checks

Added a strict mypy pilot for AI context budgeting and MCP cursor/result
contracts, with explicit cursor-argument protocol and dynamic-JSON boundaries.
The two-file type check, existing budget/cursor unit tests and Ruff pass.
Imports outside the declared pilot remain skipped, explicitly documented.
SDK tests derive their pin from the tracked manifest and reject an installed
wrong version. Actual isolated SDK 2.4 results are 119 protocol and two authenticated
HTTP cases, zero skips/failures; previous version-mismatch skips were not passes.
The dedicated CI job now requires the SDK import before running interoperability.


## 2026-12-20 — Replace the legacy backend OS base after actual scanning

The full native Bookworm scan retained 383 OS advisory/package matches, including
two CRITICAL and 77 HIGH, all without distro-fixed versions. Compared the same Python
3.12.16/application dependencies on supported Debian13/Trixie: 202 total matches,
zero CRITICAL and 51 HIGH and no fixable findings. The web image has zero findings. Debian's
primary trackers confirm Trixie fixes the SQLite critical match and the old zlib
match concerns unbuilt MiniZip code. Selected the newer supported runtime base;
actual native build/API-worker imports pass, and copied its real OS/runtime
inventories and legal files. Remaining vendor-unfixed findings are retained,
not waived or called zero vulnerabilities. Final application-image runtime
qualification and hosted/both-platform gates are still pending. Raw comparisons,
source references and exact image identities live in private maintenance evidence.


## 2026-12-20 — Retain supply-chain evidence and verify private proxy actors

Added pinned secret scanning with a recurring real canary and privacy-preserving
finding coordinates; default rules remain enabled. The actual history review
resolved 320 synthetic/public-metadata matches and retained zero secret findings.
Enabled available repository secret scanning, push protection and Dependabot
security automation; validity checks are unavailable for this personal repository.
Independently revalidated all ten existing CodeQL alerts against actual source
and reconciled their existing dispositions; no rules or severity gates changed.

Publication and recurring checks retain all-severity/unfixed Trivy JSON and SPDX
for exact platform digests, validate subject/platform/package policy, retain
failed-image evidence and attest SBOMs only after successful gates. Dispositions
are component/target/version-bound and expire within 90 days; policy starts empty.
Separate native Docker-ID qualification passed on the actual Debian13 image. A
read-only scan of published main correctly failed on 12 fixable HIGH/CRITICAL
findings; it does not describe the updated candidate. Added disposable real-proxy
actor/CSRF/revocation/cache verification to image smoke gates; final image
execution remains pending. Generic unauthenticated DAST is supplementary and
cannot replace these actor/worker contracts.

Independent final B3/D3 source review (HEAD fa0fc893 plus the reviewed working
files, manifest a6c7d9b9923277da6b7f2b15456d3fd76f59eec7e0fdde5d9d5dd797e420325f)
found no remaining material issue. Actual checks: 24 security-operation cases,
18 partition/CI-contract cases, three-workflow actionlint, installed scanner
canary/history and real registry/native inventory subjects. Hosted publication,
registry attestations and ARM64 execution are not claimed. Next: commit the
reviewed test partitioning and run the authenticated matrix on final images.


## 2026-12-20 — Preserve complete coverage while splitting CI feedback

Added deterministic unit/services-a/services-b pytest lanes and exact collection
union validation; retained complete ordinary local pytest behavior and all
overall/critical coverage floors. Independent review passed 18 contract tests,
24 related security-operation tests and actionlint. Fresh actual collection
proof covers all 5,280 current nodes (3,505/907/868); synthetic execution also
proves legacy two-lane compatibility and rejects corrupt/mismatched evidence.
Three random parameter display IDs discovered by the first real collection
comparison now have stable explicit IDs; that failed comparison is retained.

Full local category runs passed 3,496 unit and 1,773 service cases, with combined
87.24% branch-aware coverage and all critical floors. Seven comparator cases
added afterward pass separately. The complete final unpartitioned run is now
active; no hosted timing improvement or unique aggregate skip count is claimed.
Source review is the same final B3/D3 manifest recorded above. Next: finish the
complete run and image/browser/capacity qualification on the final source.


## 2026-12-20 — Reduce public transfer and bound dashboard navigation

Frontend changes deliver precompressed fingerprinted assets, including the five
byte-identical fonts, while HTML/private/error responses retain explicit cache
boundaries. Added whole-bundle budgets, decoded sidecar integrity checks and
actual transport verification to native/published smoke gates. Report polling
backs off only for settled empty lists with no protected rows; active/error/denial
states retain 10-second checks and focus/reconnect refetch. Dashboard uses the
additive count-free cursor API, preserves legacy restored-page navigation and
explicit saved-view intent, and bounds retained cursor positions. Statistics
request a bounded feed breakdown and disclose truncation without changing totals.

Independent security review of final frontend inputs found and verified fixes
for in-session saved-page restoration and immutable missing-asset headers. Final
source aggregate: c1ec7fe5452cb067d264ed7792f8f3ef312464047936a966588f53abfe33d863.
Actual validation: 1,820 Vitest cases in 217 files, lint/types/build/dist, four
Node budget cases and actual nginx 200/206/304/308/404/413/502/504 transport cases.
Paired controlled browser measurements across eight scenarios reduced cold
transfer 61–64% and warm transfer 94–99%, with no declared latency regression
flags. Five samples per scenario are not field-vitals/SLA qualification. Final
Playwright 1.66.1 browser/server lanes and complete source images are still active
or pending. No runtime font bytes or embedded legal notices changed.


## 2026-12-20 — Validate synthetic proxy fixture inputs

The actual user-create schema rejects special-use `.test` domains, so corrected
the new security probe's synthetic addresses to reserved `example.com` addresses.
Direct `UserCreateRequest` validation proves the old inputs reject and the new
inputs accept; no email/provider is contacted. The 24 security-operation cases
and root Ruff pass. Actual full proxy execution remains a required gate. The
first native stack trial failed worker health under deliberately reduced local
CPU quotas and cleaned all owned resources; it is retained as a failed trial,
not an image pass. Resource/startup diagnosis and another bounded run follow.


## 2026-12-20 — Complete three-engine browser qualification

Independent browser qualification at 2aeb8e7e passed 228 engine/case checks:
165 interactions, 57 real-server workflows and six separately enabled AI
settings/statistics cases. Zero failures, flakes or retries. Every disabled-AI
skip in the normal server lanes matched a successful enabled case. Verified
733 frozen web inputs and 802 backend/runtime inputs, then removed all 22
owned containers and restored pre-existing ignored logs. Updated the browser
runbook to the pinned Playwright 1.66.1 image/tooling.

Actual engine versions: Chromium 161.0.8219.4, Firefox 162.0.1, WebKit 27.2,
Node 22.24.0 and npm 11.21.3 on amd64. Host API fixtures use Python 3.12.3 with
PostgreSQL 16.14/Redis 7.4.11, distinct from image Python 3.12.16/proxy gates.
Private summary browser-final/qualification-summary.json has SHA256
975bb49c4b73b41d8e19719852262117f31a4ebd9a9f99a402a06d2fc9997fd7;
its complete evidence manifest covers 107 files. Final image, full-suite and
corrected cursor-bound capacity acceptance remain in progress.


## 2026-12-20 — Verify complete owned process-family shutdown

Independent capacity review found a parent-exit cleanup gap. Applied the
failure-mode-and-resilience-review workflow to the disposable supervisor: retain
unreaped leader ownership through final group escalation, adopt/reap orphaned
children under scoped/restored subreaper state, verify absent groups, reject
role overwrite and record remaining roles on failure. Existing sampled cgroup
memory/OOM observations remain. No production service or global host setting
was changed. The scope is ordinary same-group Celery descendants; daemonized
new-session escape is outside this trusted synthetic workload.

Four real process regressions pass, including a stubborn child after parent
exit, memory-triggered teardown, an unrelated sibling, cleanup-error evidence
and nested setting restoration in a fresh process. The original frozen runtime
fails the child regression; its test fixture safely kills and reaps that child.
Ruff with the tracked backend configuration passes. Separate independent review
verified the final runtime SHA256 9bca7840e245bdf41aff3d88ee95da3e367f6aded136ecd03a6dcf18f78d08da
and tests SHA256 540dc808c4ec50b09fd03fd1ab2c1e557f35a812ef49416afbf67634f6f2cf63,
including additional prior-setting/restore-failure checks, with no material
finding. Comparator/schema discovery and legacy cleanup fixture fixes are still
required before the final cursor-bound capacity trials.


## 2026-12-20 — Pass actual native-image private proxy and runtime gates

The c55c28d1 source image pair passed a full uniquely owned 11-role Compose
startup, real migration head 0128, bootstrap session/login/logout, 32 actor/CSRF/
revocation/cache cases, real identity/gzip/font/cache/header/status transport,
bounded editorial upload, access-log privacy and export-worker non-root/read-only/
capability/tempfile boundaries. All owned containers, volumes and networks were
removed and verified absent. Native runtime/legal inventories match both images.
Baked-image research separately passed stored-source/cited-answer, idempotency,
duplicate delivery, inflight cancellation and source withdrawal with four
controlled provider calls, zero paid calls and complete owned cleanup.

Earlier resource-constrained startup trials and the first actual proxy failure
are retained. The successful profile uses one notification child and 768MiB
while preserving normal health gates. The actual probe discovered its PUT user
update was wrong; corrected to canonical PATCH, including cleanup. Unexpected
case statuses are now retained without bodies/credentials. Independent actual
image OpenAPI consistency, five unit cases and a 405 privacy/evidence regression
pass at helper SHA256 6422790abbe83972643fc284e9fc1cfcd7c3f1f9243c0264c0118c31ee89d9ff.
The corrected 32-case actual rerun passes. Added explicit Node22.24.0 setup to
transport CI steps and clarified successful browser-version qualification.

Independent OS review retains 202 backend matches (51 HIGH/15 unique CVEs), no
fixable HIGH/CRITICAL blockers, and zero web findings. No waiver is recorded;
SQLite library reachability remains uncertain. The separate residual advisory
review assigns maintainer monitoring and December21/before-promotion recheck.
Strict final audits cover 92 runtime, 106 development and 114 SDK packages, all
zero findings. Full unpartitioned backend and corrected capacity trials remain
active; these c55 images are not the eventual versioned final-source artifacts.
Private native-stack-tl-maintenance-1a6589f6ed99 evidence binds image IDs, quotas,
source/helper hashes, commands/outcomes and cleanup.


## 2026-12-20 — Freeze reviewed retained HTTP capacity qualification

Extended the existing disposable topology qualifier with 10k/100k retained
corpora, actual authenticated offset/cursor reads at 1/5/20 paced readers,
credential-bound processing admission, controlled RSS normalization/upsert and
article fetching, disjoint full-text exports, and positive provider task/receipt/
usage evidence. Source/runtime/image/resource fingerprints, raw HTTP attempts,
DB/broker/retry observations, sampled process RSS, cgroup peaks/OOMs and exact
process/container cleanup are retained. The wrapper now forwards the mounted
product schema and verifies actual cursor responses/continuations; required-field
comparison rejects absent evidence, forged summaries and incomplete background
work rather than accepting equality between missing fields.

Kept failed fixture/60-second trials and completed legacy-offset observations.
The 100k baseline at PostgreSQL 0.5 CPU genuinely exhausted its 3+1 API pool; the
explicit final v3 profile uniformly assigns PostgreSQL 1 CPU, host processes 1 CPU
and Redis/nginx 0.25 CPU each, unchanged nominal 5.25 GiB guard-plus-container memory
and 300-second normal-backoff settlement ceilings. Controlled AI is synchronous
provider-service contention, not Celery AI throughput; native feed polling and
final application-image/browser qualification remain separate gates.

Independent review approved the exact final 15-file source manifest and replayed
the original schema/omission/cleanup/export evidence failures. Config-consistent
Ruff, 72 focused backend cases (45 comparator, 2 mounted-ASGI, 25 legacy contracts)
and 200 operations tests pass; the one explicitly gated host-loss drill is skipped.
The v3 small smoke passes 46/46 HTTP 200 with 14 actual cursor continuations, all
accepted background evidence, and no remaining owned process/container resources.
The full four-case v3 matrix and separate owned host/container utilization observer
are active. Final paired outcomes/evidence are pending; this is a reviewed tool
checkpoint, not a production-capacity claim. Committing these same bytes can
change recorded Git revision/dirty metadata without changing measured source
content hashes.


## 2026-12-20 — Expose native and median frontend measurement limits

Independent performance review verified all 160 actual navigations, identical
harness/toolchain/caps, 43 sidecars and five unchanged fonts. It found the
p95-only summary omitted median/CPU/layout review signals. Corrected only the
postprocessor and its CLI regression tests: require complete bounded resource/
toolchain/native/sample evidence, retain explicit null LCP, report median and
native LCP/CLS/long-task metrics, and flag median/tail/CPU/CLS review reasons.
The experiment inputs, application, asset bytes and raw samples are unchanged.

Seven Node cases pass; independent review additionally passed 15 malformed-input
cases and recomputed all 352 metric fields/reasons. Actual unchanged samples
still prove cold transfer61.35–64.08% and warm93.78–99.65% reductions. Seven
scenario/cache groups now require explicit review: four readiness medians have
418–484ms increases with only0–8ms native median LCP change/no recorded long
tasks; expect polling overhead is supported but unproven. A12-panel cold CPU
outlier includes post-load theme clicks and cannot be attributed from five
samples. Research-detail CLS~0.3365 in both revisions exceeds0.1 and is assigned
for bounded source/fixture diagnosis. No universal latency or CLS-budget pass
is claimed. Original and reviewed outputs remain separately hash-bound.

Final independent performance report SHA256
769fe42296b80b5e5783a69b91c36c72ea4f2d263cd2d22325667bd1e5a57dc5.
Next: complete CLS diagnosis and corrected cursor-bound capacity/full backend
runs, then bind final versioned source/images and release-gate evidence.


## 2026-12-20 — Stabilize research detail and complete backend gates

Native source tracing established the pre-existing research-detail CLS defect:
late back navigation and saved findings displaced the visible composer. The
three-file fix shows static navigation immediately and settles the first saved
run before revealing the form, then preserves its DOM/draft during subsequent
reads. Existing session/permission/capability/lease checks remain authoritative.
Four delayed/authority regressions raise the frontend total to 1,824 tests in
217 files; lint/build/browser TypeScript/dist/budgets pass. Added a production-
bundle native Chromium layout regression to CI. Separate security review ran
26 DOM cases; separate browser review passed 12 affected interactions across all
three engines and four actual native navigations at CLS 0.0400–0.04016 (before
0.1145–0.3366). Unrelated cases from the earlier 228-case pass were not rerun.
Both independent review hashes and exact source/artifacts are in the frontend
summary. Final versioned assets still need their own byte comparison/image pass.

The complete unpartitioned backend run finished: 5,276 passed, five explicit
skips, zero failures, 2,392.57s; overall coverage 87.24%, reporting 87.54% and
all unchanged critical floors pass. All backend application/migration sources
are unchanged from its initial fa0fc893 revision. Forty subsequently added
benchmark-tool tests pass in the independently reviewed 72-case supplement;
final current collection/CI union proof remains to be recorded. SDK skips are
covered by the separate actual 119+2 SDK pass. Both explicit capacity skips now
have successful owned smoke and real worker-death/broker-recovery harness runs,
with cleanup verified. Non-destructive recovery tests pass 127 cases with four
explicit opt-in qualifications skipped; this is not a disaster-recovery pass.
Operations pass 200 cases with the explicit host-loss qualification skipped.
Native worker recovery ran on a different allowed host CPU from the paired
capacity lane; all tests used owned disposable fixtures. Remaining work: finish
the four paired capacity trials, prepare version metadata and qualify the exact
final image/asset pair and final independent gate review.


## 2026-12-20 — Distinguish cgroup pressure from an incorrect memory limit

The full v3 30-second paired matrix passed actual HTTP, processing/export/AI,
health and exact cleanup gates at both corpora. The 100k baseline's first-reader
phase has only 24 samples per path, so its tail comparison remains inconclusive;
both 100k sources are being repeated uniformly at 60 seconds per phase under the
same frozen seven measurement inputs and unchanged resource/settlement gates.

Both 100k cases recorded small lifetime charge peaks over the configured 1 GiB
PostgreSQL cap, with zero OOMs and explicit reclaim-boundary events. Official
Linux 6.8 cgroup documentation permits transient memory.max overshoot. Corrected
only comparison semantics: independently inspected actual limits must match the
declared caps; current/peak validity, zero OOMs, health and cleanup remain gates.
Exact peak-over-cap bytes and max-boundary counts are exposed as resource-pressure
warnings without rounding, tolerances, waivers or a changed runtime memory cap.
The original pre-correction failed comparison remains retained.

Config-consistent Ruff and 77 focused backend cases pass, including wrong actual
limits, absent counters, visible no-OOM overshoot and OOM-kill negatives. Separate
independent review reproduced actual 327680/180224-byte peaks and 3995/2691 max
events, verified the memory review manifest, and found no material issue. The
seven measured harness hashes are unchanged; actual final 60-second results and
utilization evidence are still pending.

## 2026-12-20 — Align supported PostgreSQL and Redis patch defaults

Updated the fourteen reviewed infrastructure-default/reference paths to
PostgreSQL 16.16 and Redis 7.4.12-alpine, including Compose, CI/backend/browser/
smoke/recovery fixtures, and weekly Compose dependency updates with explicit
major-upgrade review. Added the retained-database minor-upgrade guide and
cross-surface default contracts. No backend application code, frozen performance
harness, package/version metadata or deployment was changed by this increment.

Actual checks: six infrastructure-default contracts, fifteen backend Compose/
capacity-binding cases, twenty recovery-safety and thirty-six recovery-shell
simulations pass (77 focused cases total); project-configured Ruff and diff checks
pass. Independent security/source review confirmed the exact reviewed files and
reran all six default contracts. Source hashes and command evidence remain in
`maintenance-20261220/infrastructure-default-implementation-handoff.json` and
`infrastructure-defaults-independent-review.json` under the private state root.

These are supported server patch defaults, not a clean-image qualification.
Fresh official images still have the separately recorded fixable supply-chain
findings. No retained database repair, REINDEX, production change or new image
qualification occurred in this increment. Next: build and independently qualify
thin infrastructure images retaining upstream server/entrypoint behavior and
required source/license/provenance materials.


## 2026-12-20 — Record retained HTTP outcomes and the observed capacity envelope

Completed the same-harness 10k/100k 1/5/20-reader HTTP matrix and uniform longer
100k repeats, with actual source/image identities and 271 timestamped scoped
CPU/network/I/O/memory observations (zero profiler errors). Seven original run
artifacts retain 5,938 attempts and two HTTP errors: both errors belong to the
failed 100k baseline at 20 readers in the 60-second profile. All candidate cases
pass; the final frozen candidate serves 945/945 HTTP 200 responses with complete
36-item ingestion, 196 classification/IOC stages each, six verified full-text
exports and 63 matching provider task/receipt/usage rows. All seven owned
process/container cleanup checks pass; no live campaign resources remain.

The 10k comparison is compatible/conclusive with no provisional latency
regressions. The 100k 30-second comparison stays inconclusive because the
baseline has 24 first-reader samples per path; the 60-second comparison rejects
its failed baseline rather than asserting a clean latency pass. Exact database
pressure warnings and all diagnostic successes/failures are retained. The final
candidate's 20-reader p95 is 5.28 seconds in this constrained lab, not a
production SLA or supported-limit claim. Historical performance uses version
2.2 source and PostgreSQL 16.14. A detached 7221c501 snapshot with identical
backend/nginx/harness hashes kept the final candidate stable while main-checkout
2.3 metadata and separate PostgreSQL 16.16 qualification proceeded.

The factual report and machine-readable raw/derived evidence are under the
retained HTTP review/evidence paths. Source/runtime/comparator reviews and
77 focused tests pass; the prior full operations suite passes 200 with one
explicit host-loss skip. Final independent outcome/evidence review is PENDING:
initial separate checks verified raw hashes, counts/errors, cleanup, source
identities and all recomputed comparisons with no mismatch; profiler/privacy/
reference checks remain for the root agent to resume. No final production
capacity or exact final-image qualification is implied.

## 2026-12-20 — Package release-paired PostgreSQL and Redis images

Added narrow infrastructure Docker build contexts with immutable official
multi-platform base/toolchain pins, exact source checksums, upstream recipes,
license texts and verifiable source/provenance inventories. PostgreSQL retains
16.16/Trixie and rebuilds unchanged gosu 1.20 with Go 1.27.5. Redis retains
7.4.12/Alpine 3.22 and upgrades stable APK packages. Four builders share release
identity; the production manifest stays image-only and release-pairs all images.
The Redis start wrapper preserves authentication/AOF, writes a private escaped
tmpfs config without password argv, and restores the upstream privilege drop.
Dockerfile update automation now requires explicit PostgreSQL/Redis major review.

Twenty owned operations cases and ten subtests, project Ruff and diff checks
pass. Independent source/security and artifact-generator/verifier reviews pass;
the verifier rejects extra, missing and nonregular payload entries. Actual native
R2 images export and verify 196 PostgreSQL / 47 Redis material files and have
zero fixable policy blockers in the independent scan. Native tests verify special
password bytes, nonroot identity, authentication, durable AOF restart and cleanup;
the separate root-owned transition helper also exercises backup/restore and
upstream/derived/rollback paths. Exact identities, raw checks and independent
review manifests remain under private maintenance state, including
`infrastructure-images/` and `production-infrastructure-final-review/`.

This checkpoint qualifies the reviewed R2 working-tree artifacts, not rebuilt
images of this commit. Final four-image clean-archive builds, runtime gates and
baked research remain next. The vendor-unfixed libxml2 advisory, Redis license
choice and corresponding-source/publication obligations remain explicit; neither
an integrity check nor a scanner result supplies legal clearance. No publication,
deployment or retained database repair was performed.


## 2026-12-20 — Qualify exact infrastructure state transitions

Added `scripts/verify_infrastructure_images.py` and its negative operation tests,
ADR0010, and explicit non-default loopback port enforcement in the public asset
probe. The helper pins observed Docker image IDs, verifies actual container
identity, exact selected server versions and ordered retained data, and exercises
stock → maintained → stock PostgreSQL and Redis packaging transitions. A maintained
PostgreSQL update survives rollback and a real dump/restore. Redis adopts legacy
root-owned AOF files, retains old/new queued data across restart/rollback, denies
anonymous access and drops root/capabilities. Its write fence uses SET/LPUSH/WAITAOF
on the same connection. No published service, existing volume or external model
provider is used.

Validation: 11 operation tests and 14 subtests, configured Ruff, Python compilation,
Node syntax and four rejected asset-probe origins pass. The independent final
review verified helper SHA256 d6d953913b0d8e3e90fb455e772fa655cd1800672fbd2dda00e9ce783f2bbbc0
and actual fenced r2 evidence e5ce2772767a75a598b78060666e6948e5d80b9b72245ff36d82d199268e8725:
eight native AMD64 cases and exact owned cleanup pass. Earlier pilots and the
separate-connection fence correction remain distinguishable in private evidence.
The complete 2.3.0 backend run separately passed 5,321 tests with five explicit
skips on patched stock PostgreSQL16.16/Redis7.4.12; coverage gates passed overall
87.23%, reporting87.54%. The 13 version/Compose contracts passed after semantic
all-four build-argument validation replaced the brittle literal-count assertion.

This increment qualifies local r2 packaging, not hosted/ARM64 execution, final
published subjects, power-loss recovery or production capacity. Next: build all
four images from the committed clean source and run the complete owned stack,
exact-subject inventories and final workflow review. Redis publication obligations
and vendor-unfixed OS findings remain visible; no deployment or push occurred.


## 2026-12-20 — Enforce the configured release-tool quality rules

The four-family release chain is committed at886a02c3. Independent reviewers
verified all28 committed blobs against aggregate
a0d8ed50e5fcea2d08924c92a3b5e46d7a63538835e2c1abdac8e5efff0a5ef0.
Final project-configured Ruff found one validator above complexity25 and two
semicolon style errors missed by a narrower earlier command. The validator now
separates image identity, scanner binding, SBOM binding and finding assessment.
All four complete saved reports exactly match their pre-refactor/recorded fields
and input hashes; no lint threshold, exception or vulnerability policy changed.

Added the explicit backend/pyproject.toml Ruff command to recurring/reusable
security evidence checks, installing only the existing pinned PyYAML/pip/Ruff
tools. A cross-file regression prevents falling back to default rules. Independent
review verified both final files (workflow77c107d5…, testcf20e440…), eight focused
workflow tests and a negative configuration-removal probe. The actual configured
Ruff command, actionlint, shell syntax and extracted ShellCheck0.9.0 pass.
The final all-operations command ran308 cases in4.781s:307passed and one explicit
host-loss opt-in skip. This is not a simulated host-loss pass. Application/image
build contexts remain identical to7c85d552; only release controls changed.

Next: commit the final source/evidence ledger, run final sanitized secret checks,
and retain the unresolved hosted/ARM64 and actual distribution-review gates.
No external publication, registry mutation, deployment or history rewrite occurred.


## 2026-12-20 — Close the maintenance implementation at 2.3.0

The single current ledger is docs/reviews/2026-12-20-maintenance-implementation.md;
release/upgrade instructions are in docs/releases/2.3.0.md. It supersedes earlier
pending checkpoints without changing historical raw outcomes. All four maintenance
workstreams have concrete code/operator changes and independent final reviews.
Image source is 7c85d552; release controls are 886a02c3, followed by reviewed lint
enforcement ec26a293 and precise scanner correction 74f5dea5. Their actual committed
blobs match the approved hashes. App/image build contexts have not changed.

The full backend run passed 5,321 with five explicit skips, overall 87.23% and
reporting 87.54% coverage; all critical floors pass. Three collection manifests
prove the complete 5,325-ID nonoverlapping union. One skipped module is outside
selected IDs. Frontend qualification passed 1,824 Vitest cases and 228 unique
browser engine/cases, plus 12 affected research-layout reruns. Final exact-image
qualification passed all four builds/material inventories, the 11-role stack and
32 authenticated proxy cases, five baked research scenarios with 837 matching
runtime files, four synthetic model calls and zero paid calls. Eight owned
infrastructure transitions retain exact old/new payloads through restart/rollback
and real PostgreSQL dump/restore. All owned cleanup inventories are empty.

Final operations: 310 selected, 309 passed, one explicit host-loss qualification skip
in 4.447s; the security subset has 103 cases. Configured Ruff/complexity 25, mypy's
two declared files, actionlint, source-size, shell syntax and ShellCheck 0.9.0 pass.
The final four-image scan has zero fixable HIGH/CRITICAL blockers; backend 202 and
PostgreSQL 406 vendor-unfixed matches remain visible, including libxml2 CRITICAL.
Web/Redis scans have zero matches. Package audits and exact runtime/legal material
checks pass. No vulnerability exceptions or broad secret exclusions were added.

The six baked-browser readiness flags are preserved. 450 native diagnostic
navigations reproduce polling sensitivity, without a corresponding 450ms content
delay or a field/SLA claim. Actual image assets have their own 80-navigation
comparison and 61–64% cold / 94–99% warm transfer reduction. Historical retained
capacity outcomes remain scoped to 2.2 / PostgreSQL 16.14: 10k comparison conclusive,
100k/30s inconclusive, 100k/60s candidate passes while baseline fails with two HTTP 503s.

Final code-history/delta scans at 74f5dea5 and a reviewed-document snapshot have
zero findings. The real scanner detects/sanitizes four inactive same-path canaries.
Three historical tuple-assignment false positives have independently reviewed
exact path+line exceptions; their original bytes/history remain unchanged.

Remaining before publication: actual Redis/source-delivery owner disposition,
hosted full CI and actual ARM64 execution, registry attestations/promotion and a
fresh before-promotion scan. The pending distribution record blocks every platform
push; engineering tests do not select commercial terms or give legal clearance.
Native ARM hardware, real vendor services, production sizing and field vitals are
outside these fixtures. No push, tag, deployment, history rewrite, global host
change or retained user-data repair occurred. User uv.lock/backups and deployment
remain untouched. Next executable step is the release-owner distribution record,
followed by separately authorized hosted release qualification.


## 2026-12-21 — Push the 2.3.0 source and correct hosted qualification

Pushed a90a6e28 to origin/maintenance/2026-12-20 and opened draft PR #56. Initial
hosted quality run 50727494123 and security run 50727494255 preserve the original
outcomes. Security evidence/lint, four-canary/zero-finding source scan, frontend
1,824 tests/build, all three browsers, both CodeQL analyses, OpenSearch, migrations
and the complete AMD64 image/material/runtime/research/scanner job pass. Current
job details remain in GitHub; no pending/cancelled job is counted as a pass.
CodeQL #35 was independently traced to UUID credential-row identifiers used for
cursor scope, then specifically dismissed as false positive; query unchanged.

The literal thin recovery environment omitted locked httpx. Its negative-CLI
regression reproduced the import failure in a clean environment. Added only the
existing pin; the literal corrected snippet passes 309 of 310 selected cases,
with one explicit skip and pipcheck clean. The ARM64 stack separately failed Redis's ARM64-COW-BUG
protection under QEMU. The correction uses the standard native ARM runner for
both quality and published runtime smoke. All 11 roles, all four images, exact
platform, authentication, persistence, rollback, backup/restore and scanner gates remain;
no warning bypass. Cross-platform image builds retain their prior QEMU setup.

Both separate reviews approved the six-file source aggregate
189caebea98d4f587a1f9bd51395a56420dcaca99696242eddb89619268c426c.
Clean minimal-environment validation passes 310 of 311 selected operations cases
(one opt-in skip), 23 backend CI/Compose contracts, project Ruff and actionlint. Context rejects host/
target mismatches and never grants hardware qualification from caller metadata.
Actual hosted native ARM execution remains pending until the source retry passes.

The December 21 publication check and fresh security evidence distinguish today's
211/0/415/0 image matches from yesterday's snapshot. All four have zero fixable
HIGH/CRITICAL blockers; the PG LOW module match is Windows-only by official Go
source evidence, with the raw finding/policy retained. Strict 92/106/114-package
Python and 470-dependency npm audits are clean. The user asked about external Redis;
the official same-patch Bookworm image passes fresh scans on both architectures
but still needs real authentication/AOF migration/rollback/native execution. This
assessment does not choose terms or change the pending publication record. No main/tag/image publication/deployment,
user-data repair or global host change occurred. User uv.lock/backups preserved.
Next: push this reviewed CI retry, require green actual hosted gates and settle
Redis delivery before main/release publication. See the December 21 check for exact links.

## 2026-12-21 — Prepare complete PostgreSQL source delivery

The release owner chose official external Redis with ThreatLens configuration in
Compose. Runtime/release-chain authors are implementing and qualifying that
change; this checkpoint is the separate PostgreSQL source-delivery work unit.
The current CI correction is committed/pushed at 2a5ee7bd. Its recovery and all
backend/coverage/AMD64 gates pass. Native ARM executes startup/auth/persistence/
rollback/proxy successfully; a strict native SPDX format adapter is under review.
No failed inventory is counted as a pass.

Actual owned stopped-container exports cover both exact PostgreSQL base platforms,
with verified cleanup and no server execution. Each has 145 installed packages;
the union is 96 exact source versions. Four official InRelease signatures and
compressed Sources hashes pass gpgv using public keyrings from those exact bases.
All 313 descriptors/source members were downloaded, SHA/size checked and bound to
the authenticated indexes, without extraction or execution. The source manifest
is 9385cb218b402e9943d7616241b296987e693df37bb35187351e89d670e319f6.

The new standard-library collector verifies exact versions, every descriptor
member, safe paths, closed output and deterministic no-clobber packaging. Failed
retries invalidate old success receipts. The publication gate requires an
anonymous full download of the canonical source ZIP, complete checksum, exact
controls/metadata and every source member before any binary push. Its small
coverage controls bind actual per-platform dpkg inventories; the runtime author
is wiring those checks into the PostgreSQL build without adding the 612 MiB ZIP.

Independent review approved the final ten source-control files, aggregate
5bb1b79799aa88c0d98037b7904530a9754d2583bba7d2a4255b6a4b27ddc08c. Both reviewers'
actual source verification passes; 16 delivery negatives/functional cases plus
five distribution-record cases and configured Ruff pass. The private deterministic
ZIP is 642043937 bytes, SHA5982592bbba9f1a17b10774bfaa3857dec3100e6cb4f236a61cb864a44d1814c.
Its local verification explicitly reports public availability false. No source
asset or new binary image is published yet; the distribution record remains
pending. This bundle covers PostgreSQL APT sources, not backend/web source terms
or whole-release legal clearance. See docs/reference/postgresql-source-delivery.md.
Next: complete the actual source publication/download evidence, independent final
runtime/release review and green hosted qualification before the publishing merge.

## 2026-12-21 — Qualify official Redis and publish PostgreSQL sources

The verified PostgreSQL source-only tag points to 994fce9d. Its public release asset
is published and an actual anonymous 642,043,937-byte download passes the complete
SHA, controls, metadata and all 313 member checks. It is not an application
release or binary-image publication. The sanitized receipt is in the December 21
publication-check evidence directory; source-only assets are retained unchanged.

Official Redis Bookworm now replaces the derivative build. Compose contains the
protected launcher, generated from canonical source and tested from a copy-only
empty directory. Actual AMD64 checks preserve 999:999 with cleared capabilities,
private mode-0600 tmpfs configuration, special-character authentication, no
password argv, AOF/queue payloads, restart and Alpine rollback. Eight infrastructure
transition/restore checks plus two credential-negative cases pass with verified
owned cleanup. PostgreSQL's 196 material files and 96-source build coverage pass;
its server, Trixie base and gosu remain unchanged.

The runtime source has independent final approval at aggregate
1685ea4b004554f51d0b89da2a8104c0e25168a1b2a27247c455f180703286ac.
The three-image release chain, exact external-vendor inventory/recovery binding,
native SPDX representation checks and bounded CI prerequisites are independently
approved at ad2839662dd0bc4242e71ba7db9caee1eac4a23ca3a55511bced21ea02c33971.
No vendor repository writes or ThreatLens Redis attestations remain. Actual
Docker storage IDs are distinguished from registry index/platform/config digests.

Operations: 362 selected, 361 passed, one explicit opt-in skip. Infrastructure:
40 passed; Compose contracts: 11 passed. Actual MCP current SDK 2.4 and explicit
2.3 compatibility both pass auto/legacy, proxy/OAuth/revocation and cleanup;
five baked research scenarios pass. Earlier SDK 2.4 stale-assert failure is
retained and fixed with an explicit version guard. Configured Ruff, ShellCheck,
actionlint and generated Compose parity pass. This remains an AMD64 working-tree
pilot with the earlier7c85 backend; final committed/native ARM gates remain.

The release record is rebound to the PostgreSQL-only source lock and actual
public source artifact but stays pending. Existing application source closure is
a concrete next unit: replace the same-version prebuilt database driver (old
vendored native libraries/incomplete source provenance) with source-built
psycopg-c/system libpq, and supply exact application OS source access. Its author
owns separate app/requirement changes, excluded from the Redis commit. No main
merge, application tag/image publication or deployment has occurred. User uv.lock,
backups and global configuration remain untouched. Next: finish that source/build
unit, repeat actual final-image gates, obtain independent final review and require
green hosted checks before the publishing merge.

## 2026-12-21 — Build the same-version database driver from source

Psycopg remains 3.3.10; psycopg-c is built from preferred source commit e81d4474
and linked to maintained Debian libpq17.12. Its old prebuilt native bundle is
removed. Preferred/generated C, exact tools, licenses and rebuild instructions
are retained; no compiler/build tools/pip remain in the runtime image. A real
default-user permission failure on the source archives was independently found,
fixed and rechecked with read-only root and dropped capabilities.

The final local candidate is sha256:544f8a88db90edcd27af5c2ced7f46ef680d8fe816effa34868180ba51fe438b,
label c9eab5de, version2.3.0. Two ELF extensions resolve18 dpkg-owned libraries;
all85 pure Psycopg,7 Certifi and50 Chardet delivered source files match retained
source. The100-row APT inventory hash is b9e69a2429bdb347c939e7fae60b147a11c70e84a0d9a16590a201beef1cdee6.
Actual research5scenarios, paid calls0, MCP SDK2.4 auto/legacy, proxy/OAuth/revocation
and owned cleanup pass. Full compiled-driver package/legal artifacts were exported
from that immutable image and regenerated, not copied from the old host environment.

The32-path source freeze has independent approval at edc456f8c9b3919e780d59c14722f1bf289d5cbb365d73f05ecca0af09fa7d1f.
Its six-path CI prerequisite/capture wiring is independently approved at
2b478be949a48676a24195941aacdc2ba83e03d03c99653539b1af028de2e8fd.
The two-file stopped-inventory helper is separately reviewed at
8ef81850aa0fb2cd9e7825914789974ed28232718e75eb864c5259b295d7949e.
It exports exact backend/web package DBs before execution and retains minimal
identity/hash/cleanup evidence without Env. A malformed cleanup Name failure was
found independently and fixed; forced termination/missing receipts remain failures.

Strict pin audits cover92 runtime/106dev/114SDK/5build packages with zero skips or
known vulnerabilities; actual runtime versions match the audited pins. The final
candidate scan/SPDX retains268 unfixed matches/194packages, zero fixable blockers.
Newly visible native advisory matches are retained without waivers. No generic
zero-vulnerability or legal-clearance claim is made.

Next: push this independently reviewed unit for final full/nativeARM hosted tests
and actual two-platform package DB capture. The application source-access unit
will reuse65 exact PostgreSQL source versions and three verified supplements;
web source recipes/bytes are being completed separately. The source/publication
record stays pending until those actual assets and coverage are complete. No main
merge, application tag/image publication or deployment occurred; user uv.lock,
backups and global host configuration remain untouched.

## 2026-12-21 — Close application source coverage and the combined source gate

Both native 0f79 jobs passed actual C-driver container startup/runtime/image scans.
Their stopped-image package captures have expected source/version labels and
verified cleanup. The synthetic merge f05403dd tree dd496f19 equals the 0f79
committed tree. Source captures alone are not runtime execution proof; the jobs'
actual server checks are separate. New tiny source controls still need their own
committed rebuild and native qualification.

Backend source closure: 100 packages/68 source versions on each real platform,
65 exact shared PG sources plus 3 supplemental sources / 8 files. Complete 46,334,632-byte
ZIP SHA 2705d68b6938f735afda34ec04965e98aa69c13dfffed2949536b24e6dc7dcba
verifies actual source tuples, signed snapshots and every member. Independent
13-path review approved 1b8780b54bb3e18c7fbe6da76067cf4d57ae7f5f02dd501840dd8aef586c0c50.
The default-app/read-only drift guard passes on d95ad75c; package or version drift
cannot bypass it. Original PG format/data remain unchanged; only its Python
package/CLI import compatibility was corrected for reuse.

Web source closure: 72 APKs / 21 declared source-required packages per platform,
14 groups/181 full recipe files/172 checksum members / 129,579,781 source bytes.
Inert original Git link blobs/modes and reconstruction instructions preserve the
source without active symlinks. The six nginx vendor packages have 12 verified
notice records on their separate BSD route. Source ZIP 135,047,288 bytes,
SHA ac1ae4e1fc6798137c67f748aac01ca5d6960ae4067469a242604ec7c866db3b.
Independent13-path review approved 1aa2dc3c0c46647e08247552f81a28662eb5fc348780cb622b8aa2aa766ac59d;
27 focused tests, Ruff, ShellCheck and actual native control checks pass.

Root's combined publication gate now requires all three exact source assets,
binds the backend's shared PG identity to the actual verified canonical PG asset,
and performs anonymous full byte/member verification before binary pushes.
Independent review found and fixed the missing shared-asset binding and malformed
URL object failure;7 application gate+6 record+16 legacy PG cases pass. The source
job budget is 15 min for the required 823 MB downloads. No exception/skip/token
forwarding was introduced. Actual local namespace API verification of both
complete application archives passes; neither is yet a public availability pass.

The source-only assets are ready for publication after this reviewed feature
commit. Next: upload immutable source-only releases, perform actual anonymous
combined verification, record the real source disposition, push the final branch
and require green full/native CI before main/tag publication. No main/application
release or deployment occurred; user uv.lock/backups/global configuration preserved.


## 2026-12-21 — Verify public source delivery before image publication

Source-only backend/web tags target df4571d9 and publish immutable archives with
the previously independently approved hashes. Actual anonymous combined download
at06:47UTC passes all three exact assets, full coverage/member checks and the
backend shared-PG binding. The sanitized public receipt retains only stable
identities; no project credentials or signed CDN URLs are published. The record
now identifies the actual release owner and independent engineering reviewers
and resolves the mechanical source/notice prerequisite, without legal clearance.
Runtime/image/promotion gates remain unchanged and publication repeats the actual
source check. Release notes and the publication ledger reflect this actual state. Final review
also corrected a stale MCP image-version example and clarified six owned
platform attestations versus two vendor Redis scan subjects and native SPDX
identity binding in the security operator instructions.

Next: require the actual distribution CLI and focused record/gate regressions to
pass, independently review this factual final record, commit and push the final
branch for full/native CI. Main/application tag/image publication still pending.
User uv.lock/backups/deployments/global configuration remain untouched.


## 2026-12-21 — Clarify archive provenance in release notes

Final independent documentation review distinguishes signed PostgreSQL/backend
APT metadata from commit-bound Alpine Git recipes. Only the release-note wording
and this checkpoint change; source bytes, controls and actual receipts are
unchanged. Whitespace validation passes. The ensuing full hosted CI must qualify
the actual final commit before merge; earlier head results remain scoped.


## 2026-12-21 — Pin provenance verification for publication recovery

Main80ba publication50751228272 passed every required gate; all three promoted
indexes and both architecture manifests/configs are anonymously readable. The
v2.3.0 tag50757158903 passed quality and native runtime checks but stopped in
read-only promotion preflight. Both backend filesystem/runtime configurations
match main; two history timestamps changed the OCI digests. No version-tag or
channel mutation occurred during that failed promotion, and the tag is preserved.

A pinned GitHub CLI2.108.0 installer now verifies the official archive, executable
and MIT notice, installs only in an explicit task directory and refuses modified
existing contents. Four focused cases/Ruff and actual official-archive installation
pass. Independent security review approves both source files; the original main
provenance also passes the standard verifier with exact source/signer identity.
No authentication/global configuration was changed.

Next: complete independently reviewed immutable-cohort selection and explicit
release-qualification evidence, prepare2.3.1 and require new main/tag publication
gates. User uv.lock/backups/deployments remain untouched.


## 2026-12-21 — Select only the verified original main image cohort

The strict resolver requires all three full-SHA indexes and six exact platform
configurations with matching application/source identity. It verifies nine original
main SLSA statements with the pinned standard client, exact certificate/source/
signer identity, repository and owner numeric IDs, issuer and hosted-runner
identity. Push and manual main triggers must agree with the signed statement.
Only an authenticated all-three404 main result permits new builds; tag misses,
partial sets, alias conflicts and registry/verifier uncertainty fail closed.

Eleven focused cases/Ruff and independent review approve source aggregate
c895f8f7cb3920650dd995fd818040d028d6aa6ab2c0c534f6b7cd9fe161afdf. Actual
read-only pinned-client verification of all nine existing80ba subjects passes;
both tag and main selection contexts bind all six selectors to the promoted
main leaves/configs. These are actual existing-subject interoperability checks,
not qualification of new2.3.1 images. No registry writes occurred.

Next: integrate the independently reviewed workflow and completed-promotion
qualification predicates, finish2.3.1 metadata/docs and require full hosted gates.


## 2026-12-21 — Reuse qualified subjects through every publication gate

The workflow now performs complete immutable selection before any platform push.
One effective digest drives every blocking/raw scan, SPDX/source export, attestation
and downstream artifact. Tags cannot rebuild; reused leaves/indexes retain verified
original build provenance and gain fresh SBOM/release-qualification attestations.
The custom predicate requires exact fresh platform evidence or a complete schema2
promotion journal, acknowledged/hash-bound recovery plan, verified aliases and the
canonical Redis binding. Original immutable/promotion/recovery code is unchanged.

Independent eight-path source/wiring review approves aggregate
d8561a6b3eadfaa34df4e1d2d8862e5fa974b516760349f27a69aa8d7d9fc862. The
reviewer's38 focused tests/Ruff/actionlint and nine actual-main predicate integrations
pass, including missing-journal and noncanonical-vendor negatives. The complete
working-tree operations selection passes451/452, with one explicit opt-in skip.
These are scoped local/actual-existing-artifact results; new2.3.1 hosted execution
and genuine qualification attestation publication remain required.

Next: finalize/review2.3.1 metadata and operator instructions, commit the version,
push main and require full successful publication before the new version tag.


## 2026-12-21 — Prepare version 2.3.1 after immutable preflight protection

Version helper updates application/container/web metadata and both recipe copies;
API/OpenAPI artifacts are regenerated at2.3.1. The release guide preserves the
2.3.0 feature/upgrade contract and explains its unsuccessful tag. Operator/security
instructions now require successful main publication and anonymous access before
tagging, original-provenance reuse with fresh qualification, and reconciliation
for partial/missing evidence. The publication ledger and sanitized actual failure
receipt distinguish identical runtime bytes from changed OCI metadata.

Next: independently review these exact metadata/docs and the final committed
snapshot, run appropriate operations/lint/version/secret checks, then push main
for full hosted publication and require success before creating v2.3.1. Existing
v2.3.0, immutable main subjects, source assets and user files stay preserved.


## 2026-12-21 — Await configuration readiness in real browser qualification

Newmainf8fe run50765072727 exposed a WebKit legacy-summary visibility failure.
Independent trace/source reviews observe the provider response arriving during
pointer dispatch and changing page scroll; statistics passes and no provider API
failed. This supports an initial-loading race, not a demonstrated product click
handler defect. The browser case now waits for saved providers/Add readiness and
feature-assignment/account-quota loading to settle before the original pointer
click. Native summary/heading, credential/routing checks, deadlines and0retry
policy remain unchanged. No production UI/API/driver code changes.

Browser TypeScript checking passes. The real disposable provider/statistics
harness passes6/6 across Chromium/Firefox/WebKit,0skips/retries, with verified
empty owned containers/processes afterward. Independent exact spec review approves
SHA7c9867f5ca4bfccf967872f068548148302c58dce88a85108237811e00a36a3f. This
local functional check uses the existing binary-driver environment; it does not
qualify final C-driver/baked images. Next: push this tested fix on2.3.1 main and
require the entire hosted publication before creating its version tag.

## 2026-12-22 — Isolation, dashboard privacy and maintenance

Reviewed published 5bc2820c. 3d972f0f changes the feed upsert and item constraint
with migration 0129. The 18 focused PostgreSQL feed identity and migration tests
pass including two handling labels in both orders. b799c2c5 clears notes only
during layout serialization. Both DashboardPage suites (65 tests) and tsc pass.
[Maintenance evidence](../reviews/2026-12-22-maintenance.md) covers the GitHub
settings readback, open proposal review, resolver conflicts, fresh scans and
weekly summary. Pip check, root lock resolution and all 222 security operations
tests passed. The scan covers published images. Qualify new images separately.

## 2026-12-22 — Integrated hardening and operations

Reviewed changes through d91b94f4 on the post-2.3.1 branch. Authentication,
OIDC provenance and recovery are in the auth routes, user directory, Account
and Login pages and recovery quarantine. HTTP, SMTP and provider code use
exact origin controls and bounded regex redaction. Pipeline, graph, retention,
live-authorized statistics, queue admission, operations CLI and private ledger
changes are documented in the [upgrade sequence](../reviews/2026-12-22-maintenance.md).
Migrations 0129–0133 form a single head.

The populated CI migration sequence passed twice including Alembic check,
downgrade to base and clean upgrade. The first combined run exposed a conflict
with migration 0078's automatic AI governance update. 81eb6dd4 preserves that
restriction and enforces receipt transitions. All 17 focused audit/AI tests
passed. 81735d8b separates webhook ages including adoption, 12 integration cases
passed. A 0068 fixture needed historical fields, corrected at 8b2e4c8b with
35 migration cases passing. Review also identified a repeated-role PATCH and
a hidden-tool catalog limit. The fixes at 421c53a4 and 3bf22dae passed their
focused OIDC and connector tests. Audit, redaction and credential changes were
independently rechecked at 81735d8b.

Ruff and strict mypy passed on 19 selected Python files. The first integrated
frontend run passed 1,827 tests, lint, build, dist smoke, bundle budgets and
browser type checking. Disposable Chromium WebAuthn passed with a virtual
device and real HTTPS application. Docker drill and quarantine checks passed
on 9b872d83 with the 90bf9e80 image. The same image passed an offline policy
probe with Compose JSON and secure login settings. No host timer was enabled.
Next run the full integrated suites and [image capacity procedure](../reference/image-capacity.md).
The strict Python audit still blocks release. See the advisory above.

## 2026-12-22 — Integrated verification and capacity

Reviewed the application through 639af521, the host tools through ef67780b and
the isolated evaluator tests at 6e23f52e. The [maintenance record](../reviews/2026-12-22-maintenance.md)
contains upgrade steps, dependency blockers, remote housekeeping decisions
and [image measurements](../reviews/evidence/2026-12-22-image-capacity.json).
Changes since d91b94f4 include the account directory, OIDC role history, IOC
and investigation projections, incremental publication-date corrections,
migration tests, type checking and the test-only PDF reader. Independent
review found two privacy and authorization issues. ccb8b7a0 keeps the first
raw spelling of a shared indicator out of restricted projections. 827f12b2
preserves the prior synchronized role when synchronization is paused.
The revised graphs, Atom fallback, worker settlement checks, monitoring
validator and planner refresh also received independent read-only review.

- Five isolated pytest groups at 402006c6 using PostgreSQL and Redis produced
  5,458 passes and five skips. Three optional SDK cases were absent in those
  groups. With the pinned SDK installed, 119 protocol and two HTTP tests
  passed. The two remaining opt-ins concern a separate controlled workload
  and worker death. There was no fault-injection campaign.
- Follow-up runs passed 104 feed and rollup cases with the Atom correction
  and 110 PDF, citation and SDK cases with the updated reader. Six new tests
  at 6e23f52e cover payload bounds and failure responses. Running
  `pytest tests/unit/test_{bounded_regex,ai_redaction}.py --cov=app.services.bounded_regex --cov-branch`
  passed 50 tests with 100% coverage on the named module. Overall hosted
  coverage was not measured locally.
- The final frontend passed 1,829 tests across 217 files, lint, production
  build, distribution smoke, bundle limits and browser type checking.
  Playwright repeated enrollment, sign-in and recovery against a disposable
  HTTPS server using a Chromium virtual authenticator. Hardware devices
  and other browsers remain separate qualification targets.
- `python -m unittest discover -s tests/operations` ran 477 tests with one
  opt-in skip. The corresponding recovery suite ran 137 with five skips.
  Separately, four disposable PostgreSQL recovery cases and the scheduled
  restore drill passed in Docker. A repeat scheduled run with the 639af521
  image passed. No host-loss simulation or installation of timers took place.
- An independent check of `scripts/operations/publish_runtime_metrics.sh`
  reproduced silent loss of one alerting credential row. c81ce452 added
  `validate_runtime_metrics.py`, a complete 69-series fixture and collector
  tests. An independent recheck against the real formatter rejected all
  single-line omissions and duplicates. The capacity runner now checks the
  same contract with live database and broker observations.
- `qualify_image_capacity.py --analyze` on the same ef67780b amd64 images
  completed 360 scheduled reads each at 100k and 200k using default database
  limits. Overview p95 was 147 ms and 236 ms. The record includes all six
  attempts, including the three failed schedules without the refresh.
  Each disposable project verified removal. The 200k peak was close to the
  memory cap. Repeat on deployment hardware before sizing.
- Backend Ruff passed and strict mypy passed for 27 configured modules.
  `check_dependency_environment.py` found no drift among 103 development
  and three SDK pins. Runtime lock generation, legal inventory comparison,
  web audit, actionlint and source-size checks passed. Both strict Python
  audits still report CVE-2026-137940. No exception was applied.

The only live repository setting changed was main protection. All 20 contexts
and app IDs matched PR 60 check runs. No source was pushed, deployed or tagged.
The next release step is to resolve the outstanding Pillow advisory, repeat
the strict audits, PDF checks and image verification, then obtain the required
hosted checks and independent review of the proposed merge revision.

## 2026-12-22 — Prepare 2.4.0 publication

3290c155 updates VERSION, application and image metadata, build recipes and
the generated API. Version, Compose and workflow contract tests passed.
Public source verification passed against the checked-in disposition.
The release owner authorized shipping with the outstanding Pillow advisory.
The [release decision](../releases/2.4.0.md#accepted-python-dependency-risk)
limits that exception to one unfixed finding for 2.4.0 through January 21 UTC.
The strict lock and installed SDK environment scans both reported only that
finding. The wrapper and workflow tests check that other failures still block
publication. Next verify all protected checks, main publication, anonymous
access to both image architectures, then the matching version tag workflow.

## 2026-12-22 — Bind Alpine bootstrap packages to reviewed sources

Both web builds in PR 61 run 51169993223 rejected apk-tools and libapk
3.0.14-r0 after Alpine replaced 3.0.13-r0. The local cached layer hid this
difference. docker/web.Dockerfile now pins the nginx base and uses a read-only
build mount under web/build/alpine. The signed 3.0.13-r0 APKs and matching
source ZIP retain the [existing GPL-2.0-only disposition and original
sources](../../web/build/alpine/README.md). No source check or scanner was
disabled. Architecture-specific signature checks passed for all four APKs.
The fresh amd64 build passed its exact database check and the image inventory
comparison. All 28 application source tests passed. Repeat both native CI builds
and the remaining release gates on the corrected commit.

## 2026-12-22 — Drain synthetic origin requests before browser teardown

All 20 protected checks passed for 96739fd9 on PR 61. The sustained backend
comparison 51170086159 against 5bc2820c used 1eb4d85b before the web packaging
correction and reported no flagged regression. Main publication 51175753668
then encountered a Chromium fixture error after the assertions passed.
A font callback at login.example.test was still in flight at context shutdown.

web/browser/fixtures.ts now unloads synthetic documents while the network
guard remains active, waits for pending handlers and leaves redirect handling
under browser interception. No retry or ignored error was added. In isolated
Playwright 1.66.1 containers with networking disabled, delaying the 400-weight
font response by 800 ms reproduced the failure four times on the old revision.
All four delayed cases passed after the change. With unmodified assets,
Playwright passed 24 Chromium cases across six repetitions and six Firefox
and WebKit cases with the two Chromium-only cases skipped. Browser TypeScript
and targeted ESLint passed. Repeat the protected checks and main publication
on the corrected revision before tagging 2.4.0.

Independent review of 389f268c identified that forwarding redirects to
Chromium could allow follow-up requests outside the route handler. The
synthetic asset proxy now rejects redirects explicitly. An isolated Vite
probe returning HTTP 302 for the font produced the expected fixture failure.
All four delayed cases and all ten applicable browser checks across the
three engines passed on the updated fixture with retries disabled.

## 2026-12-22 — Verify registry alias changes after publication

The 20 protected checks passed for 59b320bf on PR 72. Both native stacks
passed in main run 51188533857. Three promotion attempts failed while updating
PostgreSQL aliases. In each case rollback observed the intended digest and
restored the previous one. Separate public reads confirmed all six channel
tags and the three immutable indexes after each attempt. The original journal
could not distinguish a lost write acknowledgement from a delayed read.

The registry client and promotion script under scripts/security now distinguish
write and readback failures and bound verification reads after a successful
write or restore. Repeated stale reads cannot certify recovery of an
unverified change. The two registry and promotion test modules under
tests/operations exercise these cases with simulated responses. Ruff passed
and unittest discovery for `test_security_*.py` passed all 232 tests. Retry
through protected branch checks and native image publication before tagging.
