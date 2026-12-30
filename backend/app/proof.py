"""P6 operator-side evidence for the approved synthetic lending cases."""

import asyncio
import re
import sqlite3
from dataclasses import dataclass
from hashlib import sha256
from uuid import UUID, uuid4

import httpx
from sqlalchemy import Table, select
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session

from .auth import digest
from .contracts import Reason
from .core.classification import REVISION
from .core.decisions import OPERATION, PURPOSE, ROUTE
from .gateway.audit import AuditFailure, Entry, Journal, entry_hash
from .gateway.proxy import MAX_BYTES, ORIGIN, PrivateTransport
from .models import ApiService, ConsentGrant, Credential, Partner, Policy
from .registry import PolicyView
from .scanner.cases import Cases
from .scanner.comparator import Comparison, Difference, PathRedactor, compare
from .scanner.json_data import InvalidData, decode, mapping
from .scanner.openapi import parse_spec
from .scanner.service import Result, collect, fingerprint, persist

TIMEOUT = 5.0


@dataclass(frozen=True)
class Scenario:
    case_id: str
    service_id: str
    operation: str
    route: str
    partner_id: UUID
    subject_id: UUID
    purpose: str
    fixture_revision: str
    fixture_sha256: str
    spec_revision: str
    spec_sha256: str
    classifier_revision: str
    policy_id: UUID
    policy_version: int


@dataclass(frozen=True)
class Observation:
    scenario: Scenario
    result: Result
    scope: str
    comparison: Comparison | None
    audit: Entry | None = None
    fixture_sha256: str | None = None


def summarize(baseline: Observation, protected: Observation) -> dict[str, object]:
    """Only compare complete, authorized observations with matching provenance."""
    a, b = baseline.comparison, protected.comparison
    scenario = baseline.scenario
    entry = protected.audit
    report: dict[str, object] = {
        "proof_id": str(uuid4()),
        "baseline_run": baseline.result.run_id,
        "protected_run": protected.result.run_id,
        "case": scenario.case_id,
        "operation": scenario.operation,
        "route": scenario.route,
        "purpose": scenario.purpose,
        "contract_version": scenario.spec_revision,
        "spec_sha256": scenario.spec_sha256,
        "fixture_revision": scenario.fixture_revision,
        "fixture_sha256": baseline.fixture_sha256,
        "protected_fixture_sha256": protected.fixture_sha256,
        "classifier_revision": scenario.classifier_revision,
        "policy_version": scenario.policy_version,
        "policy_id": str(scenario.policy_id),
        "partner_id": str(scenario.partner_id),
        "subject_id": str(scenario.subject_id),
        "status": "inconclusive",
        "resolved": [],
        "persists": [],
        "new": [],
        "limitation": "Limited to the observed synthetic case and declared fields.",
        "service": scenario.service_id,
        "path_scope": baseline.scope,
        "audit_verified": False,
        "baseline_status": baseline.result.status,
        "protected_status": protected.result.status,
    }
    if (
        baseline.result.run_id == protected.result.run_id
        or baseline.scenario != protected.scenario
        or any(row.result.case_id != scenario.case_id for row in (baseline, protected))
    ):
        return {**report, "reason": "scenario_mismatch"}
    if (
        a is None
        or b is None
        or any(
            row.result.status not in ("clean", "findings")
            or row.result.reason is not None
            for row in (baseline, protected)
        )
    ):
        return {
            **report,
            "reason": baseline.result.reason or protected.result.reason or "incomplete",
        }
    if (
        entry is None
        or entry.event.outcome != "allow"
        or entry.event.reason != Reason.ALLOW
        or entry.current_hash != entry_hash(entry)
    ):
        return {**report, "reason": "unverified_transfer"}
    event, context = entry.event, entry.context
    if (
        not baseline.fixture_sha256
        or baseline.fixture_sha256 != scenario.fixture_sha256
        or protected.fixture_sha256 != baseline.fixture_sha256
        or context.fixture_sha256 != protected.fixture_sha256
    ):
        return {**report, "reason": "fixture_unverified_or_mismatched"}
    if (
        event.partner_id != scenario.partner_id
        or context.subject_id != scenario.subject_id
        or event.purpose != scenario.purpose
        or context.operation_id != scenario.operation
        or context.policy_id != scenario.policy_id
        or event.policy_version != scenario.policy_version
        or context.grant_id is None
        or event.consent_version is None
    ):
        return {**report, "reason": "authorization_mismatch"}
    report.update(
        {
            "audit_verified": True,
            "audit_sequence": entry.sequence,
            "audit_hash": entry.current_hash,
            "transfer_id": str(event.transfer_id),
            "consent_version": event.consent_version,
            "grant_id": str(context.grant_id),
            "consent_state": "active_at_release",
            "policy_state": "published_at_release",
        }
    )
    if a.expected != b.expected or not a.observed or not b.observed:
        return {**report, "reason": "coverage_mismatch"}
    if any(
        row.result.finding_count != len(data.findings)
        or row.result.status != ("findings" if data.findings else "clean")
        for row, data in ((baseline, a), (protected, b))
    ):
        return {**report, "reason": "inconsistent_observation"}
    if (
        not baseline.scope
        or baseline.scope != protected.scope
        or baseline.scope != str(context.path_scope)
    ) and any(
        segment and segment.startswith("[redacted:")
        for paths in (a.expected, a.observed, b.observed)
        for path, _ in paths
        for segment in path
    ):
        return {**report, "reason": "opaque_scope_mismatch"}

    def link(diff: Difference) -> dict[str, object]:
        return {
            "path": diff.path,
            "discrepancy": diff.discrepancy,
            "finding_key": fingerprint(scenario.case_id, diff),
            "observed": diff.observed,
            "expected": diff.expected,
        }

    if any(d.discrepancy == "missing_required" for d in a.findings | b.findings):
        return {
            **report,
            "reason": "missing_required",
            "protected_discrepancies": [link(d) for d in sorted(b.findings, key=str)],
        }
    if any(d.discrepancy == "type_mismatch" for d in b.findings):
        return {
            **report,
            "reason": "schema_mismatch",
            "protected_discrepancies": [link(d) for d in sorted(b.findings, key=str)],
        }
    if not a.findings:
        return {
            **report,
            "reason": "no_baseline_findings",
            "new": [link(d) for d in sorted(b.findings, key=str)],
        }

    observed = {path for path, _ in b.observed}
    remaining = {(d.path, d.discrepancy) for d in b.findings}
    previous = {(d.path, d.discrepancy) for d in a.findings}
    resolved: list[dict[str, object]] = []
    persists: list[dict[str, object]] = []
    for diff in sorted(a.findings, key=str):
        still_present = (diff.path, diff.discrepancy) in remaining or (
            diff.discrepancy == "extra" and diff.path in observed
        )
        item = link(diff)
        item["action"] = next(
            (field.action for field in event.fields if field.path == diff.path), None
        )
        (persists if still_present else resolved).append(item)
    new = [
        link(d)
        for d in sorted(b.findings, key=str)
        if (d.path, d.discrepancy) not in previous
    ]
    if not persists and not new:
        actions = {field.path: field.action for field in event.fields}
        if any(actions.get(diff.path) != "strip" for diff in a.findings):
            return {**report, "reason": "unverified_removal"}
    return {
        **report,
        "status": "findings" if persists or new else "clean",
        "resolved": resolved,
        "persists": persists,
        "new": new,
    }


class ProofSession:
    """A trusted operator process, with one immutable case and one private path key."""

    def __init__(
        self,
        db: Session,
        journal: Journal,
        spec: bytes,
        cases: bytes,
        fixture_sha256: str,
        case_id: str,
        policy: PolicyView,
    ) -> None:
        self.db = db
        self.journal = journal
        self.manifest = Cases.model_validate(decode(cases, 16384))
        selected = next(
            (case for case in self.manifest.cases if case.id == case_id), None
        )
        if selected is None:
            raise PermissionError("Unapproved case")
        self.case = selected
        stored = db.get(Policy, policy.id)
        if (
            stored is None
            or PolicyView.model_validate(stored, from_attributes=True) != policy
        ):
            raise PermissionError("Policy does not match reviewed version")
        self.policy = policy
        service = db.get(ApiService, policy.service_id)
        partner = db.get(Partner, policy.partner_id)
        if (
            not service
            or service.id != "lending"
            or service.upstream_origin != ORIGIN
            or not service.staging_approved
            or not partner
            or partner.organization_id != service.organization_id
            or partner.id != self.manifest.partner_id
            or policy.purpose != self.manifest.purpose
            or service.spec_revision != self.manifest.fixture_revision
            or not re.fullmatch("[0-9a-f]{64}", fixture_sha256)
        ):
            raise PermissionError("Unapproved proof scope")
        self.service = service
        self.operation = parse_spec(spec, service.spec_revision)
        if 200 not in self.operation.statuses:
            raise InvalidData("Missing success contract")
        self.redactor = PathRedactor()
        self.scenario = Scenario(
            case_id,
            service.id,
            OPERATION,
            ROUTE,
            journal.pseudonym("partner", partner.id),
            journal.pseudonym("subject", self.case.subject_ref),
            PURPOSE,
            self.manifest.fixture_revision,
            fixture_sha256,
            service.spec_revision,
            sha256(spec).hexdigest(),
            REVISION,
            journal.pseudonym("policy", policy.id),
            policy.version,
        )

    def record(
        self,
        stage: str,
        comparison: Comparison | None,
        reason: str | None,
        audit: Entry | None = None,
        *,
        fixture_sha256: str | None = None,
    ) -> Observation:
        scope = self.redactor.scope_id
        identity = {
            "spec_sha256": self.scenario.spec_sha256,
            "path_scope": scope,
            "operation": OPERATION,
            "route": ROUTE,
            "purpose": PURPOSE,
            "policy_id": str(self.scenario.policy_id),
            "policy_version": str(self.scenario.policy_version),
            "partner_id": str(self.scenario.partner_id),
            "subject_id": str(self.scenario.subject_id),
        }
        if fixture_sha256 is not None:
            identity["fixture_sha256"] = fixture_sha256
        if audit:
            identity["transfer_id"] = str(audit.event.transfer_id)
            identity["audit_hash"] = audit.current_hash
            identity["audit_sequence"] = str(audit.sequence)
        result = persist(
            self.db,
            self.service,
            self.manifest,
            self.case,
            comparison,
            reason,
            identity,
            stage=stage,
        )
        self.db.commit()
        return Observation(
            self.scenario, result, scope, comparison, audit, fixture_sha256
        )

    async def baseline(self, scanner_token: str) -> Observation:
        role = self.db.scalar(
            select(Credential).where(
                Credential.digest == digest(scanner_token),
                Credential.role == "scanner",
                Credential.active.is_(True),
                Credential.organization_id == self.service.organization_id,
            )
        )
        if not role:
            raise PermissionError("Scanner credential required")
        transport = PrivateTransport(
            scanner_token, fixture_sha256=self.scenario.fixture_sha256
        )
        async with httpx.AsyncClient(
            base_url=ORIGIN,
            transport=transport,
            trust_env=False,
            follow_redirects=False,
            headers={
                "Authorization": "Bearer " + scanner_token,
                "Accept-Encoding": "identity",
            },
        ) as client:
            try:
                comparison, reason = await collect(
                    client,
                    self.case,
                    self.operation,
                    self.redactor,
                    expected_fixture_sha256=self.scenario.fixture_sha256,
                )
            except InvalidData, OSError, ValueError:
                comparison, reason = None, "upstream_failure"
        return self.record(
            "raw",
            comparison,
            reason,
            fixture_sha256=comparison.fixture_sha256
            if comparison is not None
            else None,
        )

    def verified_entry(self, transfer_id: UUID, previous_sequence: int) -> Entry:
        with self.journal.locked_head(self.service.organization_id, write=False) as (
            _,
            head,
        ):
            self.journal.verify(self.db, head)
            if head.sequence != previous_sequence + 1:
                raise AuditFailure("No unique new transfer")
            table: Table = self.db.connection().info["audit_records"]
            row = self.db.scalar(
                select(table.c.body).where(
                    table.c.organization_id == str(head.organization_id),
                    table.c.sequence == head.sequence,
                )
            )
            if row is None:
                raise AuditFailure("No transfer record")
            entry = Entry.model_validate_json(row)
            if (
                entry.event.transfer_id != transfer_id
                or entry.context.subject_id != self.scenario.subject_id
                or entry.context.service_id
                != self.journal.pseudonym("service", self.service.id)
            ):
                raise AuditFailure("Wrong transfer")
            grant = self.db.scalar(
                select(ConsentGrant).where(
                    ConsentGrant.partner_id == self.policy.partner_id,
                    ConsentGrant.subject_ref == self.case.subject_ref,
                    ConsentGrant.purpose == PURPOSE,
                    ConsentGrant.version == entry.event.consent_version,
                )
            )
            current = self.db.get(Policy, self.policy.id, populate_existing=True)
            if (
                grant is None
                or entry.context.grant_id != self.journal.pseudonym("grant", grant.id)
                or current is None
                or current.status != "published"
                or PolicyView.model_validate(current, from_attributes=True)
                != self.policy.model_copy(update={"status": "published"})
            ):
                raise AuditFailure("Unmatched consent or policy")
            return entry

    async def replay(self, port: int, access_token: str) -> Observation:
        if not 1 <= port <= 65535:
            raise PermissionError("Invalid gateway port")
        comparison = None
        entry = None
        reason = None
        try:
            with self.journal.locked_head(
                self.service.organization_id, write=False
            ) as (_, head):
                previous_sequence = head.sequence
            async with (
                asyncio.timeout(TIMEOUT),
                httpx.AsyncClient(
                    base_url=f"http://127.0.0.1:{port}",
                    trust_env=False,
                    follow_redirects=False,
                    headers={
                        "Authorization": "Bearer " + access_token,
                        "Accept-Encoding": "identity",
                    },
                    timeout=TIMEOUT,
                ) as client,
                client.stream(
                    "GET",
                    f"/gateway/loans/{self.case.subject_ref}",
                    params={"purpose": PURPOSE},
                ) as response,
            ):
                if (
                    response.status_code != 200
                    or self.case.expected_status != 200
                    or self.case.expected_schema != "loan_summary"
                ):
                    reason = "denied_or_failed"
                elif (
                    response.headers.get("content-type") != "application/json"
                    or response.headers.get("content-encoding", "identity")
                    != "identity"
                ):
                    reason = "unsupported_content"
                else:
                    body = bytearray()
                    async for chunk in response.aiter_bytes():
                        if len(body) + len(chunk) > MAX_BYTES:
                            raise InvalidData("Response limit exceeded")
                        body.extend(chunk)
                    value = mapping(decode(bytes(body), MAX_BYTES))
                    comparison = compare(
                        self.operation.schema, value, redactor=self.redactor
                    )
                    entry = self.verified_entry(
                        UUID(response.headers["X-Transfer-ID"]), previous_sequence
                    )
                    if entry.context.fixture_sha256 != self.scenario.fixture_sha256:
                        reason = "fixture_unverified_or_mismatched"
        except httpx.TimeoutException, TimeoutError:
            reason = "timeout"
        except (
            AuditFailure,
            sqlite3.Error,
            SQLAlchemyError,
            KeyError,
            ValueError,
            OSError,
            httpx.HTTPError,
            httpx.InvalidURL,
        ):
            reason = "invalid_response_or_audit"
        return self.record(
            "protected",
            comparison if not reason else None,
            reason,
            entry,
            fixture_sha256=entry.context.fixture_sha256 if entry is not None else None,
        )
