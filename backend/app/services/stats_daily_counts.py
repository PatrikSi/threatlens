"""Read the transactionally maintained feed/day/status count cache.

Authorization always joins the live Feed, never a cached label, permission,
user or previously filtered response. The rollup covers whole UTC days, so
subtract the future tail of the last day via the item timeline index.
"""
from datetime import datetime, timedelta
import uuid

from sqlalchemy import func, literal, select

from app.models.feed import Feed
from app.models.item import Item
from app.models.stats import StatsItemBucket as Bucket
from app.services.data_access_policy import DataAccessContext, handling_label_access_predicate


def visible_feeds(data_access: DataAccessContext, selected_feed_ids: list[uuid.UUID]):
    query = select(Feed.id, Feed.name, Feed.enabled).where(
        handling_label_access_predicate(Feed.handling_label_id, data_access)
    )
    if selected_feed_ids:
        query = query.where(Feed.id.in_(selected_feed_ids))
    return query.cte("visible_feeds")


def visible_buckets(feeds):
    return select(Bucket.feed_id, Bucket.day, Bucket.status, Bucket.item_count).join(
        feeds, feeds.c.id == Bucket.feed_id
    )


def future_tail(feeds, window_end: datetime):
    timeline = func.coalesce(Item.published_at, Item.first_seen_at)
    tomorrow = window_end.replace(hour=0, minute=0, second=0, microsecond=0) + timedelta(days=1)
    return (
        select(Item.feed_id, literal(window_end.date()).label("day"), (-func.count()).label("n"))
        .join(feeds, feeds.c.id == Item.feed_id)
        .where(timeline > window_end, timeline < tomorrow)
        .group_by(Item.feed_id)
    )


def daily_counts(
    data_access: DataAccessContext,
    selected_feed_ids: list[uuid.UUID],
    window_start: datetime,
    window_end: datetime,
):
    feeds = visible_feeds(data_access, selected_feed_ids)
    daily = (
        visible_buckets(feeds)
        .with_only_columns(Bucket.feed_id, Bucket.day, Bucket.item_count.label("n"))
        .where(Bucket.day.between(window_start.date(), window_end.date()))
        .union_all(future_tail(feeds, window_end))
        .subquery()
    )
    count = func.sum(daily.c.n)
    return (
        select(daily.c.feed_id, daily.c.day, count.label("n"))
        .group_by(daily.c.feed_id, daily.c.day)
        .having(count > 0)
        .subquery()
    )
