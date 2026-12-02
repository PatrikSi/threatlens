"""Closed, bounded contracts for the read-only MCP retrieval tools."""

from datetime import datetime, timezone
from typing import Any, Literal
import uuid

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

from app.schemas.reports import ReportPublicationStatus, ReportStatus


class ReadArguments(BaseModel):
    model_config = ConfigDict(extra="forbid")


class SearchArticlesArguments(ReadArguments):
    q: str | None = Field(default=None, max_length=200, strict=True)
    feed_id: uuid.UUID | None = None
    indicator_type: str | None = Field(default=None, max_length=32)
    indicator_value: str | None = Field(default=None, max_length=4096)
    since: datetime | None = None
    until: datetime | None = None
    limit: int = Field(default=20, ge=1, le=50, strict=True)
    cursor: str | None = Field(default=None, max_length=2048, strict=True)
    feed_ids: list[uuid.UUID] = Field(default_factory=list, max_length=25)
    tag_ids: list[uuid.UUID] = Field(default_factory=list, max_length=25)
    tags_mode: Literal["any", "all"] = "any"
    classifications: list[str] = Field(default_factory=list, max_length=20)
    ai_relevance_labels: list[Literal["low", "medium", "high"]] = Field(
        default_factory=list, max_length=3
    )
    ai_score_min: float | None = Field(default=None, ge=0, le=1, strict=True)
    ai_score_max: float | None = Field(default=None, ge=0, le=1, strict=True)
    has_article_text: bool | None = Field(default=None, strict=True)
    has_iocs: bool | None = Field(default=None, strict=True)

    @field_validator("classifications", mode="before")
    @classmethod
    def bounded_classifications(cls, value):
        if not isinstance(value, list) or any(
            not isinstance(entry, str) or not 1 <= len(entry.strip()) <= 64
            for entry in value
        ):
            raise ValueError(
                "Classifications must be nonempty strings of at most 64 characters."
            )
        return list(dict.fromkeys(entry.strip().lower() for entry in value))

    def cursor_filters(self):
        values = self.model_dump(mode="json", exclude={"cursor"})
        # Default additive filters do not invalidate existing v1 article cursors.
        for key in (
            "feed_ids",
            "tag_ids",
            "classifications",
            "ai_relevance_labels",
            "ai_score_min",
            "ai_score_max",
            "has_article_text",
            "has_iocs",
        ):
            if values[key] is None or values[key] == []:
                values.pop(key)
        if values["tags_mode"] == "any":
            values.pop("tags_mode")
        return values

    @field_validator("since", "until", mode="before")
    @classmethod
    def reject_numeric_dates(cls, value):
        if isinstance(value, str):
            try:
                return datetime.fromisoformat(value)
            except ValueError as exc:
                raise ValueError("Use an ISO 8601 timestamp with a timezone.") from exc
        if value is not None and not isinstance(value, (str, datetime)):
            raise ValueError("Use an ISO 8601 timestamp with a timezone.")
        return value

    @field_validator("since", "until")
    @classmethod
    def require_timezone(cls, value):
        if value is not None:
            if value.tzinfo is None or value.utcoffset() is None:
                raise ValueError("Timestamps must include a timezone.")
            try:
                return value.astimezone(timezone.utc)
            except OverflowError as exc:
                raise ValueError(
                    "Timestamp is outside the supported UTC range."
                ) from exc
        return value

    @model_validator(mode="after")
    def ordered_dates(self):
        if (self.indicator_type is None) != (self.indicator_value is None):
            raise ValueError(
                "indicator_type and indicator_value must be supplied together"
            )
        if self.since and self.until and self.since > self.until:
            raise ValueError("since must not be later than until")
        if (
            self.ai_score_min is not None
            and self.ai_score_max is not None
            and self.ai_score_min > self.ai_score_max
        ):
            raise ValueError("ai_score_min must not exceed ai_score_max")
        return self


class ArticleEvidenceArguments(ReadArguments):
    item_id: uuid.UUID
    text_limit: int = Field(default=12000, ge=1, le=16000, strict=True)
    cursor: str | None = Field(default=None, max_length=2048, strict=True)


class TeamAssessmentArguments(ReadArguments):
    item_id: uuid.UUID
    team_id: uuid.UUID


class InvestigationArguments(ReadArguments):
    investigation_id: uuid.UUID
    limit: int = Field(default=20, ge=1, le=50, strict=True)


class ReportArguments(ReadArguments):
    report_id: uuid.UUID
    limit: int = Field(default=20, ge=1, le=50, strict=True)


class SearchReportsArguments(ReadArguments):
    q: str | None = Field(default=None, max_length=200, strict=True)
    status: ReportStatus | None = None
    publication_status: ReportPublicationStatus | None = None
    report_type: str | None = Field(
        default=None, min_length=1, max_length=64, strict=True
    )
    trigger_source: Literal["manual", "scheduled", "retry"] | None = None
    created_from: datetime | None = None
    created_before: datetime | None = None
    limit: int = Field(default=20, ge=1, le=50, strict=True)
    cursor: str | None = Field(default=None, max_length=4096, strict=True)

    _reject_numeric_dates = field_validator(
        "created_from", "created_before", mode="before"
    )(SearchArticlesArguments.reject_numeric_dates.__func__)
    _require_timezone = field_validator("created_from", "created_before")(
        SearchArticlesArguments.require_timezone.__func__
    )

    @model_validator(mode="after")
    def ordered_dates(self):
        if (
            self.created_from
            and self.created_before
            and self.created_from >= self.created_before
        ):
            raise ValueError("created_from must be earlier than created_before")
        return self


class ReportSourceEvidenceArguments(ReadArguments):
    report_id: uuid.UUID
    citation_key: str = Field(min_length=1, max_length=16, strict=True)
    editorial_version: int = Field(ge=1, strict=True)
    text_limit: int = Field(default=12000, ge=1, le=16000, strict=True)
    cursor: str | None = Field(default=None, max_length=4096, strict=True)


class ReportSectionArguments(ReadArguments):
    report_id: uuid.UUID
    section_key: str = Field(min_length=1, max_length=64, strict=True)
    editorial_version: int = Field(ge=1, strict=True)
    text_limit: int = Field(default=12000, ge=1, le=16000, strict=True)
    cursor: str | None = Field(default=None, max_length=4096, strict=True)


class ReadTruncation(BaseModel):
    model_config = ConfigDict(extra="forbid")
    truncated: bool = False
    fields: list[str] = Field(default_factory=list)
    reasons: list[str] = Field(default_factory=list)


class MCPReadResult(BaseModel):
    model_config = ConfigDict(extra="forbid")
    data: dict[str, Any]
    provenance: dict[str, Any]
    freshness: dict[str, Any]
    canonical_link: str
    truncation: ReadTruncation = Field(default_factory=ReadTruncation)
    next_cursor: str | None = None


class IndicatorArguments(ReadArguments):
    item_id: uuid.UUID
    team_id: uuid.UUID | None = None
    page: int = Field(default=1, ge=1, le=1000, strict=True)
    limit: int = Field(default=20, ge=1, le=50, strict=True)


class HuntQueueArguments(ReadArguments):
    team_id: uuid.UUID
    status: Literal["pending", "stale", "accepted", "rejected"] | None = None
    ownership: Literal["all", "mine", "unclaimed"] = "all"
    order: Literal["newest", "oldest", "due"] = "oldest"
    priority: Literal["low", "normal", "high", "urgent"] | None = None
    overdue: bool = False
    limit: int = Field(default=10, ge=1, le=25, strict=True)
    cursor: str | None = Field(default=None, max_length=4096)


class PublicationArguments(ReadArguments):
    team_id: uuid.UUID
    limit: int = Field(default=20, ge=1, le=50, strict=True)
    cursor: str | None = Field(default=None, max_length=512)


class TechniqueArguments(ReadArguments):
    technique_id: str = Field(pattern=r"^T[0-9]{4}(?:\.[0-9]{3})?$")
