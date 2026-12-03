"""Index active research deadlines without rewriting retained history."""

from alembic import op
import sqlalchemy as sa

revision = "0127_research_deadlines"
down_revision = "0126_ai_research"
branch_labels = depends_on = None


def upgrade():
    op.create_index(
        "ix_research_runs_active_deadline",
        "research_runs",
        ["deadline_at", "id"],
        postgresql_where=sa.text("status IN ('queued','running')"),
    )


def downgrade():
    op.drop_index("ix_research_runs_active_deadline", table_name="research_runs")
