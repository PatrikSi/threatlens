"""Publisher identities remain exact without exceeding PostgreSQL index limits."""

import hashlib
import random
import string
import uuid

import pytest
from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError

from app.models.feed import Feed
from app.models.item import Item
from app.services.connectors.rss import RSSConnector
from app.services.feed_pipeline import upsert_item_from_parsed


def _entries(guid: str, url: str):
    body = f'''<rss version="2.0"><channel><title>Identity regression</title>
      <item><guid>normal-id</guid><title>Normal entry</title><link>https://source.example/normal</link></item>
      <item><guid>{guid}</guid><title>Long identity</title><link>{url}</link></item>
    </channel></rss>'''.encode()
    return RSSConnector().poll({"body": body}, None)[0]


@pytest.mark.parametrize("prefix", ["", "資料"])
def test_large_identifiers_do_not_rollback_other_entries(db_session, prefix):
    guid = prefix + "".join(random.Random(3).choices(string.ascii_letters + string.digits, k=8192))
    url = "https://source.example/" + guid
    entries = _entries(guid, url)
    feed = Feed(name="Long identifiers", url=f"https://source.example/{uuid.uuid4()}")
    db_session.add(feed)
    db_session.flush()
    inserted = [upsert_item_from_parsed(db_session, feed, entry)[0] for entry in entries]
    inserted[1].canonical_url = url
    db_session.commit()
    assert db_session.scalar(select(func.count()).select_from(Item).where(Item.feed_id == feed.id)) == 2
    assert inserted[1].source_guid == guid
    assert inserted[1].source_guid_digest == hashlib.sha256(guid.encode()).hexdigest()
    assert inserted[1].dedupe_digest == hashlib.sha256(inserted[1].dedupe_key.encode()).hexdigest()
    same, changed, created = upsert_item_from_parsed(db_session, feed, entries[1])
    assert same.id == inserted[1].id and not changed and not created
    # Distinct long identities cannot collapse merely because prefixes match.
    another = _entries(guid + "z", url)[1]
    assert upsert_item_from_parsed(db_session, feed, another)[2]
    # Feed-scoped GUID uniqueness remains enforced for every writer, even with
    # an unrelated dedupe key; the database computes both digests itself.
    with pytest.raises(IntegrityError), db_session.begin_nested():
        db_session.add(Item(feed_id=feed.id, source_guid=guid, url=url, title="Duplicate",
                            dedupe_key=str(uuid.uuid4()), content_hash="a" * 64))
        db_session.flush()


def test_long_url_fallback_preserves_deduplication(db_session):
    url = "https://source.example/" + "".join(random.Random(7).choices(string.ascii_letters, k=8192))
    entry = _entries("", url)[1]
    feed = Feed(name="Long URL", url=f"https://source.example/{uuid.uuid4()}")
    db_session.add(feed)
    db_session.flush()
    original, _, created = upsert_item_from_parsed(db_session, feed, entry)
    assert created
    same, changed, created = upsert_item_from_parsed(db_session, feed, entry)
    assert same.id == original.id and not changed and not created


@pytest.mark.parametrize("with_link", [True, False])
@pytest.mark.parametrize("restricted_first", [False, True])
def test_fallback_identity_isolated_per_feed_and_label(
    client, db_session, seed_users, auth_headers, monkeypatch, with_link, restricted_first,
):
    from app.models.data_policy import UNRESTRICTED_HANDLING_LABEL_ID
    from tests.integration.test_data_policy_read_coverage import _enable_enforcement
    from tests.unit.test_migration_0107 import _migration

    restricted = _enable_enforcement(db_session, seed_users, monkeypatch)
    feeds = [
        Feed(name="Public", url="https://public.example/feed", handling_label_id=UNRESTRICTED_HANDLING_LABEL_ID),
        Feed(name="Restricted", url="https://private.example/feed", handling_label_id=restricted.id),
    ]
    db_session.add_all(feeds)
    db_session.flush()

    def ingest(index, description):
        link = "<link>https://publisher.example/same</link>" if with_link else ""
        body = f"""<rss version="2.0"><channel><title>Channel</title><item>
            <title>Same headline</title>{link}<description>{description}</description>
            </item></channel></rss>""".encode()
        parsed = RSSConnector().poll({"body": body}, None)[0][0]
        assert not parsed.guid
        return upsert_item_from_parsed(db_session, feeds[index], parsed)

    ids = {}
    for index in ([1, 0] if restricted_first else [0, 1]):
        item, changed, created = ingest(index, ["Visible", "Private canary"][index])
        assert changed and created and item.feed_id == feeds[index].id
        ids[index] = item.id
    assert ids[0] != ids[1]
    item, changed, created = ingest(1, "Private canary updated")
    assert item.id == ids[1] and changed and not created
    assert ingest(0, "Visible")[1:] == (False, False)
    db_session.commit()
    response = client.get("/items", headers=auth_headers["analyst"])
    assert response.status_code == 200 and str(ids[0]) in response.text
    assert str(ids[1]) not in response.text and "Private canary" not in response.text
    assert "Private canary updated" in client.get("/items", headers=auth_headers["admin"]).text
    migration = _migration(db_session, monkeypatch, "0129_feed_identity")
    with pytest.raises(RuntimeError, match="independent cross-feed"):
        migration.downgrade()
    assert db_session.scalar(select(func.count()).select_from(Item).where(Item.id.in_(ids.values()))) == 2


def test_corrected_publication_moves_retention_and_stats_without_reprocessing(db_session):
    from dataclasses import replace
    from datetime import datetime, timezone

    from app.models.article import Article
    from app.models.stats import StatsItemBucket
    from app.services.lifecycle_targets import _article_base_predicate

    db = db_session
    feed = Feed(name="Correction", url="https://correction.example/rss")
    db.add(feed)
    db.flush()
    old = datetime(2024, 1, 1, tzinfo=timezone.utc)
    corrected = datetime(2026, 9, 1, tzinfo=timezone.utc)
    entry = replace(_entries("s1", "https://correction.example/1")[1], published_at=old)
    item, _, _ = upsert_item_from_parsed(db, feed, entry)
    item.status = "content_fetched"
    db.add(Article(item_id=item.id, final_url=item.url, http_status=200, text="Retain"))
    db.flush()
    version = item.classification_required_version
    _, expired = _article_base_predicate(datetime(2025, 1, 1, tzinfo=timezone.utc))
    query = select(Article.id).join(Item).where(Item.id == item.id, expired)
    assert db.scalar(query) is not None
    for date in (corrected, None):
        same, changed, created = upsert_item_from_parsed(db, feed, replace(entry, published_at=date))
        assert not changed and not created and same.id == item.id
        db.refresh(same)
        assert same.published_at == corrected and same.status == "content_fetched"
        assert same.classification_required_version == version
        assert db.scalar(query) is None
        assert db.scalars(select(StatsItemBucket.day).where(StatsItemBucket.feed_id == feed.id)).all() == [
            corrected.date()
        ]


def test_atom_update_time_cannot_override_publication_or_move_known_fallback(db_session):
    from datetime import datetime, timezone

    feed = Feed(name="Atom", url="https://atom.example/rss")
    db_session.add(feed)
    db_session.flush()

    def ingest(updated, published="", summary="Same"):
        original = f"<published>{published}T00:00:00Z</published>" if published else ""
        body = f"""<feed xmlns="http://www.w3.org/2005/Atom"><title>Updates</title>
          <entry><id>urn:synthetic:1</id><title>News</title><link href="https://atom.example/a"/>
            {original}<updated>{updated}T00:00:00Z</updated><summary>{summary}</summary>
          </entry></feed>""".encode()
        entries, _ = RSSConnector().poll({"body": body}, None)
        return upsert_item_from_parsed(db_session, feed, entries[0])

    item, _, _ = ingest("2025-01-01")
    assert item.published_at == datetime(2025, 1, 1, tzinfo=timezone.utc)
    assert ingest("2025-02-01") == (item, False, False)
    assert item.published_at == datetime(2025, 1, 1, tzinfo=timezone.utc)
    assert ingest("2025-02-01", "2024-12-01") == (item, False, False)
    assert ingest("2026-03-01") == (item, False, False)
    assert ingest("2026-04-01", summary="Edited") == (item, True, False)
    db_session.refresh(item)
    assert item.published_at == datetime(2024, 12, 1, tzinfo=timezone.utc)
