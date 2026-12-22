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
