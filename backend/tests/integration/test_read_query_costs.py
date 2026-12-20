"""Read-path query budgets with optional synthetic-corpus measurement artifacts."""
from __future__ import annotations

import json
import os
import statistics
import time
import uuid
from dataclasses import replace
from datetime import datetime, timedelta, timezone
from pathlib import Path

from sqlalchemy import event, insert, text
from sqlalchemy.orm import Session

from app.api.routes.items import list_items
from app.api.routes.stats import get_stats_overview
from app.models.article import Article
from app.models.data_policy import UNRESTRICTED_HANDLING_LABEL_ID
from app.models.feed import Feed
from app.models.item import Item
from app.services.data_access_policy import (
    DataAccessContext, current_data_policy_revision, fence_data_access_context,
)
from app.services.item_library import _decode, _encode, _scope, list_item_library
from app.services.item_read_queries import ItemReadFilters


def test_read_query_budget_and_measurement(db_session, database_engine, seed_users):
    # The ordinary regression stays small; explicit isolated measurement runs can
    # exercise the same paths at representative corpus sizes without timing gates.
    count = min(100_000, max(40, int(os.environ.get("THREATLENS_QUERY_CORPUS", "40"))))
    now = datetime.now(timezone.utc) - timedelta(minutes=5)
    feeds = [Feed(name=f"Read cost {i}", url=f"https://cost-{i}.example/feed.xml",
                  enabled=i % 2 == 0, handling_label_id=UNRESTRICTED_HANDLING_LABEL_ID)
             for i in range(20)]
    db_session.add_all(feeds)
    db_session.flush()
    articles = []
    for batch_start in range(0, count, 1000):
        rows = []
        for i in range(batch_start, min(count, batch_start + 1000)):
            item_id = uuid.uuid4()
            observed = now - timedelta(seconds=i)
            rows.append({"id": item_id, "feed_id": feeds[i % len(feeds)].id,
                         "url": f"https://cost-{i % 20}.example/{i}",
                         "url_domain": f"cost-{i % 20}.example", "title": f"Article {i}",
                         "summary": "Synthetic read-path measurement only.",
                         "published_at": observed if i % 4 else None,
                         "first_seen_at": observed, "dedupe_key": f"cost:{i}",
                         "content_hash": f"{i:064x}",
                         "status": ("new", "content_fetched", "error")[i % 3]})
            if i % 10 == 0:
                articles.append({"id": uuid.uuid4(), "item_id": item_id,
                                 "final_url": f"https://cost-{i % 20}.example/{i}",
                                 "http_status": 200, "text": "Synthetic content."})
        db_session.execute(insert(Item), rows)
    if articles:
        db_session.execute(insert(Article), articles)
    db_session.flush()
    db_session.execute(text("ANALYZE items"))
    db_session.execute(text("ANALYZE articles"))
    principal = seed_users["viewer"]
    access = DataAccessContext(mode="enforced", policy_revision=1, coverage_version=1,
                               principal_type="user", principal_id=principal.id,
                               principal_eligible=True,
                               allowed_label_ids=frozenset({UNRESTRICTED_HANDLING_LABEL_ID}))
    statements = []

    def capture(_conn, _cursor, statement, _parameters, _context, _executemany):
        statements.append(statement)

    def measure(name, operation):
        times = []
        result = None
        query_count = 0
        for _ in range(7):
            statements.clear()
            started = time.perf_counter()
            result = operation()
            times.append((time.perf_counter() - started) * 1000)
            query_count = len(statements)
        return result, {"name": name, "samples": len(times), "query_count": query_count,
                        "p50_ms": statistics.median(times), "max_ms": max(times),
                        "samples_ms": times}

    item_args = dict(q=None, feed_id=None, feed_ids=None, tag=None, tags=None,
                     tags_mode="any", ai_relevance="all", is_starred=None, is_read=None,
                     since=None, until=None, has_article=None, date_basis="first_seen_at",
                     page_size=25, sort="first_seen_desc", db=db_session,
                     principal=principal, data_access=access)
    event.listen(db_session.bind, "before_cursor_execute", capture)
    try:
        overview, overview_measure = measure("stats_overview", lambda: get_stats_overview(
            days=30, feed_ids=None, db=db_session, _principal=principal, data_access=access))
        first, first_measure = measure("items_first", lambda: list_items(page=1, **item_args))
        last_page = (count + 24) // 25
        deep, deep_measure = measure("items_last", lambda: list_items(page=last_page, **item_args))
        search = ItemReadFilters(sort="first_seen_desc")
        cursor_args = dict(db=db_session, search=search, principal=principal, data_access=access,
                           authority="synthetic-benchmark", cursor_secret=b"synthetic-only" * 4, page_size=25)
        initial = list_item_library(**cursor_args)
        previous = list_items(page=last_page - 1, **item_args).items[-1]
        position = _decode(initial.current_cursor,
                           scope=_scope(search, access, cursor_args["authority"], 25),
                           secret=cursor_args["cursor_secret"], now=datetime.now(timezone.utc))
        # Simulate the position already obtained from the preceding page. This
        # setup query is excluded from seek timings, as it is from normal navigation.
        deep_cursor = _encode(position.model_copy(update={
            "seen": previous.first_seen_at, "identity": previous.id, "published": previous.published_at,
        }), cursor_args["cursor_secret"])
        _cursor_first, cursor_first_measure = measure("item_library_first", lambda: list_item_library(**cursor_args))
        _cursor_deep, cursor_deep_measure = measure("item_library_last", lambda: list_item_library(cursor=deep_cursor, **cursor_args))
    finally:
        event.remove(db_session.bind, "before_cursor_execute", capture)
    output = os.environ.get("THREATLENS_QUERY_MEASUREMENT")
    if output:
        # A proposed cross-request MVCC cache must bypass assigned-XID
        # transactions. Verify whether the mandatory read fence allows a useful
        # hit path rather than weakening that fence to manufacture cache hits.
        with Session(database_engine) as probe:
            before_fence = probe.scalar(text("SELECT txid_current_if_assigned()"))
            fence_data_access_context(probe, replace(access, policy_revision=current_data_policy_revision(probe)))
            after_fence = probe.scalar(text("SELECT txid_current_if_assigned()"))
        Path(output).write_text(json.dumps({"corpus_items": count, "corpus_feeds": len(feeds),
                                           "scope": "isolated synthetic PostgreSQL; route SQL only, no HTTP/auth latency",
                                           "cache_eligibility_probe": {"fresh_transaction_xid": before_fence,
                                                                       "after_required_policy_fence_xid": after_fence},
                                           "measurements": [overview_measure, first_measure, deep_measure,
                                                            cursor_first_measure, cursor_deep_measure]}, indent=2) + "\n")
    assert overview.totals.items_total == count
    assert overview.totals.articles_total == len(articles)
    assert first.total == deep.total == count
    assert _cursor_first.items == first.items
    assert _cursor_deep.items == deep.items
    assert overview_measure["query_count"] <= 4
    assert cursor_first_measure["query_count"] <= 2
    assert cursor_deep_measure["query_count"] <= 2
