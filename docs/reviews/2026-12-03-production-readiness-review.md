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
| R01 | P1 | The maintenance stale-task selector omits research. Its generic 10-minute grace also consumes the entire maximum research deadline, so a selector-only fix cannot provide timely replay. Expired queued/running runs need bounded settlement without a returning AI consumer. | Fixed with bounded research reconciliation and additive migration `0127_research_deadlines`. Four realistic cases failed on the original source; 87 affected tests pass. A separate security reviewer checked the final locks, replay decisions and tests. Full gate pending. |
| R02 | P2 | Statistics maps research usage and queue rows to `other`, hiding the new workload's costs and state. | Fixed and independently reviewed by the coordinator; two regressions failed before, and the 40-case affected integration group passed after. Combined final gates remain pending. |
| R03 | P2 | Structural encryption wrappers containing raw JSON are treated as encrypted; connector credential reads also accept raw dicts. Imported/corrupt state can bypass mandatory-new-store admission. | Fixed. Versioned-ciphertext admission and optional connector semantics pass 33 focused tests; the coordinator independently reviewed the exact delta. Full native/report/inventory compatibility is under the combined gate. |
| R04 | P2 | Worker checkpoint/replay paths use permissive JSON decoding for mandatory research steps; terminal bookkeeping can promote plaintext artifacts into valid envelopes. | Fixed. Strict encrypted-object worker reads and terminal preservation pass 69 affected tests; a separate security reviewer verified final source/tests. Combined gate pending. |
| R05 | P2 | Runtime lock includes lxml-html-clean 0.4.6 affected by [GHSA-vfhw-gfwp-vxfj](https://github.com/advisories/GHSA-vfhw-gfwp-vxfj), published to the advisory database on 2026-12-03. | Updated to 0.4.7 without other pin changes. Exact lock resolution, strict runtime/installed audits and 76 affected regressions pass. A fresh backend image and the unchanged web image pass vulnerability policy and exact packaged inventory/notice verification. Combined runtime qualification continues. |
| R06 | P3 | Operator instructions name only migration 0126 and describe an obsolete Debian package upgrade allowlist. | Updated research/recovery/release/model docs for migration 0127, strict checkpoint reads and bounded deadline reconciliation. Release instructions now match the full installed-package upgrade and minimum-version checks in the actual Dockerfile. |
| R07 | P2 | Automatically created test PostgreSQL/Redis fixtures publish known/unauthenticated synthetic services on all host interfaces without resource limits. | Fixed to explicit ephemeral localhost bindings and memory/swap/CPU/PID limits. A separate reviewer checked the actual patch. Two real SDK HTTP cases passed through an observer that preserved every Docker argument and independently verified actual limits, bindings and owned cleanup. |
| R08 | P3 | The research image qualifier creates mounted `.env`, provider source and CA files unreadable to the nonroot image UID under restrictive umask 077. | Fixed explicit read permissions on those synthetic read-only binds while retaining a private 0700 host parent. Separate security review cleared the exact delta. The unchanged baked image now passes all five real API/Celery research scenarios under the same restrictive umask, with complete owned cleanup. |
| X01 | Rejected | A suspected report read/write UI mismatch assumed write permission did not imply read. | Canonical backend/frontend permission helpers intentionally imply read from write. The proposed changes were reverted; failed experimental tests are retained as a rejected finding, not product failures. |

No production-ready conclusion is made at this checkpoint. The final ledger will
record exact reviewed revisions, changed files, commands/results and unresolved
limitations after fixes and independent review. Private evidence is under
`/home/patrik/.local/state/threatlens/review-20261203-89be9b79/`.
