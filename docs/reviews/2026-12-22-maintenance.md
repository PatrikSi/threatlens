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
The readback matched all 20 required check names and the GitHub Actions app
ID to observed runs on the head of PR 60 at `9d0036fa`. Its failing checks
will prevent merging that revision.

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

The [2.4.0 release decision](../releases/2.4.0.md#accepted-python-dependency-risk)
supersedes the original pre-merge recommendation below for this one finding.
Every other finding and scanner failure remains blocking.

The December 22 lock regeneration matched the checked-in requirements.
The container's Python package metadata, license files and runtime inventory
match the repository. WebAuthn adds webauthn, cbor2, pyOpenSSL, pyasn1 and
pyasn1-modules. `pip check` passed. The frontend package audit also passed.

The strict runtime audit failed on Pillow 13.0.0, installed by ReportLab.
[GitHub's advisory for CVE-2026-137940](https://github.com/advisories/GHSA-rr9w-vmjp-9cg9)
lists all versions through 13.0.0 and no patched version at review time. A
source search found no use of ImageMath in the application or the installed
ReportLab Python files. That search alone cannot establish unreachability.
ReportLab 4.5.1 imports PIL even on the text rendering path.
[ReportLab 5.2.0 metadata](https://pypi.org/pypi/reportlab/5.2.0/json)
still requires Pillow. Keep both Python audits required. Before merging,
resolve to a patched release when available, regenerate the dependency
inventory, rerun the PDF tests and both strict audits and rebuild the affected
images.

A separate installed-environment audit also found
[pypdf CVE-2026-150312](https://github.com/advisories/GHSA-vxwm-8m4v-3m2w)
in the test-only PDF reader. Updated the development pin from 6.21.4 to 7.4.2.
The joint development and SDK environment passed dependency checks and all
110 PDF presentation, rendering, citation and authenticated MCP SDK tests.
The repeated installed-environment audit reported only the Pillow advisory.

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

## Mixed workload on local images

The [procedure](../reference/image-capacity.md) and [observations](evidence/2026-12-22-image-capacity.json)
cover a synthetic amd64 installation with the pinned external Redis image,
five worker services, migration 0133, a loopback web proxy and enforced
handling labels. The test host exposed 24 logical CPUs. Every minute of reads
included three feed refreshes and three research runs against private
fixtures. The driver offered six reads per second, with at most eight in
flight. A missed dispatch fails a run even when all
issued requests succeed. Timings are p95 in milliseconds for successful
requests. The evidence includes per-route sample counts.

| Image revision | Articles | DB CPUs / GiB | Explicit ANALYZE | Completed / offered | Overview p95 | Library p95 | Graph p95 |
| --- | ---: | ---: | --- | ---: | ---: | ---: | ---: |
| `e35896bb` | 100,000 | 2 / 2 | No | 359 / 360 | 669 | 112 | 792 |
| `639af521` | 100,000 | 2 / 2 | No | 360 / 360 | 418 | 83 | 329 |
| `639af521` | 200,000 | 2 / 2 | No | 279 / 360 | 5,229 | 118 | 4,460 |
| `dc8f4fe9` | 200,000 | 4 / 4 | No | 358 / 360 | 1,521 | 1,050 | 1,918 |
| `ef67780b` | 100,000 | 2 / 2 | Yes | 360 / 360 | 147 | 45 | 99 |
| `ef67780b` | 200,000 | 2 / 2 | Yes | 360 / 360 | 236 | 46 | 126 |

The first run overlapped backend testing. The next three runs used the same
application source as the final pair, with different build metadata and
host-side tools. Every issued read succeeded. The driver dropped requests
when it could no longer offer them on schedule. The first 200,000-article
run recorded 195 database cgroup memory limit events. Doubling both database
limits still missed two requests.

The final pair used identical local image IDs, the ordinary Compose database
limits and `--analyze` after seeding. Refreshing planner statistics took
1.14 and 1.09 seconds respectively, outside the read interval. The database
with 200,000 articles peaked at 2,079,002,624 bytes including startup and import,
about 97% of its limit. There is little headroom for a wider workload.
[Refresh estimates after bulk loads](../pages/stats.md#update-cost-and-recovery)
and repeat the measurement on representative hardware before choosing
resource limits. Routine application startup does not run this operation.

Every attempt ingested and classified 12 articles, delivered three research
results with six private provider calls, drained pending broker messages and
verified cleanup. The final larger run observed settlement 11.93 seconds
after the read interval. No service restarted or recorded an OOM kill.
All three completed runs collected 69 monitoring series. Native Trivy
inventories for the four image sets had zero fixable high or critical
findings under the same database snapshot. The separate Python audit above
still fails.

These are individual local observations. Background maintenance, concurrent
host activity, warm caches and the short sample window limit comparisons.
The earlier controlled statistics benchmark used different fixtures. This
exercise does not establish a production latency guarantee, an isolated
causal effect of the refresh or an arm64 capacity result.
