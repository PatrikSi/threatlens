"""Administrator-only configuration and explicit remote research tool approval."""

from contextlib import ExitStack, contextmanager
import uuid

from fastapi import APIRouter, Depends, Query, Request
from sqlalchemy.orm import Session

from app.api.deps import (
    get_admin_user,
    get_authorization_context,
    get_data_access_context,
    require_token_scopes,
)
from app.core.api_errors import ApiHTTPException
from app.db.budgets import database_operation
from app.db.session import get_db
from app.models.user import User
from app.schemas.research_connectors import (
    ResearchConnectorCreate,
    ResearchConnectorUpdate,
    ResearchConnectorDiscovery,
    ResearchToolApproval,
    ResearchConnectorView,
    ResearchConnectorList,
)
from app.services.audit import record_audit
from app.services.data_access_policy import DataAccessContext
from app.services.export_job_access import ExportJobAccessDenied
from app.services.report_command_authority import (
    capture_report_command_authority,
    authorize_report_command_authority,
)
from app.services import research_connectors as service

router = APIRouter(prefix="/research/connectors", tags=["research connectors"])


def _authority(db, request, access, permission):
    kind = getattr(request.state, "auth_credential_kind", None)
    credential_id = {
        "session_cookie": getattr(request.state, "auth_session_id", None),
        "api_token": getattr(request.state, "api_token_id", None),
    }.get(kind)
    authorization = get_authorization_context(request)
    if credential_id is None or authorization is None:
        raise ApiHTTPException(
            status_code=403,
            error_code="research_connector_admin_required",
            detail="Use a current administrator session or personal credential.",
        )
    authority = capture_report_command_authority(
        db,
        authorization=authorization,
        data_access=access,
        credential_kind=kind,
        credential_id=credential_id,
        required_permissions=(permission,),
    )
    _refence(db, authority)
    return authority


def _exclusive_connector_policy(
    request: Request,
    _actor: User = Depends(get_admin_user),
    db: Session = Depends(get_db),
):
    from app.services.authorization import fence_authorization_context

    authorization = get_authorization_context(request)
    if authorization is None:
        raise ApiHTTPException(
            status_code=403,
            error_code="research_connector_admin_required",
            detail="Current administrator access is required.",
        )
    # Resolve BEFORE get_data_access_context takes its shared policy fence.
    # Preserve IAM -> policy -> principal -> credential -> connector ordering.
    fence_authorization_context(db, authorization)
    service.lock_connector_policy(db)


def _connector_update_context(
    _locked: None = Depends(_exclusive_connector_policy),
    access: DataAccessContext = Depends(get_data_access_context),
):
    return access


def _refence(db, authority):
    authorization, _ = authorize_report_command_authority(db, authority=authority)
    if authorization.legacy_role != "admin":
        raise ApiHTTPException(
            status_code=403,
            error_code="research_connector_admin_required",
            detail="Current administrator access is required.",
        )


@contextmanager
def _operation(db):
    try:
        with ExitStack() as transactions:
            transactions.enter_context(database_operation(db, operation="interactive"))
            yield transactions
    except service.ResearchConnectorError as exc:
        raise ApiHTTPException(
            status_code=exc.status_code, error_code=exc.code, detail=str(exc)
        ) from exc
    except ExportJobAccessDenied as exc:
        raise ApiHTTPException(
            status_code=403,
            error_code="research_connector_admin_required",
            detail="The accepting administrator credential is unavailable.",
        ) from exc


def _finish(db, *, request, connector, authority, action, actor, transactions):
    _refence(db, authority)
    record_audit(
        db,
        actor_user_id=actor.id,
        action=action,
        resource_type="research_connector",
        resource_id=str(connector.id),
        metadata={"revision": connector.revision},
    )
    db.commit()
    # A committed acceptance ends its database budget and authority transaction.
    # Rebuild disclosure authority under a separate bounded transaction.
    transactions.close()
    transactions.enter_context(database_operation(db, operation="interactive"))
    _refence(db, authority)
    connector = service._connector(db, connector.id)
    return service.connector_view(db, connector)


@router.get("", response_model=ResearchConnectorList)
def list_research_connectors(
    request: Request,
    limit: int = Query(default=25, ge=1, le=50),
    offset: int = Query(default=0, ge=0, le=10000),
    db: Session = Depends(get_db),
    _actor: User = Depends(get_admin_user),
    _scope: User = Depends(require_token_scopes("read:integrations")),
    access: DataAccessContext = Depends(get_data_access_context),
):
    with _operation(db):
        _authority(db, request, access, "read:integrations")
        return service.list_connectors(db, limit=limit, offset=offset)


@router.post("", response_model=ResearchConnectorView, status_code=201)
def create_research_connector(
    payload: ResearchConnectorCreate,
    request: Request,
    db: Session = Depends(get_db),
    actor: User = Depends(get_admin_user),
    _scope: User = Depends(require_token_scopes("write:integrations")),
    access: DataAccessContext = Depends(get_data_access_context),
):
    with _operation(db) as transactions:
        authority = _authority(db, request, access, "write:integrations")
        connector = service.create_connector(db, payload=payload, actor_id=actor.id)
        return _finish(
            db,
            request=request,
            connector=connector,
            authority=authority,
            action="research_connectors.create",
            actor=actor,
            transactions=transactions,
        )


@router.put("/{identifier:uuid}", response_model=ResearchConnectorView)
def update_research_connector(
    identifier: uuid.UUID,
    payload: ResearchConnectorUpdate,
    request: Request,
    db: Session = Depends(get_db),
    actor: User = Depends(get_admin_user),
    _scope: User = Depends(require_token_scopes("write:integrations")),
    access: DataAccessContext = Depends(_connector_update_context),
):
    with _operation(db) as transactions:
        authority = _authority(db, request, access, "write:integrations")
        connector = service.update_connector(db, identifier=identifier, payload=payload)
        return _finish(
            db,
            request=request,
            connector=connector,
            authority=authority,
            action="research_connectors.update",
            actor=actor,
            transactions=transactions,
        )


@router.post("/{identifier:uuid}/discover", response_model=ResearchConnectorView)
def discover_research_connector(
    identifier: uuid.UUID,
    payload: ResearchConnectorDiscovery,
    request: Request,
    db: Session = Depends(get_db),
    actor: User = Depends(get_admin_user),
    _scope: User = Depends(require_token_scopes("write:integrations")),
    access: DataAccessContext = Depends(get_data_access_context),
):
    with _operation(db) as transactions:
        authority = _authority(db, request, access, "write:integrations")
        connector = service.discover_connector(
            db, identifier=identifier, revision=payload.revision
        )
        return _finish(
            db,
            request=request,
            connector=connector,
            authority=authority,
            action="research_connectors.discover",
            actor=actor,
            transactions=transactions,
        )


@router.post(
    "/{identifier:uuid}/tools/{tool_id:uuid}/approval",
    response_model=ResearchConnectorView,
)
def approve_research_connector_tool(
    identifier: uuid.UUID,
    tool_id: uuid.UUID,
    payload: ResearchToolApproval,
    request: Request,
    db: Session = Depends(get_db),
    actor: User = Depends(get_admin_user),
    _scope: User = Depends(require_token_scopes("write:integrations")),
    access: DataAccessContext = Depends(get_data_access_context),
):
    with _operation(db) as transactions:
        authority = _authority(db, request, access, "write:integrations")
        connector = service.approve_tool(
            db,
            identifier=identifier,
            tool_id=tool_id,
            payload=payload,
            actor_id=actor.id,
        )
        return _finish(
            db,
            request=request,
            connector=connector,
            authority=authority,
            action="research_connectors.approve"
            if payload.approved
            else "research_connectors.revoke",
            actor=actor,
            transactions=transactions,
        )
