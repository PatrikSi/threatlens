"""Count-free item pages using the same read filters and current authorization.

Cursors describe positions only. The caller must enforce ordinary permissions
and hold its current authorization/data-policy read fences for every request.
"""
from __future__ import annotations

import base64
import binascii
import hashlib
import hmac
import json
import uuid
from dataclasses import asdict
from datetime import datetime, timedelta, timezone
from typing import Literal

from pydantic import AwareDatetime, BaseModel, ConfigDict, Field, ValidationError, model_validator
from sqlalchemy import and_, or_, tuple_
from sqlalchemy.orm import Session

from app.models.item import Item
from app.models.service_account import ServiceAccount
from app.models.user import User
from app.schemas.item_library import ItemLibraryPage
from app.services.data_access_policy import DataAccessContext
from app.services.item_read_queries import (
    ItemReadFilters, parse_item_feed_ids, parse_item_tag_filters, build_item_read_query, item_list_entries, item_order_by,
)


class ItemLibraryCursorError(ValueError):
    pass


class _Cursor(BaseModel):
    model_config = ConfigDict(extra="forbid")
    version: Literal[1] = 1
    as_of: AwareDatetime
    scope: str = Field(pattern=r"^[a-f0-9]{64}$")
    seen: AwareDatetime | None = None
    identity: uuid.UUID | None = None
    published: AwareDatetime | None = None

    @model_validator(mode="after")
    def valid_position(self):
        if (self.seen is None) != (self.identity is None):
            raise ValueError("incomplete cursor position")
        if self.published is not None and self.seen is None:
            raise ValueError("publication without item position")
        if self.seen is not None and self.seen > self.as_of:
            raise ValueError("position exceeds acceptance cutoff")
        return self


def _scope(search: ItemReadFilters, data_access: DataAccessContext, authority: str, page_size: int) -> str:
    value = {"filters": asdict(search), "actor": str(data_access.principal_id),
             "principal_type": data_access.principal_type, "authority": authority,
             "policy": data_access.policy_revision, "mode": data_access.mode,
             "eligible": data_access.principal_eligible,
             "labels": sorted(str(label) for label in data_access.allowed_label_ids),
             "page_size": page_size}
    return hashlib.sha256(json.dumps(value, sort_keys=True, default=str, separators=(",", ":")).encode()).hexdigest()


def _encode(cursor: _Cursor, secret: bytes) -> str:
    payload = cursor.model_dump_json().encode()
    signature = hmac.digest(secret, payload, "sha256")
    return base64.urlsafe_b64encode(payload + signature).rstrip(b"=").decode()


def _decode(raw: str, *, scope: str, secret: bytes, now: datetime) -> _Cursor:
    try:
        if len(raw) > 2048:
            raise ValueError("cursor too long")
        decoded = base64.b64decode(raw + "=" * (-len(raw) % 4), altchars=b"-_", validate=True)
        payload, signature = decoded[:-32], decoded[-32:]
        if not hmac.compare_digest(signature, hmac.digest(secret, payload, "sha256")):
            raise ValueError("invalid cursor")
        cursor = _Cursor.model_validate_json(payload)
        if cursor.scope != scope or cursor.as_of > now + timedelta(seconds=30):
            raise ValueError("changed scope or future cutoff")
        if now - cursor.as_of > timedelta(minutes=30):
            raise ValueError("expired cursor")
        return cursor
    except (ValueError, ValidationError, binascii.Error) as exc:
        raise ItemLibraryCursorError(
            "Invalid or expired item cursor, or changed filters/access. Restart from the first page."
        ) from exc


def _after_position(position: _Cursor, sort: str):
    seen = tuple_(Item.first_seen_at, Item.id)
    last_seen = tuple_(position.seen, position.identity)
    if sort == "first_seen_desc":
        return seen < last_seen
    if sort == "first_seen_asc":
        return seen > last_seen
    if sort == "published_at_desc":
        if position.published is None:
            return and_(Item.published_at.is_(None), seen < last_seen)
        return or_(Item.published_at < position.published, Item.published_at.is_(None),
                   and_(Item.published_at == position.published, seen < last_seen))
    if position.published is None:
        return or_(Item.published_at.is_not(None), and_(Item.published_at.is_(None), seen > last_seen))
    return or_(Item.published_at > position.published,
               and_(Item.published_at == position.published, seen > last_seen))


def list_item_library(
    db: Session, *, search: ItemReadFilters, principal: User | ServiceAccount,
    data_access: DataAccessContext, authority: str, cursor_secret: bytes,
    cursor: str | None = None, page_size: int = 25,
) -> ItemLibraryPage:
    if not 1 <= page_size <= 100:
        raise ValueError("Item page size must be between 1 and 100.")
    selected_feeds = set(parse_item_feed_ids(search.feed_ids))
    if search.feed_id is not None:
        selected_feeds.add(search.feed_id)
    if len(selected_feeds) > 500 or len(parse_item_tag_filters(search.tag, search.tags)) > 100:
        raise ItemLibraryCursorError("Select at most 500 feeds and 100 tags for item navigation.")
    now = datetime.now(timezone.utc)
    scope = _scope(search, data_access, authority, page_size)
    position = _decode(cursor, scope=scope, secret=cursor_secret, now=now) if cursor else _Cursor(as_of=now, scope=scope)
    query = build_item_read_query(principal, data_access, search).where(Item.first_seen_at <= position.as_of)
    if position.seen is not None:
        query = query.where(_after_position(position, search.sort))
    rows = db.execute(query.order_by(*item_order_by(search.sort)).limit(page_size + 1)).all()
    entries = item_list_entries(db, rows[:page_size], principal)
    next_cursor = None
    if len(rows) > page_size:
        last = entries[-1]
        next_cursor = _encode(position.model_copy(update={
            "seen": last.first_seen_at, "identity": last.id, "published": last.published_at,
        }), cursor_secret)
    return ItemLibraryPage(items=entries, current_cursor=_encode(position, cursor_secret),
                           next_cursor=next_cursor, as_of=position.as_of, page_size=page_size)
