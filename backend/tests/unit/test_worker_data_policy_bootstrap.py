"""Exercise clean Celery-process policy startup outside pytest's API imports."""

from __future__ import annotations

from pathlib import Path
import subprocess
import sys
import textwrap


_BACKEND = Path(__file__).resolve().parents[2]
_NO_IO = """
import socket
from sqlalchemy.engine import Engine

def unexpected_io(*args, **kwargs):
    raise AssertionError("Worker route validation must not open database or network connections")

socket.socket.connect = unexpected_io
socket.socket.connect_ex = unexpected_io
Engine.connect = unexpected_io
"""


def _clean_process(source: str, *, cwd: Path) -> None:
    result = subprocess.run(
        [sys.executable, "-c", textwrap.dedent(_NO_IO) + textwrap.dedent(source)],
        cwd=cwd,
        env={
            "PYTHONPATH": str(_BACKEND),
            "APP_ENV": "development",
            "DATABASE_URL": "postgresql+psycopg://probe:probe@db.invalid/probe",
            "REDIS_URL": "redis://redis.invalid/0",
            "JWT_SECRET": "worker-policy-probe-synthetic-secret-0000",
            "REQUIRE_EXPLICIT_DATA_ENCRYPTION_KEY": "false",
            "AI_ENABLED": "false",
        },
        capture_output=True,
        text=True,
        timeout=30,
        check=False,
    )
    # Do not echo inherited configuration or imported application logging.
    assert result.returncode == 0, f"Fresh worker policy probe exited {result.returncode}"


def test_fresh_worker_validates_canonical_routes_without_api_lifespan_or_io(tmp_path):
    _clean_process("""
        import sys
        from collections import Counter
        from celery.signals import worker_init
        from app.tasks.celery_app import attest_worker_data_policy_routes
        from app.core.data_policy_route_attestation import installed_route_governance_attestation
        from app.core.data_policy_route_manifest import (
            ROUTE_GOVERNANCE_MANIFEST, ROUTE_GOVERNANCE_MANIFEST_SHA256,
            ROUTE_GOVERNANCE_MANIFEST_VERSION,
        )

        assert "app.main" not in sys.modules
        assert installed_route_governance_attestation() is None
        responses = worker_init.send(sender=object())
        assert any(receiver is attest_worker_data_policy_routes and result is None
                   for receiver, result in responses)
        assert "app.main" not in sys.modules
        attestation = installed_route_governance_attestation()
        assert attestation is not None
        assert attestation.manifest_version == ROUTE_GOVERNANCE_MANIFEST_VERSION
        assert attestation.manifest_sha256 == ROUTE_GOVERNANCE_MANIFEST_SHA256
        assert attestation.canonical_prefix == ROUTE_GOVERNANCE_MANIFEST.canonical_prefix
        assert attestation.declared_operation_count == len(ROUTE_GOVERNANCE_MANIFEST.entries)
        assert attestation.validated_operation_count == attestation.declared_operation_count
        assert attestation.request_context_operation_count == sum(
            entry.governance_class in ROUTE_GOVERNANCE_MANIFEST.request_context_classes
            for entry in ROUTE_GOVERNANCE_MANIFEST.entries
        )
        assert dict(attestation.governance_class_counts) == Counter(
            entry.governance_class.value for entry in ROUTE_GOVERNANCE_MANIFEST.entries
        )
        from app.main import app
        from app.core.data_policy_route_attestation import validate_route_governance_manifest
        assert validate_route_governance_manifest(app) == attestation
    """, cwd=tmp_path)


def test_worker_startup_aborts_when_actual_application_has_an_unmanifested_route(tmp_path):
    _clean_process("""
        from celery.signals import worker_init
        from app.tasks.celery_app import attest_worker_data_policy_routes
        from app.core.data_policy_route_attestation import RouteGovernanceManifestError
        from fastapi import APIRouter
        from app import route_registry

        extra_router = APIRouter()

        @extra_router.get("/unmanifested-worker-probe")
        def unexpected_worker_route():
            return {}

        route_registry.API_ROUTERS = (*route_registry.API_ROUTERS, extra_router)
        try:
            worker_init.send(sender=object())
        except SystemExit as exc:
            assert isinstance(exc.__cause__, RouteGovernanceManifestError)
            assert "unmanifested application operations" in str(exc.__cause__)
        else:
            raise AssertionError("Celery must not swallow a startup attestation failure")
    """, cwd=tmp_path)
