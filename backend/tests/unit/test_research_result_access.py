"""Current external classifications also protect retained provider exchanges."""

from dataclasses import replace
import uuid

import pytest
from sqlalchemy import select

from app.models.ai_task_event import AITaskEvent
from app.models.ai_task_run import AITaskRun
from app.models.ai_usage_event import AIUsageEvent
from app.models.data_policy import (
    DataPolicyState,
    HandlingLabel,
    UNRESTRICTED_HANDLING_LABEL_ID as PUBLIC,
)
from app.models.research import ResearchConnector
from app.schemas.research_connectors import ResearchConnectorUpdate
from app.services.ai_telemetry_data_policy import (
    ai_usage_event_access_predicate,
    get_ai_task_run_detail_for_data_access,
)
from app.services.data_access_envelopes import (
    DataAccessSourceInput,
    copy_data_access_envelope_lineage,
    data_access_envelope_predicate,
    evaluate_data_access_envelope,
    put_data_access_envelope_sources,
)
from app.services.data_access_policy import (
    DataAccessContext,
    DataPolicyRevisionConflict,
    fence_data_access_context,
)
from app.services.research_connectors import update_connector


@pytest.fixture
def artifacts(db_session):
    db = db_session
    restricted = HandlingLabel(
        key="research-private-" + uuid.uuid4().hex,
        name="Research private",
    )
    connector = ResearchConnector(
        name="Synthetic external source",
        endpoint="https://source.example/mcp",
        allowed_label_ids=[str(PUBLIC)],
        result_handling_label_id=PUBLIC,
    )
    run = AITaskRun(
        task_type="research",
        trigger_source="manual",
        status="ready",
        data_access_scope="governed",
        data_access_lineage_complete=True,
    )
    db.add_all([restricted, connector, run])
    db.flush()
    state = db.get(DataPolicyState, 1)
    context = DataAccessContext(
        mode="enforced",
        policy_revision=state.revision,
        coverage_version=1,
        principal_type="user",
        principal_id=uuid.uuid4(),
        principal_eligible=True,
        allowed_label_ids=frozenset({PUBLIC}),
    )
    put_data_access_envelope_sources(
        db,
        resource_type="ai_task_run",
        resource_id=run.id,
        sources=[DataAccessSourceInput(
            source_type="research_mcp_result",
            source_id=str(connector.id),
            source_version="v1:synthetic-tool",
            handling_label_id=PUBLIC,
            captured_policy_revision=state.revision,
        )],
    )
    db.add(AITaskEvent(
        task_run_id=run.id,
        event_type="provider_exchange",
        payload_json={"response": "Retained synthetic sensitive evidence"},
    ))
    usage = AIUsageEvent(
        feature_type="research", success=True, task_run_id_snapshot=run.id
    )
    db.add(usage)
    db.flush()
    copy_data_access_envelope_lineage(
        db,
        source_resource_type="ai_task_run",
        source_resource_id=run.id,
        target_resource_type="ai_usage_event",
        target_resource_id=usage.id,
    )
    return db, context, connector, restricted, run, usage


def _update(db, connector, label_id):
    return update_connector(
        db,
        identifier=connector.id,
        payload=ResearchConnectorUpdate(
            name=connector.name,
            endpoint=connector.endpoint,
            enabled=connector.enabled,
            revision=connector.revision,
            allowed_label_ids=[PUBLIC],
            result_handling_label_id=label_id,
        ),
    )


@pytest.mark.parametrize("coverage_version", [0, 1])
def test_current_result_floor_withdraws_exchange_and_inherited_usage(
    artifacts, coverage_version
):
    db, context, connector, restricted, run, usage = artifacts
    context = replace(context, coverage_version=coverage_version)
    detail = get_ai_task_run_detail_for_data_access(
        db, run_id=run.id, data_access=context
    )
    assert detail.events[0].payload["response"] == "Retained synthetic sensitive evidence"
    assert db.scalar(select(AIUsageEvent.id).where(
        AIUsageEvent.id == usage.id, ai_usage_event_access_predicate(context)
    )) == usage.id

    _update(db, connector, restricted.id)
    assert get_ai_task_run_detail_for_data_access(
        db, run_id=run.id, data_access=context
    ) is None
    assert db.scalar(select(AIUsageEvent.id).where(
        AIUsageEvent.id == usage.id, ai_usage_event_access_predicate(context)
    )) is None
    decision = evaluate_data_access_envelope(
        db, resource_type="ai_task_run", resource_id=run.id, context=context
    )
    assert not decision.allowed
    assert decision.label_ids == {PUBLIC, restricted.id}
    with pytest.raises(DataPolicyRevisionConflict):
        fence_data_access_context(db, context)

    cleared = replace(context, allowed_label_ids=frozenset({PUBLIC, restricted.id}))
    assert get_ai_task_run_detail_for_data_access(
        db, run_id=run.id, data_access=cleared
    ) is not None
    assert db.scalar(select(AIUsageEvent.id).where(
        AIUsageEvent.id == usage.id, ai_usage_event_access_predicate(cleared)
    )) == usage.id


@pytest.mark.parametrize("source_state", ["archived", "deleted", "missing"])
def test_current_result_source_fails_closed_for_all_envelope_reads(artifacts, source_state):
    db, context, connector, restricted, run, _ = artifacts
    if source_state == "missing":
        # Invalid imported provenance is a denial, never a UUID cast error.
        from app.models.data_policy import DataAccessEnvelopeSource

        source = db.scalar(select(DataAccessEnvelopeSource).where(
            DataAccessEnvelopeSource.source_id == str(connector.id)
        ))
        source.source_id = "invalid-imported-source"
    elif source_state == "deleted":
        db.delete(connector)
    else:
        connector.result_handling_label_id = restricted.id
        restricted.is_active = False
        context = replace(context, allowed_label_ids=frozenset({PUBLIC, restricted.id}))
    db.flush()
    assert db.scalar(select(AITaskRun.id).where(
        AITaskRun.id == run.id,
        data_access_envelope_predicate("ai_task_run", AITaskRun.id, context),
    )) is None
    decision = evaluate_data_access_envelope(
        db, resource_type="ai_task_run", resource_id=run.id, context=context
    )
    assert not decision.allowed
    audit = evaluate_data_access_envelope(
        db, resource_type="ai_task_run", resource_id=run.id,
        context=replace(context, mode="audit"),
    )
    assert audit.allowed and audit.would_deny


def test_unchanged_result_floor_does_not_invalidate_policy(artifacts):
    db, context, connector, _, _, _ = artifacts
    _update(db, connector, PUBLIC)
    fence_data_access_context(db, context)
