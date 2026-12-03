"""The active deadline index upgrades existing research without deleting history."""

import uuid

from alembic.autogenerate import compare_metadata
from alembic.migration import MigrationContext
from sqlalchemy import inspect

from app.db.base import Base
from app.models.research import ResearchSession
from tests.unit.test_migration_0107 import _migration


INDEX = "ix_research_runs_active_deadline"


def test_active_research_deadline_index_round_trip_preserves_existing_history(
    db_session, seed_users, monkeypatch
):
    retained = ResearchSession(
        owner_user_id=seed_users["analyst"].id,
        title="Retained history across index migration",
        request_key_hash=uuid.uuid4().hex,
        request_digest="f" * 64,
    )
    db_session.add(retained)
    db_session.flush()
    migration = _migration(db_session, monkeypatch, "0127_research_deadlines")
    migration.downgrade()
    assert INDEX not in {row["name"] for row in inspect(db_session.connection()).get_indexes("research_runs")}
    assert db_session.get(ResearchSession, retained.id) is retained
    migration.upgrade()
    index = next(row for row in inspect(db_session.connection()).get_indexes("research_runs") if row["name"] == INDEX)
    assert index["column_names"] == ["deadline_at", "id"]
    assert "queued" in str(index["dialect_options"]["postgresql_where"])
    assert "running" in str(index["dialect_options"]["postgresql_where"])
    context = MigrationContext.configure(db_session.connection(), opts={
        "include_object": lambda obj, name, kind, reflected, compared: (
            name == "research_runs" if kind == "table"
            else getattr(getattr(obj, "table", None), "name", None) == "research_runs"
        ),
    })
    assert compare_metadata(context, Base.metadata) == []
    assert db_session.get(ResearchSession, retained.id) is retained
