import uuid
from dataclasses import dataclass
from datetime import date, datetime, timedelta, timezone

from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy import Integer, cast, func, select
from sqlalchemy.orm import Session

from app.api.deps import (
    AuthenticatedPrincipal,
    get_data_access_context,
    require_permissions,
)
from app.core.config import get_settings
from app.core.token_scopes import SCOPE_READ_STATS
from app.db.session import get_db
from app.models.feed import Feed
from app.models.item import Item
from app.models.item_classification import ItemClassification
from app.services.classification import CLASSIFICATION_CATEGORIES
from app.services.data_access_policy import (
    DataAccessContext,
    handling_label_access_predicate,
)
from app.schemas.stats import (
    ActivityHeatmapDayRow,
    ActivityHeatmapResponse,
    DailyVolumePoint,
    DerivedSummary,
    DomainPoint,
    FeedTimeSeriesPoint,
    FeedTimeSeriesResponse,
    FeedTimeSeriesSeries,
    SignalRadarAxisPoint,
    SignalRadarResponse,
    StatsOverviewResponse,
    StatusPoint,
)

from app.services.stats_overview_counts import load_overview_counts

router = APIRouter(prefix="/stats", tags=["stats"])
MAX_STATS_FEED_SELECTION = 500
DEFAULT_TIMESERIES_FEED_LIMIT = 100


@dataclass(frozen=True)
class StatsWindow:
    generated_at: datetime
    start_at: datetime
    start_date: date


def _build_stats_window(days: int) -> StatsWindow:
    generated_at = datetime.now(timezone.utc)
    window_start_date = (generated_at - timedelta(days=days - 1)).date()
    start_at = datetime.combine(
        window_start_date, datetime.min.time(), tzinfo=timezone.utc
    )
    return StatsWindow(
        generated_at=generated_at, start_at=start_at, start_date=window_start_date
    )


def _parse_feed_ids(feed_ids: str | None) -> list[uuid.UUID]:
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
            if len(parsed) > MAX_STATS_FEED_SELECTION:
                raise HTTPException(
                    status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
                    detail=f"Select at most {MAX_STATS_FEED_SELECTION} feeds for statistics.",
                )
    return parsed


@router.get("/overview", response_model=StatsOverviewResponse)
def get_stats_overview(
    days: int = Query(default=30, ge=7, le=365),
    feed_ids: str | None = Query(default=None),
    feed_limit: int | None = Query(default=None, ge=1, le=500),
    db: Session = Depends(get_db),
    _principal: AuthenticatedPrincipal = Depends(require_permissions(SCOPE_READ_STATS)),
    data_access: DataAccessContext = Depends(get_data_access_context),
):
    settings = get_settings()
    selected_feed_ids = _parse_feed_ids(feed_ids)
    window = _build_stats_window(days)
    timeline_at = func.coalesce(Item.published_at, Item.first_seen_at)

    feed_access_filter = handling_label_access_predicate(
        Feed.handling_label_id, data_access
    )
    item_filters = [Item.feed_id.in_(selected_feed_ids)] if selected_feed_ids else []

    counts = load_overview_counts(
        db, data_access=data_access, selected_feed_ids=selected_feed_ids,
        window_start=window.start_at, window_end=window.generated_at,
        feed_limit=feed_limit if isinstance(feed_limit, int) else None,
    )
    items_total = counts.totals.items_total
    items_content_fetched = counts.totals.items_content_fetched
    items_error = counts.totals.items_error

    status_query = (
        select(Item.status, func.count())
        .join(Feed, Feed.id == Item.feed_id)
        .where(feed_access_filter, *item_filters)
    )
    status_rows = db.execute(
        status_query.group_by(Item.status).order_by(func.count().desc())
    ).all()
    status_breakdown = [
        StatusPoint(status=status, count=int(count)) for status, count in status_rows
    ]

    volume_query = (
        select(
            func.date(timeline_at).label("date_key"), func.count(Item.id).label("count")
        )
        .join(Feed, Feed.id == Item.feed_id)
        .where(timeline_at.between(window.start_at, window.generated_at), feed_access_filter, *item_filters)
        .group_by(func.date(timeline_at))
        .order_by(func.date(timeline_at).asc())
    )
    volume_rows = db.execute(volume_query).all()
    daily_volume = [
        DailyVolumePoint(date=str(date_key), count=int(count or 0))
        for date_key, count in volume_rows
        if date_key
    ]

    top_domains = _load_top_domains(
        db,
        window_start=window.start_at,
        window_end=window.generated_at,
        timeline_at=timeline_at,
        item_filters=item_filters,
        data_access=data_access,
        limit=settings.stats_top_domains_limit,
    )

    extraction_success_rate = (
        (items_content_fetched / items_total * 100.0) if items_total else 0.0
    )
    error_rate = (items_error / items_total * 100.0) if items_total else 0.0
    avg_items_per_day_window = (
        (sum(point.count for point in daily_volume) / days) if days else 0.0
    )

    return StatsOverviewResponse(
        generated_at=window.generated_at,
        window_days=days,
        window_start_at=window.start_at,
        window_end_at=window.generated_at,
        totals=counts.totals,
        activity=counts.activity,
        derived=DerivedSummary(
            extraction_success_rate_pct=round(extraction_success_rate, 2),
            error_rate_pct=round(error_rate, 2),
            avg_items_per_day_window=round(avg_items_per_day_window, 2),
        ),
        status_breakdown=status_breakdown,
        daily_volume=daily_volume,
        feed_breakdown=counts.feed_breakdown,
        feed_breakdown_total=counts.feed_total,
        feed_breakdown_limit=feed_limit if isinstance(feed_limit, int) else None,
        feed_breakdown_truncated=counts.feed_total > len(counts.feed_breakdown),
        top_domains=top_domains,
    )


@router.get("/feed-timeseries", response_model=FeedTimeSeriesResponse)
def get_feed_timeseries(
    days: int = Query(default=30, ge=7, le=365),
    feed_ids: str | None = Query(default=None),
    top_feeds: int = Query(default=DEFAULT_TIMESERIES_FEED_LIMIT, ge=1, le=MAX_STATS_FEED_SELECTION),
    db: Session = Depends(get_db),
    _principal: AuthenticatedPrincipal = Depends(require_permissions(SCOPE_READ_STATS)),
    data_access: DataAccessContext = Depends(get_data_access_context),
):
    selected_feed_ids = _parse_feed_ids(feed_ids)
    window = _build_stats_window(days)
    timeline_at = func.coalesce(Item.published_at, Item.first_seen_at)
    feed_access_filter = handling_label_access_predicate(
        Feed.handling_label_id, data_access
    )

    target_feed_ids = selected_feed_ids
    total_feeds = 0
    feed_limit = MAX_STATS_FEED_SELECTION if selected_feed_ids else top_feeds
    if not target_feed_ids:
        target_feed_rows_query = (
            select(Item.feed_id, func.count(Item.id).label("count"))
            .join(Feed, Feed.id == Item.feed_id)
            .where(timeline_at.between(window.start_at, window.generated_at), feed_access_filter)
            .group_by(Item.feed_id)
        )
        total_feeds = int(db.scalar(select(func.count()).select_from(target_feed_rows_query.subquery())) or 0)
        target_feed_rows = db.execute(
            target_feed_rows_query.order_by(func.count(Item.id).desc(), Item.feed_id.asc()).limit(feed_limit)
        ).all()
        target_feed_ids = [feed_id for feed_id, _count in target_feed_rows]

    if not target_feed_ids:
        return FeedTimeSeriesResponse(
            generated_at=window.generated_at,
            window_days=days,
            window_start_at=window.start_at,
            window_end_at=window.generated_at,
            series=[],
            feed_limit=feed_limit,
        )

    feed_rows = db.execute(
        select(Feed.id, Feed.name).where(
            Feed.id.in_(target_feed_ids), feed_access_filter
        )
    ).all()
    feed_name_by_id = {feed_id: feed_name for feed_id, feed_name in feed_rows}
    target_feed_ids = [
        feed_id for feed_id in target_feed_ids if feed_id in feed_name_by_id
    ]
    if selected_feed_ids:
        total_feeds = len(feed_rows)

    if not target_feed_ids:
        return FeedTimeSeriesResponse(
            generated_at=window.generated_at,
            window_days=days,
            window_start_at=window.start_at,
            window_end_at=window.generated_at,
            series=[],
            feed_limit=feed_limit,
        )

    time_rows = db.execute(
        select(
            Item.feed_id,
            func.date(timeline_at).label("date_key"),
            func.count(Item.id).label("count"),
        )
        .join(Feed, Feed.id == Item.feed_id)
        .where(
            Item.feed_id.in_(target_feed_ids),
            timeline_at.between(window.start_at, window.generated_at),
            feed_access_filter,
        )
        .group_by(Item.feed_id, func.date(timeline_at))
        .order_by(func.date(timeline_at).asc())
    ).all()

    counts_by_feed_and_date: dict[uuid.UUID, dict[str, int]] = {
        feed_id: {} for feed_id in target_feed_ids
    }
    for feed_id, date_key, count in time_rows:
        if date_key is None:
            continue
        counts_by_feed_and_date.setdefault(feed_id, {})[str(date_key)] = int(count or 0)

    date_axis = [
        (window.start_date + timedelta(days=offset)).isoformat()
        for offset in range(days)
    ]
    series = [
        FeedTimeSeriesSeries(
            feed_id=str(feed_id),
            feed_name=feed_name_by_id.get(feed_id, str(feed_id)),
            points=[
                FeedTimeSeriesPoint(
                    date=date_key,
                    count=counts_by_feed_and_date.get(feed_id, {}).get(date_key, 0),
                )
                for date_key in date_axis
            ],
        )
        for feed_id in target_feed_ids
    ]

    return FeedTimeSeriesResponse(
        generated_at=window.generated_at,
        window_days=days,
        window_start_at=window.start_at,
        window_end_at=window.generated_at,
        series=series,
        total_feeds=total_feeds,
        feed_limit=feed_limit,
        truncated=total_feeds > len(series),
    )


@router.get("/activity-heatmap", response_model=ActivityHeatmapResponse)
def get_activity_heatmap(
    days: int = Query(default=30, ge=7, le=365),
    feed_ids: str | None = Query(default=None),
    db: Session = Depends(get_db),
    _principal: AuthenticatedPrincipal = Depends(require_permissions(SCOPE_READ_STATS)),
    data_access: DataAccessContext = Depends(get_data_access_context),
):
    selected_feed_ids = _parse_feed_ids(feed_ids)
    window = _build_stats_window(days)
    timeline_at = func.coalesce(Item.published_at, Item.first_seen_at)
    feed_access_filter = handling_label_access_predicate(
        Feed.handling_label_id, data_access
    )

    day_axis = [
        (window.start_date + timedelta(days=offset)).isoformat()
        for offset in range(days)
    ]
    bucket_unit = "hour" if days <= 7 else "day"
    bucket_labels = (
        [f"{hour:02d}:00" for hour in range(24)] if bucket_unit == "hour" else ["Daily"]
    )
    bucket_size = len(bucket_labels)
    counts_by_day = {day_key: [0] * bucket_size for day_key in day_axis}

    if bucket_unit == "hour":
        heatmap_query = (
            select(
                func.date(timeline_at).label("day_key"),
                cast(func.extract("hour", timeline_at), Integer).label("hour_key"),
                func.count(Item.id).label("count"),
            )
            .join(Feed, Feed.id == Item.feed_id)
            .where(timeline_at.between(window.start_at, window.generated_at), feed_access_filter)
            .group_by(
                func.date(timeline_at), cast(func.extract("hour", timeline_at), Integer)
            )
        )
        if selected_feed_ids:
            heatmap_query = heatmap_query.where(Item.feed_id.in_(selected_feed_ids))

        for day_key, hour_key, count in db.execute(heatmap_query):
            if day_key is None or hour_key is None:
                continue
            day_key_str = str(day_key)
            hour_index = int(hour_key)
            if day_key_str in counts_by_day and 0 <= hour_index < 24:
                counts_by_day[day_key_str][hour_index] = int(count or 0)
    else:
        heatmap_query = (
            select(
                func.date(timeline_at).label("day_key"),
                func.count(Item.id).label("count"),
            )
            .join(Feed, Feed.id == Item.feed_id)
            .where(timeline_at.between(window.start_at, window.generated_at), feed_access_filter)
            .group_by(func.date(timeline_at))
        )
        if selected_feed_ids:
            heatmap_query = heatmap_query.where(Item.feed_id.in_(selected_feed_ids))

        for day_key, count in db.execute(heatmap_query):
            if day_key is None:
                continue
            day_key_str = str(day_key)
            if day_key_str in counts_by_day:
                counts_by_day[day_key_str][0] = int(count or 0)

    rows = [
        ActivityHeatmapDayRow(day=day_key, counts=counts_by_day[day_key])
        for day_key in day_axis
    ]
    max_count = max((count for row in rows for count in row.counts), default=0)

    return ActivityHeatmapResponse(
        generated_at=window.generated_at,
        window_days=days,
        window_start_at=window.start_at,
        window_end_at=window.generated_at,
        bucket_unit=bucket_unit,
        bucket_labels=bucket_labels,
        rows=rows,
        max_count=max_count,
    )


@router.get("/signal-radar", response_model=SignalRadarResponse)
def get_signal_radar(
    days: int = Query(default=30, ge=7, le=365),
    feed_ids: str | None = Query(default=None),
    db: Session = Depends(get_db),
    _principal: AuthenticatedPrincipal = Depends(require_permissions(SCOPE_READ_STATS)),
    data_access: DataAccessContext = Depends(get_data_access_context),
):
    selected_feed_ids = _parse_feed_ids(feed_ids)
    window = _build_stats_window(days)
    feed_access_filter = handling_label_access_predicate(
        Feed.handling_label_id, data_access
    )

    query = (
        select(
            ItemClassification.primary_category, func.count(ItemClassification.item_id)
        )
        .join(Item, Item.id == ItemClassification.item_id)
        .join(Feed, Feed.id == Item.feed_id)
        .where(
            func.coalesce(Item.published_at, Item.first_seen_at).between(window.start_at, window.generated_at),
            feed_access_filter,
        )
    )
    if selected_feed_ids:
        query = query.where(Item.feed_id.in_(selected_feed_ids))

    rows = db.execute(query.group_by(ItemClassification.primary_category)).all()
    raw_counts = {category: int(count or 0) for category, count in rows}

    categories = [
        category for category in CLASSIFICATION_CATEGORIES if category != "multi"
    ] + ["multi"]
    counts_by_category = {
        category: raw_counts.get(category, 0) for category in categories
    }
    total = sum(counts_by_category.values())
    max_count = max(counts_by_category.values(), default=0)

    axes = [
        SignalRadarAxisPoint(
            category=category,
            count=count,
            pct=round((count / total) * 100.0, 2) if total else 0.0,
        )
        for category, count in counts_by_category.items()
    ]

    return SignalRadarResponse(
        generated_at=window.generated_at,
        window_days=days,
        window_start_at=window.start_at,
        window_end_at=window.generated_at,
        total=total,
        max_count=max_count,
        axes=axes,
    )


def _ensure_aware(value: datetime) -> datetime:
    if value.tzinfo is None:
        return value.replace(tzinfo=timezone.utc)
    return value


def _load_top_domains(
    db: Session,
    *,
    window_start: datetime,
    window_end: datetime,
    timeline_at,
    item_filters: list,
    data_access: DataAccessContext,
    limit: int,
) -> list[DomainPoint]:
    if limit <= 0:
        return []

    feed_access_filter = handling_label_access_predicate(
        Feed.handling_label_id, data_access
    )
    query = (
        select(Item.url_domain.label("domain"), func.count(Item.id).label("count"))
        .join(Feed, Feed.id == Item.feed_id)
        .where(
            timeline_at.between(window_start, window_end),
            Item.status == "content_fetched",
            Item.url_domain.is_not(None),
            Item.url_domain != "",
            feed_access_filter,
            *item_filters,
        )
        .group_by(Item.url_domain)
        .order_by(func.count(Item.id).desc())
        .limit(limit)
    )
    return [
        DomainPoint(domain=domain, count=int(count or 0))
        for domain, count in db.execute(query)
        if domain
    ]
