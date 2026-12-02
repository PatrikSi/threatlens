"""Run packaged quarantine SQL against migrated research storage."""

import uuid
from datetime import datetime, timedelta, timezone

from app.models.research import (
    ResearchSession,
    ResearchStep,
    ResearchRun,
    ResearchConnector,
    ResearchConnectorTool,
)
from app.models.ai_task_run import AITaskRun
from app.models.ai_workflow import AIWorkflowDispatch
from app.services.ai_ops import queue_ai_task_run
from app.services.secret_storage import encrypt_json
from tests.integration.test_restore_machine_quarantine import _quarantine


def test_restore_blocks_research_removes_external_credentials_and_revokes_approvals(
    db_session, seed_users
):
    owner = seed_users["analyst"]
    session = ResearchSession(
        owner_user_id=owner.id,
        title="Interrupted research",
        request_key_hash="1" * 64,
        request_digest="2" * 64,
    )
    db_session.add(session)
    db_session.flush()
    run_id = uuid.uuid4()
    task = queue_ai_task_run(
        db_session,
        task_type="research",
        trigger_source="manual",
        actor_user_id=owner.id,
        metadata={"research_run_id": str(run_id)},
    )
    run = ResearchRun(
        id=run_id,
        session_id=session.id,
        owner_user_id=owner.id,
        ai_task_run_id=task.id,
        status="queued",
        request_key_hash="3" * 64,
        request_digest="4" * 64,
        authorization_encrypted=encrypt_json({}),
        payload_encrypted=encrypt_json({}),
        source_encrypted=encrypt_json([]),
        deadline_at=datetime.now(timezone.utc) + timedelta(minutes=5),
    )
    connector = ResearchConnector(
        name="Restored source",
        endpoint="https://source.example/mcp",
        enabled=True,
        credential_encrypted=encrypt_json({"token": "synthetic-recovery-secret"}),
        allowed_label_ids=[],
        created_by_user_id=owner.id,
    )
    db_session.add_all([run, connector])
    db_session.flush()
    tool = ResearchConnectorTool(
        connector_id=connector.id,
        name="read_source",
        description="Read",
        input_schema={"type": "object"},
        definition_json={},
        schema_digest="5" * 64,
        connector_revision=1,
        approved=True,
        approval_revision=1,
        approved_by_user_id=owner.id,
    )
    step = ResearchStep(run_id=run.id, position=1, tool="planner", status="planned", request_digest="6" * 64, payload_encrypted=encrypt_json({"completion": "retained synthetic response"}))
    db_session.add_all([tool, step])
    db_session.flush()
    _quarantine(db_session)
    db_session.refresh(run)
    db_session.refresh(connector)
    db_session.refresh(tool)
    db_session.refresh(step)
    assert step.status == "blocked" and step.error_code == "restore_quarantine"
    assert run.status == "blocked" and run.cancel_requested
    assert run.error_code == "restore_quarantine"
    assert not connector.enabled and connector.credential_encrypted is None
    assert connector.revision == 2
    assert not tool.approved and tool.approval_revision == 2
    assert db_session.get(AITaskRun, task.id).status == "error"
    assert db_session.get(AIWorkflowDispatch, task.id).state == "complete"
