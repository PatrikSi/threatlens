"""Report research uses current authorization and complete revision-pinned pages."""

from datetime import datetime, timedelta, timezone
import uuid

from pydantic import ValidationError
import pytest
from sqlalchemy import event, select

from app.models.article import Article
from app.models.data_policy import UNRESTRICTED_HANDLING_LABEL_ID
from app.models.feed import Feed
from app.models.report import Report
from app.models.report_section import ReportSection
from app.models.report_source_item import ReportSourceItem
from app.schemas.mcp_reads import (
    ReportSectionArguments,
    ReportSourceEvidenceArguments,
    SearchReportsArguments,
)
from app.services.data_access_envelopes import (
    DataAccessSourceInput,
    put_data_access_envelope_sources,
)
from app.services.mcp_read_contracts import (
    MCPReadError,
    decode_bound_cursor,
    encode_bound_cursor,
    json_bytes,
)
from app.services.mcp_read_service import available_read_tools
from app.services.mcp_report_reads import SECTION_SCOPE, SOURCE_SCOPE
from tests.integration.test_data_policy_read_coverage import _enable_enforcement
from tests.integration.test_mcp_read_service import _call, _context, _item
from tests.unit.test_mcp_read_contracts import _context as _cursor_context


def _report(
    db,
    *,
    title="Stored research report",
    text="Frozen evidence.",
    section="Stored section.",
    item=None,
    **values,
):
    now = datetime.now(timezone.utc)
    report = Report(
        title=title,
        status="ready",
        period_start=now - timedelta(days=1),
        period_end=now,
        **values,
    )
    db.add(report)
    db.flush()
    db.add(
        ReportSourceItem(
            report_id=report.id,
            item_id=item.id if item else None,
            citation_key="S1",
            title_snapshot="Retained source",
            feed_name_snapshot="Stored feed",
            url_snapshot="https://example.test/retained",
            first_seen_at_snapshot=now,
            evidence_text=text,
        )
    )
    db.add(
        ReportSection(
            report_id=report.id,
            section_key="summary",
            title="Summary",
            status="ready",
            body_markdown=section,
        )
    )
    db.flush()
    return report


@pytest.mark.parametrize(
    "arguments",
    [
        {"created_from": "2026-01-01"},
        {"created_before": 123},
        {"created_from": "0001-01-01T00:00:00+14:00"},
        {
            "created_from": "2026-01-02T00:00:00Z",
            "created_before": "2026-01-01T00:00:00Z",
        },
        {"limit": True},
        {"limit": "2"},
        {"limit": 51},
        {"q": "x" * 201},
        {"report_type": ""},
        {"status": "published"},
        {"publication_status": "approved-by-ai"},
        {"trigger_source": "arbitrary"},
        {"offset": 20},
    ],
)
def test_report_search_schema_closes_unbounded_or_ambiguous_inputs(arguments):
    with pytest.raises(ValidationError):
        SearchReportsArguments.model_validate(arguments)


@pytest.mark.parametrize(
    "model,key",
    [
        (ReportSourceEvidenceArguments, "citation_key"),
        (ReportSectionArguments, "section_key"),
    ],
)
def test_report_passage_schema_requires_an_exact_report_revision(model, key):
    valid = {"report_id": str(uuid.uuid4()), key: "S1", "editorial_version": 1}
    for changed in (
        {"editorial_version": True},
        {"editorial_version": 0},
        {"text_limit": 16001},
        {key: ""},
        {"offset": 10},
    ):
        with pytest.raises(ValidationError):
            model.model_validate(valid | changed)
    with pytest.raises(ValidationError):
        model.model_validate({"report_id": valid["report_id"], key: "S1"})


def test_report_cursor_versions_and_tool_scopes_cannot_be_substituted():
    context = _cursor_context()
    args = ReportSectionArguments(
        report_id=uuid.uuid4(), section_key="summary", editorial_version=1
    )
    position = {"offset": 1, "revision": "a" * 64}
    cursor = encode_bound_cursor(context, args, position, scope=SECTION_SCOPE)
    continued = args.model_copy(update={"cursor": cursor})
    assert decode_bound_cursor(context, continued, scope=SECTION_SCOPE) == position
    for scope in (SOURCE_SCOPE, None):
        with pytest.raises(MCPReadError) as failure:
            decode_bound_cursor(context, continued, scope=scope)
        assert failure.value.code == "invalid_cursor"
    legacy = encode_bound_cursor(context, args, position)
    assert (
        decode_bound_cursor(context, args.model_copy(update={"cursor": legacy}))
        == position
    )


def test_report_tools_require_report_read_permission_and_keep_existing_tools(
    db_session, seed_users
):
    restricted = _context(
        db_session, seed_users["analyst"], scopes=["read:mcp", "read:items"]
    )
    report_tools = {
        "search_reports",
        "get_report_source_evidence",
        "get_report_section",
    }
    assert report_tools.isdisjoint(available_read_tools(restricted))
    complete = set(available_read_tools(_context(db_session, seed_users["analyst"])))
    assert complete == report_tools | {
        "search_articles",
        "get_article_evidence",
        "get_team_assessment",
        "get_investigation",
        "get_report",
        "get_indicator_assessments",
        "get_hunt_queue",
        "get_reviewed_publications",
        "lookup_attack_technique",
    }
    with pytest.raises(MCPReadError) as failure:
        _call(db_session, restricted, "search_reports", {})
    assert failure.value.code == "access_denied"


def test_search_reports_reuses_library_title_filters_and_exact_id(
    db_session, seed_users
):
    now = datetime.now(timezone.utc)
    wanted = _report(
        db_session,
        title="Ransomware campaign alpha",
        report_type="weekly",
        trigger_source="scheduled",
        publication_status="published",
        created_at=now - timedelta(hours=2),
    )
    _report(
        db_session,
        title="Ransomware campaign beta",
        publication_status="draft",
        created_at=now - timedelta(hours=1),
    )
    context = _context(db_session, seed_users["analyst"])
    result = _call(
        db_session,
        context,
        "search_reports",
        {
            "q": '"ransomware campaign" -beta',
            "publication_status": "published",
            "report_type": "weekly",
            "trigger_source": "scheduled",
            "status": "ready",
            "created_from": (now - timedelta(days=1)).isoformat(),
            "created_before": now.isoformat(),
        },
    )
    assert [row["id"] for row in result["data"]["reports"]] == [str(wanted.id)]
    exact = _call(db_session, context, "search_reports", {"q": str(wanted.id)})
    assert [row["id"] for row in exact["data"]["reports"]] == [str(wanted.id)]
    assert result["data"]["query_basis"] == "report_title_or_exact_report_id"


def test_report_search_byte_trimming_has_no_missing_or_duplicate_rows(
    db_session, seed_users
):
    now = datetime.now(timezone.utc) - timedelta(minutes=1)
    reports = [
        _report(db_session, title="界🧪" * 100, created_at=now) for _ in range(7)
    ]
    context = _context(db_session, seed_users["analyst"])
    seen = []
    args = {"limit": 5}
    first_cursor = None
    for _ in range(20):
        result = _call(
            db_session, context, "search_reports", args, max_response_bytes=4096
        )
        assert len(json_bytes(result)) <= 4096
        seen.extend(row["id"] for row in result["data"]["reports"])
        if not result["next_cursor"]:
            break
        first_cursor = first_cursor or result["next_cursor"]
        args["cursor"] = result["next_cursor"]
    assert set(seen) == {str(report.id) for report in reports}
    assert len(seen) == len(set(seen)) == 7
    for changed in ({"q": "other"}, {"limit": 4}):
        with pytest.raises(MCPReadError) as failure:
            _call(
                db_session,
                context,
                "search_reports",
                {"limit": 5, "cursor": first_cursor, **changed},
            )
        assert failure.value.code == "invalid_cursor"
    with pytest.raises(MCPReadError) as failure:
        _call(
            db_session,
            _context(db_session, seed_users["analyst"]),
            "search_reports",
            {"limit": 5, "cursor": first_cursor},
        )
    assert failure.value.code == "invalid_cursor"


@pytest.mark.parametrize(
    "tool,key,field",
    [
        ("get_report_source_evidence", "citation_key", "evidence_text"),
        ("get_report_section", "section_key", "body_markdown"),
    ],
)
def test_complete_report_passages_survive_unicode_byte_trimming(
    db_session, seed_users, tool, key, field
):
    text = "界🧪z" * 3500
    report = _report(db_session, text=text, section=text)
    context = _context(db_session, seed_users["analyst"])
    args = {
        "report_id": str(report.id),
        key: "S1" if key == "citation_key" else "summary",
        "editorial_version": report.editorial_version,
        "text_limit": 3000,
    }
    collected = ""
    for _ in range(200):
        result = _call(db_session, context, tool, args, max_response_bytes=4096)
        assert len(json_bytes(result)) <= 4096
        assert result["data"]["offset"] == len(collected)
        assert result["data"][field]
        collected += result["data"][field]
        if not result["next_cursor"]:
            assert result["data"]["next_offset"] is None
            break
        assert result["data"]["next_offset"] == len(collected)
        args["cursor"] = result["next_cursor"]
    assert collected == text


def test_report_source_uses_frozen_evidence_and_rejects_replaced_retained_text(
    db_session, seed_users
):
    item = _item(db_session, text="Current article differs.")
    report = _report(db_session, item=item, text="Frozen report evidence. " * 100)
    context = _context(db_session, seed_users["analyst"])
    args = {
        "report_id": str(report.id),
        "citation_key": "S1",
        "editorial_version": report.editorial_version,
        "text_limit": 40,
    }
    result = _call(db_session, context, "get_report_source_evidence", args)
    assert result["data"]["evidence_text"].startswith("Frozen report evidence.")
    article = db_session.scalar(select(Article).where(Article.item_id == item.id))
    article.text = "Changed current article."
    db_session.flush()
    continued = _call(
        db_session,
        context,
        "get_report_source_evidence",
        args | {"cursor": result["next_cursor"]},
    )
    assert continued["data"]["source_revision"] == result["data"]["source_revision"]
    retained = db_session.scalar(
        select(ReportSourceItem).where(ReportSourceItem.report_id == report.id)
    )
    retained.evidence_text = "Different retained evidence. " * 100
    db_session.flush()
    with pytest.raises(MCPReadError) as failure:
        _call(
            db_session,
            context,
            "get_report_source_evidence",
            args | {"cursor": result["next_cursor"]},
        )
    assert failure.value.code == "source_revision_changed"


@pytest.mark.parametrize(
    "tool,key",
    [
        ("get_report_source_evidence", "citation_key"),
        ("get_report_section", "section_key"),
    ],
)
def test_report_passages_reject_editorial_changes_and_other_credentials(
    db_session, seed_users, tool, key
):
    report = _report(db_session, text="Frozen. " * 100, section="Section. " * 100)
    context = _context(db_session, seed_users["analyst"])
    args = {
        "report_id": str(report.id),
        key: "S1" if key == "citation_key" else "summary",
        "editorial_version": report.editorial_version,
        "text_limit": 40,
    }
    result = _call(db_session, context, tool, args)
    with pytest.raises(MCPReadError) as failure:
        _call(
            db_session,
            _context(db_session, seed_users["analyst"]),
            tool,
            args | {"cursor": result["next_cursor"]},
        )
    assert failure.value.code == "invalid_cursor"
    report.editorial_version += 1
    db_session.flush()
    with pytest.raises(MCPReadError) as failure:
        _call(db_session, context, tool, args | {"cursor": result["next_cursor"]})
    assert failure.value.code == "report_revision_changed"


def test_section_digest_and_signed_invalid_positions_fail_safely(
    db_session, seed_users
):
    report = _report(db_session, section="Section body. " * 100)
    context = _context(db_session, seed_users["analyst"])
    args = ReportSectionArguments(
        report_id=report.id,
        section_key="summary",
        editorial_version=report.editorial_version,
        text_limit=40,
    )
    result = _call(
        db_session, context, "get_report_section", args.model_dump(mode="json")
    )
    section = db_session.scalar(
        select(ReportSection).where(ReportSection.report_id == report.id)
    )
    for position in (
        {},
        {"offset": True, "revision": "a" * 64},
        {"offset": -1, "revision": "a" * 64},
        {"offset": 100000001, "revision": "a" * 64},
        {"offset": 1, "revision": "wrong"},
        {"offset": 1, "revision": "a" * 64, "extra": "no"},
    ):
        cursor = encode_bound_cursor(context, args, position, scope=SECTION_SCOPE)
        with pytest.raises(MCPReadError) as failure:
            _call(
                db_session,
                context,
                "get_report_section",
                args.model_dump(mode="json") | {"cursor": cursor},
            )
        assert failure.value.code == "invalid_cursor"
    section.body_markdown = "Changed section body. " * 100
    db_session.flush()
    with pytest.raises(MCPReadError) as failure:
        _call(
            db_session,
            context,
            "get_report_section",
            args.model_dump(mode="json") | {"cursor": result["next_cursor"]},
        )
    assert failure.value.code == "section_revision_changed"


def test_report_research_enforces_live_feed_labels_without_exposing_titles(
    db_session, seed_users, monkeypatch
):
    restricted = _enable_enforcement(db_session, seed_users, monkeypatch)
    item = _item(db_session)
    report = _report(db_session, item=item)
    put_data_access_envelope_sources(
        db_session,
        resource_type="report",
        resource_id=report.id,
        sources=[
            DataAccessSourceInput(
                source_type="item",
                source_id=str(item.id),
                source_version="1",
                source_feed_id=item.feed_id,
                handling_label_id=UNRESTRICTED_HANDLING_LABEL_ID,
                captured_policy_revision=1,
            )
        ],
    )
    db_session.flush()
    feed = db_session.get(Feed, item.feed_id)
    feed.handling_label_id = restricted.id
    db_session.flush()
    context = _context(db_session, seed_users["analyst"])
    assert _call(db_session, context, "search_reports", {})["data"]["reports"] == []
    for tool, key, value in (
        ("get_report_source_evidence", "citation_key", "S1"),
        ("get_report_section", "section_key", "summary"),
    ):
        errors = []
        for report_id in (report.id, uuid.uuid4()):
            with pytest.raises(MCPReadError) as failure:
                _call(
                    db_session,
                    context,
                    tool,
                    {
                        "report_id": str(report_id),
                        key: value,
                        "editorial_version": report.editorial_version,
                    },
                )
            errors.append((failure.value.code, failure.value.message))
        assert errors[0] == errors[1]


def test_report_passage_sql_projects_a_slice_before_materialization(
    db_session, seed_users
):
    report = _report(db_session, text="x" * 1_000_000, section="y" * 1_000_000)
    context = _context(db_session, seed_users["analyst"])
    statements = []

    def record(_connection, _cursor, statement, _parameters, _context, _many):
        if statement.lstrip().startswith("SELECT"):
            statements.append(statement)

    event.listen(db_session.bind, "before_cursor_execute", record)
    try:
        for tool, key, field, value in (
            ("get_report_source_evidence", "citation_key", "evidence_text", "S1"),
            ("get_report_section", "section_key", "body_markdown", "summary"),
        ):
            result = _call(
                db_session,
                context,
                tool,
                {
                    "report_id": str(report.id),
                    key: value,
                    "editorial_version": report.editorial_version,
                    "text_limit": 100,
                },
            )
            assert len(result["data"][field]) == 100
    finally:
        event.remove(db_session.bind, "before_cursor_execute", record)
    assert any(
        "substr(" in statement and "report_source_items.evidence_text" in statement
        for statement in statements
    )
    assert any(
        "substr(" in statement and "report_sections.body_markdown" in statement
        for statement in statements
    )


def test_native_research_reads_use_the_actual_credential_without_mcp_consent(
    db_session, seed_users
):
    from app.models.api_token import ApiToken
    from app.services.mcp_read_service import (
        available_research_read_tools,
        call_research_read_tool,
    )

    item = _item(db_session)
    context = _context(
        db_session, seed_users["analyst"], scopes=["read:research", "read:items"]
    )
    assert "search_articles" in available_research_read_tools(context)
    assert available_read_tools(context) == ()
    result = call_research_read_tool(
        db_session,
        context=context,
        tool_name="get_article_evidence",
        arguments={"item_id": str(item.id)},
    )
    assert result["data"]["item_id"] == str(item.id)
    with pytest.raises(MCPReadError):
        _call(db_session, context, "get_article_evidence", {"item_id": str(item.id)})
    token = db_session.get(ApiToken, context.credential_snapshot.credential_id)
    token.revoked_at = datetime.now(timezone.utc)
    db_session.flush()
    with pytest.raises(MCPReadError) as failure:
        call_research_read_tool(
            db_session,
            context=context,
            tool_name="get_article_evidence",
            arguments={"item_id": str(item.id)},
        )
    assert failure.value.code == "access_denied"


def test_article_filters_share_export_semantics_and_bind_continuations(
    db_session, seed_users
):
    from app.models.item_classification import ItemClassification
    from app.models.item_ai_enrichment import ItemAIEnrichment
    from app.models.ioc import IOC, ItemIOC
    from app.models.tag import Tag, ItemTag

    wanted, other = _item(db_session), _item(db_session, text="")
    tag1, tag2 = Tag(name="a-" + uuid.uuid4().hex), Tag(name="b-" + uuid.uuid4().hex)
    indicator = IOC(
        type="domain", value_raw="filter.example", value_norm="filter.example"
    )
    db_session.add_all([tag1, tag2, indicator])
    db_session.flush()
    db_session.add_all(
        [
            ItemClassification(
                item_id=wanted.id, primary_category="malware", source_hash="a" * 64
            ),
            ItemAIEnrichment(
                item_id=wanted.id,
                status="ready",
                relevance_score=0.85,
                relevance_label="high",
            ),
            ItemTag(item_id=wanted.id, tag_id=tag1.id),
            ItemTag(item_id=wanted.id, tag_id=tag2.id),
            ItemTag(item_id=other.id, tag_id=tag1.id),
            ItemIOC(item_id=wanted.id, ioc_id=indicator.id),
        ]
    )
    db_session.flush()
    context = _context(db_session, seed_users["analyst"])
    args = {
        "feed_ids": [str(wanted.feed_id), str(other.feed_id)],
        "tag_ids": [str(tag1.id), str(tag2.id)],
        "tags_mode": "all",
        "classifications": [" Malware "],
        "ai_relevance_labels": ["high"],
        "ai_score_min": 0.8,
        "ai_score_max": 0.9,
        "has_article_text": True,
        "has_iocs": True,
    }
    result = _call(db_session, context, "search_articles", args)
    assert [row["item_id"] for row in result["data"]["articles"]] == [str(wanted.id)]
    empty = _call(
        db_session,
        context,
        "search_articles",
        {"has_article_text": False, "has_iocs": False},
    )
    assert [row["item_id"] for row in empty["data"]["articles"]] == [str(other.id)]
    page = _call(
        db_session, context, "search_articles", {"tag_ids": [str(tag1.id)], "limit": 1}
    )
    with pytest.raises(MCPReadError) as failure:
        _call(
            db_session,
            context,
            "search_articles",
            {"tag_ids": [str(tag2.id)], "limit": 1, "cursor": page["next_cursor"]},
        )
    assert failure.value.code == "invalid_cursor"
