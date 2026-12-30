"""Run the approved baseline cases and persist only redacted metadata."""

import asyncio
import json
import re
from dataclasses import dataclass
from hashlib import sha256
from uuid import NAMESPACE_URL, uuid4, uuid5

import httpx
from pydantic import ValidationError
from sqlalchemy.orm import Session

from ..contracts import FieldPath
from ..core.classification import REVISION, unknown
from ..models import ApiService, Finding, ScanRun
from .cases import Case, Cases
from .comparator import Comparison, Difference, PathRedactor, compare
from .json_data import InvalidData, decode
from .openapi import ROUTE, Operation, Unsupported, parse_spec

MAX_BYTES = 64 * 1024
TIMEOUT = 3.0


@dataclass(frozen=True)
class Result:
    case_id: str
    status: str
    reason: str | None
    finding_count: int
    run_id: str


def approved_origin(db: Session, origin: str) -> ApiService:
    match = re.fullmatch(r"http://127\.0\.0\.1:([1-9][0-9]{0,4})", origin)
    service = db.get(ApiService, "lending")
    if (
        not match
        or int(match[1]) > 65535
        or service is None
        or not service.staging_approved
        or service.upstream_origin != origin
    ):
        raise PermissionError("Unapproved staging origin")
    return service


async def collect(
    client: httpx.AsyncClient,
    case: Case,
    operation: Operation,
    redactor: PathRedactor,
    *,
    expected_fixture_sha256: str | None = None,
) -> tuple[Comparison | None, str | None]:
    path = ROUTE.replace("{subject_ref}", case.subject_ref)
    try:
        async with asyncio.timeout(TIMEOUT), client.stream("GET", path) as response:
            status = response.status_code
            if 300 <= status < 400:
                return None, "redirect"
            if status not in operation.statuses or status != case.expected_status:
                return None, "unexpected_status"
            if status != 200:
                return None, "http_error"
            actual = response.extensions.get("verified_fixture_sha256")
            if (
                expected_fixture_sha256 is not None
                and actual != expected_fixture_sha256
            ):
                return None, "fixture_unverified"
            media = (
                response.headers.get("content-type", "").split(";")[0].strip().lower()
            )
            if (
                media != "application/json"
                or response.headers.get("content-encoding", "identity").lower()
                != "identity"
            ):
                return None, "unsupported_content"
            body = bytearray()
            async for chunk in response.aiter_raw():
                if len(body) + len(chunk) > MAX_BYTES:
                    return None, "body_limit"
                body.extend(chunk)
        value = decode(bytes(body), MAX_BYTES)
        if case.expected_schema != "loan_summary":
            return None, "unexpected_fixture"
        comparison = compare(operation.schema, value, redactor=redactor)
        if expected_fixture_sha256 is not None and isinstance(actual, str):
            comparison.fixture_sha256 = actual
        return comparison, None
    except TimeoutError, httpx.TimeoutException:
        return None, "timeout"
    except httpx.HTTPError, httpx.InvalidURL:
        return None, "transport_error"
    except InvalidData:
        return None, "invalid_response"


def coverage(paths: set[tuple[FieldPath, str]]) -> list[dict[str, object]]:
    return [
        {"path": path, "type": kind}
        for path, kind in sorted(paths, key=lambda pair: json.dumps(pair))
    ]


def fingerprint(case_id: str, difference: Difference) -> str:
    identity = json.dumps(
        [
            "lending",
            "getLoan",
            case_id,
            difference.path,
            difference.discrepancy,
            difference.observed,
            difference.expected,
        ]
    )
    return str(uuid5(NAMESPACE_URL, identity))


def persist(
    db: Session,
    service: ApiService,
    manifest: Cases,
    case: Case,
    comparison: Comparison | None,
    reason: str | None,
    identity: dict[str, str] | None = None,
    *,
    stage: str = "raw",
) -> Result:
    status = (
        "incomplete"
        if comparison is None
        else ("findings" if comparison.findings else "clean")
    )
    run = ScanRun(
        id=str(uuid4()),
        service_id=service.id,
        stage=stage,
        case_id=case.id,
        status=status,
        classifier_revision=REVISION if comparison is not None else None,
        reason_code=reason,
        spec_revision=service.spec_revision,
        fixture_revision=manifest.fixture_revision,
        coverage=None
        if comparison is None
        else {
            **(identity or {}),
            "expected": coverage(comparison.expected),
            "observed": coverage(comparison.observed),
        },
    )
    db.add(run)
    db.flush()
    if comparison is None:
        return Result(case.id, status, reason, 0, run.id)
    for difference in comparison.findings:
        key = fingerprint(case.id, difference)
        assessment = comparison.assessments.get(difference.path) or unknown(
            "missing_value"
        )
        db.add(
            Finding(
                id=str(uuid5(NAMESPACE_URL, f"{run.id}:{key}")),
                run_id=run.id,
                finding_key=key,
                path=difference.path or ("$",),
                observed_type=difference.observed,
                expected_type=difference.expected,
                discrepancy=difference.discrepancy,
                category=assessment.category,
                classification=assessment.classification,
                confidence_band=assessment.confidence,
                evidence_code=assessment.evidence_code,
                evidence={
                    "source": assessment.source,
                    "explanation": assessment.explanation,
                    "remediation": assessment.remediation,
                },
                status="open",
            )
        )
    db.flush()
    return Result(case.id, status, reason, len(comparison.findings), run.id)


async def scan(
    db: Session, *, origin: str, scanner_token: str, cases: bytes, spec: bytes
) -> list[Result]:
    """The caller owns the transaction. Invalid scope fails before any request."""
    service = approved_origin(db, origin)
    try:
        manifest = Cases.model_validate(decode(cases, 16 * 1024))
    except ValidationError, InvalidData:
        raise PermissionError("Invalid case manifest") from None
    if service.spec_revision != manifest.fixture_revision:
        raise PermissionError("Unapproved revision")
    if not re.fullmatch(r"[A-Za-z0-9_-]{32,128}", scanner_token):
        raise PermissionError("Invalid scanner credential")
    try:
        operation = parse_spec(spec, service.spec_revision)
    except Unsupported:
        return [
            persist(db, service, manifest, case, None, "unsupported_spec")
            for case in manifest.cases
        ]
    except InvalidData:
        return [
            persist(db, service, manifest, case, None, "invalid_spec")
            for case in manifest.cases
        ]

    # Scope the secret to the caller's in-memory session. Only its public
    # scope identifier and the exact contract digest are written to SQLite.
    redactor = db.info.get("path_redactor")
    if redactor is None:
        redactor = PathRedactor()
        db.info["path_redactor"] = redactor
    if not isinstance(redactor, PathRedactor):
        raise TypeError("Invalid path redactor")
    identity = {
        "spec_sha256": sha256(spec).hexdigest(),
        "path_scope": redactor.scope_id,
    }
    results: list[Result] = []
    async with httpx.AsyncClient(
        base_url=origin,
        headers={
            "Authorization": f"Bearer {scanner_token}",
            "Accept-Encoding": "identity",
        },
        timeout=TIMEOUT,
        follow_redirects=False,
        trust_env=False,
    ) as client:
        for case in manifest.cases:
            comparison, reason = await collect(client, case, operation, redactor)
            results.append(
                persist(db, service, manifest, case, comparison, reason, identity)
            )
    return results
