# Article navigation and statistics

New dashboard browsing uses `GET /v1/items/library`, a count-free cursor API.
It shares ordinary item filters and access checks with `GET /v1/items`. Existing
offset/page/total consumers remain supported; a saved dashboard opened at an old
page number can continue using that legacy contract.

The cursor response contains `items`, `current_cursor`, `next_cursor`, `as_of`
and `page_size`. Send the returned cursor unchanged with the same filters, sort,
page size and credential. A cursor is a position, not an access grant. Every
request revalidates current authorization and handling-label policy; changed
authority, filters or a cursor older than 30 minutes requires a fresh first page.
Malformed/tampered/expired cursors return HTTP 422. Page size is at most 100;
selected feeds and tags are bounded to 500 and 100 respectively.

All four existing publication/first-seen ascending/descending orders retain
deterministic ID tie breakers and publication-null ordering. The acceptance
cutoff excludes normally newer items. This is not a database snapshot: deletion,
backdated inserts, publication updates and access changes can change membership
or order. Refresh starts a new cutoff. Cursor pages disclose their current page
without inventing an exact total; previous/next navigation retains positions
within a bounded browser history.

`GET /v1/stats/overview` accepts optional `feed_limit` from 1 to 500. Omit it for
the legacy full feed breakdown. `feed_breakdown_total`, `feed_breakdown_limit`
and `feed_breakdown_truncated` disclose any limit; totals and activity always
cover the complete authorized selection before the breakdown limit. The current
statistics UI requests at most 100 feed rows and displays truncation explicitly.

## Migration and operating limits

Apply migration `0128_item_navigation` with the matching release before resuming
writers. It adds a publication/first-seen/ID index supporting both navigation
directions. The transactional index build blocks writes and consumes temporary
disk/I/O; use the normal backup and stopped-writer maintenance procedure and
allow space for the index build. This is not an online concurrent migration.
Downgrade removes only this index and retains article data.

There is no new cross-request statistics result cache. Actual PostgreSQL probes
show that the required authorization/policy read fences assign a transaction ID;
the reviewed conservative MVCC cache would therefore have no eligible hits.
Keep the fences and use query consolidation, indexed navigation, bounded
responses and existing session-scoped browser caching. A time-to-live alone
cannot replace authorization or source-access invalidation.
