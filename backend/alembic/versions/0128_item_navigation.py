"""Index publication keyset ordering without changing retained article data.

Run with the deployment's normal stopped-writer migration procedure. This
transactional index build takes a write-blocking lock and needs disk/I/O headroom
proportional to the retained item table; it is not an online concurrent build.
"""

from alembic import op
import sqlalchemy as sa

revision = "0128_item_navigation"
down_revision = "0127_research_deadlines"
branch_labels = depends_on = None


def upgrade():
    op.create_index(
        "ix_items_published_navigation", "items",
        [sa.text("published_at DESC NULLS LAST"), sa.text("first_seen_at DESC"), sa.text("id DESC")],
    )


def downgrade():
    op.drop_index("ix_items_published_navigation", table_name="items")
