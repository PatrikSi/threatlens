"""Research usage and queues retain their feature identity in governed statistics."""

from dataclasses import replace
from datetime import datetime, timezone
import uuid

from app.models.ai_task_run import AITaskRun
from app.models.data_policy import HandlingLabel, UNRESTRICTED_HANDLING_LABEL_ID
from app.services.ai_statistics import build_ai_statistics
from app.services.data_access_envelopes import (
    DataAccessSourceInput,
    put_data_access_envelope_sources,
)
from tests.integration.test_ai_provider_usage import access, usage


def _queued(db, feature):
    task = AITaskRun(
        task_type=feature,
        trigger_source="manual",
        status="queued",
        data_access_scope="governed",
        data_access_lineage_complete=True,
        queued_at=datetime.now(timezone.utc),
    )
    db.add(task)
    db.flush()
    return task


def _lineage(db, context, kind, row, label):
    put_data_access_envelope_sources(
        db,
        resource_type=kind,
        resource_id=row.id,
        sources=[DataAccessSourceInput(
            source_type="system",
            source_id=str(uuid.uuid4()),
            source_version="research-statistics-test:v1",
            handling_label_id=label,
            captured_policy_revision=context.policy_revision,
        )],
    )


def test_statistics_attribute_research_usage_and_queue_without_absorbing_unknown_features(db_session):
    usage(db_session, feature_type="research", data_access_scope="governed", total_tokens=29)
    usage(db_session, feature_type="future_feature", data_access_scope="governed", total_tokens=71)
    _queued(db_session, "research")
    _queued(db_session, "future_feature")

    result = build_ai_statistics(db_session, days=30, data_access=access(db_session))

    features = {row.feature: row for row in result.features}
    queues = {row.feature: row for row in result.queues}
    assert set(features) == set(queues) == {"research", "other"}
    assert features["research"].requests == features["research"].successful == 1
    assert features["research"].total_tokens == 29
    assert features["other"].total_tokens == 71
    assert queues["research"].queued == queues["other"].queued == 1
    assert queues["research"].running == queues["other"].running == 0


def test_research_statistics_keep_current_handling_and_missing_provenance_filters(db_session):
    context = access(db_session, enforced=True)
    private = HandlingLabel(key="private-research-statistics", name="Private research statistics")
    db_session.add(private)
    db_session.flush()
    for label, amount in [(UNRESTRICTED_HANDLING_LABEL_ID, 29), (private.id, 71)]:
        row = usage(db_session, feature_type="research", data_access_scope="governed", total_tokens=amount)
        _lineage(db_session, context, "ai_usage_event", row, label)
        task = _queued(db_session, "research")
        _lineage(db_session, context, "ai_task_run", task, label)
    usage(db_session, feature_type="research", data_access_scope="governed", total_tokens=9999)
    _queued(db_session, "research")

    public = build_ai_statistics(db_session, days=30, data_access=context)
    assert [(row.feature, row.requests, row.total_tokens) for row in public.features] == [("research", 1, 29)]
    assert [(row.feature, row.queued) for row in public.queues] == [("research", 1)]
    both_context = replace(context, allowed_label_ids=frozenset({UNRESTRICTED_HANDLING_LABEL_ID, private.id}))
    both = build_ai_statistics(db_session, days=30, data_access=both_context)
    assert [(row.feature, row.requests, row.total_tokens) for row in both.features] == [("research", 2, 100)]
    assert [(row.feature, row.queued) for row in both.queues] == [("research", 2)]
    private.is_active = False
    db_session.flush()
    archived = build_ai_statistics(db_session, days=30, data_access=both_context)
    assert [(row.feature, row.requests, row.total_tokens) for row in archived.features] == [("research", 1, 29)]
    assert [(row.feature, row.queued) for row in archived.queues] == [("research", 1)]
