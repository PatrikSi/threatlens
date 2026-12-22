# Stats Page

## Purpose

Operational analytics for ingestion, extraction, feed contribution and AI usage.
Use **Ingestion statistics** and **AI statistics** to switch sections. The section
is preserved in the URL (`/stats?section=ai` or `section=ingestion`).

Ingestion requires `read:stats`. AI statistics retain the administrator role and
`read:ai` permission; AI must be enabled on the installation. An inaccessible
section keeps the navigation visible so the user can return to an allowed one.
Administrators with only AI access can discover Statistics and open its AI
section. These navigation rules do not grant permissions to either API.

The following ingestion filters and charts are independent of the AI request
window and backlog metrics.

## Filters

- Time window selector: `7`, `30`, `90`, `180` days
- Selected windows are aligned to UTC day boundaries: today plus the previous `n-1` calendar days
- Feed multi-select
- `All feeds` reset
- `Select all` shortcut

Ingestion scope is shareable and survives section changes, Back navigation and
reload through `ingestion_days` and `ingestion_feeds` URL parameters. The default
30-day/all-accessible-feeds scope omits these parameters. An unavailable selected
feed remains in the explicit scope, with a notice; losing the last selected feed
never silently widens a saved URL to all accessible feeds. Clear the filter to
make that choice deliberately.

## KPI Cards

- Total Items
- Articles Extracted
- Feeds Enabled
- Items / Day (avg)

## Visual Sections

- Posts Per Feed Over Time (interactive line chart)
- Activity Heatmap (single day/hour matrix for selected time window)
- Signal Radar View (classification intensity by category)
- Derived Health metrics
- Status Breakdown bars
- Daily Volume bars
- Top Domains bars
- Feed Share bars
- Feed Contribution table

The overview requests at most 100 feed-breakdown rows, ordered by contribution.
If more feeds match, the page discloses the returned and total feed counts.
Summary totals continue to include every accessible selected feed. Select
individual feeds to inspect contributions outside the returned leading rows.
The table's expanded view shows all **returned** rows, rather than implying
that omitted feeds were loaded.

## Time-Series Chart Interactions

- Per-feed legend chips toggle line visibility
- Hover crosshair line
- Hover legend sorted by count descending
- Date range labels at chart edges
- Daily buckets use item `published_at`, falling back to `first_seen_at` when publication time is missing

## Activity heatmap accessibility

**Inspect activity bucket** provides one keyboard focus target for the entire
heatmap. Use Left/Right arrows to inspect the adjacent hour or day, and Home/End
to reach the first or last bucket. The selected UTC bucket and exact article
count are shown as text and exposed to assistive technology. Pointer selection
uses the same values; color is not the only way to read the chart.

Expand **Show exact activity counts** for a table with explicit day/hour headers,
zero counts and ten days per page. Its scroll region supports keyboard scrolling
on narrow screens. Pagination and selection stay within the available data when
the selected time window or feed scope changes.

## API Calls

- `GET /feeds`
- `GET /stats/overview?days=<n>&feed_ids=<csv>&feed_limit=100`
- `GET /stats/feed-timeseries?days=<n>&feed_ids=<csv>`
- `GET /stats/activity-heatmap?days=<n>&feed_ids=<csv>`
- `GET /stats/signal-radar?days=<n>&feed_ids=<csv>`

## Returned Metric Families

From `StatsOverviewResponse`:

- `totals`
- `activity`
- `derived`
- `status_breakdown`
- `daily_volume`
- `feed_breakdown`
- `feed_breakdown_total`, `feed_breakdown_limit`, `feed_breakdown_truncated`
- `top_domains`

From `FeedTimeSeriesResponse`:

- `series[]` with `feed_id`, `feed_name`, and daily `points[]`
- Scope/disclosure fields report a bounded result. The default series limit is
  100; explicit `top_feeds` accepts at most 500. The contribution table initially
  shows 50 rows and offers an explicit expansion.

From `ActivityHeatmapResponse`:

- `window_days`
- `rows[]` day rows with 24 hour columns each
- `max_count`

From `SignalRadarResponse`:

- `total`, `max_count`, `window_days`
- `axes[]` with `category`, `count`, and `pct`

## AI statistics

All overview analytics previously under **Settings → AI** now live here. AI
settings retains configuration, provider routing, prompts, jobs and history, with
a link to Statistics. The AI section includes:

- Provider/version/model usage and per-feature request outcomes.
- Known input/output/total tokens and calls whose usage was not reported.
- Successful-call P50, P95 and P99 latency and a latency distribution.
- Typed deadline, timeout, truncated-output and budget-rejection counts.
- Recorded pre-send failures and reserved provider retry attempts.
- Current queued/running work, oldest work by feature and evidence coverage.

Four linked trend charts show successful/failed requests, recorded tokens, request
latency (average and P95), and success rate. Hover a graph or use the **Trend date**
slider (arrow keys, Home and End) to inspect the same UTC date across all charts.
**View exact trend data** opens an accessible table of every daily bucket.

The charts use UTC calendar days within the rolling window, so the first and last
days can be partial. Idle days have zero requests and no success rate. Missing
latency or entirely unreported token usage appears as a gap, while recorded zero
measurements remain zero. Partially reported token totals include only the known
usage; the selected date and table disclose how many requests have unreported usage.
The latency **trend** includes all measured requests, including failures; the
successful-call reliability table and headline latency metrics exclude failures.

The request window supports 1, 7, 30 or 90 days. Coverage, current queues and
retained-history totals describe the current accessible dataset and do not inherit
ingestion feed filters. Deadline failures are included within timeout totals.
Successful-call latency percentiles exclude failed calls and missing measurements. Unknown usage
is disclosed; it is not proof of a zero-token or zero-cost request. Retry receipts
are not additional billable requests, and currency costs are not estimated.

`GET /ai/ops/overview?days=<n>` supplies the existing overview;
`GET /ai/ops/statistics?days=<n>` supplies bounded database aggregates for feature
reliability, latency, retry receipts and queue ages. Both use current authorization
and data-policy scope. A transient error retains previously loaded metrics with
an error and retry action; confirmed access withdrawal hides cached data.

## Related item ranking

When an analyst follows an article through `GET /items/{item_id}/graph`, related
articles must be currently accessible and within the first-seen window.
PostgreSQL ranks matches by the sum of occurrence counts plus one per shared
indicator. Most recently observed articles then stable item IDs break ties.
Only edges for those selected articles and the requested indicators reach the
application. Both limits are at most 60, so even a common indicator returns at
most 3,600 related edges. Ranking still examines matching links in PostgreSQL.
Under label enforcement, equal-frequency indicators use stable IDs to avoid
letting a hidden feed's activity influence the selection.

## Ingestion count cache and upgrades

PostgreSQL maintains daily counts for each feed and processing status in
`stats_item_buckets`. The table stores feed IDs, UTC dates, status values,
counter fragments and signed counts. No actor, grant, label, title, URL,
article text or rendered response is cached there. Each read checks the
current principal and policy revision, joins the authorized feeds and applies
the requested filters before computing totals and ranks. Changing a feed label
or withdrawing access affects the next authorized read without a TTL delay.
HTTP responses remain `no-store`. Redis availability does not determine the
freshness of these counts.

Overview inventory, status counts, daily volumes, daily heatmap and feed
time series use these preaggregated counts. A current-day correction excludes
future publication times from windowed results. Rolling first-seen activity,
article counts, latest dates, top domains, hourly heatmaps and category
signals still use live records. A multi-query dashboard can span concurrent
commits. Refresh to see the latest complete state.

### Update cost and recovery

Back up PostgreSQL and stop writers before running migrations. The rollup
migration locks `items` against writes while scanning it to build the cache.
Reserve I/O and disk headroom for the scan, aggregation and new table. The
normal runtime role needs feed read access and ordinary DML on the new table,
covered by the [database role setup](database-privileges.md). Do not grant
schema ownership to the runtime role.

Statement triggers combine changes by feed, UTC day and status. An unrelated
edit that leaves all bucket counts unchanged causes no counter writes. Each
net change folds up to eight unlocked fragments into the new signed count.
Concurrent writers can leave multiple fragments, including negative values
or pairs that cancel. Sum all fragments before interpreting a count. Writers
skip locked fragments and can consolidate them on later updates. Rollback
reverts the cache change in the same transaction. Deleting a feed cascades
to all its counters. Monitor dead tuples, autovacuum, transaction age, lock
timeouts and storage growth on high-churn installations.

After a large import or restore, [refresh PostgreSQL planner statistics](https://www.postgresql.org/docs/16/populate.html#POPULATE-ANALYZE)
before measuring read performance. During maintenance, the migration owner
can run the same targeted refresh used by the [image capacity runner](../reference/image-capacity.md).
Check for warnings about skipped tables, especially after changing ownership.

```sql
ANALYZE public.feeds, public.items, public.articles,
        public.item_classifications, public.item_iocs, public.stats_item_buckets;

SELECT relname, n_live_tup, n_mod_since_analyze, last_analyze, last_autoanalyze
FROM pg_stat_user_tables
WHERE schemaname = 'public'
  AND relname IN ('feeds', 'items', 'articles', 'item_classifications',
                  'item_iocs', 'stats_item_buckets')
ORDER BY relname;
```

This refresh updates query planning estimates. It leaves the cached counts
unchanged. Keep automatic maintenance enabled and budget extra I/O for the
refresh. Use the reconciliation query below to check the counts themselves.

After a restore or suspected trigger bypass, the migration owner can check
for drift with this read-only query. It scans all retained items. Run it in
a maintenance window and expect zero mismatches.

```sql
WITH actual AS (
  SELECT feed_id, (coalesce(published_at, first_seen_at) AT TIME ZONE 'UTC')::date AS day,
         status, count(*) AS n
  FROM items GROUP BY feed_id, day, status
), cached AS (
  SELECT feed_id, day, status, sum(item_count) AS n
  FROM stats_item_buckets GROUP BY feed_id, day, status
)
SELECT count(*) AS mismatched_buckets
FROM actual FULL JOIN cached USING (feed_id, day, status)
WHERE coalesce(actual.n, 0) <> coalesce(cached.n, 0);
```

If counts diverge, stop affected reads and writers, preserve a backup and
investigate the restore and triggers. Restore a verified database with the
matching schema or rebuild through a reviewed migration. Do not edit fragments
or disable triggers in service. The rollup downgrade removes its triggers and
derived table only. Roll back to code that reads the source tables before
downgrading, and review any later migrations separately.
