"""Common indicators must never expand more than the authorized top-N edge set."""
from datetime import datetime, timedelta, timezone
import uuid

from sqlalchemy import event, insert

from app.models.data_policy import QUARANTINE_HANDLING_LABEL_ID, UNRESTRICTED_HANDLING_LABEL_ID
from app.models.feed import Feed
from app.models.ioc import IOC, ItemIOC
from app.models.item import Item
from app.services.data_access_policy import DataAccessContext
from app.services.item_views import build_item_graph


def test_graph_scores_authorized_items_before_limiting_links(db_session):
    now = datetime.now(timezone.utc)
    visible = Feed(name="Visible", url="https://visible.example/rss",
                   handling_label_id=UNRESTRICTED_HANDLING_LABEL_ID)
    hidden = Feed(name="Hidden", url="https://hidden.example/rss",
                  handling_label_id=QUARANTINE_HANDLING_LABEL_ID)
    iocs = [IOC(type="domain", value_raw=d, value_norm=d)
            for d in ("first.example", "second.example", "other.example")]
    db_session.add_all([visible, hidden, *iocs])
    db_session.flush()
    access = DataAccessContext(
        mode="enforced", policy_revision=1, coverage_version=1,
        principal_type="user", principal_id=uuid.uuid4(), principal_eligible=True,
        allowed_label_ids=frozenset({UNRESTRICTED_HANDLING_LABEL_ID}),
    )
    items, links = [], []

    def article(feed, occurrences, age=1):
        key = uuid.uuid4()
        items.append(dict(id=key, feed_id=feed.id, title=str(key), content_hash="a" * 64,
                          dedupe_key=str(key), url="https://example.test/graph",
                          first_seen_at=now - timedelta(days=age)))
        links.extend(dict(item_id=key, ioc_id=iocs[i].id, occurrences=n)
                     for i, n in enumerate(occurrences))
        return f"item:{key}"

    root = article(visible, [1, 1])
    for _ in range(600):
        article(visible, [1])
    article(hidden, [5000])
    article(visible, [5000], age=45)
    winner = article(visible, [3, 3])  # score 8
    first = article(visible, [6])  # score 7, same timestamp
    second = article(visible, [5, 1, 9000])  # score 8, unrelated IOC excluded
    article(visible, [6], age=5)
    db_session.execute(insert(Item), items)
    db_session.execute(insert(ItemIOC), links)
    row_counts = []

    def capture(_conn, cursor, statement, _params, _context, _many):
        if "ranked_graph_items" in statement:
            row_counts.append(cursor.rowcount)

    event.listen(db_session.bind, "after_cursor_execute", capture)
    try:
        graph = build_item_graph(
            db_session, item_id=items[0]["id"], focus_node_id=None, related_item_limit=3,
            ioc_limit=2, since_days=30, data_access=access,
        )
    finally:
        event.remove(db_session.bind, "after_cursor_execute", capture)
    assert row_counts == [5]
    assert [node.id for node in graph.nodes if node.type == "item"] == [
        root, *sorted([winner, second]), first,
    ]
    assert [edge.weight for edge in graph.edges if edge.target == winner] == [3.0, 3.0]
    assert str(iocs[2].id) not in graph.model_dump_json()
