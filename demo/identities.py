"""Per-run credentials for the synthetic environment."""

from dataclasses import dataclass, field
from datetime import UTC, datetime, timedelta
from secrets import compare_digest, token_urlsafe

from backend.app.models import Partner, Subject
from sqlalchemy.orm import Session


@dataclass(frozen=True, repr=False)
class Identities:
    admin: str = field(default_factory=token_urlsafe, init=False)
    scanner: str = field(default_factory=token_urlsafe, init=False)
    partner: str = field(default_factory=token_urlsafe, init=False)
    subject: str = field(default_factory=token_urlsafe, init=False)
    expires: datetime = field(
        default_factory=lambda: datetime.now(UTC) + timedelta(minutes=15)
    )

    def is_admin(self, credential: str) -> bool:
        return compare_digest(credential.encode(), self.admin.encode())

    def authorize_partner(
        self, db: Session, credential: str, operation: str, purpose: str
    ) -> bool:
        if not compare_digest(credential.encode(), self.partner.encode()):
            return False
        partner = db.get(Partner, "partner-01")
        return (
            partner is not None
            and partner.credential_ref == "demo-partner"
            and partner.operation_id == operation
            and partner.purpose == purpose
        )

    def subject_session(self, db: Session, credential: str) -> str | None:
        if datetime.now(UTC) >= self.expires or not compare_digest(
            credential.encode(), self.subject.encode()
        ):
            return None
        subject = db.get(Subject, "subject-02")
        if subject and subject.portal_identity == "demo-subject":
            return subject.ref
        return None
