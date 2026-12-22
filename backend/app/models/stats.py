"""Transactional count cache. Current label authorization comes from Feed."""
import uuid
from datetime import date

from sqlalchemy import BigInteger, CheckConstraint, Date, ForeignKey, String, Uuid, text
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base


class StatsItemBucket(Base):
    __tablename__ = "stats_item_buckets"
    __table_args__ = (
        CheckConstraint("item_count <> 0", name="ck_stats_item_bucket_nonzero"),
    )

    feed_id: Mapped[uuid.UUID] = mapped_column(
        Uuid, ForeignKey("feeds.id", ondelete="CASCADE"), primary_key=True
    )
    day: Mapped[date] = mapped_column(Date, primary_key=True)
    status: Mapped[str] = mapped_column(String(32), primary_key=True)
    # Contending writers may each own a signed fragment. Only a grouped sum
    # (with zero totals removed) represents the current inventory.
    fragment: Mapped[uuid.UUID] = mapped_column(
        Uuid, primary_key=True, server_default=text("gen_random_uuid()")
    )
    item_count: Mapped[int] = mapped_column(BigInteger, nullable=False)
