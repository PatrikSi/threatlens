from __future__ import annotations

import uuid
from datetime import datetime
from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator

_Base64Url = Annotated[str, Field(pattern=r"^[a-zA-Z0-9_-]+$")]


class PasskeySummary(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    label: str
    rp_id: str
    created_at: datetime
    last_used_at: datetime | None


class PasskeyInventory(BaseModel):
    keys: list[PasskeySummary]
    mfa_required: bool
    limit: int


class PasskeyProof(BaseModel):
    current_password: str = Field(
        min_length=1,
        max_length=256,
        json_schema_extra={"format": "password", "writeOnly": True},
    )
    code: str | None = Field(
        default=None, max_length=48, json_schema_extra={"writeOnly": True}
    )


class _Credential(BaseModel):
    id: _Base64Url = Field(max_length=1364)
    rawId: _Base64Url = Field(max_length=1364)
    type: Literal["public-key"]


class RegistrationData(BaseModel):
    clientDataJSON: _Base64Url = Field(max_length=8192)
    attestationObject: _Base64Url = Field(max_length=65536)


class AssertionData(BaseModel):
    clientDataJSON: _Base64Url = Field(max_length=8192)
    userHandle: _Base64Url = Field(max_length=86)
    authenticatorData: _Base64Url = Field(max_length=8192)
    signature: _Base64Url = Field(max_length=2048)


class PasskeyRegistration(_Credential):
    response: RegistrationData


class PasskeyAssertion(_Credential):
    response: AssertionData


class PasskeyEnrollment(BaseModel):
    label: str = Field(min_length=1, max_length=80)
    credential: PasskeyRegistration

    @field_validator("label")
    @classmethod
    def validate_label(cls, value: str) -> str:
        value = value.strip()
        if not value or not value.isprintable():
            raise ValueError("Choose a non-empty printable passkey name")
        return value
