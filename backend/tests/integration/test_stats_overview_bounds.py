from __future__ import annotations

import uuid
from datetime import datetime, timedelta, timezone

import pytest

from app.api.routes.stats import get_stats_overview
from app.models.article import Article
from app.models.data_policy import QUARANTINE_HANDLING_LABEL_ID, UNRESTRICTED_HANDLING_LABEL_ID
from app.models.feed import Feed
from app.models.item import Item
from app.services.data_access_policy import DataAccessContext


def _read(db_session, user, limit=None, feed_ids=None, *, labels=None):
    return get_stats_overview(
        days=7, feed_ids=feed_ids, feed_limit=limit, db=db_session, _principal=user,
        data_access=DataAccessContext(
            mode="enforced", policy_revision=1, coverage_version=1,
            principal_type="user", principal_id=user.id, principal_eligible=True,
            allowed_label_ids=frozenset(labels or {UNRESTRICTED_HANDLING_LABEL_ID}),
        ),
    )


def test_feed_limit_bounds_rows_without_changing_visible_totals(db_session, seed_users):
    now = datetime.now(timezone.utc) - timedelta(minutes=5)
    feeds = []
    for i, count in enumerate((3, 2, 0, 7)):
        feed = Feed(name=f"Bounded {i}", url=f"https://bounded-{i}.example/feed",
                    enabled=i != 1, handling_label_id=(
                        QUARANTINE_HANDLING_LABEL_ID if i == 3 else UNRESTRICTED_HANDLING_LABEL_ID))
        db_session.add(feed)
        db_session.flush()
        feeds.append(feed)
        for n in range(count):
            item = Item(feed_id=feed.id, title=f"Article {i}:{n}",
                        url=f"https://bounded-{i}.example/{n}",
                        first_seen_at=now, published_at=now if n % 2 else None,
                        dedupe_key=f"bounded:{i}:{n}", content_hash=uuid.uuid4().hex * 2,
                        status=("new", "error", "custom_status")[n % 3])
            db_session.add(item)
            db_session.flush()
            if n == 0:
                db_session.add(Article(item_id=item.id, final_url=item.url, http_status=200))
    db_session.flush()
    full = _read(db_session, seed_users["viewer"])
    limited = _read(db_session, seed_users["viewer"], 1)
    assert full.totals == limited.totals
    assert full.activity == limited.activity
    assert full.status_breakdown == limited.status_breakdown
    assert limited.totals.items_total == 5
    assert limited.totals.articles_total == 2
    assert limited.totals.feeds_total == 3
    assert limited.totals.feeds_enabled == 2
    assert limited.feed_breakdown_total == 3
    assert limited.feed_breakdown_limit == 1
    assert limited.feed_breakdown_truncated
    assert [row.feed_id for row in limited.feed_breakdown] == [str(feeds[0].id)]
    assert {row.status: row.count for row in limited.status_breakdown} == {
        "new": 2, "error": 2, "custom_status": 1,
    }
    assert not full.feed_breakdown_truncated
    assert full.feed_breakdown_limit is None
    selected = _read(db_session, seed_users["viewer"], 1, str(feeds[1].id))
    assert selected.feed_breakdown_total == 1
    assert selected.totals.items_total == 2
    assert not selected.feed_breakdown_truncated


def test_empty_overview_keeps_zero_totals_and_limit_metadata(db_session, seed_users):
    result = _read(db_session, seed_users["viewer"], 25)
    assert result.totals.items_total == result.totals.feeds_total == 0
    assert result.activity.items_last_24h == 0
    assert result.feed_breakdown == result.status_breakdown == result.daily_volume == []
    assert result.feed_breakdown_total == 0
    assert result.feed_breakdown_limit == 25
    assert not result.feed_breakdown_truncated


@pytest.mark.parametrize("limit", [0, 501])
def test_overview_feed_limit_is_validated(client, auth_headers, limit):
    response = client.get(f"/stats/overview?feed_limit={limit}", headers=auth_headers["viewer"])
    assert response.status_code == 422
