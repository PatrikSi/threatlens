# Production readiness review — 2026-12-03

## Scope and evidence

Fresh review begins at `89be9b79` on `expand-ai-research`. It covers the shipped
analyst/admin UI, API contracts, authentication and authorization, AI/MCP and
external-data boundaries, durable work/recovery, query/resource bounds, migrations,
operator deployment and package security. Three separate agents review security,
backend resilience and UI workflows; the coordinator reviews integration gaps,
dependencies, deployment and final evidence. No installed SOC product profile
defines requirements for this repository. Existing ADRs remain authoritative.

The local qualification target is Linux/amd64 Docker with PostgreSQL16/Redis7,
Python3.12 and Node22, plus the pinned Chromium/Firefox/WebKit browser matrix.
Source review and controlled services do not qualify paid model vendors, hosted
MCP clients, ARM64 execution or the actual production deployment. Public image
promotion still requires the repository's per-architecture hosted gates. Existing
user environment files, deployment resources, untracked `backend/uv.lock` and
`backups/`, authentication and global settings are preserved. No push or deploy
is part of this review.

## Findings and disposition

| ID | Priority | Finding | Current disposition |
| --- | --- | --- | --- |
| R01 | P1 | The maintenance stale-task selector omits research. Its generic 10-minute grace also consumes the entire maximum research deadline, so a selector-only fix cannot provide timely replay. Expired queued/running runs need bounded settlement without a returning AI consumer. | Fixed with bounded research reconciliation and additive migration `0127_research_deadlines`. Four realistic cases failed on the original source; 87 affected tests pass. A separate security reviewer checked the final locks, replay decisions and tests. The full 5,210-pass backend gate and all critical coverage floors also pass. |
| R02 | P2 | Statistics maps research usage and queue rows to `other`, hiding the new workload's costs and state. | Fixed and independently reviewed by the coordinator; two regressions failed before, and the 40-case affected integration group passed after. Full backend and real-server statistics workflows pass. |
| R03 | P2 | Structural encryption wrappers containing raw JSON are treated as encrypted; connector credential reads also accept raw dicts. Imported/corrupt state can bypass mandatory-new-store admission. | Fixed. Versioned-ciphertext admission and optional connector semantics pass 33 focused tests; the coordinator independently reviewed the exact delta. Full native/report/inventory compatibility passes in the combined backend gate. |
| R04 | P2 | Worker checkpoint/replay paths use permissive JSON decoding for mandatory research steps; terminal bookkeeping can promote plaintext artifacts into valid envelopes. | Fixed. Strict encrypted-object worker reads and terminal preservation pass 69 affected tests; a separate security reviewer verified final source/tests. The combined backend and five baked-image research scenarios also pass. |
| R05 | P2 | Runtime lock includes lxml-html-clean 0.4.6 affected by [GHSA-vfhw-gfwp-vxfj](https://github.com/advisories/GHSA-vfhw-gfwp-vxfj), published to the advisory database on 2026-12-03. | Updated to 0.4.7 without other pin changes. Exact lock resolution, strict runtime/installed audits and 76 affected regressions pass. A fresh backend image and the unchanged web image pass vulnerability policy and exact packaged inventory/notice verification. Full backend, populated migrations, actual-image research and 11-role stack checks also pass. |
| R06 | P3 | Operator instructions name only migration 0126 and describe an obsolete Debian package upgrade allowlist. | Updated research/recovery/release/model docs for migration 0127, strict checkpoint reads and bounded deadline reconciliation. Release instructions now match the full installed-package upgrade and minimum-version checks in the actual Dockerfile. |
| R07 | P2 | Automatically created test PostgreSQL/Redis fixtures publish known/unauthenticated synthetic services on all host interfaces without resource limits. | Fixed to explicit ephemeral localhost bindings and memory/swap/CPU/PID limits. A separate reviewer checked the actual patch. Two real SDK HTTP cases passed through an observer that preserved every Docker argument and independently verified actual limits, bindings and owned cleanup. |
| R08 | P3 | The research image qualifier creates mounted `.env`, provider source and CA files unreadable to the nonroot image UID under restrictive umask 077. | Fixed explicit read permissions on those synthetic read-only binds while retaining a private 0700 host parent. Separate security review cleared the exact delta. The unchanged baked image now passes all five real API/Celery research scenarios under the same restrictive umask, with complete owned cleanup. |
| X01 | Rejected | A suspected report read/write UI mismatch assumed write permission did not imply read. | Canonical backend/frontend permission helpers intentionally imply read from write. The proposed changes were reverted; failed experimental tests are retained as a rejected finding, not product failures. |

## Final local validation

Functional revision: `743b04ef54312dc665d0dc7124fd9333c53a264b`. Eight coherent
review increments use author and committer `Patrik <patrik@local>` and plain
imperative subjects. Subsequent closure changes are documentation/evidence only.
The final source review has no further established material findings within its
risk-directed scope; this does not assert that every repository line was manually
reviewed or that all possible defects are absent. Approved research/MCP scope is
implemented; the independent ingestion roadmap remains outside ADR 0009.

| Gate | Actual outcome |
| --- | --- |
| Full backend | 5,210 passed, five explicit skips; zero failures/errors. Combined statement/branch coverage 87.1863%, branch-only 75.9276%; all critical floors pass. |
| Frontend | 1,806 passed in 216 files; strict lint, app/build-config TypeScript, private production build and actual bundle smoke pass. |
| Browser interactions | 165 engine/case checks: 55 per Chromium, Firefox and WebKit. |
| Real-server browsers | All 63 engine/case checks in all 11 specs: 21 per engine, zero skips/failures. Real API/PostgreSQL/Redis, session/CSRF/OIDC, access withdrawal, providers, reporting, exports, processing, webhooks, governance and accessibility. |
| MCP SDK | 119 protocol and two authenticated route cases pass with pinned SDK 2.3.0; zero skips. Two additional real route cases verify corrected automatic fixture arguments and actual Docker limits/bindings/cleanup. Counts overlap other gates and are not summed. |
| Operations/recovery units | 159 passed/one opt-in skip; 123 passed/four opt-in skips respectively. Separate opt-in outcomes follow below. Shell syntax and ShellCheck pass. |
| Populated migrations | All 14 canonical CI stages pass: retained 0042/0100 fixtures upgrade to 0127, both verifiers and downgrade guards, no metadata drift, downgrade to base and upgrade to head. |
| Full canonical Compose | All 11 roles verified: ten persistent services healthy, migration exits zero. Login/logout, readiness, version, nonroot roles, limited runtime database role, exact baked source, notices, upload wire limits and API/nginx log privacy pass. |
| Actual-image research | All five real API/Redis/Celery scenarios pass against baked 2.2.0 source: cited retrieval, idempotency, duplicate delivery, inflight cancellation and source withdrawal. Four private stub calls; zero paid calls. |
| OpenSearch contract | Canonical contract passes against actual pinned 3.8.0: launch/poll, persisted identity, duplicate suppression, withdrawal and lost-response explicit-binding recovery. Synthetic local evidence only. |
| Docker backup/restore | Four canonical cases pass, zero skips/failures/errors: backup/drill/destructive restore, offline legacy ownership/sequence upgrades, and split-role migration round trip. Exact current backend image; complete owned cleanup. |
| Disposable source-loss reconstruction | One canonical case passes, zero skips/failures/errors: source removal, reconstruction with new credentials, restored synthetic-key decryption, quarantine and runtime-role checks. Exact current image; complete owned cleanup. This same-host simulation does not qualify an independent recovery target. |
| Dependency/image policies | Strict runtime 96-package, installed backend 105-package and SDK 113-package audits pass without vulnerable/skipped distributions. npm reports zero vulnerabilities at every severity. Actual backend/web images pass fixable HIGH/CRITICAL policy with Trivy 0.76.2 and a fresh database. Packaged inventories/legal trees match the exact image pair. |
| Static/contracts | Backend Ruff, compile checks, source-size gate, regenerated API/preview fixture consistency and runtime lock reproduction pass. Canonical concurrent smoke passes; sustained capacity is not inferred. |

The full backend run froze 1,304 files. Its later sole source difference is the
separately reviewed/tested R07 fixture configuration; full-run assertions and
product source remain unchanged. The original full gate's daemon-owned fixtures
were uncapped and bound on all interfaces, explicitly disclosed and subsequently
removed. Its actual client cgroup had a 1.5 GiB hard cap, no swap, peak
1,131,397,120 bytes and zero OOM/limit events. The later fixture proof verifies the patched
source arguments without inserting limits in the observer. All 715 tracked web
input hashes remain unchanged through final browser checks.

Retained failures are distinct from passes: a rejected report-permission
hypothesis; the initial Firefox accessibility-scan timeout under excessive
container memory reclamation; zero-test real-server startup under exhausted
host inotify watchers; the public qualifier's restrictive-umask permission bug;
the first private Compose validator's missing host import path; and a private
source-loss checksum validator using string instead of canonical Path ordering. Full-engine
reruns use unchanged assertions/timeouts, corrected private memory/polling
settings, and verified cleanup. The qualifier correction is committed as R08;
the private validator now reads literal migration metadata without importing host
settings. The canonical source-loss test passed before the extra checksum
validator failed; a fresh unchanged-test repeat then passed the corrected validator
and all cleanup checks. No failed attempt is relabeled as passing.

The backend image is
`sha256:6c5942d0918c979d23127ffade07fb24fbdcad0ffb293624164eacaf16c71b98`,
built from normal Dockerfile/source revision `03729948` with `--pull --no-cache`.
Its unchanged 827-file runtime fingerprint is
`98a4d70c190815482f897076267485484b086c174870883258103d9c2e1a316b`.
The unchanged web image is
`sha256:13ec39c29ba769d021f60db5245a41f3a527439282b7e720e7bf47d9bbcfa6dd`.
Later changes affect only host test harnesses, inventories or documentation;
actual image probes verify current baked source rather than relying on a version
label. Private logs, traces, manifests, resource events and cleanup proofs remain
under `/home/patrik/.local/state/threatlens/review-20261203-89be9b79/`.

## Release boundary and next step

Implementation and the recorded local qualification are **verified in scope**.
No established material code findings remain after the final independent reviews.
The [sanitized evidence ledger](evidence/2026-12-03-production-readiness/summary.json)
records exact counts, source/image identity, frozen receipts, skips and boundaries.
Public production promotion is **not yet qualified**. The repository requires hosted final-revision
quality gates, including both CodeQL languages; backend/web builds and scans for
both amd64 and arm64; smoke tests of the exact published per-architecture digest
pairs; and gated multi-architecture promotion. No ARM64 execution, hosted CodeQL,
registry digest promotion, push, tag, merge or deployment occurred in this review.
The amd64 paired-inventory comparison is a pre-merge/local gate; publication's
exact-digest smoke is a distinct check and is not described as repeating it.

Controlled providers and local services do not qualify arbitrary remote MCP
servers, paid vendors, production TLS/ingress, hardware, sustained volumes or real
independent key escrow/recovery. New AI/MCP execution gates remain disabled by
default. The next executable release step is the authorized final-revision CI and
per-digest publication workflow described in [the release process](../reference/release-process.md).
Apply migrations through 0127 before rollout. Existing environment/deployment
resources, global configuration, remotes, `backend/uv.lock` and `backups/` remain
preserved. Full commands, changed files, revisions, limitations and outcomes are
recorded in [the work log](../engineering/work-log.md).
