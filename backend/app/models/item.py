import uuid
from datetime import datetime

from sqlalchemy import BigInteger, Boolean, CheckConstraint, Computed, DateTime, ForeignKey, Index, Integer, String, Text, UniqueConstraint, Uuid, func, text
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base


class Item(Base):
    __tablename__ = "items"

    __table_args__ = (
        UniqueConstraint("feed_id", "dedupe_digest", name="uq_items_feed_dedupe_digest"),
        Index("ix_items_feed_id", "feed_id"),
        Index("ix_items_source_guid", "source_guid", postgresql_using="hash"),
        Index("ix_items_canonical_url", "canonical_url", postgresql_using="hash"),
        Index("ix_items_url_domain", "url_domain"),
        Index("ix_items_published_at", "published_at"),
        Index("ix_items_first_seen_at", "first_seen_at"),
        Index("ix_items_status_first_seen_at", "status", "first_seen_at"),
        Index("ix_items_feed_first_seen_at", "feed_id", "first_seen_at"),
        Index("ix_items_feed_published_at", "feed_id", "published_at"),
        Index("ix_items_content_hash", "content_hash"),
        Index("ix_items_ioc_extraction_state", "ioc_extraction_state"),
        CheckConstraint(
            "classification_required_version >= 1 AND classification_completed_version >= 0 "
            "AND classification_completed_version <= classification_required_version",
            name="ck_items_classification_versions",
        ),
        Index(
            "ix_items_pending_classification", "first_seen_at", "id",
            postgresql_where=text("classification_completed_version < classification_required_version"),
        ),
        CheckConstraint("tagging_attempts >= 0 AND tagging_attempts <= 5", name="ck_items_tagging_attempts"),
        Index("ix_items_pending_tagging", "tagging_retry_at", "id", postgresql_where=text("tagging_pending")),
        Index(
            "ix_items_feed_guid_unique_not_null",
            "feed_id",
            "source_guid_digest",
            unique=True,
            postgresql_where=text("source_guid_digest IS NOT NULL"),
        ),
    )

    id: Mapped[uuid.UUID] = mapped_column(Uuid(as_uuid=True), primary_key=True, default=uuid.uuid4)
    feed_id: Mapped[uuid.UUID] = mapped_column(Uuid(as_uuid=True), ForeignKey("feeds.id", ondelete="CASCADE"), nullable=False)
    source_guid: Mapped[str | None] = mapped_column(Text, nullable=True)
    source_guid_digest: Mapped[str | None] = mapped_column(
        String(64), Computed("threatlens_item_identity_digest(source_guid)", persisted=True),
    )
    url: Mapped[str] = mapped_column(Text, nullable=False)
    canonical_url: Mapped[str | None] = mapped_column(Text, nullable=True)
    url_domain: Mapped[str | None] = mapped_column(String(253), nullable=True)
    title: Mapped[str] = mapped_column(Text, nullable=False)
    summary: Mapped[str | None] = mapped_column(Text, nullable=True)
    published_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    first_seen_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, server_default=func.now())
    dedupe_key: Mapped[str] = mapped_column(Text, nullable=False)
    dedupe_digest: Mapped[str] = mapped_column(
        String(64), Computed("threatlens_item_identity_digest(dedupe_key)", persisted=True), nullable=False,
    )
    content_hash: Mapped[str] = mapped_column(String(64), nullable=False)
    status: Mapped[str] = mapped_column(String(32), nullable=False, default="new", server_default="new")
    ioc_extraction_state: Mapped[str | None] = mapped_column(String(32), nullable=True)
    classification_required_version: Mapped[int] = mapped_column(
        BigInteger, nullable=False, default=1, server_default="1",
    )
    classification_required_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, server_default=func.now())
    classification_completed_version: Mapped[int] = mapped_column(
        BigInteger, nullable=False, default=0, server_default="0",
    )
    tagging_pending: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False, server_default="false")
    tagging_pending_since_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    tagging_retry_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    tagging_attempts: Mapped[int] = mapped_column(Integer, nullable=False, default=0, server_default="0")
    tagging_error_code: Mapped[str | None] = mapped_column(String(32), nullable=True)
    last_error: Mapped[str | None] = mapped_column(Text, nullable=True)
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now(), onupdate=func.now()
    )


Index(
    "ix_items_title_trgm",
    func.lower(Item.title).label("title_lower"),
    postgresql_using="gin",
    postgresql_ops={"title_lower": "gin_trgm_ops"},
)
Index(
    "ix_items_summary_trgm",
    func.lower(func.coalesce(Item.summary, "")).label("summary_lower"),
    postgresql_using="gin",
    postgresql_ops={"summary_lower": "gin_trgm_ops"},
)
Index(
    "ix_items_url_trgm",
    func.lower(Item.url).label("url_lower"),
    postgresql_using="gin",
    postgresql_ops={"url_lower": "gin_trgm_ops"},
)
Index(
    "ix_items_canonical_url_trgm",
    func.lower(func.coalesce(Item.canonical_url, "")).label("canonical_url_lower"),
    postgresql_using="gin",
    postgresql_ops={"canonical_url_lower": "gin_trgm_ops"},
)
Index(
    "ix_items_lifecycle_age",
    func.coalesce(Item.published_at, Item.first_seen_at),
    Item.id,
)
Index(
    "ix_items_published_navigation",
    Item.published_at.desc().nulls_last(),
    Item.first_seen_at.desc(),
    Item.id.desc(),
)
