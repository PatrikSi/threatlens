"""Explicit MCP command acceptance; never run through retained read dispatch."""

from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.models.api_token import ApiToken
from app.models.user import User
from app.schemas.mcp_commands import (
    GenerateReportDraftArguments,
    PreviewReportGenerationArguments,
    ReportGenerationArguments,
)
from app.services.mcp_access import authorize_mcp_read_context
from app.services.mcp_read_contracts import MCPReadError, bounded_result
from app.services.report_command_authority import capture_report_command_authority


COMMAND_PERMISSIONS = {
    "preview_report_generation": (
        "read:mcp",
        "write:mcp",
        "read:items",
        "read:reports",
        "write:reports",
    ),
    "generate_report_draft": (
        "read:mcp",
        "write:mcp",
        "read:items",
        "read:reports",
        "write:reports",
    ),
    "get_report_generation": ("read:mcp", "write:mcp", "read:reports"),
}
COMMAND_ARGUMENTS = {
    "preview_report_generation": PreviewReportGenerationArguments,
    "generate_report_draft": GenerateReportDraftArguments,
    "get_report_generation": ReportGenerationArguments,
}
COMMAND_DESCRIPTIONS = {
    "preview_report_generation": "Preview bounded stored sources and context estimates for a reviewed report draft. Does not call a model or queue work; requires explicit MCP command consent.",
    "generate_report_draft": "Queue a human-reviewed report draft using existing workers. May incur configured model usage. Requires an explicit user request and a stable idempotency_key UUID; retry with the same key and exact report intent. Never publishes or delivers the report.",
    "get_report_generation": "Read bounded status for a report command created with this exact user credential and client. Requires the report_id and task_run_id returned by generate_report_draft. Does not retry or publish work.",
}


def available_command_tools(context):
    if not get_settings().mcp_report_commands_enabled or not isinstance(
        context.principal, User
    ):
        return ()
    if "write:mcp" not in (context.authorization.credential_grants or ()):
        return ()
    return tuple(
        name
        for name, permissions in COMMAND_PERMISSIONS.items()
        if all(context.authorization.has(permission) for permission in permissions)
    )


def authorize_mcp_command_context(db, context, tool_name):
    if tool_name not in available_command_tools(context):
        raise MCPReadError(
            "tool_unavailable", "This report command is unavailable to this credential."
        )
    authorize_mcp_read_context(
        db, context, required_permissions=COMMAND_PERMISSIONS[tool_name]
    )
    token = db.get(ApiToken, context.credential_snapshot.credential_id)
    if token is None or "write:mcp" not in (token.scopes or ()):
        raise MCPReadError(
            "access_denied",
            "Report commands require a literal write:mcp credential scope.",
        )


def _authority(db, context, name):
    authorize_mcp_command_context(db, context, name)
    return capture_report_command_authority(
        db,
        authorization=context.authorization,
        data_access=context.data_access,
        credential_kind=context.credential_snapshot.credential_kind,
        credential_id=context.credential_snapshot.credential_id,
        required_permissions=COMMAND_PERMISSIONS[name],
    )


def call_mcp_command(
    db: Session,
    *,
    context,
    tool_name,
    arguments,
    max_response_bytes,
    canonical_base_url="",
):
    from app.services.mcp_read_service import _bounded_egress, _result
    from app.services.report_commands import (
        _active_reporting_settings,
        queue_report_command,
    )
    from app.services.report_sources import (
        build_report_source_plan,
        filters_for_report_period,
        report_preview_from_plan,
    )
    from app.services.report_command_authority import authorize_report_command_status

    args = COMMAND_ARGUMENTS[tool_name].model_validate(arguments)
    authority = _authority(db, context, tool_name)
    base = canonical_base_url.rstrip("/")
    if tool_name == "preview_report_generation":
        payload = args.report
        filters = filters_for_report_period(
            payload.filters,
            period_start=payload.period_start,
            period_end=payload.period_end,
        )
        plan = build_report_source_plan(
            db,
            user_id=context.principal.id,
            filters=filters,
            excluded_item_ids=payload.excluded_item_ids,
            prompt=payload.prompt,
            sections=payload.sections,
            active=_active_reporting_settings(db),
            data_access=context.data_access,
        )
        data = report_preview_from_plan(plan, preview_limit=10).model_dump(mode="json")
        data.update(review_required=True, delivery_requested=False)
        result = _result(
            context,
            data=data,
            link=f"{base}/reporting",
            kind="report_generation_preview",
        )
    else:
        created = False
        if tool_name == "generate_report_draft":
            accepted = queue_report_command(
                db,
                principal=context.principal,
                authorization=context.authorization,
                data_access=context.data_access,
                payload=args.report,
                idempotency_key=str(args.idempotency_key),
                initiating_authority=authority,
                force_review=True,
                no_delivery=True,
            )
            report, run, created = accepted.report, accepted.task_run, accepted.created
        else:
            report, run = authorize_report_command_status(
                db,
                report_id=args.report_id,
                run_id=args.task_run_id,
                authority=authority,
            )
        _bounded_egress(db, context, "report", report.id)
        result = _result(
            context,
            data={
                "report_id": report.id,
                "task_run_id": run.id,
                "created": created,
                "report_status": report.status,
                "generation_status": run.status,
                "generation_stage": report.generation_stage,
                "publication_status": report.publication_status,
                "review_required": report.review_required,
                "delivery_requested": report.delivery_requested,
                "editorial_version": report.editorial_version,
                "started_at": run.started_at,
                "finished_at": run.finished_at,
                "dispatch_pending": run.dispatch_published_at is None
                and run.status == "queued",
            },
            link=f"{base}/reporting/{report.id}",
            kind="report_generation",
            freshness={"updated_at": report.updated_at},
        )
    return bounded_result(result, max_bytes=max_response_bytes)
