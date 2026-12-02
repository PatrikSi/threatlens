"""Keep derived AI artifacts subject to their external source's current floor."""

from sqlalchemy import Uuid, case, cast, exists, select
from sqlalchemy.orm import aliased

from app.models.data_policy import DataAccessEnvelopeSource, HandlingLabel
from app.models.research import ResearchConnector


RESEARCH_RESULT_SOURCE_TYPE = "research_mcp_result"
_CONNECTOR_ID_PATTERN = (
    r"^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$"
)


def _connector_id(source):
    # Guard the cast inside CASE: malformed imported provenance is a denial.
    # Keep the connector PK uncast so large histories use indexed lookups.
    return case(
        (source.source_id.op("~")(_CONNECTOR_ID_PATTERN), cast(source.source_id, Uuid)),
        else_=None,
    )


def research_result_access_predicate(envelope_id, context):
    source = aliased(DataAccessEnvelopeSource)
    connector = aliased(ResearchConnector)
    label = aliased(HandlingLabel)
    current_source_allowed = exists(
        select(connector.id)
        .join(label, label.id == connector.result_handling_label_id)
        .where(
            connector.id == _connector_id(source),
            label.is_active.is_(True),
            label.id.in_(context.allowed_label_ids),
        )
    )
    return ~exists(
        select(source.id).where(
            source.envelope_id == envelope_id,
            source.source_type == RESEARCH_RESULT_SOURCE_TYPE,
            ~current_source_allowed,
        )
    )


def research_result_label_state(db, *, envelope_id):
    """Return current floors and fail closed for absent/archived sources."""
    rows = db.execute(
        select(ResearchConnector.result_handling_label_id, HandlingLabel.is_active)
        .select_from(DataAccessEnvelopeSource)
        .outerjoin(
            ResearchConnector,
            ResearchConnector.id == _connector_id(DataAccessEnvelopeSource),
        )
        .outerjoin(
            HandlingLabel,
            HandlingLabel.id == ResearchConnector.result_handling_label_id,
        )
        .where(
            DataAccessEnvelopeSource.envelope_id == envelope_id,
            DataAccessEnvelopeSource.source_type == RESEARCH_RESULT_SOURCE_TYPE,
        )
    ).all()
    return (
        frozenset(label_id for label_id, _ in rows if label_id is not None),
        any(label_id is None or not active for label_id, active in rows),
    )
