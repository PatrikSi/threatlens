# Maintenance implementation and qualification — 2026-12-20

Latest publication work is tracked in the [December 21 check](2026-12-21-publication-check.md);
this document preserves the December 20 local qualification.

The maintenance implementation is on `maintenance/2026-12-20`, prepared as
**2.3.0**. Final image source is `7c85d552e7c0a5ed3cafec764d817977afe50fed`.
The complete backend suite, final four-image stack/inventories, baked research,
infrastructure transitions and bounded browser qualifications pass. Independent final source reviews and local gates are complete.
This is a qualified local candidate, not an external publication or production
readiness declaration.
Release-control source is independently verified at `886a02c3`, followed by the
reviewed lint-enforcement commit `ec26a293` and scanner-precision commit
`74f5dea5`. No push, release tag, registry
publication or deployment has occurred. Hosted
CI, registry attestations/promotion and ARM64 execution remain separate gates.

Baseline is `7c89d076`, application source `f7e1f589` / 2.2.0. This ledger closes
forward from the [assessment and plan](2026-12-20-maintenance-assessment-and-plan.md).
Its read-only/no-execution statements describe that original assessment, not
this authorized implementation. The December 3 publication passed for 2.2.0;
that historical result does not qualify the maintenance branch.

## Workstream coverage

| Plan | Implemented outcome | Evidence and limits |
|---|---|---|
| A1 | Separate clean runtime/development/SDK environments and read-only pin-drift diagnostic. | 92 runtime / 106 development / 114 SDK packages audited without findings; existing environment, untracked `uv.lock`, backups and deployment preserved. |
| A2/A3 | Compatible Python/frontend refresh, minimatch 11.0.19, normal peer resolution, separate major Dependabot proposals. | Clean installation, strict audits, pip checks, pin diagnostics, full backend/frontend tests and actual SDK 2.4 qualification. No forced peer resolution. |
| A4 | Python 3.12.16/Debian13, nginx 1.31.11, Node 22.24.0/npm 11.21.3; release-paired PostgreSQL 16.16 and Redis 7.4.12 packaging. | All four native images built from the clean committed archive. Same server binary hashes; source/license/material integrity and eight actual transition/restore cases pass. Hosted/ARM64 gates remain. Optional runtime-major migrations stay separate from patched supported lines. |
| B1 | Available secret scanning, push protection and Dependabot automation enabled; existing ten CodeQL dispositions independently reconciled; recurring pinned scanner/canary. | Zero open CodeQL alerts at recheck; real history/canary checks. Personal-repository validity-check entitlement unavailable. New workflow activates on merge; no fabricated branch protection. |
| B2 | Canonical backend/private proxy no-store; successful public fingerprinted assets remain cacheable. | Focused header tests, actual 32-case proxy matrix and nginx transport/status checks. Error/HTML/private responses do not inherit immutable caching. |
| B3 | Complete all-severity/unfixed JSON, SPDX, exact platform/image binding, scoped dispositions and attestations for all four image families. | Final native scans are separate from older-main findings. No blanket exception or zero-vulnerability claim. Hosted attestation/promotion unexecuted. |
| B4 | Actor/session/CSRF/revocation/cache matrix, negative authorization tests and ASVS category map. | Actual synthetic proxy matrix and complete application/browser regressions. No generic DAST or ASVS certification claim. |
| C1 | Repeatable bounded browser and 10k/100k HTTP/database/queue measurements. | Seven retained HTTP runs, 5,938 attempts and 271 profiler observations. Ten-thousand comparison passes; 100k/30s inconclusive; 100k/60s candidate passes while baseline fails. Historical 2.2 / PostgreSQL 16.14 conditions do not size the final images. |
| C2 | Public precompression/fingerprinted fonts, aggregate bundle budgets, safe empty-report polling backoff and stable initial research layout. | 1,824 Vitest tests/217 files; Node budget/comparator tests, types/lint/build/dist;228 browser engine/cases plus12 affected research reruns. Final80-navigation candidate transfer savings and timing flags retained. |
| C3 | Count-free actor/credential/policy/filter-bound article cursors, composite index, overview 7→4 queries and optional bounded feed breakdown. | PostgreSQL 100k plans, migration/legacy/cursor/security regressions and independent source review. UI discloses100-feed truncation without truncating totals. |
| C4 | Measure cache eligibility before adding cross-request state. | Mandatory authorization fences assign an XID: the conservative MVCC cache has zero eligible hits. Preserve fences and optimize reads; no ineffective result cache added. |
| D1 | Typed durable AI receipt settlement, report preparation, SMTP preparation and atomic metric-cohort phases. | 182 focused regressions and independent review preserve transaction/receipt/retry/I/O ordering. |
| D2 | Two-module strict mypy pilot, explicit MCP cursor protocol and enforced real SDK version/import. | Declared modules pass typing;119 protocol+two HTTP official SDK cases pass without skips. The imported ORM/backend remainder is explicitly outside this pilot. |
| D3 | Unit/services-a/services-b jobs, stable test IDs, complete nonoverlapping collection proof and unchanged coverage floors. | Complete ordinary run: 5,321 passed, five explicit skips in 38m21s; overall 87.23%, reporting 87.54%, critical floors pass. No hosted timing claim. |
| D4 | This ledger, work-log checkpoints, release notes, operator/runbook updates, architecture decision and independent final reviews. | Final subject evidence and reviewed revisions are linked below; unresolved environment/vendor/legal limits remain explicit. |

## Exact source and runtime scope

The four final local subjects are tagged `maintenance-7c85d552`; all carry app
2.3.0 and full source revision labels. The clean archive contains 2,972 tracked
files, SHA256 `c53502273fdf465f53d9e207c7ae0603d39169952b1e9022caea4f0544235c76`.
It contains no deployment `.env`, untracked `backend/uv.lock` or backups.
Image identities and final stack/inventory results are in the
[machine-readable qualification summary](evidence/2026-12-20-maintenance-assessment/final-qualification.json).
Local Docker ImageIDs are distinct from registry platform-manifest digests.

The full backend run used host Python 3.12.3 with the exact current dependency
pins and fresh official PostgreSQL 16.16/Redis 7.4.12 digests. Native image smoke
uses Python 3.12.16. Five full-run skips comprise optional SDK/module and capacity
cases; separate real SDK and capacity qualifications execute those optional
paths. The later semantic all-four Compose/version assertion passes13 focused
contracts and preserves its existing test ID. No broad test/coverage floor was
reduced. The final three-lane collection proves all 5,325 IDs are represented
exactly once: 3,550 unit, 907 services-a and 868 services-b. One full-run skip is a
module-level collection skip and therefore is not a selected test ID. This is
collection evidence, not a claim that hosted lane jobs ran. The 228-case browser qualification used Playwright 1.66.1, all three engines,
zero failures/flakes/retries; six disabled-AI skips ran in separate enabled fixtures.

## Performance interpretation

The [retained HTTP report](2026-12-20-retained-http-capacity-review.md) and its
committed raw/derived evidence passed independent final review at `8afa088e`.
The 100k/60s candidate completed 945/945 HTTP 200 responses and all synthetic
producer/export/receipt phases, but the paired baseline returned two HTTP 503s.
A clean 100k latency comparison therefore cannot be claimed. The candidate's
20-reader p95 was 5.28 seconds in a constrained lab, not a production SLA.

Host-built 2.3.0 benchmark assets have index SHA256
`270fe4b5852dff4094fcdd6d2cf52cd79e4d0f5726e1f11d8d7c54869eccc72c`.
The [final comparison](evidence/2026-12-20-maintenance-assessment/frontend-loading-2.3.0-comparison.json)
recomputes exactly against the frozen baseline/browser/harness/resource ceilings:
cold transfer falls 61.35–64.08%, warm 93.78–99.65%; research-detail observed CLS
falls about 0.3365→0.04 and all candidate CLS stays below 0.047. Five readiness
medians increase 418–482ms. Native LCP cannot disprove later target-content delay;
expectation polling is a possible explanation, not a proven dismissal. Retain
all five flags and five-sample limitations.

The actual final web image has a different index,
`417754538f73ffb852f2a5d4880757178f4d266a80d5669670a1f3961633fe89`.
Its separately exported bytes passed their own 80-navigation frozen-harness run:
the [baked comparison](evidence/2026-12-20-maintenance-assessment/frontend-loading-baked-2.3.0-comparison.json)
retains six readiness-median flags, the same transfer-saving range and no native
LCP/CLS/long-task flags. Do not equate host-built and baked asset identities.
The [450-navigation diagnostic](evidence/2026-12-20-maintenance-assessment/frontend-native-readiness-summary.json)
verified identical native/original-locator elements and used a clean repeat for
the potentially CPU-contaminated baseline groups. Eight baseline-to-baked native
target-visible median changes were −0.402 to +8.785ms; no matching 450ms delay was
reproduced. Hundreds of milliseconds of expectation wait after target visibility
were observed directly, including in the unchanged baseline. The original flags
remain preserved as polling-sensitive observations. This visibility proxy adds
measurement overhead and does not prove presentation, interaction or an SLA.

## Security, licensing and release boundaries

The [backend residual advisory review](2026-12-20-residual-os-advisories.md)
preserves vendor-unfixed findings and reachability uncertainty. The maintained
PostgreSQL final subject retains 406 matches, including 73 HIGH and one CRITICAL
libxml2 `CVE-2026-6653`; stable vendor fixes are unavailable in the reviewed
subject. Final web/Redis subjects have zero findings. All four pass the zero-fixable-HIGH/CRITICAL
policy without exemptions. Final image scans must retain fresh exact identities
and every severity. The exception policy remains empty; monitoring assignment
is not risk acceptance. Maintain weekly and before-promotion rechecks.

[ADR0010](../architecture/0010-maintained-infrastructure-images.md) records the
narrow packaging decision. PostgreSQL/Redis server binaries and stock startup/
storage contracts are unchanged. Redis now adopts old root-owned AOF files and
drops to its service account, stores config mode 0600 on tmpfs and avoids password
arguments. Eight actual cases test exact old/new payloads, restart, stock rollback
and PostgreSQL dump/restore. They do not prove power-loss recovery or repair an
arbitrary retained deployment. Assess conditional vendor REINDEX/extension work
in the [minor-upgrade guide](../reference/postgresql-minor-upgrades.md).

Exact source/license/notice/build materials are retained and verified from actual
images. Redis RSALv2 and SSPLv1 alternatives remain intact; no commercial terms
are selected and engineering review is not legal clearance. Release owners must
resolve redistribution/source obligations for the actual delivery model before
external publication. A separate, source-lock-bound distribution record remains
honestly pending; the pipeline blocks every platform push until it is resolved.
Ordinary PR/local tests remain available. Four-family alias promotion is explicitly non-atomic and
retains verified rollback/incomplete-bootstrap evidence.

Private raw evidence is under
`/home/patrik/.local/state/threatlens/maintenance-20261220/`. Public summaries are
under this review's evidence directory. Never publish credentials, cookies or
raw secret matches. Independent reviewers assessed actual corrected source and
outcomes, including false-pass fixes in cursors, process cleanup, image identity,
material symlinks, exact payload preservation and same-connection Redis fencing.

Final local controls include 310 operations cases (309 passed, one explicit
host-loss qualification skip), including 103 security cases,
project-configured Ruff with unchanged complexity 25, the two-module mypy pilot,
actionlint, shell syntax and extracted ShellCheck 0.9.0. The inventory phase
refactor reproduces all four complete saved reports exactly; independent reviewers
verified final committed source. Final code-history and assessment-to-code secret
scans report zero findings, as does the explicit documentation snapshot. Four
inactive canary detections verify coverage and output privacy. Three identifier-only
historical observer lines have a precise reviewed path-and-line exception;
historical evidence and all default scanner rules remain intact. Promotion persists an acknowledged remotely
uploaded recovery plan before mutation, journals each write durably and guards
rollback against concurrent changes. Hard kills, ambiguous network completion,
non-atomic aliases and finite artifact retention remain documented limits.

Next executable step before a publishing merge: resolve the actual release-owner
Redis/source-delivery disposition in `config/releases/infrastructure-distribution.json`.
The current record deliberately blocks every platform push. Source builds work;
the new infrastructure families have not been published, so the candidate's
default pull-based installation is not yet a qualified public release. Then obtain
hosted full CI and actual ARM64 execution plus registry attestations/promotion.
Native ARM hardware, real vendor services, field vitals and production sizing
are not established by these fixtures. No existing deployment, global host
configuration or remote history was changed.
