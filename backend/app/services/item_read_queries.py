"""Shared, authorization-filtered item reads for legacy and keyset navigation."""
from __future__ import annotations

import uuid
from dataclasses import dataclass
from datetime import datetime

from fastapi import HTTPException, status
from sqlalchemy import String, and_, cast, false, func, or_, select

from app.core.api_errors import ApiHTTPException
from app.models.article import Article
from app.models.feed import Feed
from app.models.item import Item
from app.models.item_ai_enrichment import ItemAIEnrichment
from app.models.item_classification import ItemClassification
from app.models.item_state import ItemState
from app.models.service_account import ServiceAccount
from app.models.tag import ItemTag, Tag
from app.models.user import User
from app.schemas.item import ItemListEntry
from app.services.data_access_policy import DataAccessContext, handling_label_access_predicate
from app.services.item_views import load_tags_for_items


@dataclass(frozen=True)
class ItemReadFilters:
    q: str | None = None
    feed_id: uuid.UUID | None = None
    feed_ids: str | None = None
    tag: str | None = None
    tags: str | None = None
    tags_mode: str = "any"
    ai_relevance: str = "all"
    is_starred: bool | None = None
    is_read: bool | None = None
    since: datetime | None = None
    until: datetime | None = None
    has_article: bool | None = None
    date_basis: str = "first_seen_at"
    sort: str = "published_at_desc"


def parse_item_feed_ids(feed_ids: str | None) -> list[uuid.UUID]:
    if not feed_ids:
        return []

    parsed: list[uuid.UUID] = []
    seen: set[uuid.UUID] = set()
    for raw in feed_ids.split(","):
        candidate = raw.strip()
        if not candidate:
            continue
        try:
            feed_uuid = uuid.UUID(candidate)
        except ValueError as exc:
            raise HTTPException(
                status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
                detail=f"Invalid feed id: {candidate}",
            ) from exc

        if feed_uuid not in seen:
            parsed.append(feed_uuid)
            seen.add(feed_uuid)
    return parsed


def parse_item_tag_filters(tag: str | None, tags: str | None) -> list[str]:
    raw_values: list[str] = []
    if tag:
        raw_values.append(tag)
    if tags:
        raw_values.extend(tags.split(","))

    selected: list[str] = []
    seen: set[str] = set()
    for raw in raw_values:
        value = raw.strip().lower()
        if not value or value == "content_fetched" or value in seen:
            continue
        selected.append(value)
        seen.add(value)
    return selected


def _escape_like_value(value: str) -> str:
    return value.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")


def build_item_read_query(principal: User | ServiceAccount, data_access: DataAccessContext, search: ItemReadFilters):
    q = search.q
    feed_id = search.feed_id
    feed_ids = search.feed_ids
    tag = search.tag
    tags = search.tags
    tags_mode = search.tags_mode
    ai_relevance = search.ai_relevance
    is_starred = search.is_starred
    is_read = search.is_read
    since = search.since
    until = search.until
    has_article = search.has_article
    date_basis = search.date_basis
    selected_feed_ids = parse_item_feed_ids(feed_ids)
    selected_tags = parse_item_tag_filters(tag, tags)
    if feed_id and feed_id not in selected_feed_ids:
        selected_feed_ids.append(feed_id)

    if not isinstance(principal, User) and (
        is_read is not None or is_starred is not None
    ):
        raise ApiHTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=(
                "Service accounts do not have personal read or starred state. "
                "Remove user-state filters and retry."
            ),
            error_code="service_account_user_state_unsupported",
        )
    state_subq = (
        select(
            ItemState.item_id.label("item_id"),
            ItemState.is_read.label("is_read"),
            ItemState.is_starred.label("is_starred"),
        )
        .where(
            ItemState.user_id == principal.id
            if isinstance(principal, User)
            else false()
        )
        .subquery()
    )

    query = (
        select(
            Item,
            Feed.name.label("feed_name"),
            ItemClassification.primary_category.label("primary_category"),
            func.coalesce(state_subq.c.is_read, False).label("is_read"),
            func.coalesce(state_subq.c.is_starred, False).label("is_starred"),
            ItemAIEnrichment.relevance_score.label("ai_relevance_score"),
            ItemAIEnrichment.relevance_label.label("ai_relevance_label"),
            ItemAIEnrichment.status.label("ai_status"),
        )
        .join(Feed, Feed.id == Item.feed_id)
        .outerjoin(ItemClassification, ItemClassification.item_id == Item.id)
        .outerjoin(state_subq, state_subq.c.item_id == Item.id)
        .outerjoin(ItemAIEnrichment, ItemAIEnrichment.item_id == Item.id)
        .where(
            handling_label_access_predicate(
                Feed.handling_label_id,
                data_access,
            )
        )
    )

    filters = []
    if q:
        pattern = f"%{_escape_like_value(q.lower())}%"
        filters.append(
            or_(
                func.lower(Item.title).like(pattern, escape="\\"),
                func.lower(func.coalesce(Item.summary, "")).like(pattern, escape="\\"),
                func.lower(cast(Item.url, String)).like(pattern, escape="\\"),
            )
        )
    if selected_feed_ids:
        filters.append(Item.feed_id.in_(selected_feed_ids))
    timeline_at = Item.first_seen_at
    if date_basis == "published_at_or_first_seen_at":
        timeline_at = func.coalesce(Item.published_at, Item.first_seen_at)
    if since:
        filters.append(timeline_at >= since)
    if until:
        filters.append(timeline_at <= until)
    if has_article is not None:
        article_exists = (
            select(Article.id)
            .where(and_(Article.item_id == Item.id, Article.text.is_not(None)))
            .exists()
        )
        filters.append(article_exists if has_article else ~article_exists)
    if is_read is not None:
        filters.append(func.coalesce(state_subq.c.is_read, False) == is_read)
    if is_starred is not None:
        filters.append(func.coalesce(state_subq.c.is_starred, False) == is_starred)
    if ai_relevance != "all":
        filters.append(ItemAIEnrichment.relevance_label == ai_relevance)
    if selected_tags:
        if tags_mode == "all":
            for selected_tag in selected_tags:
                filters.append(
                    select(ItemTag.item_id)
                    .join(Tag, Tag.id == ItemTag.tag_id)
                    .where(
                        and_(
                            ItemTag.item_id == Item.id,
                            func.lower(Tag.name) == selected_tag,
                        )
                    )
                    .exists()
                )
        else:
            filters.append(
                select(ItemTag.item_id)
                .join(Tag, Tag.id == ItemTag.tag_id)
                .where(
                    and_(
                        ItemTag.item_id == Item.id,
                        func.lower(Tag.name).in_(selected_tags),
                    )
                )
                .exists()
            )

    if filters:
        query = query.where(and_(*filters))

    return query


def item_order_by(sort: str):
    order_clauses = {
        "published_at_desc": [
            Item.published_at.desc().nullslast(),
            Item.first_seen_at.desc(),
            Item.id.desc(),
        ],
        "published_at_asc": [
            Item.published_at.asc().nullsfirst(),
            Item.first_seen_at.asc(),
            Item.id.asc(),
        ],
        "first_seen_desc": [
            Item.first_seen_at.desc(),
            Item.id.desc(),
        ],
        "first_seen_asc": [
            Item.first_seen_at.asc(),
            Item.id.asc(),
        ],
    }
    return order_clauses[sort]



def item_list_entries(db, rows, principal: User | ServiceAccount) -> list[ItemListEntry]:
    item_ids = [row.Item.id for row in rows]
    tags_by_item, tag_details_by_item = load_tags_for_items(db, item_ids=item_ids)

    return [
        ItemListEntry(
            id=row.Item.id,
            feed_id=row.Item.feed_id,
            feed_name=row.feed_name,
            url=row.Item.url,
            canonical_url=row.Item.canonical_url,
            title=row.Item.title,
            summary=row.Item.summary,
            published_at=row.Item.published_at,
            first_seen_at=row.Item.first_seen_at,
            status=row.Item.status,
            classification=row.primary_category,
            is_read=row.is_read,
            is_starred=row.is_starred,
            personal_state_available=isinstance(principal, User),
            tags=tags_by_item.get(row.Item.id, []),
            tag_details=tag_details_by_item.get(row.Item.id, []),
            ai_relevance_score=float(row.ai_relevance_score)
            if row.ai_relevance_score is not None
            else None,
            ai_relevance_label=row.ai_relevance_label,
            ai_status=row.ai_status,
        )
        for row in rows
    ]

