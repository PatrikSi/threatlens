"""One visible-feed aggregate for overview totals, activity and feed rows.

Window totals are calculated before the optional row limit, so bounding the
breakdown never changes global metrics or hides its truncation.
"""
from __future__ import annotations

import uuid
from dataclasses import dataclass
from datetime import datetime, timedelta

from sqlalchemy import case, func, select
from sqlalchemy.orm import Session

from app.models.article import Article
from app.models.item import Item
from app.schemas.stats import ActivitySummary, FeedStats, TotalsSummary
from app.services.data_access_policy import DataAccessContext
from app.services.stats_daily_counts import future_tail, visible_buckets, visible_feeds


@dataclass(frozen=True)
class OverviewCounts:
    totals: TotalsSummary
    activity: ActivitySummary
    feed_breakdown: list[FeedStats]
    feed_total: int


def load_overview_counts(
    db: Session, *, data_access: DataAccessContext, selected_feed_ids: list[uuid.UUID],
    window_start: datetime, window_end: datetime, feed_limit: int | None,
) -> OverviewCounts:
    feeds = visible_feeds(data_access, selected_feed_ids)
    buckets = visible_buckets(feeds).subquery()
    tail = future_tail(feeds, window_end).subquery()
    count = func.sum(buckets.c.item_count)
    totals = (
        select(
            buckets.c.feed_id,
            count.label("total_items"),
            count.filter(buckets.c.status == "new").label("new_items"),
            count.filter(buckets.c.status == "error").label("error_items"),
            count.filter(buckets.c.status == "content_fetched").label("content_fetched_items"),
            count.filter(buckets.c.day.between(window_start.date(), window_end.date())).label("in_window"),
        )
        .group_by(buckets.c.feed_id)
        .subquery()
    )

    # Rolling first-seen windows, exact maxima and article existence are live.
    # Do not infer the article count from mutable processing status.
    columns = [
        Item.feed_id,
        func.count(Article.item_id).label("articles_total"),
        func.max(Item.published_at).label("last_published_at"),
        func.max(Item.first_seen_at).label("last_seen_at"),
    ]
    for label, interval in (("items_last_24h", timedelta(hours=24)),
                            ("items_last_7d", timedelta(days=7)),
                            ("items_last_30d", timedelta(days=30))):
        columns.append(func.count().filter(
            Item.first_seen_at.between(window_end - interval, window_end)
        ).label(label))
    live = (
        select(*columns)
        .join(feeds, feeds.c.id == Item.feed_id)
        .outerjoin(Article, Article.item_id == Item.id)
        .group_by(Item.feed_id)
        .subquery()
    )
    per_feed = (
        select(
            feeds.c.id.label("feed_id"), feeds.c.name.label("feed_name"), feeds.c.enabled,
            *(func.coalesce(totals.c[name], 0).label(name) for name in (
                "total_items", "new_items", "error_items", "content_fetched_items",
            )),
            (func.coalesce(totals.c.in_window, 0) + func.coalesce(tail.c.n, 0)).label("items_in_window"),
            live.c.articles_total, live.c.last_published_at, live.c.last_seen_at,
            live.c.items_last_24h, live.c.items_last_7d, live.c.items_last_30d,
        )
        .select_from(feeds)
        .outerjoin(totals, totals.c.feed_id == feeds.c.id)
        .outerjoin(tail, tail.c.feed_id == feeds.c.id)
        .outerjoin(live, live.c.feed_id == feeds.c.id)
        .cte("visible_feed_counts")
    )
    summed = ("total_items", "new_items", "error_items", "content_fetched_items",
              "articles_total", "items_last_24h", "items_last_7d", "items_last_30d")
    query = select(
        per_feed, func.count().over().label("feeds_total"),
        func.sum(case((per_feed.c.enabled.is_(True), 1), else_=0)).over().label("feeds_enabled"),
        *(func.sum(per_feed.c[name]).over().label(f"all_{name}") for name in summed),
    ).order_by(per_feed.c.total_items.desc(), per_feed.c.feed_name.asc(), per_feed.c.feed_id.asc())
    if isinstance(feed_limit, int):
        query = query.limit(feed_limit)
    rows = db.execute(query).mappings().all()
    first = rows[0] if rows else {}

    def value(key: str) -> int:
        return int(first.get(key) or 0)

    return OverviewCounts(
        totals=TotalsSummary(
            feeds_total=value("feeds_total"), feeds_enabled=value("feeds_enabled"),
            feeds_disabled=value("feeds_total") - value("feeds_enabled"),
            items_total=value("all_total_items"), items_new=value("all_new_items"),
            items_content_fetched=value("all_content_fetched_items"),
            items_error=value("all_error_items"), articles_total=value("all_articles_total"),
        ),
        activity=ActivitySummary(**{key: value(f"all_{key}") for key in (
            "items_last_24h", "items_last_7d", "items_last_30d")}),
        feed_breakdown=[FeedStats(feed_id=str(row["feed_id"]), **{key: row[key] for key in (
            "feed_name", "total_items", "items_in_window", "error_items",
            "content_fetched_items", "last_published_at", "last_seen_at")}) for row in rows],
        feed_total=value("feeds_total"),
    )
