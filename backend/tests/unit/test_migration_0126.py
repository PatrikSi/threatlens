"""Research schema stays reproducible and refuses destructive data downgrades."""

import uuid

import pytest
from alembic.autogenerate import compare_metadata
from alembic.migration import MigrationContext
from sqlalchemy import inspect

from app.db.base import Base
from app.models.ai_task_run import AITaskRun
from app.models.ai_usage_event import AIUsageEvent
from app.models.research import ResearchSession
from tests.unit.test_migration_0107 import _migration, later_revisions


TABLES = {
    "research_sessions",
    "research_runs",
    "research_steps",
    "research_connectors",
    "research_connector_tools",
}


def test_research_migration_round_trip_matches_registered_models(
    db_session, monkeypatch
):
    migration = _migration(db_session, monkeypatch, "0126_ai_research")
    later = [_migration(db_session, monkeypatch, name) for name in later_revisions("0126_ai_research")]
    for entry in reversed(later):
        entry.downgrade()
    migration.downgrade()
    assert TABLES.isdisjoint(inspect(db_session.connection()).get_table_names())
    migration.upgrade()
    for entry in later:
        entry.upgrade()
    context = MigrationContext.configure(
        db_session.connection(),
        opts={
            "include_object": lambda obj, name, kind, reflected, compared: (
                name in TABLES | {"ai_task_runs"}
                if kind == "table"
                else getattr(getattr(obj, "table", None), "name", None)
                in TABLES | {"ai_task_runs"}
            )
        },
    )
    assert compare_metadata(context, Base.metadata) == []


def test_research_downgrade_refuses_retained_owner_history(
    db_session, monkeypatch, seed_users
):
    session = ResearchSession(
        owner_user_id=seed_users["analyst"].id,
        title="Retained history",
        revision=1,
        request_key_hash=uuid.uuid4().hex,
        request_digest="f" * 64,
    )
    db_session.add(session)
    db_session.flush()
    migration = _migration(db_session, monkeypatch, "0126_ai_research")
    with pytest.raises(RuntimeError, match="research"):
        migration.downgrade()
    assert db_session.get(ResearchSession, session.id) is not None


@pytest.mark.parametrize("history_kind", ["task", "usage"])
def test_research_downgrade_refuses_operational_history_without_native_sessions(
    db_session, monkeypatch, history_kind
):
    if history_kind == "task":
        history = AITaskRun(
            task_type="research", trigger_source="manual", status="ready"
        )
    else:
        history = AIUsageEvent(feature_type="research", success=True)
    db_session.add(history)
    db_session.flush()
    migration = _migration(db_session, monkeypatch, "0126_ai_research")
    with pytest.raises(RuntimeError, match="research AI task and usage history"):
        migration.downgrade()
    assert TABLES.issubset(inspect(db_session.connection()).get_table_names())
    assert db_session.get(type(history), history.id) is not None
