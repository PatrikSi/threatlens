"""Add optional discoverable passkeys and per-identity base role overrides."""

from alembic import op
import sqlalchemy as sa

revision = "0130_passkeys"
down_revision = "0129_feed_identity"
branch_labels = depends_on = None


def upgrade():
    op.add_column(
        "external_identities",
        sa.Column("manual_base_role", sa.Boolean(), server_default=sa.false(), nullable=False),
    )
    op.create_table(
        "user_passkeys",
        sa.Column("id", sa.Uuid(), primary_key=True),
        sa.Column("user_id", sa.Uuid(), sa.ForeignKey("users.id", ondelete="CASCADE"), nullable=False),
        sa.Column("credential_id", sa.LargeBinary(), nullable=False, unique=True),
        sa.Column("public_key", sa.LargeBinary(), nullable=False),
        sa.Column("label", sa.String(80), nullable=False),
        sa.Column("rp_id", sa.String(253), nullable=False),
        sa.Column("sign_count", sa.BigInteger(), nullable=False),
        sa.Column("backup_eligible", sa.Boolean(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.Column("last_used_at", sa.DateTime(timezone=True)),
        sa.CheckConstraint("sign_count >= 0", name="ck_user_passkeys_counter"),
        sa.CheckConstraint("octet_length(credential_id) BETWEEN 1 AND 1023", name="ck_user_passkeys_id"),
    )
    op.create_index("ix_user_passkeys_user_id", "user_passkeys", ["user_id"])


def downgrade():
    # A downgrade must never remove a sign-in method or restore provider control silently.
    if op.get_bind().scalar(sa.text(
        "SELECT EXISTS(SELECT 1 FROM user_passkeys) OR "
        "EXISTS(SELECT 1 FROM external_identities WHERE manual_base_role)"
    )):
        raise RuntimeError("Revoke passkeys and release all manual OIDC base roles before downgrading.")
    op.drop_table("user_passkeys")
    op.drop_column("external_identities", "manual_base_role")
