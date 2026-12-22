"""Preserve original item identities while isolating each publisher's observations."""
from alembic import op
import sqlalchemy as sa


revision = "0129_feed_identity"
down_revision = "0128_item_navigation"
branch_labels = depends_on = None


def upgrade():
    op.create_unique_constraint("uq_items_feed_dedupe_digest", "items", ["feed_id", "dedupe_digest"])
    op.drop_constraint("uq_items_dedupe_digest", "items", type_="unique")


def downgrade():
    # Build first so a conflict can never leave an unprotected table. Never
    # merge records across handling labels or silently discard user history.
    if op.get_bind().scalar(sa.text("""
        SELECT EXISTS (SELECT 1 FROM items GROUP BY dedupe_digest HAVING count(*) > 1)
    """)):
        raise RuntimeError("Cannot downgrade with independent cross-feed observations")
    op.create_unique_constraint("uq_items_dedupe_digest", "items", ["dedupe_digest"])
    op.drop_constraint("uq_items_feed_dedupe_digest", "items", type_="unique")
