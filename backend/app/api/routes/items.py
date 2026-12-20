import hashlib
import json
import logging
import uuid
from datetime import datetime

from fastapi import APIRouter, Depends, HTTPException, Query, Request, status
from fastapi.responses import HTMLResponse
from sqlalchemy import and_, func, select
from sqlalchemy.orm import Session

from app.api.deps import (
    AuthenticatedPrincipal,
    get_data_access_context,
    get_authorization_context,
    get_auth_credential_kind,
    get_current_auth_session_id,
    require_permissions,
)
from app.core.config import get_settings
from app.core.logging_config import verbose_logging_enabled
from app.core.token_scopes import SCOPE_READ_ITEMS, SCOPE_WRITE_ITEMS
from app.db.session import get_db
from app.models.article import Article
from app.models.feed import Feed
from app.models.item import Item
from app.models.item_ai_enrichment import ItemAIEnrichment
from app.models.item_classification import ItemClassification
from app.models.item_state import ItemState
from app.models.tag import ItemTag, Tag
from app.models.user import User
from app.schemas.item_library import ItemLibraryPage
from app.services.item_library import ItemLibraryCursorError, list_item_library
from app.core.api_errors import ApiHTTPException
from app.schemas.item import (
    ItemDetailResponse,
    ItemGraphResponse,
    ItemClassificationResponse,
    ItemAIInsightResponse,
    ItemListResponse,
    ItemStateResponse,
    ItemTagSuggestionListResponse,
    ItemTagsUpdateRequest,
    NoteUpdateRequest,
    ReadUpdateRequest,
    StarUpdateRequest,
)
from app.services.audit import record_audit
from app.services.ai_extraction import item_extraction_response
from app.services.ai_extraction_sections import extraction_progress_response
from app.services.article_preview import (
    article_preview_response_headers,
    ArticlePreviewFetchError,
    fetch_article_preview_document,
)
from app.services.data_access_policy import (
    DataAccessContext,
    handling_label_access_predicate,
)
from app.services.item_state import get_or_create_item_state
from app.services.item_views import (
    build_item_graph,
    load_item_tag_suggestions,
    load_tags_for_items,
)
from app.services.tag_feedback import record_feedback_events
from app.tasks.feed_tasks import fetch_article

from app.services.item_read_queries import (
    ItemReadFilters, build_item_read_query, item_list_entries, item_order_by,
)

router = APIRouter(prefix="/items", tags=["items"])
logger = logging.getLogger(__name__)


@router.get("", response_model=ItemListResponse)
def list_items(
    q: str | None = None,
    feed_id: uuid.UUID | None = None,
    feed_ids: str | None = Query(default=None),
    tag: str | None = None,
    tags: str | None = Query(default=None),
    tags_mode: str = Query(default="any", pattern="^(any|all)$"),
    ai_relevance: str = Query(default="all", pattern="^(all|low|medium|high)$"),
    is_starred: bool | None = None,
    is_read: bool | None = None,
    since: datetime | None = None,
    until: datetime | None = None,
    has_article: bool | None = None,
    date_basis: str = Query(
        default="first_seen_at",
        pattern="^(first_seen_at|published_at_or_first_seen_at)$",
    ),
    page: int = Query(default=1, ge=1),
    page_size: int = Query(default=25, ge=1, le=100),
    sort: str = Query(
        default="published_at_desc",
        pattern="^(published_at_desc|published_at_asc|first_seen_desc|first_seen_asc)$",
    ),
    db: Session = Depends(get_db),
    principal: AuthenticatedPrincipal = Depends(require_permissions(SCOPE_READ_ITEMS)),
    data_access: DataAccessContext = Depends(get_data_access_context),
):
    search = ItemReadFilters(
        q=q,
        feed_id=feed_id,
        feed_ids=feed_ids,
        tag=tag,
        tags=tags,
        tags_mode=tags_mode,
        ai_relevance=ai_relevance,
        is_starred=is_starred,
        is_read=is_read,
        since=since,
        until=until,
        has_article=has_article,
        date_basis=date_basis,
        sort=sort,
    )
    query = build_item_read_query(principal, data_access, search)
    total = db.scalar(select(func.count()).select_from(query.subquery())) or 0
    rows = db.execute(query.order_by(*item_order_by(sort)).offset((page - 1) * page_size).limit(page_size)).all()
    return ItemListResponse(items=item_list_entries(db, rows, principal), total=total, page=page, page_size=page_size)


@router.get("/library", response_model=ItemLibraryPage)
def list_item_library_page(
    request: Request,
    q: str | None = Query(default=None, max_length=2000),
    feed_id: uuid.UUID | None = None,
    feed_ids: str | None = Query(default=None, max_length=20_000),
    tag: str | None = Query(default=None, max_length=256),
    tags: str | None = Query(default=None, max_length=8192),
    tags_mode: str = Query(default="any", pattern="^(any|all)$"),
    ai_relevance: str = Query(default="all", pattern="^(all|low|medium|high)$"),
    is_starred: bool | None = None,
    is_read: bool | None = None,
    since: datetime | None = None,
    until: datetime | None = None,
    has_article: bool | None = None,
    date_basis: str = Query(
        default="first_seen_at",
        pattern="^(first_seen_at|published_at_or_first_seen_at)$",
    ),
    cursor: str | None = Query(default=None, max_length=2048),
    page_size: int = Query(default=25, ge=1, le=100),
    sort: str = Query(
        default="published_at_desc",
        pattern="^(published_at_desc|published_at_asc|first_seen_desc|first_seen_asc)$",
    ),
    db: Session = Depends(get_db),
    principal: AuthenticatedPrincipal = Depends(require_permissions(SCOPE_READ_ITEMS)),
    data_access: DataAccessContext = Depends(get_data_access_context),
):
    search = ItemReadFilters(
        q=q,
        feed_id=feed_id,
        feed_ids=feed_ids,
        tag=tag,
        tags=tags,
        tags_mode=tags_mode,
        ai_relevance=ai_relevance,
        is_starred=is_starred,
        is_read=is_read,
        since=since,
        until=until,
        has_article=has_article,
        date_basis=date_basis,
        sort=sort,
    )
    authorization = get_authorization_context(request)
    authority = json.dumps({
        "credential_kind": get_auth_credential_kind(request),
        "credential_id": str(getattr(request.state, "service_account_credential_id", None)
                             or getattr(request.state, "api_token_id", None)
                             or get_current_auth_session_id(request)),
        "iam_revision": authorization.policy_revision if authorization else None,
        "credential_grants": sorted(authorization.credential_grants or ()) if authorization else [],
    }, sort_keys=True)
    secret = hashlib.sha256(("threatlens-item-library-v1:" + get_settings().jwt_secret).encode()).digest()
    try:
        return list_item_library(db, search=search, principal=principal, data_access=data_access,
                                 authority=authority, cursor_secret=secret, cursor=cursor, page_size=page_size)
    except ItemLibraryCursorError as exc:
        raise ApiHTTPException(status_code=422, detail=str(exc), error_code="invalid_item_cursor") from exc


@router.get("/{item_id}", response_model=ItemDetailResponse)
def get_item(
    item_id: uuid.UUID,
    db: Session = Depends(get_db),
    principal: AuthenticatedPrincipal = Depends(require_permissions(SCOPE_READ_ITEMS)),
    data_access: DataAccessContext = Depends(get_data_access_context),
):
    row = db.execute(
        select(Item, Feed)
        .join(Feed, Feed.id == Item.feed_id)
        .where(
            Item.id == item_id,
            handling_label_access_predicate(
                Feed.handling_label_id,
                data_access,
            ),
        )
    ).first()
    if row is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND, detail="Item not found"
        )

    item = row.Item
    feed = row.Feed

    article = db.scalar(select(Article).where(Article.item_id == item_id))
    classification = db.scalar(
        select(ItemClassification).where(ItemClassification.item_id == item_id)
    )
    enrichment = db.scalar(
        select(ItemAIEnrichment).where(ItemAIEnrichment.item_id == item_id)
    )
    structured_extraction, structured_extraction_stale = item_extraction_response(
        enrichment, item=item, article=article,
    )
    state = (
        db.scalar(
            select(ItemState).where(
                and_(
                    ItemState.user_id == principal.id,
                    ItemState.item_id == item_id,
                )
            )
        )
        if isinstance(principal, User)
        else None
    )
    if state is None:
        state_view = ItemStateResponse(
            is_read=False,
            is_starred=False,
            personal_state_available=isinstance(principal, User),
            note=None,
            updated_at=None,
        )
    else:
        state_view = ItemStateResponse(
            is_read=state.is_read,
            is_starred=state.is_starred,
            note=state.note,
            updated_at=state.updated_at,
        )

    tags_by_item, tag_details_by_item = load_tags_for_items(db, item_ids=[item_id])
    existing_tag_names = tags_by_item.get(item_id, [])
    tag_suggestions = load_item_tag_suggestions(
        db,
        item=item,
        classification=classification,
        article=article,
        feed=feed,
        existing_tag_names=existing_tag_names,
        data_access=data_access,
    )

    return ItemDetailResponse(
        id=item.id,
        feed_id=item.feed_id,
        feed_name=feed.name,
        source_guid=item.source_guid,
        url=item.url,
        canonical_url=item.canonical_url,
        title=item.title,
        summary=item.summary,
        published_at=item.published_at,
        first_seen_at=item.first_seen_at,
        status=item.status,
        classification=ItemClassificationResponse(
            primary_category=classification.primary_category,
            secondary_categories=classification.secondary_categories or [],
            confidence=classification.confidence,
            scores=classification.scores_json or {},
            rules_version=classification.rules_version,
            classified_at=classification.classified_at,
        )
        if classification
        else None,
        last_error=item.last_error,
        tags=existing_tag_names,
        tag_details=tag_details_by_item.get(item_id, []),
        tag_suggestions=tag_suggestions,
        ai_insight=ItemAIInsightResponse(
            status=enrichment.status,
            summary_text=enrichment.summary_text,
            relevance_score=float(enrichment.relevance_score)
            if enrichment.relevance_score is not None
            else None,
            relevance_label=enrichment.relevance_label,
            relevance_reasons=list(enrichment.relevance_reasons_json or []),
            model=enrichment.model,
            generated_at=enrichment.generated_at,
            error=enrichment.error,
            structured_extraction=structured_extraction,
            structured_extraction_stale=structured_extraction_stale,
            extraction_progress=extraction_progress_response(enrichment.extraction_progress_json),
        )
        if enrichment
        else None,
        article=article,
        state=state_view,
    )


@router.get("/{item_id}/graph", response_model=ItemGraphResponse)
def get_item_graph(
    item_id: uuid.UUID,
    focus_node_id: str | None = Query(default=None),
    related_item_limit: int = Query(default=16, ge=1, le=60),
    ioc_limit: int = Query(default=18, ge=1, le=60),
    since_days: int = Query(default=30, ge=1, le=180),
    db: Session = Depends(get_db),
    _principal: AuthenticatedPrincipal = Depends(require_permissions(SCOPE_READ_ITEMS)),
    data_access: DataAccessContext = Depends(get_data_access_context),
):
    return build_item_graph(
        db,
        item_id=item_id,
        focus_node_id=focus_node_id,
        related_item_limit=related_item_limit,
        ioc_limit=ioc_limit,
        since_days=since_days,
        data_access=data_access,
    )


@router.get(
    "/{item_id}/article-preview",
    response_class=HTMLResponse,
    responses={200: {"content": {"text/html": {}}}},
)
def get_item_article_preview(
    item_id: uuid.UUID,
    external_resources: bool = Query(
        default=False,
        description="Allow this preview to load publisher and third-party resources in the browser.",
    ),
    db: Session = Depends(get_db),
    _principal: AuthenticatedPrincipal = Depends(require_permissions(SCOPE_READ_ITEMS)),
    data_access: DataAccessContext = Depends(get_data_access_context),
):
    item = db.scalar(
        select(Item)
        .join(Feed, Feed.id == Item.feed_id)
        .where(
            Item.id == item_id,
            handling_label_access_predicate(
                Feed.handling_label_id,
                data_access,
            ),
        )
    )
    if item is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND, detail="Item not found"
        )

    article = db.scalar(select(Article).where(Article.item_id == item_id))
    try:
        preview = fetch_article_preview_document(item, article, settings=get_settings())
    except ArticlePreviewFetchError as exc:
        raise HTTPException(status_code=exc.status_code, detail=exc.detail) from exc

    return HTMLResponse(
        content=preview.html,
        headers=article_preview_response_headers(external_resources=external_resources),
    )


@router.post("/{item_id}/read", status_code=status.HTTP_200_OK)
def set_item_read(
    item_id: uuid.UUID,
    payload: ReadUpdateRequest,
    db: Session = Depends(get_db),
    user: User = Depends(require_permissions(SCOPE_WRITE_ITEMS)),
    data_access: DataAccessContext = Depends(get_data_access_context),
):
    item = _accessible_item_id(db, item_id=item_id, data_access=data_access)
    if item is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND, detail="Item not found"
        )

    state = get_or_create_item_state(db, user_id=user.id, item_id=item_id)
    previous_is_read = state.is_read
    state.is_read = payload.is_read
    db.add(state)
    if previous_is_read != payload.is_read:
        existing_tag_names, _ = load_tags_for_items(db, item_ids=[item_id])
        record_feedback_events(
            db,
            user_id=user.id,
            item_id=item_id,
            signal_type="read" if payload.is_read else "unread",
            tag_names=existing_tag_names.get(item_id, []),
        )
    record_audit(
        db,
        actor_user_id=user.id,
        action="items.set_read",
        resource_type="item",
        resource_id=str(item_id),
        metadata={"is_read": payload.is_read},
    )
    db.commit()
    return {"status": "ok"}


@router.post("/{item_id}/star", status_code=status.HTTP_200_OK)
def set_item_star(
    item_id: uuid.UUID,
    payload: StarUpdateRequest,
    db: Session = Depends(get_db),
    user: User = Depends(require_permissions(SCOPE_WRITE_ITEMS)),
    data_access: DataAccessContext = Depends(get_data_access_context),
):
    item = _accessible_item_id(db, item_id=item_id, data_access=data_access)
    if item is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND, detail="Item not found"
        )

    state = get_or_create_item_state(db, user_id=user.id, item_id=item_id)
    previous_is_starred = state.is_starred
    state.is_starred = payload.is_starred
    db.add(state)
    if previous_is_starred != payload.is_starred:
        existing_tag_names, _ = load_tags_for_items(db, item_ids=[item_id])
        record_feedback_events(
            db,
            user_id=user.id,
            item_id=item_id,
            signal_type="star" if payload.is_starred else "unstar",
            tag_names=existing_tag_names.get(item_id, []),
        )
    record_audit(
        db,
        actor_user_id=user.id,
        action="items.set_star",
        resource_type="item",
        resource_id=str(item_id),
        metadata={"is_starred": payload.is_starred},
    )
    db.commit()
    return {"status": "ok"}


@router.post("/{item_id}/note", status_code=status.HTTP_200_OK)
def set_item_note(
    item_id: uuid.UUID,
    payload: NoteUpdateRequest,
    db: Session = Depends(get_db),
    user: User = Depends(require_permissions(SCOPE_WRITE_ITEMS)),
    data_access: DataAccessContext = Depends(get_data_access_context),
):
    item = _accessible_item_id(db, item_id=item_id, data_access=data_access)
    if item is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND, detail="Item not found"
        )

    state = get_or_create_item_state(db, user_id=user.id, item_id=item_id)
    state.note = payload.note
    db.add(state)
    record_audit(
        db,
        actor_user_id=user.id,
        action="items.set_note",
        resource_type="item",
        resource_id=str(item_id),
    )
    db.commit()
    return {"status": "ok"}


@router.post("/{item_id}/retry-article-fetch", status_code=status.HTTP_202_ACCEPTED)
def retry_item_article_fetch(
    item_id: uuid.UUID,
    db: Session = Depends(get_db),
    user: User = Depends(require_permissions(SCOPE_WRITE_ITEMS)),
    data_access: DataAccessContext = Depends(get_data_access_context),
):
    item = _accessible_item_id(db, item_id=item_id, data_access=data_access)
    if item is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND, detail="Item not found"
        )

    try:
        task = fetch_article.delay(str(item_id), force=True)
    except Exception as exc:
        logger.warning(
            "article_fetch_retry_enqueue_failed item_id=%s error_type=%s",
            item_id,
            type(exc).__name__,
            exc_info=verbose_logging_enabled(get_settings()),
        )
        record_audit(
            db,
            actor_user_id=user.id,
            action="items.retry_article_fetch",
            resource_type="item",
            resource_id=str(item_id),
            success=False,
            metadata={"error": "task_queue_unavailable"},
        )
        db.commit()
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Task queue is temporarily unavailable. Try again later.",
        ) from exc

    record_audit(
        db,
        actor_user_id=user.id,
        action="items.retry_article_fetch",
        resource_type="item",
        resource_id=str(item_id),
        metadata={"task_id": getattr(task, "id", None)},
    )
    db.commit()
    return {"status": "queued"}


@router.post("/{item_id}/tags", status_code=status.HTTP_200_OK)
def set_item_tags(
    item_id: uuid.UUID,
    payload: ItemTagsUpdateRequest,
    db: Session = Depends(get_db),
    user: User = Depends(require_permissions(SCOPE_WRITE_ITEMS)),
    data_access: DataAccessContext = Depends(get_data_access_context),
):
    item = _accessible_item_id(db, item_id=item_id, data_access=data_access)
    if item is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND, detail="Item not found"
        )

    existing_tag_rows = db.execute(
        select(Tag.name)
        .join(ItemTag, ItemTag.tag_id == Tag.id)
        .where(ItemTag.item_id == item_id)
    ).all()
    existing_tag_names = {tag_name for (tag_name,) in existing_tag_rows}

    requested_tag_ids = list(payload.tag_ids)
    applied: list[str] = []
    requested_tag_names: list[str] = []
    if requested_tag_ids:
        valid_tag_rows = db.scalars(
            select(Tag).where(Tag.id.in_(requested_tag_ids))
        ).all()
        valid_tag_by_id = {tag.id: tag for tag in valid_tag_rows}
        valid_tag_set = set(valid_tag_by_id.keys())
        missing_tag_ids = [
            str(tag_id) for tag_id in requested_tag_ids if tag_id not in valid_tag_set
        ]
        if missing_tag_ids:
            raise HTTPException(
                status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
                detail=f"Unknown tag IDs: {', '.join(missing_tag_ids)}",
            )
        requested_tag_names = [
            valid_tag_by_id[tag_id].name for tag_id in requested_tag_ids
        ]

    db.query(ItemTag).filter(ItemTag.item_id == item_id).delete(
        synchronize_session=False
    )

    for tag_id in requested_tag_ids:
        db.add(
            ItemTag(
                item_id=item_id,
                tag_id=tag_id,
                source="manual",
                confidence=1.0,
                rules_version="manual:v1",
            )
        )
        applied.append(str(tag_id))

    requested_tag_name_set = set(requested_tag_names)
    added_tag_names = sorted(requested_tag_name_set - existing_tag_names)
    removed_tag_names = sorted(existing_tag_names - requested_tag_name_set)
    if added_tag_names:
        record_feedback_events(
            db,
            user_id=user.id,
            item_id=item_id,
            signal_type="manual_add",
            tag_names=added_tag_names,
        )
    if removed_tag_names:
        record_feedback_events(
            db,
            user_id=user.id,
            item_id=item_id,
            signal_type="manual_remove",
            tag_names=removed_tag_names,
        )

    record_audit(
        db,
        actor_user_id=user.id,
        action="items.set_tags",
        resource_type="item",
        resource_id=str(item_id),
        metadata={"tag_ids": applied},
    )
    db.commit()
    return {"status": "ok"}


@router.get("/{item_id}/tag-suggestions", response_model=ItemTagSuggestionListResponse)
def get_item_tag_suggestions(
    item_id: uuid.UUID,
    db: Session = Depends(get_db),
    _principal: AuthenticatedPrincipal = Depends(require_permissions(SCOPE_READ_ITEMS)),
    data_access: DataAccessContext = Depends(get_data_access_context),
):
    row = db.execute(
        select(Item, Feed)
        .join(Feed, Feed.id == Item.feed_id)
        .where(
            Item.id == item_id,
            handling_label_access_predicate(
                Feed.handling_label_id,
                data_access,
            ),
        )
    ).first()
    if row is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND, detail="Item not found"
        )
    item = row.Item

    article = db.scalar(select(Article).where(Article.item_id == item_id))
    classification = db.scalar(
        select(ItemClassification).where(ItemClassification.item_id == item_id)
    )
    feed = row.Feed
    tags_by_item, _ = load_tags_for_items(db, item_ids=[item_id])

    suggestions = load_item_tag_suggestions(
        db,
        item=item,
        classification=classification,
        article=article,
        feed=feed,
        existing_tag_names=tags_by_item.get(item_id, []),
        data_access=data_access,
    )
    return ItemTagSuggestionListResponse(item_id=item_id, suggestions=suggestions)


def _accessible_item_id(
    db: Session,
    *,
    item_id: uuid.UUID,
    data_access: DataAccessContext,
) -> uuid.UUID | None:
    return db.scalar(
        select(Item.id)
        .join(Feed, Feed.id == Item.feed_id)
        .where(
            Item.id == item_id,
            handling_label_access_predicate(
                Feed.handling_label_id,
                data_access,
            ),
        )
    )
