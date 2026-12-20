"""Publication navigation index round-trip, retained rows and usable sort order."""
import uuid
from datetime import datetime, timezone

from alembic.autogenerate import compare_metadata
from alembic.migration import MigrationContext
from sqlalchemy import inspect, select, text

from app.db.base import Base
from app.models.feed import Feed
from app.models.item import Item
from tests.unit.test_migration_0107 import _migration


INDEX = "ix_items_published_navigation"


def _plan_nodes(plan):
    yield plan
    for child in plan.get("Plans", []):
        yield from _plan_nodes(child)


def test_item_navigation_index_round_trip_matches_schema_and_preserves_rows(db_session, monkeypatch):
    feed = Feed(name="Retained navigation", url="https://navigation.example/feed")
    db_session.add(feed)
    db_session.flush()
    item = Item(feed_id=feed.id, title="Retained item", url="https://navigation.example/one",
                first_seen_at=datetime.now(timezone.utc), published_at=None,
                dedupe_key=f"navigation:{uuid.uuid4()}", content_hash="a" * 64)
    db_session.add(item)
    db_session.flush()
    migration = _migration(db_session, monkeypatch, "0128_item_navigation")
    migration.downgrade()
    assert INDEX not in {row["name"] for row in inspect(db_session.connection()).get_indexes("items")}
    assert db_session.scalar(select(Item.id).where(Item.id == item.id)) == item.id
    migration.upgrade()
    reflected = next(row for row in inspect(db_session.connection()).get_indexes("items") if row["name"] == INDEX)
    assert reflected["column_names"] == ["published_at", "first_seen_at", "id"]
    definition = db_session.scalar(text("SELECT indexdef FROM pg_indexes WHERE schemaname=current_schema() AND indexname=:name"), {"name": INDEX})
    assert "published_at DESC NULLS LAST, first_seen_at DESC, id DESC" in definition
    context = MigrationContext.configure(db_session.connection(), opts={
        "include_object": lambda obj, name, kind, reflected, compared: (
            name == "items" if kind == "table"
            else getattr(getattr(obj, "table", None), "name", None) == "items"
        ),
    })
    assert compare_metadata(context, Base.metadata) == []
    # This is an ordering-compatibility check on a tiny corpus, not a latency
    # assertion. Disable sequential scans so the planner can demonstrate both
    # required publication orders without a separate sort node.
    db_session.execute(text("SET LOCAL enable_seqscan=off"))
    for order in ("published_at DESC NULLS LAST, first_seen_at DESC, id DESC",
                  "published_at ASC NULLS FIRST, first_seen_at ASC, id ASC"):
        plan = db_session.scalar(text("EXPLAIN (FORMAT JSON) SELECT id FROM items ORDER BY " + order + " LIMIT 25"))
        nodes = list(_plan_nodes(plan[0]["Plan"]))
        assert any(node.get("Index Name") == INDEX for node in nodes)
        assert not any(node["Node Type"] in {"Sort", "Incremental Sort"} for node in nodes)
    assert db_session.scalar(select(Item.id).where(Item.id == item.id)) == item.id
