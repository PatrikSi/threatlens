"""Explicit, closed report-draft MCP command contracts."""

import uuid
from typing import Literal

from pydantic import field_validator

from app.schemas.mcp_reads import ReadArguments, SearchArticlesArguments
from app.schemas.reports import ReportCreateRequest


class MCPReportDraftRequest(ReportCreateRequest):
    deliver_when_ready: Literal[False] = False

    @field_validator("period_start", "period_end", mode="before")
    @classmethod
    def aware_period(cls, value):
        value = SearchArticlesArguments.reject_numeric_dates(value)
        return SearchArticlesArguments.require_timezone(value)


class PreviewReportGenerationArguments(ReadArguments):
    report: MCPReportDraftRequest


class GenerateReportDraftArguments(PreviewReportGenerationArguments):
    idempotency_key: uuid.UUID


class ReportGenerationArguments(ReadArguments):
    report_id: uuid.UUID
    task_run_id: uuid.UUID
