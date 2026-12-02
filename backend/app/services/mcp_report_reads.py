"""Bounded MCP adapters for stored report discovery and revision-pinned passages."""

from __future__ import annotations

from datetime import datetime

from pydantic import BaseModel, ConfigDict, Field, ValidationError
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.core.api_errors import ApiHTTPException
from app.models.report import Report
from app.models.report_section import ReportSection
from app.schemas.mcp_reads import (
    MCPReadResult,
    ReportSectionArguments,
    ReportSourceEvidenceArguments,
    SearchReportsArguments,
)
from app.schemas.report_library import ReportLibraryFilters
from app.services.data_access_envelopes import DATA_ACCESS_RESOURCE_REPORT
from app.services.mcp_read_contracts import (
    MCPReadContext,
    MCPReadError,
    bounded_result,
    decode_bound_cursor,
    encode_bound_cursor,
)
from app.services.report_evidence_reads import retained_source_evidence
from app.services.report_library import (
    ReportLibraryCursorError,
    _Cursor,
    _encode,
    _scope,
    list_report_library_page,
)
from app.services.report_read_access import get_accessible_report

SEARCH_SCOPE = "search_reports:v1"
SOURCE_SCOPE = "get_report_source_evidence:v1"
SECTION_SCOPE = "get_report_section:v1"


class _TextPosition(BaseModel):
    model_config = ConfigDict(extra="forbid")
    offset: int = Field(ge=0, le=100_000_000, strict=True)
    revision: str = Field(pattern=r"^[0-9a-f]{64}$", strict=True)


class _SearchPosition(BaseModel):
    model_config = ConfigDict(extra="forbid")
    library_cursor: str = Field(min_length=1, max_length=2048, strict=True)


def _position(context, args, *, scope):
    value = decode_bound_cursor(context, args, scope=scope)
    if value is None:
        return None
    try:
        model = _SearchPosition if scope == SEARCH_SCOPE else _TextPosition
        return model.model_validate(value)
    except ValidationError as exc:
        raise MCPReadError(
            "invalid_cursor", "Invalid report continuation position."
        ) from exc


def _report(db, context, report_id, *, fields=()):
    from app.services.mcp_read_service import _bounded_egress, _missing

    report = get_accessible_report(
        db,
        report_id=report_id,
        data_access=context.data_access,
        read_lock=True,
        load_fields=(
            Report.id,
            Report.editorial_version,
            Report.updated_at,
            Report.status,
            Report.publication_status,
            *fields,
        ),
    )
    if report is None:
        raise _missing()
    _bounded_egress(db, context, DATA_ACCESS_RESOURCE_REPORT, report.id)
    return report


def _require_revision(report, version):
    if report.editorial_version != version:
        raise MCPReadError(
            "report_revision_changed",
            "The report changed. Read the report again and restart pagination with its current editorial_version.",
        )


def _filters(args):
    return ReportLibraryFilters.model_validate(
        args.model_dump(
            exclude={"cursor", "limit"},
            exclude_none=True,
        )
        | {"q": (args.q or "").strip()}
    )


def _search_cursor(context, args, *, snapshot, last):
    # Keep report-library keyset ordering and scope in its existing typed cursor.
    library_cursor = _encode(
        _Cursor(
            as_of=snapshot,
            before=last["created_at"],
            before_id=last["id"],
            scope=_scope(_filters(args), context.data_access),
        )
    )
    return encode_bound_cursor(
        context, args, {"library_cursor": library_cursor}, scope=SEARCH_SCOPE
    )


def search_reports(
    db: Session, context: MCPReadContext, args: SearchReportsArguments, base: str
) -> MCPReadResult:
    from app.services.mcp_read_service import _result

    position = _position(context, args, scope=SEARCH_SCOPE)
    try:
        page = list_report_library_page(
            db,
            filters=_filters(args),
            data_access=context.data_access,
            cursor=position.library_cursor if position else None,
            limit=args.limit,
        )
    except ReportLibraryCursorError as exc:
        raise MCPReadError(
            "invalid_cursor",
            "The report cursor is invalid. Restart from the first page.",
        ) from exc
    reports = []
    fields = (
        Report.title,
        Report.report_type,
        Report.status,
        Report.publication_status,
        Report.created_at,
        Report.generated_at,
        Report.period_start,
        Report.period_end,
        Report.source_count,
        Report.included_source_count,
    )
    for item in page.items:
        try:
            report = _report(
                db,
                context,
                item.id,
                fields=fields,
            )
        except MCPReadError as exc:
            if exc.code != "not_found":
                raise
            # The library envelope and live feed authorization are complementary.
            # A reclassified source must not expose even a stored report title.
            continue
        reports.append(
            {
                name: getattr(report, name)
                for name in (
                    "id",
                    "title",
                    "report_type",
                    "status",
                    "publication_status",
                    "created_at",
                    "generated_at",
                    "updated_at",
                    "editorial_version",
                    "period_start",
                    "period_end",
                    "source_count",
                    "included_source_count",
                )
            }
            | {"canonical_link": f"{base}/reporting/{report.id}"}
        )
    cursor = (
        encode_bound_cursor(
            context, args, {"library_cursor": page.next_cursor}, scope=SEARCH_SCOPE
        )
        if page.next_cursor
        else None
    )
    return _result(
        context,
        data={
            "reports": reports,
            "has_more": bool(cursor),
            "date_basis": "created_at",
            "order": "created_at_desc,id_desc",
            "query_basis": "report_title_or_exact_report_id",
        },
        link=f"{base}/reporting",
        kind="report_search",
        freshness={"search_snapshot_at": page.as_of.isoformat()},
        next_cursor=cursor,
    )


def read_report_source_evidence(
    db: Session, context: MCPReadContext, args: ReportSourceEvidenceArguments, base: str
) -> MCPReadResult:
    from app.services.mcp_read_service import _result

    position = _position(context, args, scope=SOURCE_SCOPE)
    report = _report(db, context, args.report_id)
    _require_revision(report, args.editorial_version)
    try:
        page = retained_source_evidence(
            db,
            report=report,
            citation_key=args.citation_key,
            editorial_version=args.editorial_version,
            offset=position.offset if position else 0,
            limit=args.text_limit,
            source_revision=position.revision if position else None,
        )
    except ApiHTTPException as exc:
        if exc.error_code == "report_evidence_revision_changed":
            raise MCPReadError(
                "source_revision_changed",
                "The retained report evidence changed. Restart pagination to avoid mixing revisions.",
            ) from exc
        if exc.error_code == "report_evidence_offset_invalid":
            raise MCPReadError(
                "invalid_cursor", "Invalid report evidence position."
            ) from exc
        raise
    data = page.model_dump(mode="json") | {
        "report_status": report.status,
        "publication_status": report.publication_status,
    }
    return _result(
        context,
        data=data,
        link=f"{base}/reporting/{report.id}",
        kind="report_source_evidence",
        fields=("data.evidence_text",) if page.next_offset is not None else (),
        freshness={
            "editorial_version": report.editorial_version,
            "source_revision": page.source_revision,
            "report_updated_at": report.updated_at,
            "evidence_basis": "retained_report_source",
        },
    )


def read_report_section(
    db: Session, context: MCPReadContext, args: ReportSectionArguments, base: str
) -> MCPReadResult:
    from app.services.mcp_read_service import _missing, _result

    position = _position(context, args, scope=SECTION_SCOPE)
    report = _report(db, context, args.report_id)
    _require_revision(report, args.editorial_version)
    offset = position.offset if position else 0
    body = func.coalesce(ReportSection.body_markdown, "")
    row = db.execute(
        select(
            ReportSection.section_key,
            ReportSection.title,
            ReportSection.status,
            ReportSection.updated_at,
            func.substr(body, offset + 1, args.text_limit).label("body_markdown"),
            func.char_length(body).label("total_characters"),
            func.encode(func.sha256(func.convert_to(body, "UTF8")), "hex").label(
                "section_revision"
            ),
        )
        .where(
            ReportSection.report_id == report.id,
            ReportSection.section_key == args.section_key,
        )
        .with_for_update(read=True, of=ReportSection)
    ).one_or_none()
    if row is None:
        raise _missing()
    if position and position.revision != row.section_revision:
        raise MCPReadError(
            "section_revision_changed",
            "The report section changed. Restart pagination to avoid mixing revisions.",
        )
    if offset > row.total_characters:
        raise MCPReadError("invalid_cursor", "Invalid report section position.")
    end = offset + len(row.body_markdown)
    return _result(
        context,
        data={
            "report_id": report.id,
            "editorial_version": report.editorial_version,
            "report_status": report.status,
            "publication_status": report.publication_status,
            **dict(row._mapping),
            "offset": offset,
            "next_offset": end if end < row.total_characters else None,
        },
        link=f"{base}/reporting/{report.id}",
        kind="report_section",
        fields=("data.body_markdown",) if end < row.total_characters else (),
        freshness={
            "editorial_version": report.editorial_version,
            "section_revision": row.section_revision,
            "section_updated_at": row.updated_at,
            "report_updated_at": report.updated_at,
        },
    )


def finalize_report_read(context, args, tool_name, result, *, max_bytes):
    """Advance only over the exact rows or Unicode characters actually delivered."""
    bounded = bounded_result(result, max_bytes=max_bytes)
    if tool_name == "search_reports":
        previous_count = len(result.data["reports"])
        while len(bounded["data"]["reports"]) < previous_count:
            previous_count = len(bounded["data"]["reports"])
            bounded["data"]["has_more"] = True
            bounded["next_cursor"] = _search_cursor(
                context,
                args,
                snapshot=datetime.fromisoformat(
                    bounded["freshness"]["search_snapshot_at"]
                ),
                last=bounded["data"]["reports"][-1],
            )
            bounded = bounded_result(
                MCPReadResult.model_validate(bounded), max_bytes=max_bytes
            )
        return bounded
    field, revision, scope = (
        ("evidence_text", "source_revision", SOURCE_SCOPE)
        if tool_name == "get_report_source_evidence"
        else ("body_markdown", "section_revision", SECTION_SCOPE)
    )
    while True:
        data = bounded["data"]
        end = data["offset"] + len(data[field])
        more = end < data["total_characters"]
        data["next_offset"] = end if more else None
        bounded["next_cursor"] = (
            encode_bound_cursor(
                context, args, {"offset": end, "revision": data[revision]}, scope=scope
            )
            if more
            else None
        )
        new = bounded_result(MCPReadResult.model_validate(bounded), max_bytes=max_bytes)
        if new["data"][field] == data[field]:
            return new
        bounded = new
