"""Owner-scoped research intent, immutable step artifacts and approved MCP peers."""

import uuid
from datetime import datetime

from sqlalchemy import (
    Boolean,
    CheckConstraint,
    DateTime,
    ForeignKey,
    ForeignKeyConstraint,
    Index,
    Integer,
    JSON,
    String,
    UniqueConstraint,
    Uuid,
    func,
    text,
)
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base
from app.models.data_policy import QUARANTINE_HANDLING_LABEL_ID


class ResearchSession(Base):
    __tablename__ = "research_sessions"

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    owner_user_id: Mapped[uuid.UUID] = mapped_column(
        Uuid, ForeignKey("users.id", ondelete="CASCADE"), nullable=False
    )
    title: Mapped[str] = mapped_column(String(160), nullable=False)
    revision: Mapped[int] = mapped_column(Integer, nullable=False, default=1)
    request_key_hash: Mapped[str] = mapped_column(String(64), nullable=False)
    request_digest: Mapped[str] = mapped_column(String(64), nullable=False)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )

    __table_args__ = (
        UniqueConstraint(
            "owner_user_id", "request_key_hash", name="uq_research_session_request"
        ),
        UniqueConstraint("id", "owner_user_id", name="uq_research_session_owner"),
        Index(
            "ix_research_sessions_owner_created", "owner_user_id", "created_at", "id"
        ),
        CheckConstraint("revision >= 1", name="ck_research_session_revision"),
    )


class ResearchRun(Base):
    __tablename__ = "research_runs"
    __table_args__ = (
        UniqueConstraint(
            "owner_user_id", "request_key_hash", name="uq_research_run_request"
        ),
        ForeignKeyConstraint(
            ["session_id", "owner_user_id"],
            ["research_sessions.id", "research_sessions.owner_user_id"],
            ondelete="CASCADE",
            name="fk_research_run_session_owner",
        ),
        Index("ix_research_runs_session_created", "session_id", "created_at", "id"),
        Index("ix_research_runs_created", "created_at", "id"),
        Index(
            "ix_research_runs_active_deadline",
            "deadline_at",
            "id",
            postgresql_where=text("status IN ('queued','running')"),
        ),
        CheckConstraint(
            "status IN ('queued','running','ready','error','blocked','canceled')",
            name="ck_research_run_status",
        ),
        CheckConstraint(
            "tokens_reserved >= 0 AND tool_calls >= 0 AND revision >= 1",
            name="ck_research_run_counters",
        ),
    )

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    session_id: Mapped[uuid.UUID] = mapped_column(Uuid, nullable=False)
    owner_user_id: Mapped[uuid.UUID] = mapped_column(
        Uuid, ForeignKey("users.id", ondelete="CASCADE"), nullable=False
    )
    ai_task_run_id: Mapped[uuid.UUID] = mapped_column(
        Uuid,
        ForeignKey("ai_task_runs.id", ondelete="RESTRICT"),
        nullable=False,
        unique=True,
    )
    status: Mapped[str] = mapped_column(String(16), nullable=False, default="queued")
    revision: Mapped[int] = mapped_column(Integer, nullable=False, default=1)
    request_key_hash: Mapped[str] = mapped_column(String(64), nullable=False)
    request_digest: Mapped[str] = mapped_column(String(64), nullable=False)
    authorization_encrypted: Mapped[dict] = mapped_column(JSON, nullable=False)
    payload_encrypted: Mapped[dict] = mapped_column(JSON, nullable=False)
    source_encrypted: Mapped[dict | None] = mapped_column(JSON)
    tokens_reserved: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    tool_calls: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    cancel_requested: Mapped[bool] = mapped_column(
        Boolean, nullable=False, default=False
    )
    deadline_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    started_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    report_id: Mapped[uuid.UUID | None] = mapped_column(
        Uuid, ForeignKey("reports.id", ondelete="SET NULL")
    )
    error_code: Mapped[str | None] = mapped_column(String(64))
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )


class ResearchStep(Base):
    __tablename__ = "research_steps"
    __table_args__ = (
        UniqueConstraint("run_id", "position", name="uq_research_step_position"),
        Index("ix_research_steps_created", "created_at", "id"),
    )

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    run_id: Mapped[uuid.UUID] = mapped_column(
        Uuid, ForeignKey("research_runs.id", ondelete="CASCADE"), nullable=False
    )
    position: Mapped[int] = mapped_column(Integer, nullable=False)
    tool: Mapped[str] = mapped_column(String(128), nullable=False)
    status: Mapped[str] = mapped_column(String(16), nullable=False)
    request_digest: Mapped[str] = mapped_column(String(64), nullable=False)
    payload_encrypted: Mapped[dict] = mapped_column(JSON, nullable=False)
    elapsed_ms: Mapped[int | None] = mapped_column(Integer)
    error_code: Mapped[str | None] = mapped_column(String(64))
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )


class ResearchConnector(Base):
    __tablename__ = "research_connectors"
    credential_changed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    __table_args__ = (Index("ix_research_connectors_created", "created_at", "id"),)

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    name: Mapped[str] = mapped_column(String(120), nullable=False)
    endpoint: Mapped[str] = mapped_column(String(2000), nullable=False)
    protocol_version: Mapped[str] = mapped_column(
        String(16), nullable=False, default="2026-07-28", server_default="2026-07-28"
    )
    credential_encrypted: Mapped[dict | None] = mapped_column(JSON)
    result_handling_label_id: Mapped[uuid.UUID] = mapped_column(Uuid, ForeignKey("handling_labels.id", ondelete="RESTRICT"), nullable=False,
        default=QUARANTINE_HANDLING_LABEL_ID, server_default=str(QUARANTINE_HANDLING_LABEL_ID))
    allowed_label_ids: Mapped[list] = mapped_column(JSON, nullable=False, default=list)
    enabled: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    revision: Mapped[int] = mapped_column(Integer, nullable=False, default=1)
    created_by_user_id: Mapped[uuid.UUID | None] = mapped_column(
        Uuid, ForeignKey("users.id", ondelete="SET NULL")
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )


class ResearchConnectorTool(Base):
    __tablename__ = "research_connector_tools"
    __table_args__ = (
        UniqueConstraint("connector_id", "name", name="uq_research_connector_tool"),
        CheckConstraint(
            "approval_revision >= 1", name="ck_research_tool_approval_revision"
        ),
    )

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    connector_id: Mapped[uuid.UUID] = mapped_column(
        Uuid, ForeignKey("research_connectors.id", ondelete="CASCADE"), nullable=False
    )
    name: Mapped[str] = mapped_column(String(128), nullable=False)
    description: Mapped[str] = mapped_column(String(2000), nullable=False)
    input_schema: Mapped[dict] = mapped_column(JSON, nullable=False)
    definition_json: Mapped[dict] = mapped_column(JSON, nullable=False, default=dict)
    approval_revision: Mapped[int] = mapped_column(
        Integer, nullable=False, default=1, server_default="1"
    )
    schema_digest: Mapped[str] = mapped_column(String(64), nullable=False)
    connector_revision: Mapped[int] = mapped_column(Integer, nullable=False)
    approved: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    approved_by_user_id: Mapped[uuid.UUID | None] = mapped_column(
        Uuid, ForeignKey("users.id", ondelete="SET NULL")
    )
    approved_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
