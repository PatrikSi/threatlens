"""Record actual stored credential changes independently of ordinary profile edits."""
from alembic import op
import sqlalchemy as sa


revision = "0132_credential_age"
down_revision = "0131_audit_integrity"
branch_labels = depends_on = None

_SECRETS = {
    "publication_consumers": ("token_hash",),
    "research_connectors": ("credential_encrypted",),
    "integration_instances": ("secret_json",),
    "oidc_providers": ("client_secret_encrypted",),
    "ai_provider_configurations": ("api_key_encrypted",),
}


_WEBHOOK = "webhook_credential_profiles"


def _webhook_age(kind):
    secret = f"{kind}_secret_encrypted"
    age = f"{kind}_changed_at"
    # Add the default separately so earlier profiles remain unknown. Clones
    # explicitly supply the original date, including an explicit NULL.
    op.add_column(_WEBHOOK, sa.Column(age, sa.DateTime(timezone=True)))
    op.alter_column(_WEBHOOK, age, server_default=sa.text("clock_timestamp()"))
    op.execute(f"""
        CREATE FUNCTION track_webhook_{kind}() RETURNS trigger
        LANGUAGE plpgsql SET search_path = pg_catalog, pg_temp AS $$
        BEGIN
            IF NEW.{secret} IS NULL THEN
                NEW.{age} = NULL;
            ELSIF TG_OP = 'UPDATE' THEN
                IF NEW.{secret} IS DISTINCT FROM OLD.{secret} THEN
                    NEW.{age} = clock_timestamp();
                ELSE
                    NEW.{age} = OLD.{age};
                END IF;
            END IF;
            RETURN NEW;
        END $$;
    """)
    op.execute(f"""
        CREATE TRIGGER track_webhook_{kind} BEFORE INSERT OR UPDATE OF {secret}, {age}
        ON {_WEBHOOK} FOR EACH ROW EXECUTE FUNCTION track_webhook_{kind}()
    """)


def upgrade():
    for kind in ("auth", "signing"):
        _webhook_age(kind)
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
    for kind in ("auth", "signing"):
        op.execute(f"DROP TRIGGER track_webhook_{kind} ON {_WEBHOOK}")
        op.execute(f"DROP FUNCTION track_webhook_{kind}()")
        op.drop_column(_WEBHOOK, f"{kind}_changed_at")
    op.drop_index("ix_ai_waiting_age", table_name="ai_task_runs")
    for table in _SECRETS:
        op.execute(f"DROP TRIGGER track_credential ON {table}")
        op.execute(f"DROP FUNCTION track_{table}_credential()")
        op.drop_column(table, "credential_changed_at")
