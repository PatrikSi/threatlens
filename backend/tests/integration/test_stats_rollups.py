"""Transactional invalidation, permission checks and exact UTC day boundaries."""
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta, timezone
from threading import Barrier
import uuid

from sqlalchemy import delete, func, insert, select, text, update
from sqlalchemy.orm import Session

from app.core.permissions import SYSTEM_ROLE_IDS
from app.models.data_policy import UNRESTRICTED_HANDLING_LABEL_ID
from app.models.feed import Feed
from app.models.item import Item
from app.models.stats import StatsItemBucket
from app.schemas.data_policy import HandlingLabelRoleGrantsRequest
from app.services import data_access_policy as policy
from tests.integration.test_data_policy_read_coverage import _enable_enforcement
from tests.unit.test_migration_0107 import _migration


def _feed(name):
    return Feed(name=name, url=f"https://{name}.example/{uuid.uuid4()}",
                handling_label_id=UNRESTRICTED_HANDLING_LABEL_ID)


def _values(feed_id, when, status="new", published_at=None):
    key = uuid.uuid4()
    return dict(id=key, feed_id=feed_id, first_seen_at=when, published_at=published_at,
                status=status, title=str(key), url=f"https://example.test/{key}",
                content_hash="b" * 64, dedupe_key=str(key))


def _snapshot(db):
    bucket = StatsItemBucket
    keys = (bucket.feed_id, bucket.day, bucket.status)
    total = func.sum(bucket.item_count)
    return set(db.execute(select(*keys, total).group_by(*keys).having(total != 0)))


def test_rollup_migration_updates_move_rollback_and_cascade(db_session, monkeypatch):
    db = db_session
    migration = _migration(db, monkeypatch, "0133_stats_rollups")
    migration.downgrade()
    db.execute(text("SET LOCAL TIME ZONE 'America/Los_Angeles'"))
    a, b = _feed("first"), _feed("other")
    db.add_all([a, b])
    db.flush()
    seen = datetime(2026, 1, 1, 3, 10, tzinfo=timezone.utc)
    published = seen - timedelta(days=8)
    db.execute(insert(Item), [_values(a.id, seen) for _ in range(10)])
    db.execute(insert(Item), [_values(a.id, seen, "late", published)])
    migration.upgrade()
    assert _snapshot(db) == {(a.id, seen.date(), "new", 10), (a.id, published.date(), "late", 1)}
    db.execute(update(Item).values(title="Unrelated write"))
    db.execute(update(Item).where(Item.status == "new").values(feed_id=b.id, published_at=published, status="error"))
    before = {(b.id, published.date(), "error", 10), (a.id, published.date(), "late", 1)}
    assert _snapshot(db) == before
    rollback = db.begin_nested()
    db.execute(delete(Item))
    assert _snapshot(db) == set()
    rollback.rollback()
    assert _snapshot(db) == before
    db.execute(delete(Feed).where(Feed.id == b.id))
    assert _snapshot(db) == {(a.id, published.date(), "late", 1)}
    db.execute(update(Item).values(published_at=None))
    assert _snapshot(db) == {(a.id, seen.date(), "late", 1)}
    db.execute(text("TRUNCATE items CASCADE"))
    assert _snapshot(db) == set()


def test_rollup_rechecks_feed_relabeling_and_grant_revocation(
    db_session, seed_users, auth_headers, client, monkeypatch
):
    db = db_session
    restricted = _enable_enforcement(db, seed_users, monkeypatch)
    feed = _feed("cache-visibility")
    db.add(feed)
    db.flush()
    feed_id = feed.id
    db.execute(insert(Item), [_values(feed_id, datetime.now(timezone.utc) - timedelta(days=4))])
    db.commit()

    def check(role, expected):
        for endpoint in ("overview", "feed-timeseries", "activity-heatmap"):
            result = client.get(
                f"/stats/{endpoint}?days=30&feed_ids={feed_id}", headers=auth_headers[role]
            )
            assert result.status_code == 200, result.text
            payload = result.json()
            if endpoint == "overview":
                assert payload["totals"]["items_total"] == expected
                assert sum(row["count"] for row in payload["status_breakdown"]) == expected
                assert sum(row["count"] for row in payload["daily_volume"]) == expected
            elif endpoint == "feed-timeseries":
                assert len(payload["series"]) == expected
                assert sum(p["count"] for s in payload["series"] for p in s["points"]) == expected
            else:
                assert sum(sum(row["counts"]) for row in payload["rows"]) == expected

    def grant(*roles):
        policy.replace_handling_label_role_grants(
            db, label_id=restricted.id, actor_user_id=seed_users["admin"].id,
            payload=HandlingLabelRoleGrantsRequest(
                expected_revision=restricted.revision,
                role_ids=[SYSTEM_ROLE_IDS[role] for role in roles],
            ),
        )
        db.commit()

    check("viewer", 1)
    policy.assign_feed_handling_label(
        db, feed_id=feed_id, handling_label_id=restricted.id,
        expected_policy_revision=policy.current_data_policy_revision(db),
        actor_user_id=seed_users["admin"].id,
    )
    db.commit()
    check("viewer", 0)
    check("admin", 1)
    grant("admin", "viewer")
    check("viewer", 1)
    check("analyst", 0)
    grant("admin")
    check("viewer", 0)
    assert len(_snapshot(db)) == 1


def test_concurrent_rollup_deltas_preserve_other_committed_counts(database_engine):
    barrier = Barrier(2)
    now = datetime.now(timezone.utc)
    with Session(database_engine) as db, db.begin():
        feed = _feed("concurrent")
        db.add(feed)
        db.flush()
        identity = feed.id

    def write():
        with Session(database_engine) as db, db.begin():
            db.execute(text("SET LOCAL lock_timeout='3s'"))
            entries = [_values(identity, now) for _ in range(20)]
            barrier.wait(timeout=10)
            db.execute(insert(Item), entries)
            db.execute(update(Item).where(Item.id == entries[0]["id"]).values(status="error"))

    try:
        with ThreadPoolExecutor(max_workers=2) as pool:
            writes = [pool.submit(write) for _ in range(2)]
            for work in writes:
                work.result(timeout=15)
        with Session(database_engine) as db:
            assert {row for row in _snapshot(db) if row[0] == identity} == {
                (identity, now.date(), "new", 38),
                (identity, now.date(), "error", 2),
            }
    finally:
        with Session(database_engine) as db, db.begin():
            db.execute(delete(Feed).where(Feed.id == identity))


def test_opposite_feed_moves_and_rollback_do_not_wait_for_other_counter_writers(database_engine):
    now = datetime.now(timezone.utc)
    with Session(database_engine) as db, db.begin():
        a, b = _feed("move-a"), _feed("move-b")
        db.add_all([a, b])
        db.flush()
        first, second = a.id, b.id
        one, two = _values(first, now), _values(second, now)
        db.execute(insert(Item), [one, two])
    try:
        # Distinct writers move disjoint items in opposite directions. An
        # uncommitted first move must neither block nor taint the second.
        with Session(database_engine) as writer, Session(database_engine) as peer:
            writer.execute(update(Item).where(Item.id == one["id"]).values(feed_id=second))
            peer.execute(text("SET LOCAL lock_timeout='500ms'"))
            peer.execute(update(Item).where(Item.id == two["id"]).values(feed_id=first))
            peer.commit()
            writer.rollback()
            assert {r for r in _snapshot(peer) if r[0] in {first, second}} == {
                (first, now.date(), "new", 2),
            }
            peer.execute(update(Item).where(Item.feed_id == first).values(feed_id=second))
            assert {r for r in _snapshot(peer) if r[0] in {first, second}} == {
                (second, now.date(), "new", 2),
            }
            # A quiet batch folds the positive and negative fragments.
            assert peer.scalar(select(func.count()).select_from(StatsItemBucket).where(
                StatsItemBucket.feed_id.in_([first, second])
            )) == 1
            peer.commit()
    finally:
        with Session(database_engine) as db, db.begin():
            db.execute(delete(Feed).where(Feed.id.in_([first, second])))


def test_calendar_rollup_matches_hourly_utc_and_excludes_future_tail(
    db_session, client, auth_headers, monkeypatch
):
    from app.api.routes import stats

    db = db_session
    db.execute(text("SET LOCAL TIME ZONE 'America/Los_Angeles'"))
    midnight = datetime(2026, 10, 26, tzinfo=timezone.utc)
    end = midnight + timedelta(minutes=10)
    start = midnight - timedelta(days=6)
    window = stats.StatsWindow(generated_at=end, start_at=start, start_date=start.date())
    monkeypatch.setattr(stats, "_build_stats_window", lambda days: window)
    feed = _feed("calendar")
    db.add(feed)
    db.flush()
    tick = timedelta(microseconds=1)
    dates = [start - tick, start, midnight - tick, midnight, end, end + tick, end + timedelta(days=1)]
    db.execute(insert(Item), [_values(feed.id, t) for t in dates])
    db.commit()

    def get(endpoint):
        response = client.get(
            f"/stats/{endpoint}?days=7&feed_ids={feed.id}", headers=auth_headers["viewer"]
        )
        assert response.status_code == 200, response.text
        return response.json()

    overview = get("overview")
    assert overview["totals"]["items_total"] == len(dates)
    assert overview["feed_breakdown"][0]["items_in_window"] == 4
    expected = {"2026-10-20": 1, "2026-10-25": 1, "2026-10-26": 2}
    assert {row["date"]: row["count"] for row in overview["daily_volume"]} == expected
    series = get("feed-timeseries")["series"][0]
    assert {p["date"]: p["count"] for p in series["points"] if p["count"]} == expected
    hours = get("activity-heatmap")["rows"]
    assert {d["day"]: sum(d["counts"]) for d in hours if sum(d["counts"])} == expected
    assert hours[-1]["counts"][0] == 2


def test_bulk_feed_delete_removes_only_its_rollups(db_session):
    now = datetime.now(timezone.utc)
    first, second = _feed("remove"), _feed("retain")
    db_session.add_all([first, second])
    db_session.flush()
    db_session.execute(insert(Item), [
        _values(first.id, now - timedelta(days=i % 90), ("error", "new")[i % 2])
        for i in range(1200)
    ] + [_values(second.id, now)])
    db_session.execute(delete(Feed).where(Feed.id == first.id))
    assert _snapshot(db_session) == {(second.id, now.date(), "new", 1)}
