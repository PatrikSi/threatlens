"""Protect historical copies of the global first-observed IOC spelling.

Older evidence and activity could copy a raw value from an unrelated feed.
Preserve those records at rest, but display only known normalized snapshots.
Do not consult the live IOC, which may have changed or disappeared.
"""

from __future__ import annotations

from sqlalchemy import ColumnElement, and_, case

from app.models.investigation import InvestigationEvidence

IOC_FORMAT_KEY = "_ioc_value_format"
IOC_NORMALIZED = "normalized_v1"
LEGACY_IOC_TITLE = "Indicator (legacy value withheld)"


def evidence_fields(evidence: InvestigationEvidence) -> tuple[str, dict[str, object]]:
    metadata = dict(evidence.metadata_snapshot_json or {})
    title = evidence.title_snapshot
    if (
        evidence.source_type == "ioc"
        and metadata.pop(IOC_FORMAT_KEY, None) != IOC_NORMALIZED
    ):
        title = LEGACY_IOC_TITLE
        metadata.pop("value", None)
    return title, metadata


def activity_fields(stored: dict[str, object]) -> dict[str, object]:
    details = dict(stored or {})
    if (
        details.get("source_type") == "ioc"
        and details.pop(IOC_FORMAT_KEY, None) != IOC_NORMALIZED
    ):
        details["source_title"] = LEGACY_IOC_TITLE
    return details


def evidence_title_expression() -> ColumnElement[str]:
    """Apply the same rule to bounded SQL projections, including missing JSON keys."""
    evidence = InvestigationEvidence
    legacy = and_(
        evidence.source_type == "ioc",
        evidence.metadata_snapshot_json[IOC_FORMAT_KEY]
        .as_string()
        .is_distinct_from(IOC_NORMALIZED),
    )
    return case((legacy, LEGACY_IOC_TITLE), else_=evidence.title_snapshot)
