"""Pure authorization of one operation. No response values enter this module."""

from dataclasses import dataclass
from datetime import datetime
from typing import Annotated, Literal

from pydantic import Field, ValidationError, model_validator

from ..contracts import Contract, FieldDecision, FieldPath, Reason

ROUTE = "/loans/{subject_ref}"
OPERATION = "getLoan"
PURPOSE = "loan_processing"
NOTICE_VERSION = "1"
SCOPE: tuple[FieldPath, ...] = (("name",), ("loan_status",))
KNOWN = frozenset((*SCOPE, ("phone",), ("pan",), ("internal_notes",)))
Version = Annotated[int, Field(strict=True, ge=1)]
Paths = Annotated[tuple[FieldPath, ...], Field(min_length=1, max_length=32)]


class Rule(Contract):
    path: FieldPath
    action: Literal["allow", "strip", "mask"]


class PolicyDraft(Contract):
    service_id: str
    partner_id: str
    operation_id: Literal["getLoan"]
    method: Literal["GET"]
    route: Literal["/loans/{subject_ref}"]
    purpose: Literal["loan_processing"]
    fields: tuple[Rule, ...] = Field(min_length=1, max_length=32)
    required: tuple[FieldPath, ...] = Field(max_length=32)
    default_action: Literal["strip"] = "strip"

    @model_validator(mode="after")
    def check_rules(self) -> PolicyDraft:
        paths = {rule.path for rule in self.fields}
        permitted = {rule.path for rule in self.fields if rule.action != "strip"}
        if (
            len(paths) != len(self.fields)
            or not paths <= KNOWN
            or not permitted <= set(SCOPE)
        ):
            raise ValueError("Unsupported or duplicate field")
        if (
            len(set(self.required)) != len(self.required)
            or not set(self.required) <= permitted
        ):
            raise ValueError("Invalid required paths")
        return self


class PublishedPolicy(PolicyDraft):
    version: Version
    status: Literal["published"]


class GrantState(Contract):
    subject_ref: str
    partner_id: str
    purpose: str
    scope: Paths
    notice_version: str
    granted_at: datetime
    expires_at: datetime
    revoked_at: datetime | None
    version: Version


class DecisionRequest(Contract):
    service_id: str
    subject_ref: str
    purpose: str
    operation_id: str
    method: str
    route: str
    paths: Paths
    consent_version: Version | None = None
    policy_version: Version | None = None


@dataclass(frozen=True)
class Binding:
    """Resolved from authenticated credentials and the trusted object registry."""

    partner_id: str
    service_id: str
    subject_ref: str
    operation_id: str
    purpose: str


class Decision(Contract):
    outcome: Literal["allow", "deny"]
    reason: Reason
    fields: tuple[FieldDecision, ...] = ()
    consent_version: int | None = None
    policy_version: int | None = None


def deny(reason: Reason) -> Decision:
    return Decision(outcome="deny", reason=reason)


def decide(
    request: DecisionRequest,
    binding: Binding | None,
    grant: object,
    policy: object,
    now: datetime,
) -> Decision:
    """Use UTC timestamps. Any missing or malformed state fails closed."""
    if (
        binding is None
        or binding.service_id != request.service_id
        or request.method != "GET"
        or request.route != ROUTE
        or request.operation_id != OPERATION
        or binding.operation_id != request.operation_id
    ):
        return deny(Reason.PARTNER_NOT_AUTHORIZED)
    if request.subject_ref != binding.subject_ref:
        return deny(Reason.SUBJECT_NOT_AUTHORIZED)
    if request.purpose != PURPOSE or request.purpose != binding.purpose:
        return deny(Reason.PURPOSE_NOT_PERMITTED)
    if grant is None:
        return deny(Reason.CONSENT_MISSING)
    try:
        consent = GrantState.model_validate(grant, from_attributes=True)
    except ValidationError:
        return deny(Reason.CONSENT_INACTIVE)
    if (
        consent.subject_ref != binding.subject_ref
        or consent.partner_id != binding.partner_id
        or consent.purpose != binding.purpose
    ):
        return deny(Reason.CONSENT_MISSING)
    if consent.revoked_at is not None:
        return deny(Reason.CONSENT_REVOKED)
    if (
        consent.notice_version != NOTICE_VERSION
        or not set(consent.scope) <= set(SCOPE)
        or len(set(consent.scope)) != len(consent.scope)
        or any(
            t.tzinfo is not None for t in (now, consent.granted_at, consent.expires_at)
        )
        or consent.granted_at > now
        or consent.expires_at <= consent.granted_at
    ):
        return deny(Reason.CONSENT_INACTIVE)
    if consent.expires_at <= now:
        return deny(Reason.CONSENT_EXPIRED)
    if (
        request.consent_version is not None
        and request.consent_version != consent.version
    ):
        return deny(Reason.CONSENT_VERSION_MISMATCH)
    try:
        rules = PublishedPolicy.model_validate(policy, from_attributes=True)
    except ValidationError:
        return deny(Reason.POLICY_UNAVAILABLE)
    if (
        rules.partner_id != binding.partner_id
        or rules.service_id != binding.service_id
        or rules.operation_id != binding.operation_id
        or rules.purpose != binding.purpose
    ):
        return deny(Reason.POLICY_UNAVAILABLE)
    if request.policy_version is not None and request.policy_version != rules.version:
        return deny(Reason.POLICY_VERSION_MISMATCH)
    if not set(rules.required) <= set(request.paths) & set(consent.scope):
        return deny(Reason.FIELD_NOT_ALLOWED)
    actions: dict[FieldPath, Literal["allow", "mask", "strip"]] = {
        rule.path: rule.action for rule in rules.fields
    }
    fields: list[FieldDecision] = []
    for path in request.paths:
        action: Literal["allow", "mask", "strip"] = (
            actions[path] if path in consent.scope and path in actions else "strip"
        )
        reason = {
            "strip": Reason.FIELD_NOT_ALLOWED,
            "allow": Reason.ALLOW,
            "mask": Reason.FIELD_MASKED,
        }[action]
        fields.append(FieldDecision(path=path, action=action, reason=reason))
    if all(field.action == "strip" for field in fields):
        return deny(Reason.FIELD_NOT_ALLOWED)
    return Decision(
        outcome="allow",
        reason=Reason.ALLOW,
        fields=tuple(fields),
        consent_version=consent.version,
        policy_version=rules.version,
    )
