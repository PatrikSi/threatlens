# PostgreSQL and Redis patch upgrades

The production manifest selects release-paired `threatlens-postgres` alongside
backend/web and a digest-pinned official Redis dependency. PostgreSQL remains
16.16 on Debian Trixie, with its unchanged gosu source rebuilt on the patched Go
toolchain. Redis remains 7.4.12 but moves from Alpine 3.22 to the official Bookworm
image; ThreatLens embeds its protected startup configuration in Compose and does
not publish a Redis image. See [ADR 0011](../architecture/0011-use-upstream-redis.md)
and the [infrastructure context](../../docker/infrastructure/README.md).

The Redis distribution change requires actual persistence and ownership checks:
Alpine uses GID 1000 and Bookworm uses GID 999, while both use Redis UID 999.
Preserve its existing AOF/queue volume and stop writers before replacing the
service. Equal server versions do not imply equal binary hashes or universal
rollback compatibility. Current qualification results and any outstanding gates
are recorded in the [publication check](../reviews/2026-12-21-publication-check.md).
Disposable fixtures and historical performance artifacts retain their own scope.
Pull before new qualification and record actual image IDs/digests, server versions
and OS inventory; cached tags and older tests do not establish the selected image.

This procedure covers retained PostgreSQL 16.14/16.15 installations moving to
16.16. Same-major upgrades retain the data format and do not require dump/restore;
earlier starting versions require review of every intervening migration notice.
See [PostgreSQL's upgrade guidance](https://www.postgresql.org/docs/16/upgrading.html).
An application Alembic migration does not repair previously damaged indexes.

## Inventory before changing services

Use the existing Compose project, env file and override arguments for every
command; examples below assume the repository's ordinary Compose context. Use a
database administrator for maintenance, preserve runtime/migration-role separation
and keep catalog output private. This read-only inventory identifies installed
extensions, index methods/definitions and database collation-version drift:

```bash
docker compose exec -T db sh -c 'exec psql --no-psqlrc --set ON_ERROR_STOP=1 --username "$POSTGRES_USER" --dbname "$POSTGRES_DB"' <<'SQL'
SELECT current_setting('server_version') AS server_version;
SELECT extname, extversion FROM pg_extension ORDER BY extname;
SELECT n.nspname AS schema_name, t.relname AS table_name,
       c.relname AS index_name, a.amname AS method,
       i.indisvalid, i.indisready, pg_get_indexdef(c.oid) AS definition
FROM pg_index AS i
JOIN pg_class AS c ON c.oid = i.indexrelid
JOIN pg_class AS t ON t.oid = i.indrelid
JOIN pg_namespace AS n ON n.oid = t.relnamespace
JOIN pg_am AS a ON a.oid = c.relam
WHERE n.nspname NOT IN ('pg_catalog', 'information_schema')
ORDER BY n.nspname, t.relname, c.relname;
SELECT datname, datcollversion AS recorded_collation_version,
       pg_database_collation_actual_version(oid) AS actual_collation_version
FROM pg_database WHERE datname = current_database();
SQL
```

Keep the PostgreSQL major version and distribution/libc lineage compatible with
the retained volume. A distribution or collation-library change needs its own
index/ordering assessment; refreshing collation metadata alone does not rebuild
indexes. See [PostgreSQL collation maintenance](https://www.postgresql.org/docs/16/collation.html).

## Assess retained indexes and optional extensions

Read the [16.15 migration notes and changes](https://www.postgresql.org/docs/16/release-16-15.html)
when starting from 16.14. Review logical-decoding plugin allowlists, affected
`pgcrypto` data, and scripted `COPY` terminators if those features are used.
Assess `btree_gist` float indexes where NaNs were possible and `ltree` btrees
containing exceptionally long paths for vendor-directed reindexing. Do not add
compatibility flags that disable protection to make an upgrade appear successful.

The [16.16 migration notes and changes](https://www.postgresql.org/docs/16/release-16-16.html)
require an index-repair assessment. Existing `gist_trgm_ops` and unconstrained
`bpchar` btrees need the indicated rebuilds. Retained GIN indexes may need
reindexing after affected vacuum/page-split histories or suspected missing
matches. Investigate TOAST-index problems following concurrent reindexing or
missing-chunk errors. Custom C extensions need the vendor-required rebuild review.

ThreatLens declares GIN trigram indexes for item/IOC search and GIN indexes for
reports and audit/governance data. Its migrations enable `pg_trgm`; they do not
declare GiST, `btree_gist`, `ltree` or unconstrained `bpchar` indexes. Operator-added
objects can differ. Inventory every retained database, record each applicable
index/extension decision and schedule the selected repairs with the administrator.
There is no automatic blanket reindex in startup or migrations. A fresh database
passing tests cannot establish the integrity of pre-upgrade retained indexes.

## Quiesce, back up and replace the infrastructure

1. Record the current versions, image digests, extension/custom-library inventory
   and chosen target digests. Plan downtime and disk/WAL/I/O headroom for the
   patch, retained-index repairs and any separate application migration. Include
   database storage, temporary indexes, backups and replicas in the capacity check.
2. Stop ingress and all application/scheduler/worker writers, including external
   SQL/replication clients where applicable. Drain or reconcile in-flight work
   under the existing worker recovery rules before stopping PostgreSQL.
3. While the old PostgreSQL server is still available, create and verify a fresh
   backup using [the recovery tool](../../scripts/recovery/threatlens-recovery.sh)
   and the deployment's original Compose context. Retain the matching application
   keys and an independently verified recovery copy. Redis is outside this tool's
   backup scope; preserve its existing volume and account for queued/AOF state.
4. Pull the selected infrastructure images, stop the old database/broker cleanly,
   and recreate only those services with their existing volumes:

   ```bash
   docker compose pull db redis
   docker compose stop --timeout 300 db redis
   docker compose up -d --wait --no-deps db redis
   ```

5. Confirm the actual PostgreSQL/Redis versions, clean startup and expected
   extensions/collation versions. Perform only the administrator-approved index
   repairs, then validate representative indexed searches and retained records.
   Leave writers stopped if corruption, missing matches or extension errors remain.
6. Follow the [database-role and application migration procedure](../pages/database-privileges.md)
   for the matching ThreatLens release, then resume the API, workers and scheduler
   together. Verify queue recovery, authentication, report/item search and resource
   pressure. Record the final server/image identities and repair evidence.

These commands preserve volumes; they are not a data-loss recovery procedure.
If the upgrade cannot be completed, keep writers stopped and use the deployment's
verified recovery process with its recorded image/key/schema identities. Do not
assume an arbitrary image rollback reverses extension or index/data repairs.

## Ongoing updates and qualification

Weekly Dependabot `docker-compose` updates cover root service images separately
from Dockerfile updates. Compatible PostgreSQL/Redis patches are grouped; major
upgrades require an explicit retained-data/compatibility review. Keep deployment,
CI, browser, recovery and image-smoke defaults aligned when changing a pin; the
infrastructure-default contract tests check those active paths. Frozen historical
topology benchmarks retain their captured defaults and must be qualified again
against the new digests before supporting new-infrastructure performance claims.

This guide documents a maintenance procedure. No retained production database was
reindexed, upgraded or restored as part of writing it. Fresh isolated tests and
image scans qualify only their recorded versions, digests and environments.
