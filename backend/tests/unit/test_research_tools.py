"""Native tool adapters retain evidence within accepted scope without model I/O."""

import json
import re
import uuid

import pytest
from sqlalchemy import select
from starlette.exceptions import HTTPException

from app.models.article import Article
from app.models.data_policy import UNRESTRICTED_HANDLING_LABEL_ID
from app.schemas.research import ResearchRunCreate, ResearchSessionCreate
from app.services.attack_catalog import load_attack_catalog
from app.services.data_access_envelopes import (
    DataAccessSourceInput,
    put_data_access_envelope_sources,
)
from app.services.mcp_read_service import call_research_read_tool
from app.services.report_command_authority import capture_report_command_authority
from app.services.research_access import (
    EXECUTION_PERMISSIONS,
    current_run_context,
    payload_for_run,
    save_payload,
)
from app.services.research_service import accept_run, create_session
from app.services.research_tools import (
    MAX_TOOL_BYTES,
    ResearchToolError,
    execute_research_tool,
    retain_tool_evidence,
    validate_research_answer,
)
from tests.integration.test_mcp_read_service import _item
from tests.integration.test_mcp_research_reads import _report
from tests.unit.test_research_runtime import research_case as research_case


def _new_run(db, case, *, scope=None, baseline=None, max_sources=3):
    context = current_run_context(db, case["run"])
    authority = capture_report_command_authority(
        db,
        authorization=context.authorization,
        data_access=context.data_access,
        credential_kind=context.credential_snapshot.credential_kind,
        credential_id=context.credential_snapshot.credential_id,
        required_permissions=(
            *EXECUTION_PERMISSIONS,
            *(("read:reports",) if baseline else ()),
        ),
    )
    session = create_session(
        db,
        user=context.principal,
        payload=ResearchSessionCreate(title="Native tool evidence"),
        idempotency_key=uuid.uuid4().hex,
    )
    run = accept_run(
        db,
        user=context.principal,
        session_id=session.id,
        payload=ResearchRunCreate(
            expected_revision=session.revision,
            question="What does this explicitly selected evidence establish?",
            scope=scope if scope is not None else {"item_ids": [case["item"].id]},
            budget={"max_sources": max_sources},
            baseline_report_id=baseline.id if baseline else None,
        ),
        authority=authority,
        data_access=context.data_access,
        idempotency_key=uuid.uuid4().hex,
    )
    db.flush()
    return run, current_run_context(db, run), payload_for_run(run)


def _baseline(db, case, *, summary="Retained baseline analysis.", section="Saved report section."):
    report = _report(
        db,
        item=case["item"],
        title="Selected baseline report",
        summary_text=summary,
        text="Frozen report source passage.",
        section=section,
    )
    context = current_run_context(db, case["run"])
    put_data_access_envelope_sources(
        db,
        resource_type="report",
        resource_id=report.id,
        sources=[
            DataAccessSourceInput(
                source_type="item",
                source_id=str(case["item"].id),
                source_version="1",
                source_feed_id=case["item"].feed_id,
                handling_label_id=UNRESTRICTED_HANDLING_LABEL_ID,
                captured_policy_revision=context.data_access.policy_revision,
            )
        ],
    )
    db.flush()
    return report


def _execute(db, run, context, payload, name, arguments):
    return execute_research_tool(
        db, run=run, context=context, payload=payload, name=name, arguments=arguments
    )


def test_frozen_search_can_narrow_but_cannot_find_another_accessible_article(db_session, research_case):
    run = research_case["run"]
    context = current_run_context(db_session, run)
    payload = payload_for_run(run)
    outside = _item(db_session, title="Outside-only search marker")
    assert not context.authorization.has("read:mcp")
    live = call_research_read_tool(
        db_session,
        context=context,
        tool_name="search_articles",
        arguments={"q": "Outside-only search marker"},
    )
    assert {row["item_id"] for row in live["data"]["articles"]} == {str(outside.id)}
    selected = _execute(db_session, run, context, payload, "search_articles", {"q": "DEFENSIVE"})
    assert {row["item_id"] for row in selected["data"]["articles"]} == {str(research_case["item"].id)}
    assert selected["data"]["scope_frozen"] is True
    hidden = _execute(db_session, run, context, payload, "search_articles", {"q": "Outside-only search marker"})
    assert hidden["data"]["articles"] == []
    assert [source["item_id"] for source in payload["sources"]] == [str(research_case["item"].id)]


@pytest.mark.parametrize("arguments", [{"feed_ids": [str(uuid.uuid4())]}, {"limit": True}, {"q": True}])
def test_frozen_search_rejects_scope_changes_and_untyped_arguments(db_session, research_case, arguments):
    run = research_case["run"]
    with pytest.raises(ResearchToolError) as rejected:
        _execute(db_session, run, current_run_context(db_session, run), payload_for_run(run), "search_articles", arguments)
    assert rejected.value.code == "research_tool_arguments_invalid"


def test_frozen_search_obeys_requested_count_and_response_byte_budget(db_session, research_case):
    items = []
    for index in range(8):
        item = _item(db_session, title=f"Bounded source {index} " + "T" * 480, text="Evidence " * 150)
        item.url = f"https://example.test/{index}/" + "a" * 1800
        items.append(item)
    db_session.flush()
    run, context, payload = _new_run(
        db_session, research_case, scope={"item_ids": [item.id for item in items]}, max_sources=8
    )
    result = _execute(db_session, run, context, payload, "search_articles", {"limit": 30})
    rows = result["data"]["articles"]
    assert 0 < len(rows) < len(items)
    assert result["data"]["has_more"] is True
    assert {row["item_id"] for row in rows} <= {str(item.id) for item in items}
    assert len(json.dumps(result, ensure_ascii=True).encode()) <= MAX_TOOL_BYTES
    assert all(len(row["title"]) <= 200 and len(row["summary"]) <= 250 for row in rows)
    one = _execute(db_session, run, context, payload, "search_articles", {"limit": 1})
    assert len(one["data"]["articles"]) == 1 and one["data"]["has_more"] is True


@pytest.mark.parametrize("section_fallback", [False, True])
def test_baseline_report_retains_canonical_pinned_evidence_and_discloses_clipping(db_session, research_case, section_fallback):
    report = _baseline(
        db_session,
        research_case,
        summary=None if section_fallback else "Retained baseline analysis.",
        section="Retained paragraph. " * 300 if section_fallback else "Saved report section.",
    )
    run, context, payload = _new_run(
        db_session, research_case, scope={"q": "no-local-match-" + uuid.uuid4().hex}, baseline=report
    )
    assert payload["sources"] == []
    article = db_session.scalar(select(Article).where(Article.item_id == research_case["item"].id))
    article.text = "Changed live article content must not replace a saved report summary."
    db_session.flush()
    result = _execute(db_session, run, context, payload, "get_report", {"report_id": str(report.id)})
    assert result["data"]["id"] == str(report.id)
    assert result["data"]["editorial_version"] == report.editorial_version
    assert result["canonical_link"] == f"/reporting/{report.id}"
    retain_tool_evidence(payload, name="get_report", arguments={"report_id": str(report.id)}, result=result)
    evidence = payload["evidence"][0]
    assert evidence["key"] == "S1" and evidence["report_id"] == str(report.id)
    assert evidence["url"] == result["canonical_link"]
    assert evidence["source_revision"] == f"report:{report.id}:{report.editorial_version}"
    assert evidence["source_kind"] == "report"
    assert "Changed live article" not in evidence["quote"]
    if section_fallback:
        assert "Retained paragraph." in evidence["quote"] and len(evidence["quote"]) == 4000
        assert payload["evidence_truncation"]["S1"]["truncated"] is True
        assert any("[S1]" in warning for warning in payload["warnings"])
    else:
        assert evidence["quote"] == "Retained baseline analysis."
    validate_research_answer(payload, "The saved baseline supports this finding [S1].")
    save_payload(run, payload)
    report.editorial_version += 1
    db_session.flush()
    with pytest.raises(HTTPException) as changed:
        current_run_context(db_session, run)
    assert changed.value.error_code == "research_source_changed"
    assert payload_for_run(run)["evidence"][0] == evidence


def test_native_report_read_rejects_an_accessible_report_outside_the_selected_baseline(db_session, research_case):
    selected = _baseline(db_session, research_case)
    other = _baseline(db_session, research_case, summary="Accessible but not selected.")
    run, context, payload = _new_run(db_session, research_case, baseline=selected)
    accessible = call_research_read_tool(db_session, context=context, tool_name="get_report", arguments={"report_id": str(other.id)})
    assert accessible["data"]["id"] == str(other.id)
    with pytest.raises(ResearchToolError) as rejected:
        _execute(db_session, run, context, payload, "get_report", {"report_id": str(other.id)})
    assert rejected.value.code == "research_source_not_selected"
    assert payload["evidence"] == []


def test_offline_attack_lookup_retains_citable_evidence_and_honors_retained_source_budget(db_session, research_case):
    run, context, payload = _new_run(db_session, research_case, max_sources=1)
    expected = load_attack_catalog().techniques["T1059"]
    result = _execute(db_session, run, context, payload, "lookup_attack_technique", {"technique_id": expected.id})
    assert result["data"]["technique"] == {"id": expected.id, "name": expected.name, "url": expected.url}
    assert result["canonical_link"] == expected.url
    retain_tool_evidence(payload, name="lookup_attack_technique", arguments={"technique_id": expected.id}, result=result)
    evidence = payload["evidence"][0]
    assert evidence["key"] == "S2" and evidence["source_kind"] == "attack_catalogue"
    assert expected.id in evidence["quote"] and expected.url in evidence["quote"]
    assert re.fullmatch(r"[0-9a-f]{64}", evidence["source_revision"])
    validate_research_answer(payload, "The local catalogue identifies command and scripting interpretation [S2].")
    retain_tool_evidence(payload, name="lookup_attack_technique", arguments={"technique_id": expected.id}, result=result)
    assert payload["evidence"] == [evidence]
    second = _execute(db_session, run, context, payload, "lookup_attack_technique", {"technique_id": "T1105"})
    with pytest.raises(ResearchToolError) as capped:
        retain_tool_evidence(payload, name="lookup_attack_technique", arguments={"technique_id": "T1105"}, result=second)
    assert capped.value.code == "research_source_limit"
    assert payload["evidence"] == [evidence]
    with pytest.raises(ResearchToolError) as ungrounded:
        validate_research_answer(payload, "An unknown citation is not evidence [S999].")
    assert ungrounded.value.code == "research_answer_ungrounded"
