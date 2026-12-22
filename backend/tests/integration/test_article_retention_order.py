"""Lifecycle lock order matches the item age index, including publication ties."""
from datetime import datetime, timedelta, timezone
import uuid

from sqlalchemy import event

from app.models.article import Article
from app.models.feed import Feed
from app.models.item import Item
from app.models.lifecycle import LifecycleRun
from app.services.lifecycle import ensure_lifecycle_policies
from app.services.lifecycle_targets import execute_lifecycle_target_batch


def test_index_order_and_locked_byte_totals(db_session):
    now = datetime.now(timezone.utc)
    policy = next(p for p in ensure_lifecycle_policies(db_session) if p.target_key == "article_content")
    run = LifecycleRun(
        target_key=policy.target_key, trigger_source="scheduled", status="queued",
        policy_revision=policy.revision, policy_snapshot_json={"options": {}},
        cutoff_at=now - timedelta(days=30), scheduled_for=now, max_records=100,
        queued_at=now,
    )
    feed = Feed(name="Age ties", url="https://age-ties.example/feed")
    db_session.add_all([run, feed])
    db_session.flush()
    articles = []
    for n in (1, 2):
        item = Item(
            id=uuid.UUID(int=n), feed_id=feed.id, title="Equal age",
            url=f"https://age-ties.example/{n}", first_seen_at=now - timedelta(days=60),
            dedupe_key=str(n), content_hash="a" * 64,
        )
        db_session.add(item)
        db_session.flush()
        article = Article(
            id=uuid.UUID(int=3 - n), item_id=item.id, final_url=item.url,
            http_status=200, text="Résumé", language="fr", title_extracted="à",
        )
        db_session.add(article)
        articles.append(article)
    db_session.flush()
    sizes = []

    def observe(_conn, _cursor, statement, _params, _context, _many):
        if "octet_length" in statement:
            sizes.append(statement)

    event.listen(db_session.bind, "before_cursor_execute", observe)
    try:
        batch = execute_lifecycle_target_batch(
            db_session, target_key=policy.target_key, cutoff=run.cutoff_at,
            batch_size=1, run_id=run.id, options={}, now=now,
        )
    finally:
        event.remove(db_session.bind, "before_cursor_execute", observe)

    assert len(sizes) == 1 and "FOR UPDATE OF articles" in sizes[0]
    assert batch.affected_count == 1
    assert batch.affected_bytes == len("Résuméfrà".encode())
    for article in articles:
        db_session.refresh(article)
    assert articles[0].text is None
    assert articles[1].text == "Résumé"
