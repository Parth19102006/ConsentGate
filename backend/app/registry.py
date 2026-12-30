"""Subject-bound consent and scoped policy versions for the lending demo."""

from datetime import UTC, datetime, timedelta
from typing import Annotated, Literal
from uuid import uuid4

from fastapi import APIRouter, Depends, HTTPException
from pydantic import AwareDatetime, ValidationError
from sqlalchemy import select

from .auth import Db, admin, subject, utc_now
from .contracts import Contract, FieldPath
from .core.decisions import (
    NOTICE_VERSION,
    OPERATION,
    PURPOSE,
    SCOPE,
    Paths,
    PolicyDraft,
    Version,
)
from .models import (
    ApiService,
    ConsentEvent,
    ConsentGrant,
    Credential,
    Partner,
    PartnerAccess,
    Policy,
    Subject,
)

router = APIRouter(prefix="/api")
Admin = Annotated[Credential, Depends(admin)]
SubjectIdentity = Annotated[Credential, Depends(subject)]


class Notice(Contract):
    partner_id: str
    purpose: str = PURPOSE
    notice_version: str = NOTICE_VERSION
    fields: tuple[FieldPath, ...] = SCOPE
    text: str = (
        "Allow the loan partner to receive selected fields until expiry. "
        "You can revoke this consent at any time."
    )


class GrantRequest(Contract):
    partner_id: str
    purpose: Literal["loan_processing"]
    notice_version: Literal["1"]
    scope: Paths
    expires_at: AwareDatetime


class GrantView(Contract):
    id: str
    partner_id: str
    purpose: str
    notice_version: str
    scope: tuple[FieldPath, ...]
    granted_at: AwareDatetime
    expires_at: AwareDatetime
    revoked_at: AwareDatetime | None
    version: int
    status: Literal["active", "expired", "revoked", "inactive"]


def owner(db: Db, identity: SubjectIdentity) -> Subject:
    row = db.scalar(
        select(Subject).where(
            Subject.portal_identity == identity.principal,
            Subject.organization_id == identity.organization_id,
        )
    )
    if row is None:
        raise HTTPException(403, "FORBIDDEN")
    return row


def subject_partners(db: Db, user: Subject) -> list[Partner]:
    return list(
        db.scalars(
            select(Partner)
            .join(PartnerAccess)
            .join(ApiService)
            .where(
                PartnerAccess.subject_ref == user.ref,
                Partner.organization_id == user.organization_id,
                ApiService.organization_id == user.organization_id,
                ApiService.staging_approved.is_(True),
                Partner.operation_id == OPERATION,
                Partner.purpose == PURPOSE,
            )
            .distinct()
            .order_by(Partner.id)
        )
    )


def view_grant(row: ConsentGrant, now: datetime) -> GrantView:
    status: Literal["active", "expired", "revoked", "inactive"] = "active"
    if row.revoked_at is not None:
        status = "revoked"
    elif row.expires_at <= now:
        status = "expired"
    elif row.granted_at > now or row.notice_version != NOTICE_VERSION:
        status = "inactive"
    return GrantView(
        id=row.id,
        partner_id=row.partner_id,
        purpose=row.purpose,
        notice_version=row.notice_version,
        scope=tuple(row.scope),
        granted_at=row.granted_at.replace(tzinfo=UTC),
        expires_at=row.expires_at.replace(tzinfo=UTC),
        revoked_at=row.revoked_at.replace(tzinfo=UTC) if row.revoked_at else None,
        version=row.version,
        status=status,
    )


@router.get("/subject/notices")
def notices(db: Db, identity: SubjectIdentity) -> list[Notice]:
    return [
        Notice(partner_id=row.id) for row in subject_partners(db, owner(db, identity))
    ]


@router.get("/subject/consents")
def list_grants(db: Db, identity: SubjectIdentity) -> list[GrantView]:
    user = owner(db, identity)
    rows = db.scalars(
        select(ConsentGrant)
        .join(Partner)
        .where(
            ConsentGrant.subject_ref == user.ref,
            Partner.organization_id == user.organization_id,
        )
        .order_by(ConsentGrant.granted_at.desc())
    )
    now = utc_now()
    return [view_grant(row, now) for row in rows]


@router.post("/subject/consents", status_code=201)
def grant(body: GrantRequest, db: Db, identity: SubjectIdentity) -> GrantView:
    user = owner(db, identity)
    if body.partner_id not in {row.id for row in subject_partners(db, user)}:
        raise HTTPException(403, "FORBIDDEN")
    if not set(body.scope) <= set(SCOPE) or len(set(body.scope)) != len(body.scope):
        raise HTTPException(422, "INVALID_SCOPE")
    now = utc_now()
    expires = body.expires_at.astimezone(UTC).replace(tzinfo=None)
    if not now < expires <= now + timedelta(days=30):
        raise HTTPException(422, "INVALID_EXPIRY")
    previous = db.scalar(
        select(ConsentGrant)
        .where(
            ConsentGrant.subject_ref == user.ref,
            ConsentGrant.partner_id == body.partner_id,
            ConsentGrant.purpose == body.purpose,
        )
        .order_by(ConsentGrant.version.desc())
        .limit(1)
    )
    if previous and previous.revoked_at is None and previous.expires_at > now:
        raise HTTPException(409, "ACTIVE_GRANT_EXISTS")
    row = ConsentGrant(
        id=str(uuid4()),
        subject_ref=user.ref,
        partner_id=body.partner_id,
        purpose=body.purpose,
        scope=list(body.scope),
        notice_version=body.notice_version,
        granted_at=now,
        expires_at=expires,
        version=previous.version + 1 if previous else 1,
    )
    db.add(row)
    db.flush()
    db.add(
        ConsentEvent(id=str(uuid4()), grant_id=row.id, action="grant", recorded_at=now)
    )
    return view_grant(row, now)


@router.post("/subject/consents/{grant_id}/revoke")
def revoke(grant_id: str, db: Db, identity: SubjectIdentity) -> GrantView:
    user = owner(db, identity)
    row = db.scalar(
        select(ConsentGrant)
        .join(Partner)
        .where(
            ConsentGrant.id == grant_id,
            ConsentGrant.subject_ref == user.ref,
            Partner.organization_id == user.organization_id,
        )
    )
    if row is None:
        raise HTTPException(404, "NOT_FOUND")
    now = utc_now()
    if row.revoked_at is None:
        row.revoked_at = now
        db.add(
            ConsentEvent(
                id=str(uuid4()), grant_id=row.id, action="revoke", recorded_at=now
            )
        )
    return view_grant(row, now)


class PolicyView(PolicyDraft):
    id: str
    version: Version
    status: Literal["draft", "published", "retired"]


class Publication(Contract):
    expected_version: Version


def policy_view(row: Policy) -> PolicyView:
    try:
        return PolicyView.model_validate(row, from_attributes=True)
    except ValidationError:
        raise HTTPException(409, "POLICY_UNAVAILABLE") from None


def scoped_policies(db: Db, identity: Admin) -> list[Policy]:
    return list(
        db.scalars(
            select(Policy)
            .join(ApiService)
            .join(Partner)
            .where(
                ApiService.organization_id == identity.organization_id,
                Partner.organization_id == identity.organization_id,
            )
            .order_by(Policy.version.desc())
        )
    )


def validate_policy(db: Db, identity: Admin, body: PolicyDraft) -> None:
    service = db.get(ApiService, body.service_id)
    partner = db.get(Partner, body.partner_id)
    if (
        not service
        or not partner
        or not service.staging_approved
        or service.organization_id != identity.organization_id
        or partner.organization_id != identity.organization_id
        or partner.purpose != body.purpose
        or partner.operation_id != body.operation_id
    ):
        raise HTTPException(403, "FORBIDDEN")


@router.post("/policies/validate")
def validate_draft(body: PolicyDraft, db: Db, identity: Admin) -> PolicyDraft:
    validate_policy(db, identity, body)
    return body


@router.get("/policies")
def list_policies(db: Db, identity: Admin) -> list[PolicyView]:
    return [policy_view(row) for row in scoped_policies(db, identity)]


def same_scope(row: Policy, draft: PolicyDraft) -> bool:
    return (
        row.service_id == draft.service_id
        and row.partner_id == draft.partner_id
        and row.operation_id == draft.operation_id
        and row.purpose == draft.purpose
    )


@router.post("/policies", status_code=201)
def draft_policy(body: PolicyDraft, db: Db, identity: Admin) -> PolicyView:
    validate_policy(db, identity, body)
    previous = next(
        (row for row in scoped_policies(db, identity) if same_scope(row, body)), None
    )
    data = body.model_dump(mode="json", exclude={"default_action"})
    row = Policy(
        id=str(uuid4()),
        status="draft",
        version=previous.version + 1 if previous else 1,
        **data,
    )
    db.add(row)
    return policy_view(row)


def history(policy_id: str, db: Db, identity: Admin) -> list[Policy]:
    rows = scoped_policies(db, identity)
    current = next((row for row in rows if row.id == policy_id), None)
    if current is None:
        raise HTTPException(404, "NOT_FOUND")
    anchor = policy_view(current)
    return [row for row in rows if same_scope(row, anchor)]


@router.get("/policies/{policy_id}/versions")
def versions(policy_id: str, db: Db, identity: Admin) -> list[PolicyView]:
    return [policy_view(row) for row in history(policy_id, db, identity)]


@router.post("/policies/{policy_id}/publish")
def publish(policy_id: str, body: Publication, db: Db, identity: Admin) -> PolicyView:
    rows = history(policy_id, db, identity)
    current = rows[0]
    if (
        current.id != policy_id
        or current.version != body.expected_version
        or current.status != "draft"
    ):
        raise HTTPException(409, "STALE_POLICY")
    validate_policy(db, identity, policy_view(current))
    for row in rows[1:]:
        if row.status == "published":
            row.status = "retired"
    current.status = "published"
    return policy_view(current)
