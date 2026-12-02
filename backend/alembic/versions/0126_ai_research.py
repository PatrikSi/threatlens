"""Durable owner-scoped research and explicitly approved outbound MCP tools."""

from alembic import op
import sqlalchemy as sa

revision = "0126_ai_research"
down_revision = "0125_webhook_article_text"
branch_labels = depends_on = None


def upgrade():
    op.execute(
        sa.text("""
        CREATE TABLE research_sessions (
            id UUID NOT NULL,
            owner_user_id UUID NOT NULL,
            title VARCHAR(160) NOT NULL,
            revision INTEGER NOT NULL,
            request_key_hash VARCHAR(64) NOT NULL,
            request_digest VARCHAR(64) NOT NULL,
            created_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL,
            updated_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL,
            PRIMARY KEY (id),
            CONSTRAINT uq_research_session_request UNIQUE (owner_user_id, request_key_hash),
            CONSTRAINT uq_research_session_owner UNIQUE (id, owner_user_id),
            CONSTRAINT ck_research_session_revision CHECK (revision >= 1),
            FOREIGN KEY(owner_user_id) REFERENCES users (id) ON DELETE CASCADE
        )
    """)
    )
    op.execute(
        sa.text("""
        CREATE INDEX ix_research_sessions_owner_created ON research_sessions (owner_user_id, created_at, id)
    """)
    )
    op.execute(
        sa.text("""
        CREATE TABLE research_runs (
            id UUID NOT NULL,
            session_id UUID NOT NULL,
            owner_user_id UUID NOT NULL,
            ai_task_run_id UUID NOT NULL,
            status VARCHAR(16) NOT NULL,
            revision INTEGER NOT NULL,
            request_key_hash VARCHAR(64) NOT NULL,
            request_digest VARCHAR(64) NOT NULL,
            authorization_encrypted JSON NOT NULL,
            payload_encrypted JSON NOT NULL,
            source_encrypted JSON,
            tokens_reserved INTEGER NOT NULL,
            tool_calls INTEGER NOT NULL,
            cancel_requested BOOLEAN NOT NULL,
            deadline_at TIMESTAMP WITH TIME ZONE,
            started_at TIMESTAMP WITH TIME ZONE,
            report_id UUID,
            error_code VARCHAR(64),
            created_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL,
            updated_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL,
            PRIMARY KEY (id),
            CONSTRAINT uq_research_run_request UNIQUE (owner_user_id, request_key_hash),
            CONSTRAINT fk_research_run_session_owner FOREIGN KEY(session_id, owner_user_id) REFERENCES research_sessions (id, owner_user_id) ON DELETE CASCADE,
            CONSTRAINT ck_research_run_status CHECK (status IN ('queued','running','ready','error','blocked','canceled')),
            CONSTRAINT ck_research_run_counters CHECK (tokens_reserved >= 0 AND tool_calls >= 0 AND revision >= 1),
            FOREIGN KEY(owner_user_id) REFERENCES users (id) ON DELETE CASCADE,
            UNIQUE (ai_task_run_id),
            FOREIGN KEY(ai_task_run_id) REFERENCES ai_task_runs (id) ON DELETE RESTRICT,
            FOREIGN KEY(report_id) REFERENCES reports (id) ON DELETE SET NULL
        )
    """)
    )
    op.execute(
        sa.text("""
        CREATE INDEX ix_research_runs_session_created ON research_runs (session_id, created_at, id)
    """)
    )
    op.execute(
        sa.text("""
        CREATE TABLE research_steps (
            id UUID NOT NULL,
            run_id UUID NOT NULL,
            position INTEGER NOT NULL,
            tool VARCHAR(128) NOT NULL,
            status VARCHAR(16) NOT NULL,
            request_digest VARCHAR(64) NOT NULL,
            payload_encrypted JSON NOT NULL,
            elapsed_ms INTEGER,
            error_code VARCHAR(64),
            created_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL,
            PRIMARY KEY (id),
            CONSTRAINT uq_research_step_position UNIQUE (run_id, position),
            FOREIGN KEY(run_id) REFERENCES research_runs (id) ON DELETE CASCADE
        )
    """)
    )
    op.execute(
        sa.text("""
        CREATE TABLE research_connectors (
            id UUID NOT NULL,
            name VARCHAR(120) NOT NULL,
            endpoint VARCHAR(2000) NOT NULL,
            protocol_version VARCHAR(16) DEFAULT '2026-07-28' NOT NULL,
            credential_encrypted JSON,
            result_handling_label_id UUID DEFAULT '00000000-0000-4000-8000-000000000202' NOT NULL,
            allowed_label_ids JSON NOT NULL,
            enabled BOOLEAN NOT NULL,
            revision INTEGER NOT NULL,
            created_by_user_id UUID,
            created_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL,
            updated_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL,
            PRIMARY KEY (id),
            FOREIGN KEY(created_by_user_id) REFERENCES users (id) ON DELETE SET NULL,
            FOREIGN KEY(result_handling_label_id) REFERENCES handling_labels (id) ON DELETE RESTRICT
        )
    """)
    )
    op.execute(
        sa.text("""
        CREATE TABLE research_connector_tools (
            id UUID NOT NULL,
            connector_id UUID NOT NULL,
            name VARCHAR(128) NOT NULL,
            description VARCHAR(2000) NOT NULL,
            input_schema JSON NOT NULL,
            definition_json JSON NOT NULL,
            approval_revision INTEGER DEFAULT '1' NOT NULL,
            schema_digest VARCHAR(64) NOT NULL,
            connector_revision INTEGER NOT NULL,
            approved BOOLEAN NOT NULL,
            approved_by_user_id UUID,
            approved_at TIMESTAMP WITH TIME ZONE,
            PRIMARY KEY (id),
            CONSTRAINT uq_research_connector_tool UNIQUE (connector_id, name),
            CONSTRAINT ck_research_tool_approval_revision CHECK (approval_revision >= 1),
            FOREIGN KEY(connector_id) REFERENCES research_connectors (id) ON DELETE CASCADE,
            FOREIGN KEY(approved_by_user_id) REFERENCES users (id) ON DELETE SET NULL
        )
    """)
    )

    op.create_index("ix_research_runs_created", "research_runs", ["created_at", "id"])
    op.create_index("ix_research_steps_created", "research_steps", ["created_at", "id"])
    op.create_index(
        "ix_research_connectors_created", "research_connectors", ["created_at", "id"]
    )
    op.create_index(
        "ix_ai_task_runs_report_authority_inventory",
        "ai_task_runs",
        ["created_at", "id"],
        postgresql_where=sa.text(
            "CAST(metadata_json ->> 'report_command_authority_required' AS BOOLEAN) IS TRUE"
        ),
    )


def downgrade():
    # Native session deletion intentionally retains operational AI history. Older
    # applications cannot parse its research task/usage response discriminators.
    if op.get_bind().scalar(sa.text("""
        SELECT EXISTS (SELECT 1 FROM ai_task_runs WHERE task_type = 'research')
            OR EXISTS (SELECT 1 FROM ai_usage_events WHERE feature_type = 'research')
    """)):
        raise RuntimeError(
            "Archive retained research AI task and usage history before downgrade"
        )
    for table in (
        "research_sessions",
        "research_runs",
        "research_steps",
        "research_connectors",
        "research_connector_tools",
    ):
        if op.get_bind().scalar(sa.text("SELECT EXISTS (SELECT 1 FROM " + table + ")")):
            raise RuntimeError(
                "Archive retained research and connector records before downgrade"
            )
    op.drop_index(
        "ix_ai_task_runs_report_authority_inventory", table_name="ai_task_runs"
    )
    op.drop_table("research_connector_tools")
    op.drop_table("research_connectors")
    op.drop_table("research_steps")
    op.drop_table("research_runs")
    op.drop_table("research_sessions")
