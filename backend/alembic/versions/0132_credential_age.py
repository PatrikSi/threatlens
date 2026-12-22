"""Record actual stored credential changes independently of ordinary profile edits."""
from alembic import op
import sqlalchemy as sa


revision = "0132_credential_age"
down_revision = "0131_audit_integrity"
branch_labels = depends_on = None

_SECRETS = {
    "publication_consumers": ("token_hash",),
    "webhook_credential_profiles": ("auth_secret_encrypted", "signing_secret_encrypted"),
    "research_connectors": ("credential_encrypted",),
    "integration_instances": ("secret_json",),
    "oidc_providers": ("client_secret_encrypted",),
    "ai_provider_configurations": ("api_key_encrypted",),
}


def upgrade():
    for table, fields in _SECRETS.items():
        # Leave existing credentials unknown until there is actual evidence.
        op.add_column(table, sa.Column("credential_changed_at", sa.DateTime(timezone=True)))
        changed = " OR ".join(f"to_jsonb(NEW.{key}) IS DISTINCT FROM to_jsonb(OLD.{key})" for key in fields)
        op.execute(f"""
            CREATE FUNCTION track_{table}_credential() RETURNS trigger
            LANGUAGE plpgsql SET search_path = pg_catalog, pg_temp AS $$
            BEGIN
                IF TG_OP = 'INSERT' OR {changed} THEN
                    NEW.credential_changed_at = clock_timestamp();
                ELSE
                    NEW.credential_changed_at = OLD.credential_changed_at;
                END IF;
                RETURN NEW;
            END $$;
        """)
        op.execute(f"""
            CREATE TRIGGER track_credential BEFORE INSERT OR UPDATE OF {', '.join(fields)}, credential_changed_at
            ON {table} FOR EACH ROW EXECUTE FUNCTION track_{table}_credential()
        """)
    op.create_index("ix_ai_waiting_age", "ai_task_runs", ["created_at"],
                    postgresql_where=sa.text("status = 'queued' AND finished_at IS NULL"))


def downgrade():
    op.drop_index("ix_ai_waiting_age", table_name="ai_task_runs")
    for table in _SECRETS:
        op.execute(f"DROP TRIGGER track_credential ON {table}")
        op.execute(f"DROP FUNCTION track_{table}_credential()")
        op.drop_column(table, "credential_changed_at")
