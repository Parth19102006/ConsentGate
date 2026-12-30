"""Sender storage. Credentials and raw response values stay out of these tables."""

from datetime import datetime

from sqlalchemy import JSON, CheckConstraint, ForeignKey, UniqueConstraint
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column

from .contracts import FieldPath


class Base(DeclarativeBase):
    pass


class ApiService(Base):
    __tablename__ = "api_services"

    id: Mapped[str] = mapped_column(primary_key=True)
    organization_id: Mapped[str]
    upstream_origin: Mapped[str]
    staging_approved: Mapped[bool]
    spec_revision: Mapped[str]


class Subject(Base):
    __tablename__ = "subjects"

    ref: Mapped[str] = mapped_column(primary_key=True)
    organization_id: Mapped[str]
    portal_identity: Mapped[str] = mapped_column(unique=True)


class Partner(Base):
    __tablename__ = "partners"

    id: Mapped[str] = mapped_column(primary_key=True)
    organization_id: Mapped[str]
    credential_ref: Mapped[str] = mapped_column(unique=True)
    operation_id: Mapped[str]
    purpose: Mapped[str]


class ConsentGrant(Base):
    __tablename__ = "consent_grants"
    __table_args__ = (
        UniqueConstraint("subject_ref", "partner_id", "purpose", "version"),
        CheckConstraint("version > 0 AND expires_at > granted_at"),
    )

    id: Mapped[str] = mapped_column(primary_key=True)
    subject_ref: Mapped[str] = mapped_column(ForeignKey("subjects.ref"))
    partner_id: Mapped[str] = mapped_column(ForeignKey("partners.id"))
    purpose: Mapped[str]
    scope: Mapped[list[FieldPath]] = mapped_column(JSON)
    notice_version: Mapped[str]
    granted_at: Mapped[datetime]
    expires_at: Mapped[datetime]
    revoked_at: Mapped[datetime | None]
    version: Mapped[int]


class Policy(Base):
    __tablename__ = "policies"
    __table_args__ = (
        UniqueConstraint(
            "service_id", "operation_id", "partner_id", "purpose", "version"
        ),
        CheckConstraint("version > 0"),
        CheckConstraint("status IN ('draft', 'published', 'retired')"),
    )

    id: Mapped[str] = mapped_column(primary_key=True)
    service_id: Mapped[str] = mapped_column(ForeignKey("api_services.id"))
    operation_id: Mapped[str]
    method: Mapped[str]
    route: Mapped[str]
    partner_id: Mapped[str] = mapped_column(ForeignKey("partners.id"))
    purpose: Mapped[str]
    fields: Mapped[list[dict[str, object]]] = mapped_column(JSON)
    required: Mapped[list[FieldPath]] = mapped_column(JSON)
    version: Mapped[int]
    status: Mapped[str]


class ScanRun(Base):
    __tablename__ = "scan_runs"
    __table_args__ = (CheckConstraint("stage IN ('raw', 'protected')"),)

    id: Mapped[str] = mapped_column(primary_key=True)
    service_id: Mapped[str] = mapped_column(ForeignKey("api_services.id"))
    case_id: Mapped[str]
    stage: Mapped[str]
    status: Mapped[str]
    classifier_revision: Mapped[str | None]
    spec_revision: Mapped[str | None]
    fixture_revision: Mapped[str | None]
    reason_code: Mapped[str | None]
    coverage: Mapped[dict[str, object] | None] = mapped_column(JSON)


class Finding(Base):
    __tablename__ = "findings"
    __table_args__ = (UniqueConstraint("run_id", "finding_key", name="uq_run_finding"),)

    id: Mapped[str] = mapped_column(primary_key=True)
    run_id: Mapped[str] = mapped_column(ForeignKey("scan_runs.id"))
    finding_key: Mapped[str | None]
    path: Mapped[FieldPath] = mapped_column(JSON)
    observed_type: Mapped[str | None]
    expected_type: Mapped[str | None]
    discrepancy: Mapped[str]
    category: Mapped[str | None]
    confidence: Mapped[float | None]
    classification: Mapped[str | None]
    confidence_band: Mapped[str | None]
    evidence: Mapped[dict[str, str] | None] = mapped_column(JSON)
    evidence_code: Mapped[str | None]
    status: Mapped[str]
