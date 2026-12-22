# Maintenance follow-up for 2.3.1

The published baseline is [5bc2820c](https://github.com/PatrikSi/threatlens/releases/tag/v2.3.1).
Historical preparation notes and the failed 2.3.0 tag are retained for diagnosis.
New changes require their own verification.

## Main and dependency maintenance

On December 22 GitHub branch protection was enabled and read back for main.
It requires an up-to-date branch and 20 GitHub Actions checks including both
architecture smoke jobs, browser engines, CodeQL languages, recovery, migration,
coverage, frontend, MCP, OpenSearch, hygiene and security tests. Administrators
are covered. Force pushes and deletion are disabled. No reviewer quota was set.
Check the configured names against actual pull request check runs before
renaming a job. Scheduled jobs and post-merge publication do not run on every PR.

[PR 60](https://github.com/PatrikSi/threatlens/pull/60) cannot be installed.
readability-lxml 0.9 requires cssselect below 1.4. The psycopg-c 3.3.10 sdist
specifies setuptools 84.1.0. Kombu 5.7.0 with the Redis extra requires packaging
26.3. A clean install alone misses this last conflict. Resolve from the roots
with `python backend/scripts/generate_runtime_lockfile.py --output /tmp/lock.txt`
and compare with the committed lockfile. Only the three conflicting proposed
versions are excluded from routine update proposals. Recheck the constraints
on each parent upgrade or security advisory. Keep dependency audits enabled.

PRs 1–4, 7 and 55 propose action majors or minimatch already present on main.
The conflicting 2.1 release PR 31 and its old review branch predate the history
rewrite. The December 20 maintenance branch is already included in main.
Retain the October diagnostic branches and historical evidence until owners
confirm retention. Do not merge these old diffs into the current release.
PRs 57–59 need separate Redis persistence and Node/Python compatibility review.
No remote branches or pull requests were deleted, closed or merged.

## OS advisory monitoring

[Fresh Trivy inventories](evidence/2026-12-22-advisories.json) cover the published
2.3.1 backend, PostgreSQL and web images and the external Redis pin for both
Linux architectures. Per platform the scan returned 269 backend, 416 PostgreSQL,
zero web and 220 Redis matches. The critical libxml2 and zlib1g matches have no
listed fix. No fixable HIGH or CRITICAL findings blocked these images. Raw matches
are scanner observations. No waiver or exploitability determination is implied.

Maintainers should inspect the Monday security assurance summaries and retained
inventories for newly available stable fixes. Investigate missing evidence as
a failed check. Rebuild and rescan before promoting any changed subject.

## Python dependency gate

The December 22 lock regeneration matched the checked-in requirements.
The container's Python package metadata, license files and runtime inventory
match the repository. WebAuthn adds webauthn, cbor2, pyOpenSSL, pyasn1 and
pyasn1-modules. `pip check` passed. The frontend package audit also passed.

The strict runtime audit failed on Pillow 13.0.0, installed by ReportLab.
[GitHub's advisory for CVE-2026-137940](https://github.com/advisories/GHSA-rr9w-vmjp-9cg9)
lists all versions through 13.0.0 and no patched version at review time. A
source search found no use of ImageMath in the application or the installed
ReportLab Python files. That search alone cannot establish unreachability.
Keep both Python audits required. Before merging, resolve to a patched release
when available, regenerate the dependency inventory, rerun the PDF tests and
both strict audits and rebuild the affected images.

## Deployment sequence for the next candidate

1. Preserve an independently verified backup and current audit evidence.
   Test restoration on a separate host. Confirm separate application and
   migration roles. Allow disk and maintenance time for the identity index,
   audit backfill and ingestion summaries.
2. Drain AI jobs and stop all writers before upgrading. Keep API and worker
   versions consistent. Upgrade from 0128 through 0133 in order. Review
   [identity and rollback constraints](../pages/feeds.md#feed-identity-and-upgrades)
   and [authentication recovery](../pages/authentication.md) first.
3. Reconcile [statistics](../pages/stats.md#ingestion-count-cache-and-upgrades)
   and create an [independent audit checkpoint](../reference/audit-integrity.md)
   before reopening traffic. Protect the external key and the last accepted
   checkpoint separately. Ledger storage grows even after audit payloads expire.
4. Confirm local administrator recovery. Test passkeys, [connector origins](../reference/outbound-request-budgets.md#restrict-connector-destinations)
   and [AI redaction](../pages/ai-redaction.md) in staging before enabling
   each setting. They are opt-in. Applying an incomplete origins object blocks
   any unlisted connector family. Coordinate worker restarts with each policy change.
5. Configure [credential and queue monitoring](../pages/runtime-metrics.md)
   and [scheduled drills](../pages/operations.md#schedule-isolated-restore-verification)
   on a trusted host. Verify one result manually, then alert on missing results.
   The repository examples do not install timers or send evidence off host.

The database rollback path guards against losing independent feed observations,
active role overrides and passkeys. Archive credential dates and audit history
before any downgrade. A compatible backup may be necessary if earlier schemas
cannot represent the retained records.

A separate installed-environment audit also found
[pypdf CVE-2026-150312](https://github.com/advisories/GHSA-vxwm-8m4v-3m2w)
in the test-only PDF reader. Updated the development pin from 6.21.4 to 7.4.2.
The joint development and SDK environment passed dependency checks and all
110 PDF presentation, rendering, citation and authenticated MCP SDK tests.
The repeated installed-environment audit reported only the Pillow advisory.
