"""Resolve authoritative state for a partner decision check."""

from typing import Annotated

from fastapi import APIRouter, Depends
from sqlalchemy import select

from .auth import Db, partner, utc_now
from .contracts import Reason
from .core.decisions import KNOWN, Binding, Decision, DecisionRequest, decide, deny
from .models import (
    ApiService,
    ConsentGrant,
    Credential,
    Partner,
    PartnerAccess,
    Policy,
    Subject,
)

router = APIRouter(prefix="/api/partners")


@router.post("/decision")
def check_decision(
    body: DecisionRequest, db: Db, identity: Annotated[Credential, Depends(partner)]
) -> Decision:
    actor = db.scalar(
        select(Partner).where(
            Partner.credential_ref == identity.principal,
            Partner.organization_id == identity.organization_id,
        )
    )
    service = db.get(ApiService, body.service_id)
    if (
        not actor
        or not service
        or not service.staging_approved
        or service.organization_id != identity.organization_id
    ):
        return deny(Reason.PARTNER_NOT_AUTHORIZED)
    subject = db.get(Subject, body.subject_ref)
    access = db.get(PartnerAccess, (actor.id, body.subject_ref, service.id))
    if not subject or subject.organization_id != identity.organization_id or not access:
        return deny(Reason.SUBJECT_NOT_AUTHORIZED)
    binding = Binding(
        actor.id, service.id, subject.ref, actor.operation_id, actor.purpose
    )
    grant = db.scalar(
        select(ConsentGrant)
        .where(
            ConsentGrant.subject_ref == subject.ref,
            ConsentGrant.partner_id == actor.id,
            ConsentGrant.purpose == actor.purpose,
        )
        .order_by(ConsentGrant.version.desc())
        .limit(1)
    )
    policies = db.scalars(
        select(Policy).where(
            Policy.service_id == service.id,
            Policy.partner_id == actor.id,
            Policy.operation_id == actor.operation_id,
            Policy.purpose == actor.purpose,
            Policy.status == "published",
        )
    ).all()
    policy = policies[0] if len(policies) == 1 else None
    result = decide(body, binding, grant, policy, utc_now())
    # The API must never reflect an untrusted key in its response.
    return result.model_copy(
        update={
            "fields": tuple(
                field
                if field.path in KNOWN
                else field.model_copy(update={"path": ("[redacted]",)})
                for field in result.fields
            )
        }
    )
