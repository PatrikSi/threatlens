"""Administrative configuration and explicit approval of bounded MCP reads."""

from datetime import datetime
from typing import Annotated, Literal
from urllib.parse import urlsplit
import uuid

from pydantic import (
    BaseModel,
    ConfigDict,
    Field,
    SecretStr,
    field_validator,
    model_validator,
)

from app.services.url_utils import is_fetchable_url


class ConnectorSchema(BaseModel):
    model_config = ConfigDict(extra="forbid")


class ResearchConnectorFields(ConnectorSchema):
    name: str = Field(min_length=1, max_length=120, strict=True)
    endpoint: str = Field(min_length=1, max_length=2000, strict=True)
    enabled: bool = Field(default=False, strict=True)
    protocol_version: Literal["2026-07-28", "2025-11-25"] = "2026-07-28"
    allowed_label_ids: list[uuid.UUID] = Field(default_factory=list, max_length=100)
    result_handling_label_id: uuid.UUID

    @field_validator("name")
    @classmethod
    def name_text(cls, value):
        value = value.strip()
        if not value or any(ord(char) < 32 for char in value):
            raise ValueError("Use a nonempty printable name.")
        return value

    @field_validator("endpoint")
    @classmethod
    def exact_https_endpoint(cls, value):
        parts = urlsplit(value)
        _ = parts.port
        if (
            parts.scheme != "https"
            or parts.username
            or parts.password
            or parts.query
            or parts.fragment
            or "\\" in value
            or any(ord(char) <= 32 or ord(char) > 126 for char in value)
            or not is_fetchable_url(value, allow_private_network=False)
        ):
            raise ValueError(
                "Use an exact public HTTPS endpoint without credentials, query or fragment."
            )
        return value

    @field_validator("allowed_label_ids")
    @classmethod
    def unique_labels(cls, value):
        return list(dict.fromkeys(value))


class ResearchConnectorCreate(ResearchConnectorFields):
    credential: SecretStr | None = Field(default=None, max_length=4096)
    clear_credential: bool = Field(default=False, strict=True)

    @model_validator(mode="after")
    def credential_action(self):
        if self.credential is not None:
            value = self.credential.get_secret_value()
            if not value or any(ord(char) < 33 or ord(char) > 126 for char in value):
                raise ValueError(
                    "Bearer credentials must be nonempty printable ASCII without whitespace."
                )
            if self.clear_credential:
                raise ValueError("Replace or clear a credential, not both.")
        return self


class ResearchConnectorUpdate(ResearchConnectorCreate):
    revision: int = Field(ge=1, strict=True)


class ResearchConnectorDiscovery(ConnectorSchema):
    revision: int = Field(ge=1, strict=True)


class ResearchToolApproval(ConnectorSchema):
    connector_revision: int = Field(ge=1, strict=True)
    expected_approval_revision: int = Field(ge=1, strict=True)
    schema_digest: str = Field(pattern=r"^[0-9a-f]{64}$", strict=True)
    approved: bool = Field(strict=True)
    read_only_confirmed: bool = Field(default=False, strict=True)


class ResearchConnectorToolView(ConnectorSchema):
    id: uuid.UUID
    name: str
    description: str
    input_schema: dict
    definition: dict
    schema_digest: str
    connector_revision: int
    approval_revision: int
    approved: bool
    approved_by_user_id: uuid.UUID | None
    approved_at: datetime | None
    approval_block_reason: str | None
    read_only_hint: bool


class ResearchConnectorView(ResearchConnectorFields):
    id: uuid.UUID
    revision: int
    credential_configured: bool
    credential_error: str | None
    created_at: datetime
    updated_at: datetime
    tools: Annotated[list[ResearchConnectorToolView], Field(max_length=50)]


class ResearchConnectorList(ConnectorSchema):
    items: list[ResearchConnectorView]
    total: int
    limit: int
    offset: int
