"""Preserve mutation evidence separately from the runtime-writable audit records."""
import re

from alembic import op
import sqlalchemy as sa

revision = "0131_audit_integrity"
down_revision = "0130_passkeys"
branch_labels = depends_on = None


def _execute(statement):
    # Isolated migration databases may use a separate search_path. Never
    # install triggers against the public tables of a neighbouring schema.
    schema = op.get_bind().scalar(sa.text("SELECT current_schema()"))
    if not re.fullmatch(r"[a-z_][a-z_0-9]{0,55}", schema):
        raise ValueError("Unsupported database schema for audit isolation")
    if schema != "public":
        statement = statement.replace("threatlens_audit", f"{schema}_audit")
        statement = statement.replace("public.audit_logs", f"{schema}.audit_logs")
    op.execute(statement)


def upgrade():
    # The runtime CRUD and default grants only apply to public. Keep this
    # schema private, including on a --no-privileges restore.
    _execute("CREATE SCHEMA threatlens_audit")
    _execute("REVOKE ALL ON SCHEMA threatlens_audit FROM PUBLIC")
    _execute("""
        CREATE TABLE threatlens_audit.history (
            position bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
            event_id uuid NOT NULL,
            observed_at timestamptz NOT NULL DEFAULT clock_timestamp(),
            operation text NOT NULL CHECK (operation IN ('BASELINE','INSERT','UPDATE','DELETE')),
            before_hash bytea, after_hash bytea,
            CHECK ((before_hash IS NULL) = (operation IN ('BASELINE','INSERT'))),
            CHECK ((after_hash IS NULL) = (operation = 'DELETE'))
        )
    """)
    _execute("""
        CREATE FUNCTION threatlens_audit.digest_event(event public.audit_logs)
        RETURNS bytea LANGUAGE sql STABLE STRICT
        SET search_path = pg_catalog, pg_temp
        SET TimeZone = 'UTC' SET DateStyle = 'ISO, YMD' AS $$
            SELECT sha256(convert_to(to_jsonb(event)::text, 'UTF8'))
        $$
    """)
    _execute("""
        CREATE FUNCTION threatlens_audit.record_change()
        RETURNS trigger LANGUAGE plpgsql SECURITY DEFINER
        SET search_path = pg_catalog, pg_temp AS $$
        BEGIN
            IF TG_RELID <> 'public.audit_logs'::regclass THEN
                RAISE EXCEPTION 'Unexpected audit source';
            END IF;
            IF TG_OP = 'UPDATE' THEN
                -- Preserve identity and event details. Account removal can null
                -- the live actor FK. Retention and egress receipt transitions
                -- are recorded with their complete before and after digests.
                IF (to_jsonb(OLD) - ARRAY['actor_user_id','metadata_json','retention_pruning_started_at','data_access_governed'])
                   IS DISTINCT FROM
                   (to_jsonb(NEW) - ARRAY['actor_user_id','metadata_json','retention_pruning_started_at','data_access_governed'])
                   -- Migration 0078 attaches AI lineage after insert. Only
                   -- that nested tightening of access is permitted.
                   OR (NEW.data_access_governed IS DISTINCT FROM OLD.data_access_governed AND
                       (pg_trigger_depth() < 2 OR NOT NEW.data_access_governed))
                   OR (NEW.actor_user_id IS NOT NULL AND NEW.actor_user_id IS DISTINCT FROM OLD.actor_user_id)
                   OR (NEW.metadata_json IS DISTINCT FROM OLD.metadata_json AND (
                       OLD.action <> 'data_policy.egress.would_deny'
                       OR OLD.metadata_json->>'surface' IS DISTINCT FROM 'ai_provider.external_io'
                       OR NOT (OLD.metadata_json ? 'provider_io_state')
                       OR coalesce(NEW.metadata_json->>'provider_io_state', '')
                          NOT IN ('reserved', 'not_sent', 'sent', 'ambiguous')
                       OR (OLD.metadata_json->>'provider_io_state' = 'sent'
                           AND NEW.metadata_json->>'provider_io_state' <> 'sent')
                       OR (OLD.metadata_json->>'provider_io_state' = 'ambiguous'
                           AND NEW.metadata_json->>'provider_io_state' NOT IN ('ambiguous', 'sent'))
                       OR jsonb_typeof(NEW.metadata_json->'provider_attempt_count_reserved')
                          IS DISTINCT FROM 'number'
                       OR (NEW.metadata_json->>'provider_attempt_count_reserved') !~ '^[1-9][0-9]{0,9}$'
                       OR (NEW.metadata_json->'provider_attempt_count_reserved')
                          < (OLD.metadata_json->'provider_attempt_count_reserved')
                       OR (NEW.metadata_json->'request_served') IS DISTINCT FROM
                          CASE NEW.metadata_json->>'provider_io_state'
                              WHEN 'sent' THEN 'true'::jsonb
                              WHEN 'not_sent' THEN 'false'::jsonb
                          END
                   ))
                   OR (OLD.metadata_json - ARRAY['provider_io_state','provider_attempt_count_reserved','request_served'])
                      IS DISTINCT FROM
                      (NEW.metadata_json - ARRAY['provider_io_state','provider_attempt_count_reserved','request_served'])
                THEN
                    RAISE EXCEPTION 'Cannot replace protected audit fields';
                END IF;
            END IF;
            INSERT INTO threatlens_audit.history(event_id, operation, before_hash, after_hash)
            VALUES (coalesce(NEW.id, OLD.id), TG_OP,
                CASE WHEN TG_OP <> 'INSERT' THEN threatlens_audit.digest_event(OLD) END,
                CASE WHEN TG_OP <> 'DELETE' THEN threatlens_audit.digest_event(NEW) END);
            RETURN NULL;
        END
        $$
    """)
    _execute("REVOKE ALL ON ALL FUNCTIONS IN SCHEMA threatlens_audit FROM PUBLIC")
    _execute("""
        CREATE TRIGGER audit_history AFTER INSERT OR UPDATE OR DELETE ON public.audit_logs
        FOR EACH ROW EXECUTE FUNCTION threatlens_audit.record_change()
    """)
    _execute("""
        INSERT INTO threatlens_audit.history (event_id, operation, after_hash)
        SELECT a.id, 'BASELINE', threatlens_audit.digest_event(a)
        FROM public.audit_logs AS a
    """)
    _execute("CREATE INDEX audit_event_history ON threatlens_audit.history(event_id, position)")


def downgrade():
    _execute("DROP TRIGGER audit_history ON public.audit_logs")
    _execute("DROP FUNCTION threatlens_audit.record_change()")
    _execute("DROP FUNCTION threatlens_audit.digest_event(public.audit_logs)")
    _execute("DROP TABLE threatlens_audit.history")
    _execute("DROP SCHEMA threatlens_audit")
