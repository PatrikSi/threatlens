"""Role-source and passkey state must survive upgrade or block downgrade."""

from pathlib import Path

import pytest
from sqlalchemy import inspect

from app.models.passkey import UserPasskey
from tests.unit.test_migration_0107 import _migration


def test_passkey_roundtrip(db_session, monkeypatch, seed_users):
    path = next((Path(__file__).parents[2] / "alembic/versions").glob("*_passkeys.py"))
    migration = _migration(db_session, monkeypatch, path.stem)
    key = UserPasskey(
        user_id=seed_users["admin"].id,
        credential_id=b"test-migration-only",
        public_key=b"synthetic_key",
        label="Test",
        rp_id="example.com",
        sign_count=0,
        backup_eligible=False,
    )
    db_session.add(key)
    db_session.flush()
    with pytest.raises(RuntimeError, match="Revoke passkeys"):
        migration.downgrade()
    db_session.delete(key)
    db_session.flush()
    migration.downgrade()
    assert not inspect(db_session.connection()).has_table("user_passkeys")
    migration.upgrade()
    schema = inspect(db_session.connection())
    assert schema.has_table("user_passkeys")
    assert "manual_base_role" in {
        col["name"] for col in schema.get_columns("external_identities")
    }
