"""Bounded native research contracts; tool/model data never grants authority."""

from __future__ import annotations

import uuid
from datetime import datetime
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator


class ResearchSchema(BaseModel):
    model_config = ConfigDict(extra="forbid")


class ResearchBudget(ResearchSchema):
    max_steps: int = Field(default=8, ge=1, le=12, strict=True)
    max_sources: int = Field(default=15, ge=1, le=30, strict=True)
    max_tokens: int = Field(default=16000, ge=1024, le=32000, strict=True)
    max_elapsed_seconds: int = Field(default=300, ge=30, le=600, strict=True)


class ResearchScope(ResearchSchema):
    q: str | None = Field(default=None, max_length=200)
    feed_ids: list[uuid.UUID] = Field(default_factory=list, max_length=50)
    item_ids: list[uuid.UUID] = Field(default_factory=list, max_length=30)
    since: datetime | None = None
    until: datetime | None = None

    @field_validator("q")
    @classmethod
    def search_text(cls, value):
        if value is not None and "\x00" in value:
            raise ValueError("Research queries cannot contain NUL characters")
        return value.strip() or None if value is not None else None

    @field_validator("since", "until")
    @classmethod
    def aware_timestamp(cls, value):
        if value is not None and value.tzinfo is None:
            raise ValueError("Research timestamps require a timezone")
        return value

    @model_validator(mode="after")
    def valid_window(self):
        if self.since and self.until and self.since >= self.until:
            raise ValueError("since must precede until")
        if len(set(self.feed_ids)) != len(self.feed_ids) or len(
            set(self.item_ids)
        ) != len(self.item_ids):
            raise ValueError("Scope identifiers must be unique")
        return self


class ResearchSessionCreate(ResearchSchema):
    title: str = Field(default="Research", min_length=1, max_length=160)

    @field_validator("title")
    @classmethod
    def meaningful_title(cls, value):
        if not value.strip() or "\x00" in value:
            raise ValueError("Provide a non-empty title without NUL characters")
        return value.strip()


class ResearchRunCreate(ResearchSchema):
    expected_revision: int = Field(ge=1, strict=True)
    question: str = Field(min_length=1, max_length=6000)
    scope: ResearchScope = Field(default_factory=ResearchScope)
    budget: ResearchBudget = Field(default_factory=ResearchBudget)
    external_tool_ids: list[uuid.UUID] = Field(default_factory=list, max_length=8)
    baseline_report_id: uuid.UUID | None = None

    @field_validator("question")
    @classmethod
    def meaningful_question(cls, value):
        if not value.strip() or "\x00" in value:
            raise ValueError("Provide a non-empty question without NUL characters")
        return value.strip()

    @field_validator("external_tool_ids")
    @classmethod
    def unique_tools(cls, value):
        if len(set(value)) != len(value):
            raise ValueError("External tool IDs must be unique")
        return value

    @model_validator(mode="after")
    def selection_fits_budget(self):
        if len(self.scope.item_ids) > self.budget.max_sources:
            raise ValueError("The explicit article selection exceeds max_sources")
        return self


class ResearchRevision(ResearchSchema):
    expected_revision: int = Field(ge=1, strict=True)


ResearchStatus = Literal["queued", "running", "ready", "error", "blocked", "canceled"]


class ResearchCancelView(ResearchSchema):
    id: uuid.UUID
    session_id: uuid.UUID
    revision: int
    status: ResearchStatus
    cancel_requested: bool


class ResearchEvidence(ResearchSchema):
    key: str
    title: str
    url: str | None = None
    item_id: uuid.UUID | None = None
    report_id: uuid.UUID | None = None
    quote: str
    source_revision: str
    published_at: datetime | None = None
    source_kind: str


class ResearchStepView(ResearchSchema):
    id: uuid.UUID
    position: int
    tool: str
    status: str
    input_summary: str | None = None
    output_summary: str | None = None
    error_code: str | None = None
    elapsed_ms: int | None = None


class ResearchUsage(ResearchSchema):
    tool_calls: int = 0
    tokens_reserved: int = 0
    elapsed_ms: int = 0


class ResearchRunView(ResearchSchema):
    id: uuid.UUID
    session_id: uuid.UUID
    revision: int
    status: ResearchStatus
    question: str
    answer_markdown: str | None = None
    scope: ResearchScope
    budget: ResearchBudget
    external_tool_ids: list[uuid.UUID] = Field(default_factory=list)
    baseline_report_id: uuid.UUID | None = None
    evidence: list[ResearchEvidence] = Field(default_factory=list)
    accepted_article_count: int = Field(default=0, ge=0, le=30)
    warnings: list[str] = Field(default_factory=list)
    steps: list[ResearchStepView] = Field(default_factory=list)
    usage: ResearchUsage
    cancel_requested: bool
    error_code: str | None = None
    error_message: str | None = None
    report_id: uuid.UUID | None = None
    created_at: datetime
    updated_at: datetime


class ResearchSessionSummary(ResearchSchema):
    id: uuid.UUID
    title: str
    revision: int
    created_at: datetime
    updated_at: datetime
    latest_run_status: ResearchStatus | None = None


class ResearchSessionView(ResearchSessionSummary):
    runs: list[ResearchRunView] = Field(default_factory=list)
    next_run_cursor: str | None = None


class ResearchSessionList(ResearchSchema):
    items: list[ResearchSessionSummary]
    next_cursor: str | None = None


class ResearchToolView(ResearchSchema):
    id: str
    name: str
    description: str
    external: bool
    result_handling_label_id: uuid.UUID | None = None
    result_handling_label_name: str | None = None


class ResearchCapabilities(ResearchSchema):
    enabled: bool
    ai_configured: bool
    can_write: bool
    limits: ResearchBudget
    tools: list[ResearchToolView]
    feeds: list[dict[str, str]] | None = None
    feeds_truncated: bool = False


class ResearchPlan(ResearchSchema):
    """Closed model output grammar: a single server-validated step or answer."""

    action: Literal["tool", "answer"]
    tool: str | None = Field(default=None, max_length=128)
    arguments: dict = Field(default_factory=dict)
    answer_markdown: str | None = Field(default=None, max_length=24000)

    @model_validator(mode="after")
    def one_action(self):
        if self.action == "tool":
            if not self.tool or self.answer_markdown is not None:
                raise ValueError("A tool action requires a tool and no answer")
        elif not self.answer_markdown or self.tool is not None or self.arguments:
            raise ValueError("An answer action requires only answer_markdown")
        return self
