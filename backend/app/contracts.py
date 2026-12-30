from enum import StrEnum
from typing import Annotated, Literal
from uuid import UUID

from pydantic import (
    AwareDatetime,
    BaseModel,
    ConfigDict,
    Field,
    StringConstraints,
)

# A null segment denotes an array element. Literal keys are never split.
Key = Annotated[
    str, StringConstraints(min_length=1, max_length=128, pattern=r"^[^\x00-\x1f\x7f]+$")
]
FieldPath = Annotated[tuple[Key | None, ...], Field(min_length=1, max_length=32)]


class Reason(StrEnum):
    ALLOW = "ALLOW"
    PARTNER_NOT_AUTHORIZED = "PARTNER_NOT_AUTHORIZED"
    CONSENT_INACTIVE = "CONSENT_INACTIVE"
    CONSENT_VERSION_MISMATCH = "CONSENT_VERSION_MISMATCH"
    POLICY_VERSION_MISMATCH = "POLICY_VERSION_MISMATCH"
    AUTHORIZATION_CHANGED = "AUTHORIZATION_CHANGED"
    CONSENT_MISSING = "CONSENT_MISSING"
    CONSENT_REVOKED = "CONSENT_REVOKED"
    CONSENT_EXPIRED = "CONSENT_EXPIRED"
    PURPOSE_NOT_PERMITTED = "PURPOSE_NOT_PERMITTED"
    SUBJECT_NOT_AUTHORIZED = "SUBJECT_NOT_AUTHORIZED"
    FIELD_NOT_ALLOWED = "FIELD_NOT_ALLOWED"
    FIELD_MASKED = "FIELD_MASKED"
    POLICY_UNAVAILABLE = "POLICY_UNAVAILABLE"
    INVALID_UPSTREAM_RESPONSE = "INVALID_UPSTREAM_RESPONSE"
    AUDIT_UNAVAILABLE = "AUDIT_UNAVAILABLE"
    ENVELOPE_INVALID = "ENVELOPE_INVALID"
    REPLAY_DETECTED = "REPLAY_DETECTED"
    RECEIVER_MANIFEST_MISMATCH = "RECEIVER_MANIFEST_MISMATCH"


class Contract(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)


class FieldDecision(Contract):
    path: FieldPath
    action: Literal["allow", "strip", "mask"]
    reason: Reason


class TransferEvent(Contract):
    transfer_id: UUID
    request_id: UUID
    partner_id: UUID
    purpose: Annotated[str, StringConstraints(pattern=r"^[a-z][a-z0-9_]{0,63}$")]
    outcome: Literal["allow", "deny"]
    reason: Reason
    fields: tuple[FieldDecision, ...] = Field(max_length=512)
    consent_version: int | None = Field(ge=1, strict=True)
    policy_version: int | None = Field(ge=1, strict=True)
    latency_ms: int = Field(ge=0, strict=True)


class AuditEntry(Contract):
    organization_id: UUID
    chain_id: UUID
    sequence: int = Field(ge=1, strict=True)
    recorded_at: AwareDatetime
    event_id: UUID
    event: TransferEvent
    previous_hash: str = Field(pattern=r"^[0-9a-f]{64}$")
    current_hash: str = Field(pattern=r"^[0-9a-f]{64}$")
