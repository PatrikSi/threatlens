"""Explicit administration and run-bound approval of outbound MCP read tools."""

from datetime import datetime, timezone
import uuid

from sqlalchemy import func, select

from app.core.config import get_settings
from app.core.connector_origins import http_connector_allowed
from app.core.api_errors import ApiHTTPException
from app.models.data_policy import (
    DataAccessEnvelope,
    DataAccessEnvelopeSource,
    HandlingLabel,
    UNRESTRICTED_HANDLING_LABEL_ID,
)
from app.models.feed import Feed
from app.models.item import Item
from app.models.report import Report
from app.models.research import ResearchConnector, ResearchConnectorTool
from app.schemas.research_connectors import (
    ResearchConnectorList,
    ResearchConnectorView,
    ResearchConnectorToolView,
)
from app.services.data_access_policy import handling_label_access_predicate
from app.services.export_job_access import load_export_sources
from app.services.research_access import digest
from app.services.research_mcp_client import research_mcp_connection
from app.services.research_mcp_schema import check_schema, validate_arguments
from app.services.secret_storage import decrypt_json, encrypt_json, is_encrypted_json


class ResearchConnectorError(ApiHTTPException):
    def __init__(self, code, message, status_code=409):
        self.code, self.status_code = code, status_code
        self.message = message
        super().__init__(status_code=status_code, error_code=code, detail=message)

    def __str__(self):
        return self.message


def fail(code, message, status=409):
    raise ResearchConnectorError(code, message, status)


def _enabled():
    if not get_settings().research_external_mcp_enabled:
        fail("research_external_disabled", "External MCP research is disabled.", 403)


def _connector(db, identifier, *, write=False):
    result = db.scalar(
        select(ResearchConnector)
        .where(ResearchConnector.id == identifier)
        .with_for_update(read=not write)
        .execution_options(populate_existing=True)
    )
    if result is None:
        fail("research_connector_not_found", "Research connector is unavailable.", 404)
    return result


def _tools(db, connector_id, *, write=False, current_revision=None):
    statement = select(ResearchConnectorTool).where(
        ResearchConnectorTool.connector_id == connector_id
    )
    if current_revision is not None:
        statement = statement.where(
            ResearchConnectorTool.connector_revision == current_revision
        )
    rows = list(
        db.scalars(
            statement.order_by(ResearchConnectorTool.name)
            .limit(1001)
            .with_for_update(read=not write)
        )
    )
    if len(rows) > 1000 or (current_revision is not None and len(rows) > 50):
        fail(
            "research_connector_history_limit",
            "The retained connector catalogue exceeds its supported bounds.",
            422,
        )
    return rows


def _destination_allowed(connector):
    return http_connector_allowed(get_settings().outbound_connector_origins_json, "research_mcp", connector.endpoint)


def _credential(connector):
    if not _destination_allowed(connector):
        fail("research_destination_denied", "MCP endpoint blocked by the server connector destination policy.", 403)
    if connector.credential_encrypted is None:
        return None
    try:
        if not is_encrypted_json(connector.credential_encrypted):
            raise ValueError("credential encryption")
        value = decrypt_json(connector.credential_encrypted)
        if (
            not isinstance(value, dict)
            or set(value) != {"version", "endpoint", "token"}
            or value["version"] != 1
            or value["endpoint"] != connector.endpoint
            or not isinstance(value["token"], str)
            or not 1 <= len(value["token"]) <= 4096
            or any(ord(char) < 33 or ord(char) > 126 for char in value["token"])
        ):
            raise ValueError("credential")
        return value["token"]
    except Exception as exc:
        raise ResearchConnectorError(
            "research_connector_credential_unavailable",
            "Stored connector credentials are unavailable. Replace them before use.",
            409,
        ) from exc


def _credential_write(connector, payload):
    if payload.clear_credential:
        connector.credential_encrypted = None
    elif payload.credential is not None:
        connector.credential_encrypted = encrypt_json(
            {
                "version": 1,
                "endpoint": payload.endpoint,
                "token": payload.credential.get_secret_value(),
            }
        )
    elif (
        connector.credential_encrypted is not None
        and connector.endpoint != payload.endpoint
    ):
        fail(
            "research_connector_credential_origin_changed",
            "Replace or clear the credential when changing its endpoint.",
            422,
        )


def _labels(db, labels):
    if labels and len(
        set(
            db.scalars(
                select(HandlingLabel.id).where(
                    HandlingLabel.id.in_(labels), HandlingLabel.is_active.is_(True)
                )
            )
        )
    ) != len(labels):
        fail(
            "research_connector_labels_invalid",
            "Choose current active handling labels.",
            422,
        )


def _invalidate(tools):
    for tool in tools:
        tool.approved = False
        tool.approval_revision += 1
        tool.approved_by_user_id = None
        tool.approved_at = None


def approval_block_reason(tool):
    try:
        definition = tool.definition_json
        if (
            not isinstance(definition, dict)
            or digest(definition) != tool.schema_digest
            or definition.get("inputSchema") != tool.input_schema
        ):
            return "The retained discovery definition is unavailable; discover again."
        annotations = definition.get("annotations", {})
        if (
            annotations.get("readOnlyHint") is not True
            or annotations.get("destructiveHint") is True
        ):
            return "The server must declare a non-destructive read tool; declaration alone does not grant approval."
        check_schema(tool.input_schema)
        if "outputSchema" in definition:
            check_schema(definition["outputSchema"])
    except Exception:
        return "The tool schema is outside the supported bounded schema subset."
    return None


def connector_view(db, connector):
    credential_error = None
    try:
        _credential(connector)
    except ResearchConnectorError as exc:
        credential_error = (
            exc.message if exc.code == "research_destination_denied"
            else "Stored credential is unavailable. Replace or clear it."
        )
    return ResearchConnectorView(
        id=connector.id,
        name=connector.name,
        endpoint=connector.endpoint,
        enabled=connector.enabled,
        protocol_version=connector.protocol_version,
        revision=connector.revision,
        allowed_label_ids=connector.allowed_label_ids,
        result_handling_label_id=connector.result_handling_label_id,
        credential_configured=connector.credential_encrypted is not None,
        credential_error=credential_error,
        created_at=connector.created_at,
        updated_at=connector.updated_at,
        tools=[
            ResearchConnectorToolView(
                id=tool.id,
                name=tool.name,
                description=tool.description,
                input_schema=tool.input_schema,
                definition=tool.definition_json,
                schema_digest=tool.schema_digest,
                connector_revision=tool.connector_revision,
                approval_revision=tool.approval_revision,
                approved=tool.approved,
                approved_by_user_id=tool.approved_by_user_id,
                approved_at=tool.approved_at,
                approval_block_reason=approval_block_reason(tool),
                read_only_hint=tool.definition_json.get("annotations", {}).get(
                    "readOnlyHint"
                )
                is True,
            )
            for tool in _tools(db, connector.id, current_revision=connector.revision)
        ],
    )


def list_connectors(db, *, limit=25, offset=0):
    rows = db.scalars(
        select(ResearchConnector)
        .order_by(ResearchConnector.created_at.desc(), ResearchConnector.id.desc())
        .limit(limit)
        .offset(offset)
    ).all()
    return ResearchConnectorList(
        items=[connector_view(db, row) for row in rows],
        total=db.scalar(select(func.count()).select_from(ResearchConnector)),
        limit=limit,
        offset=offset,
    )


def create_connector(db, *, payload, actor_id):
    _labels(
        db,
        list(
            dict.fromkeys(
                [*payload.allowed_label_ids, payload.result_handling_label_id]
            )
        ),
    )
    connector = ResearchConnector(
        name=payload.name,
        endpoint=payload.endpoint,
        enabled=payload.enabled,
        protocol_version=payload.protocol_version,
        allowed_label_ids=[str(value) for value in payload.allowed_label_ids],
        result_handling_label_id=payload.result_handling_label_id,
        revision=1,
        created_by_user_id=actor_id,
    )
    _credential_write(connector, payload)
    db.add(connector)
    db.flush()
    return connector


def lock_connector_policy(db):
    # Take the exclusive policy fence BEFORE credential authorization acquires
    # its shared fence. This avoids shared-to-exclusive upgrades between admins.
    from app.services.data_access_policy import _lock_policy_state

    return _lock_policy_state(db)


def update_connector(db, *, identifier, payload):
    policy = lock_connector_policy(db)
    connector = _connector(db, identifier, write=True)
    if connector.revision != payload.revision:
        fail(
            "research_connector_revision_changed",
            "The connector changed. Reload it before saving.",
        )
    _labels(
        db,
        list(
            dict.fromkeys(
                [*payload.allowed_label_ids, payload.result_handling_label_id]
            )
        ),
    )
    _credential_write(connector, payload)
    connector.name, connector.endpoint, connector.enabled = (
        payload.name,
        payload.endpoint,
        payload.enabled,
    )
    connector.allowed_label_ids = [str(value) for value in payload.allowed_label_ids]
    if connector.result_handling_label_id != payload.result_handling_label_id:
        # All derived artifact responses fence this revision after selection.
        # A concurrent reclassification must invalidate a stale selection.
        policy.revision += 1
    connector.result_handling_label_id = payload.result_handling_label_id
    connector.protocol_version = payload.protocol_version
    connector.revision += 1
    connector.updated_at = datetime.now(timezone.utc)
    _invalidate(_tools(db, connector.id, write=True))
    db.flush()
    return connector


def discover_connector(db, *, identifier, revision):
    _enabled()
    connector = _connector(db, identifier, write=True)
    if connector.revision != revision:
        fail(
            "research_connector_revision_changed",
            "The connector changed. Reload it before discovery.",
        )
    try:
        with research_mcp_connection(
            endpoint=connector.endpoint,
            credential=_credential(connector),
            protocol_version=connector.protocol_version,
        ) as remote:
            definitions = remote.list_tools()
    except ResearchConnectorError:
        raise
    except Exception as exc:
        raise ResearchConnectorError(
            "research_remote_unavailable",
            "Discovery failed within the approved transport limits. Check the endpoint and credential.",
            502,
        ) from exc
    tools = _tools(db, connector.id, write=True)
    new_names = {definition["name"] for definition in definitions} - {
        tool.name for tool in tools
    }
    if len(tools) + len(new_names) > 1000:
        fail(
            "research_connector_history_limit",
            "This connector reached its retained tool-history limit. Configure a new connector for a different catalogue.",
            422,
        )
    _invalidate(tools)
    connector.revision += 1
    connector.updated_at = datetime.now(timezone.utc)
    existing = {tool.name: tool for tool in tools}
    for definition in definitions:
        tool = existing.get(definition["name"])
        if tool is None:
            tool = ResearchConnectorTool(
                connector_id=connector.id,
                name=definition["name"],
                approval_revision=1,
                approved=False,
            )
            db.add(tool)
        tool.description = definition["description"]
        tool.input_schema = definition["inputSchema"]
        tool.definition_json = definition
        tool.schema_digest = digest(definition)
        tool.connector_revision = connector.revision
    # Removed names remain unapproved historical records and cannot be selected.
    db.flush()
    return connector


def approve_tool(db, *, identifier, tool_id, payload, actor_id):
    connector = _connector(db, identifier, write=True)
    tool = db.scalar(
        select(ResearchConnectorTool)
        .where(
            ResearchConnectorTool.id == tool_id,
            ResearchConnectorTool.connector_id == connector.id,
        )
        .with_for_update()
    )
    if tool is None:
        fail("research_tool_not_found", "Research tool is unavailable.", 404)
    if (
        connector.revision != payload.connector_revision
        or tool.approval_revision != payload.expected_approval_revision
        or tool.connector_revision != connector.revision
        or tool.schema_digest != payload.schema_digest
    ):
        fail(
            "research_tool_changed",
            "The discovered tool changed. Reload and review its current schema.",
        )
    if payload.approved:
        if not payload.read_only_confirmed:
            fail(
                "research_read_confirmation_required",
                "Explicitly confirm this exact tool performs only approved reads.",
                422,
            )
        reason = approval_block_reason(tool)
        if reason:
            fail("research_tool_schema_unsupported", reason, 422)
    tool.approved = payload.approved
    tool.approval_revision += 1
    tool.approved_by_user_id = actor_id if payload.approved else None
    tool.approved_at = datetime.now(timezone.utc) if payload.approved else None
    db.flush()
    return connector


def _source_labels(db, source_ids, access):
    identifiers = sorted(set(source_ids))
    if len(identifiers) > 100:
        fail(
            "research_external_source_limit",
            "External disclosure exceeds the selected-source limit.",
            422,
        )
    rows = db.execute(
        select(Item.id, Feed.handling_label_id)
        .join(Feed, Feed.id == Item.feed_id)
        .where(
            Item.id.in_(identifiers),
            handling_label_access_predicate(Feed.handling_label_id, access),
        )
    ).all()
    if len(rows) != len(identifiers):
        fail(
            "research_external_source_denied",
            "Selected sources are unavailable for external disclosure.",
            403,
        )
    return {str(row.handling_label_id) for row in rows}


def _authorized_tool(db, tool_id, *, data_access):
    connector_id = db.scalar(
        select(ResearchConnectorTool.connector_id).where(
            ResearchConnectorTool.id == tool_id
        )
    )
    connector = _connector(db, connector_id)
    tool = db.scalar(
        select(ResearchConnectorTool)
        .where(ResearchConnectorTool.id == tool_id)
        .with_for_update(read=True)
        .execution_options(populate_existing=True)
    )
    if (
        tool is None
        or not connector.enabled
        or not _destination_allowed(connector)
        or not tool.approved
        or tool.connector_revision != connector.revision
        or approval_block_reason(tool)
    ):
        fail(
            "research_tool_unavailable",
            "The selected tool is unavailable or requires new approval.",
            403,
        )
    if not connector.allowed_label_ids:
        fail(
            "research_external_labels_denied",
            "The connector has no approved disclosure labels.",
            403,
        )
    _labels(db, [connector.result_handling_label_id])
    if not data_access.allows(connector.result_handling_label_id):
        fail(
            "research_result_label_denied",
            "Current handling access does not permit this connector's declared result classification.",
            403,
        )
    return connector, tool


def _grant(connector, tool, *, scope):
    return {
        "connector_id": str(connector.id),
        "protocol_version": connector.protocol_version,
        "connector_revision": connector.revision,
        "approval_revision": tool.approval_revision,
        "schema_digest": tool.schema_digest,
        "name": tool.name,
        "result_handling_label_id": str(connector.result_handling_label_id),
        "source_scope_digest": scope,
    }


def _scope(source_ids, report_ids):
    return digest(
        {
            "sources": sorted(str(value) for value in source_ids),
            "reports": sorted(str(value) for value in report_ids),
        }
    )


def _report_labels(db, report_ids, access):
    from types import SimpleNamespace
    from app.services.mcp_read_service import _bounded_egress
    from app.services.report_read_access import get_accessible_report

    labels = set()
    if len(report_ids) > 5:
        fail(
            "research_external_source_limit",
            "External disclosure exceeds the baseline report limit.",
            422,
        )
    for identifier in report_ids:
        if (
            get_accessible_report(
                db,
                report_id=identifier,
                data_access=access,
                read_lock=True,
                load_fields=(Report.id,),
            )
            is None
        ):
            fail(
                "research_external_labels_denied",
                "Baseline report is unavailable for external disclosure.",
                403,
            )
        _bounded_egress(db, SimpleNamespace(data_access=access), "report", identifier)
        rows = db.execute(
            select(
                DataAccessEnvelopeSource.handling_label_id,
                Feed.handling_label_id.label("current_label"),
            )
            .join(
                DataAccessEnvelope,
                DataAccessEnvelope.id == DataAccessEnvelopeSource.envelope_id,
            )
            .outerjoin(Feed, Feed.id == DataAccessEnvelopeSource.source_feed_id)
            .where(
                DataAccessEnvelope.resource_type == "report",
                DataAccessEnvelope.resource_id == identifier,
            )
            .limit(1001)
        ).all()
        if not rows or len(rows) > 1000:
            fail(
                "research_external_labels_denied",
                "Baseline report provenance is unavailable for bounded external disclosure.",
                403,
            )
        labels.update(str(row.handling_label_id) for row in rows)
        labels.update(
            str(row.current_label) for row in rows if row.current_label is not None
        )
    return labels


def capture_research_tool_grants(
    db, *, tool_ids, data_access, source_ids, report_ids=()
):
    if not tool_ids:
        return {}
    _enabled()
    if len(set(tool_ids)) != len(tool_ids) or len(tool_ids) > 8:
        fail(
            "research_external_tool_limit",
            "Select at most eight distinct approved tools.",
            422,
        )
    labels = _source_labels(db, source_ids, data_access)
    labels.update(_report_labels(db, report_ids, data_access))
    if not source_ids and not report_ids:
        labels.update(_question_only_labels(data_access))
    selected = [
        (identifier, *_authorized_tool(db, identifier, data_access=data_access))
        for identifier in sorted(tool_ids)
    ]
    # Any selected result may be used in a later call's arguments, including a
    # repeat call to the same tool. Every destination must permit every floor.
    labels.update(
        str(connector.result_handling_label_id) for _, connector, _ in selected
    )
    grants = {}
    for identifier, connector, tool in selected:
        if not labels <= set(connector.allowed_label_ids):
            fail(
                "research_external_labels_denied",
                "Selected sources or tool results exceed this connector's approved handling labels.",
                403,
            )
        grants[str(identifier)] = _grant(
            connector, tool, scope=_scope(source_ids, report_ids)
        )
    return grants


def _run_disclosure_labels(db, run, payload, context, selected):
    labels = _source_labels(
        db,
        [uuid.UUID(source["item_id"]) for source in payload.get("sources", [])],
        context.data_access,
    )
    labels.update(str(source.captured_label_id) for source in load_export_sources(run))
    # A baseline report can contain additional retained sources beyond the live
    # article selection. Its complete captured/current lineage also constrains egress.
    labels.update(
        _report_labels(
            db,
            [
                uuid.UUID(reference["id"])
                for reference in payload.get("report_references", [])
            ],
            context.data_access,
        )
    )
    if not payload.get("sources") and not payload.get("report_references"):
        labels.update(_question_only_labels(context.data_access))
    # Preserve captured restrictions and current classifications from ALL
    # selected tools; a planner can pass one tool's result to another tool.
    labels.update(
        grant["result_handling_label_id"] for grant in payload["tool_grants"].values()
    )
    labels.update(
        str(connector.result_handling_label_id) for connector, _ in selected.values()
    )
    return labels


def _question_only_labels(access):
    # Explicit external-only research still discloses a user question. Give it
    # real system provenance, never an invented article or an empty-label bypass.
    if not access.allows(UNRESTRICTED_HANDLING_LABEL_ID):
        fail(
            "research_external_labels_denied",
            "The current handling policy does not permit question-only external disclosure.",
            403,
        )
    return {str(UNRESTRICTED_HANDLING_LABEL_ID)}


def call_approved_research_tool(db, *, run, tool_id, arguments):
    from app.services.research_access import current_run_context, payload_for_run
    from app.services.research_tools import assert_current_source_revisions

    _enabled()
    context = current_run_context(db, run, executing=True)
    payload = payload_for_run(run)
    identifier = str(tool_id)
    if identifier not in payload.get("external_tool_ids", []):
        fail(
            "research_tool_not_selected",
            "The tool is outside this run's explicit selection.",
            403,
        )
    scope = _scope(
        [source["item_id"] for source in payload.get("sources", [])],
        [reference["id"] for reference in payload.get("report_references", [])],
    )
    selected = {
        selected_id: _authorized_tool(
            db, uuid.UUID(selected_id), data_access=context.data_access
        )
        for selected_id in sorted(payload["external_tool_ids"])
    }
    if set(selected) != set(payload.get("tool_grants", {})) or any(
        payload["tool_grants"][selected_id]
        != _grant(selected_connector, selected_tool, scope=scope)
        for selected_id, (selected_connector, selected_tool) in selected.items()
    ):
        fail(
            "research_tool_changed",
            "The selected connector or approval changed. Start a newly reviewed run.",
            403,
        )
    connector, tool = selected[identifier]
    labels = _run_disclosure_labels(db, run, payload, context, selected)
    if not labels <= set(connector.allowed_label_ids):
        fail(
            "research_external_labels_denied",
            "Run evidence exceeds this connector's approved handling labels.",
            403,
        )
    assert_current_source_revisions(db, payload)
    try:
        validate_arguments(tool.input_schema, arguments)
    except Exception as exc:
        raise ResearchConnectorError(
            "research_tool_arguments_invalid",
            "Tool arguments do not match the approved bounded schema.",
            422,
        ) from exc
    if run.deadline_at is None:
        fail(
            "research_deadline_exceeded",
            "The run has no accepted external-operation deadline.",
        )
    remaining = (run.deadline_at - datetime.now(timezone.utc)).total_seconds()
    if remaining <= 0:
        fail(
            "research_deadline_exceeded",
            "The run reached its accepted external-operation deadline.",
        )
    try:
        with research_mcp_connection(
            endpoint=connector.endpoint,
            credential=_credential(connector),
            seconds=min(15, remaining),
            protocol_version=connector.protocol_version,
        ) as remote:
            definitions = remote.list_tools()
            actual = next(
                (
                    definition
                    for definition in definitions
                    if definition["name"] == tool.name
                ),
                None,
            )
            if actual is None or digest(actual) != tool.schema_digest:
                fail(
                    "research_tool_changed",
                    "The remote schema changed after approval. Discover and approve it again.",
                    403,
                )
            # Locks on current actor/credential, policy, connector and approval
            # remain held throughout synchronous bounded transport.
            result = remote.call_tool(tool.name, arguments)
            output_schema = tool.definition_json.get("outputSchema")
            if output_schema is not None:
                validate_arguments(output_schema, result["data"]["structured_content"])
            return result
    except ResearchConnectorError:
        raise
    except Exception as exc:
        raise ResearchConnectorError(
            "research_remote_unavailable",
            "The approved remote read failed or exceeded its transport limits. It will not be automatically replayed.",
            502,
        ) from exc


def available_research_connector_tools(db, *, data_access):
    from app.schemas.research import ResearchToolView

    if (
        not get_settings().research_external_mcp_enabled
        or not data_access.principal_eligible
    ):
        return []
    # Stream one ordered snapshot so denied destinations, unavailable labels
    # and stale definitions never consume the caller's 50 visible slots.
    # Select only the fields needed for policy and presentation, never secrets.
    limit = 50
    statement = (
        select(
            ResearchConnector.endpoint,
            ResearchConnector.allowed_label_ids,
            ResearchConnector.result_handling_label_id,
            ResearchConnector.name.label("connector_name"),
            HandlingLabel.name.label("label_name"),
            ResearchConnectorTool.id,
            ResearchConnectorTool.name,
            ResearchConnectorTool.description,
            ResearchConnectorTool.input_schema,
            ResearchConnectorTool.definition_json,
            ResearchConnectorTool.schema_digest,
        )
        .select_from(ResearchConnector)
        .join(
            ResearchConnectorTool,
            ResearchConnectorTool.connector_id == ResearchConnector.id,
        )
        .join(
            HandlingLabel,
            HandlingLabel.id == ResearchConnector.result_handling_label_id,
        )
        .where(
            HandlingLabel.is_active.is_(True),
            handling_label_access_predicate(ResearchConnector.result_handling_label_id, data_access),
            ResearchConnector.enabled.is_(True),
            ResearchConnectorTool.approved.is_(True),
            ResearchConnectorTool.connector_revision == ResearchConnector.revision,
        )
        .order_by(ResearchConnector.id, ResearchConnectorTool.name)
        .execution_options(yield_per=limit)
    )
    result = []
    with db.execute(statement) as rows:
        for row in rows:
            if (
                not row.allowed_label_ids
                or str(row.result_handling_label_id) not in row.allowed_label_ids
                or not _destination_allowed(row)
                or approval_block_reason(row)
            ):
                continue
            result.append(
                ResearchToolView(
                    id=str(row.id),
                    name=f"{row.connector_name}: {row.name}",
                    description=row.description,
                    external=True,
                    result_handling_label_id=row.result_handling_label_id,
                    result_handling_label_name=row.label_name,
                )
            )
            if len(result) == limit:
                break
    return result
