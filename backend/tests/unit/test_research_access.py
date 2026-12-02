"""Native baseline reuse cannot weaken current-feed or bounded-lineage fences."""

import pytest
from starlette.exceptions import HTTPException

from app.models.data_policy import UNRESTRICTED_HANDLING_LABEL_ID
from app.models.feed import Feed
from app.services.data_access_envelopes import DataAccessSourceInput, put_data_access_envelope_sources
from app.services.research_access import authorized_baseline_report
from tests.integration.test_data_policy_read_coverage import _enable_enforcement
from tests.integration.test_mcp_read_service import _context, _item
from tests.integration.test_mcp_research_reads import _report


def test_native_baseline_rejects_live_feed_label_mismatch(db_session, seed_users, monkeypatch):
    restricted = _enable_enforcement(db_session, seed_users, monkeypatch)
    item = _item(db_session)
    report = _report(db_session, item=item)
    put_data_access_envelope_sources(db_session, resource_type="report", resource_id=report.id,
        sources=[DataAccessSourceInput(source_type="item", source_id=str(item.id), source_version="1",
            source_feed_id=item.feed_id, handling_label_id=UNRESTRICTED_HANDLING_LABEL_ID, captured_policy_revision=1)])
    db_session.flush()
    context = _context(db_session, seed_users["analyst"])
    assert authorized_baseline_report(db_session, report_id=report.id, access=context.data_access).id == report.id
    db_session.get(Feed, item.feed_id).handling_label_id = restricted.id
    db_session.flush()
    with pytest.raises(HTTPException) as error:
        authorized_baseline_report(db_session, report_id=report.id, access=context.data_access)
    assert error.value.status_code == 403


def test_native_baseline_bounds_envelope_materialization(db_session, seed_users, monkeypatch):
    from app.services import mcp_read_service
    item = _item(db_session)
    report = _report(db_session, item=item)
    put_data_access_envelope_sources(db_session, resource_type="report", resource_id=report.id,
        sources=[DataAccessSourceInput(source_type="item", source_id=str(item.id), source_version=str(index),
            source_feed_id=item.feed_id, handling_label_id=UNRESTRICTED_HANDLING_LABEL_ID, captured_policy_revision=1) for index in range(2)])
    db_session.flush()
    context = _context(db_session, seed_users["analyst"])
    monkeypatch.setattr(mcp_read_service, "MAX_LINEAGE_SOURCES", 1)
    with pytest.raises(HTTPException) as error:
        authorized_baseline_report(db_session, report_id=report.id, access=context.data_access)
    assert error.value.status_code == 403
