from __future__ import annotations

import uuid
from datetime import datetime, timedelta, timezone

import pytest

from app.models.data_policy import UNRESTRICTED_HANDLING_LABEL_ID
from app.models.feed import Feed
from app.models.item import Item
from app.models.api_token import ApiToken
from app.models.data_policy import DataPolicyState
from app.core.security import generate_api_token
from app.services.authorization import bump_iam_policy_revision
from app.services import item_library


@pytest.fixture()
def library_items(db_session):
    feed = Feed(name="Cursor source", url="https://cursor.example/feed.xml",
                handling_label_id=UNRESTRICTED_HANDLING_LABEL_ID)
    db_session.add(feed)
    db_session.flush()
    now = datetime.now(timezone.utc) - timedelta(minutes=10)
    items = []
    for i in range(9):
        value = Item(feed_id=feed.id, title=f"Cursor article {i}",
                     url=f"https://cursor.example/{i}", dedupe_key=f"cursor:{i}",
                     content_hash=f"{i:064x}", first_seen_at=now - timedelta(minutes=i // 3),
                     published_at=None if i % 3 == 0 else now - timedelta(minutes=i // 4))
        db_session.add(value)
        items.append(value)
    db_session.flush()
    return feed, items


@pytest.mark.parametrize("sort", ["first_seen_desc", "first_seen_asc", "published_at_desc", "published_at_asc"])
def test_cursor_pages_match_legacy_order_without_count_or_duplicates(
    client, auth_headers, library_items, sort,
):
    feed, _items = library_items
    filters = {"sort": sort, "feed_id": str(feed.id)}
    legacy = client.get("/items", params={**filters, "page_size": 100}, headers=auth_headers["viewer"])
    assert legacy.status_code == 200
    expected = [entry["id"] for entry in legacy.json()["items"]]
    seen = []
    params = {**filters, "page_size": 2}
    cutoff = None
    for _ in range(6):
        response = client.get("/items/library", params=params, headers=auth_headers["viewer"])
        assert response.status_code == 200, response.text
        payload = response.json()
        assert "total" not in payload
        assert payload["page_size"] == 2
        cutoff = cutoff or payload["as_of"]
        assert payload["as_of"] == cutoff
        seen.extend(entry["id"] for entry in payload["items"])
        # A page's own cursor returns that same page with unchanged authority.
        repeat = client.get("/items/library", params={**params, "cursor": payload["current_cursor"]},
                            headers=auth_headers["viewer"])
        assert repeat.status_code == 200
        assert repeat.json()["items"] == payload["items"]
        if payload["next_cursor"] is None:
            break
        params["cursor"] = payload["next_cursor"]
    assert seen == expected
    assert len(set(seen)) == len(seen)


@pytest.mark.parametrize("change", ["actor", "sort", "filter", "size", "tamper"])
def test_cursor_rejects_changed_authority_or_arguments(client, auth_headers, library_items, change):
    feed, _items = library_items
    params = {"page_size": 2, "feed_id": str(feed.id)}
    first = client.get("/items/library", params=params, headers=auth_headers["viewer"])
    assert first.status_code == 200, first.text
    cursor = first.json()["next_cursor"]
    headers = auth_headers["viewer"]
    if change == "actor":
        headers = auth_headers["analyst"]
    elif change == "sort":
        params["sort"] = "first_seen_asc"
    elif change == "filter":
        params["q"] = "different"
    elif change == "size":
        params["page_size"] = 3
    else:
        cursor = "A" + cursor[1:]
    response = client.get("/items/library", params={**params, "cursor": cursor}, headers=headers)
    assert response.status_code == 422, response.text
    assert response.json()["error"]["code"] == "invalid_item_cursor"


def test_cursor_cutoff_excludes_new_items_and_survives_deleted_position(
    client, auth_headers, db_session, library_items,
):
    feed, _items = library_items
    params = {"page_size": 2, "feed_id": str(feed.id), "sort": "first_seen_desc"}
    first = client.get("/items/library", params=params, headers=auth_headers["viewer"])
    assert first.status_code == 200, first.text
    payload = first.json()
    db_session.delete(db_session.get(Item, uuid.UUID(payload["items"][-1]["id"])))
    new = Item(feed_id=feed.id, title="Arrived later", url="https://cursor.example/later",
               first_seen_at=datetime.now(timezone.utc) + timedelta(seconds=1),
               dedupe_key="cursor:later", content_hash="f" * 64)
    db_session.add(new)
    db_session.flush()
    second = client.get("/items/library", params={**params, "cursor": payload["next_cursor"]},
                        headers=auth_headers["viewer"])
    assert second.status_code == 200
    assert new.id not in {uuid.UUID(row["id"]) for row in second.json()["items"]}
    assert not {row["id"] for row in payload["items"]} & {row["id"] for row in second.json()["items"]}


def test_cursor_expires_and_malformed_cursor_is_safe(client, auth_headers, library_items, monkeypatch):
    first = client.get("/items/library?page_size=2", headers=auth_headers["viewer"])
    assert first.status_code == 200, first.text
    clock = datetime.now(timezone.utc) + timedelta(minutes=31)

    class Later(datetime):
        @classmethod
        def now(cls, tz=None):
            return clock

    monkeypatch.setattr(item_library, "datetime", Later)
    expired = client.get("/items/library", params={"page_size": 2, "cursor": first.json()["next_cursor"]},
                         headers=auth_headers["viewer"])
    assert expired.status_code == 422
    malformed = client.get("/items/library?cursor=%25%25%25", headers=auth_headers["viewer"])
    assert malformed.status_code == 422


def _read_credential(db_session, user):
    value, prefix, digest = generate_api_token()
    token = ApiToken(user_id=user.id, name="Cursor credential", token_prefix=prefix,
                     token_hash=digest, scopes=["read:items"],
                     expires_at=datetime.now(timezone.utc) + timedelta(hours=1))
    db_session.add(token)
    db_session.flush()
    return {"Authorization": f"Bearer {value}"}, token


def test_same_owner_different_credential_cannot_reuse_cursor(client, db_session, seed_users, library_items):
    first_headers, _ = _read_credential(db_session, seed_users["viewer"])
    second_headers, _ = _read_credential(db_session, seed_users["viewer"])
    first = client.get("/items/library?page_size=2", headers=first_headers)
    assert first.status_code == 200
    assert client.get("/items/library?page_size=2", headers=second_headers).status_code == 200
    result = client.get("/items/library", params={"page_size": 2, "cursor": first.json()["next_cursor"]},
                        headers=second_headers)
    assert result.status_code == 422
    assert result.json()["error"]["code"] == "invalid_item_cursor"


@pytest.mark.parametrize("policy", ["iam", "data"])
def test_cursor_rejects_changed_current_policy(client, auth_headers, db_session, library_items, policy):
    headers = auth_headers["viewer"]
    first = client.get("/items/library?page_size=2", headers=headers)
    assert first.status_code == 200
    if policy == "iam":
        bump_iam_policy_revision(db_session)
    else:
        state = db_session.get(DataPolicyState, 1)
        state.revision += 1
        db_session.flush()
    result = client.get("/items/library", params={"page_size": 2, "cursor": first.json()["next_cursor"]}, headers=headers)
    assert result.status_code == 422
    assert client.get("/items/library?page_size=2", headers=headers).status_code == 200


def test_revoked_credential_cannot_continue_its_cursor(client, db_session, seed_users, library_items):
    headers, token = _read_credential(db_session, seed_users["viewer"])
    first = client.get("/items/library?page_size=2", headers=headers)
    assert first.status_code == 200
    token.revoked_at = datetime.now(timezone.utc)
    db_session.flush()
    result = client.get("/items/library", params={"page_size": 2, "cursor": first.json()["next_cursor"]}, headers=headers)
    assert result.status_code == 401
