"""Synthetic records for a newly migrated, temporary sender database."""

from datetime import UTC, datetime, timedelta

from backend.app.models import ApiService, ConsentGrant, Partner, Policy, Subject
from demo.identities import Identities
from sqlalchemy.orm import Session

ORGANIZATION = "demo-lender"


def seed(
    db: Session,
    identities: Identities,
    admin: str,
    origin: str,
    *,
    include_grant: bool = True,
) -> None:
    if not identities.is_admin(admin):
        raise PermissionError("Admin credential required")
    now = datetime.now(UTC).replace(tzinfo=None)
    db.add_all(
        [
            ApiService(
                id="lending",
                organization_id=ORGANIZATION,
                upstream_origin=origin,
                staging_approved=True,
                spec_revision="1.0.0",
            ),
            Partner(
                id="partner-01",
                organization_id=ORGANIZATION,
                credential_ref="demo-partner",
                operation_id="getLoan",
                purpose="loan_processing",
            ),
            *[
                Subject(
                    ref=f"subject-{index:02}",
                    organization_id=ORGANIZATION,
                    portal_identity="demo-subject"
                    if index == 2
                    else f"demo-identity-{index}",
                )
                for index in range(1, 7)
            ],
        ]
    )
    db.flush()
    if include_grant:
        db.add(
            ConsentGrant(
                id="grant-01",
                subject_ref="subject-02",
                partner_id="partner-01",
                purpose="loan_processing",
                scope=[("name",), ("loan_status",)],
                notice_version="1",
                granted_at=now,
                expires_at=now + timedelta(hours=1),
                revoked_at=None,
                version=1,
            )
        )
    db.add(
        Policy(
            id="loan-v1",
            service_id="lending",
            operation_id="getLoan",
            method="GET",
            route="/loans/{subject_ref}",
            partner_id="partner-01",
            purpose="loan_processing",
            fields=[
                {"path": ["name"], "action": "allow"},
                {"path": ["loan_status"], "action": "allow"},
            ],
            required=[("name",), ("loan_status",)],
            version=1,
            status="draft",
        )
    )
