"""Research schema stays reproducible and refuses destructive data downgrades."""

import uuid

import pytest
from alembic.autogenerate import compare_metadata
from alembic.migration import MigrationContext
from sqlalchemy import inspect

from app.db.base import Base
from app.models.research import ResearchSession
from tests.unit.test_migration_0107 import _migration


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
    migration.downgrade()
    assert TABLES.isdisjoint(inspect(db_session.connection()).get_table_names())
    migration.upgrade()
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
