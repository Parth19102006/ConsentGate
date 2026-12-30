import asyncio
import json
from dataclasses import replace
from datetime import UTC, datetime
from pathlib import Path
from secrets import token_bytes
from typing import Any, cast
from uuid import UUID, uuid4

import httpx
import pytest
from backend.tests.test_control import control_api
from demo.lending_api import DEMO
from demo.proof import run
from sqlalchemy.orm import Session

from app.contracts import FieldDecision, Reason, TransferEvent
from app.gateway.audit import (
    GENESIS,
    Entry,
    Journal,
    TransferContext,
    canonical,
    entry_hash,
)
from app.proof import Observation, ProofSession, Scenario, summarize
from app.registry import PolicyView
from app.scanner.comparator import PathRedactor, compare
from app.scanner.openapi import parse_spec
from app.scanner.service import Result

SPEC = (DEMO / "openapi/lending.json").read_bytes()
CASES = (DEMO / "cases/loans.json").read_bytes()
RULE = parse_spec(SPEC, "1.0.0").schema
CLEAN = {"name": "Synthetic", "loan_status": "pending"}
RAW = {**CLEAN, "phone": "synthetic"}
SCENARIO = Scenario(
    "leaky",
    "lending",
    "getLoan",
    "/loans/{subject_ref}",
    uuid4(),
    uuid4(),
    "loan_processing",
    "1.0.0",
    "a" * 64,
    "1.0.0",
    "spec",
    "rules",
    uuid4(),
    1,
)


def observation(
    data: object, redactor: PathRedactor, *, protected: bool
) -> Observation:
    comparison = compare(RULE, data, redactor=redactor)
    result = Result(
        "leaky",
        "findings" if comparison.findings else "clean",
        None,
        len(comparison.findings),
        str(uuid4()),
    )
    entry = None
    if protected:
        event = TransferEvent(
            transfer_id=uuid4(),
            request_id=uuid4(),
            partner_id=SCENARIO.partner_id,
            purpose="loan_processing",
            outcome="allow",
            reason=Reason.ALLOW,
            fields=(
                FieldDecision(
                    path=("phone",), action="strip", reason=Reason.FIELD_NOT_ALLOWED
                ),
            ),
            policy_version=1,
            consent_version=1,
            latency_ms=1,
        )
        entry = Entry(
            organization_id=uuid4(),
            chain_id=uuid4(),
            sequence=1,
            recorded_at=datetime.now(UTC),
            event_id=uuid4(),
            event=event,
            previous_hash=GENESIS,
            current_hash=GENESIS,
            context=TransferContext(
                service_id=uuid4(),
                subject_id=SCENARIO.subject_id,
                policy_id=SCENARIO.policy_id,
                grant_id=uuid4(),
                operation_id="getLoan",
                path_scope=UUID(redactor.scope_id),
                fixture_sha256=SCENARIO.fixture_sha256,
            ),
        )
        entry = entry.model_copy(update={"current_hash": entry_hash(entry)})
    return Observation(
        SCENARIO, result, redactor.scope_id, comparison, entry, SCENARIO.fixture_sha256
    )


def test_live_proof_and_negative_controls() -> None:
    report = run(approval="publish loan-v1:1")
    assert report["negative_controls"] == {
        "marketing": "PURPOSE_NOT_PERMITTED",
        "revoked": "CONSENT_REVOKED",
    }
    assert report["verified_sequence"] == 4
    proofs = cast(list[dict[str, Any]], report["proofs"])
    assert isinstance(proofs, list) and len(proofs) == 2
    first, second = proofs
    for proof in (first, second):
        assert proof["status"] == "clean" and proof["audit_verified"]
        assert proof["fixture_sha256"] == proof["protected_fixture_sha256"]
        assert proof["policy_version"] == proof["consent_version"] == 1
        assert not proof["new"] and not proof["persists"]
        assert all(item["action"] == "strip" for item in proof["resolved"])
        assert {item["path"][0] for item in proof["resolved"]} == {
            "phone",
            "pan",
            "internal_notes",
        }
    assert first["resolved"] == second["resolved"]
    assert first["baseline_run"] == second["baseline_run"]
    assert first["protected_run"] != second["protected_run"]
    assert first["transfer_id"] != second["transfer_id"]
    assert [first["audit_sequence"], second["audit_sequence"]] == [1, 2]
    text = json.dumps(report)
    for marker in (
        "Demo Applicant B",
        "ABCDE0000X",
        "Synthetic review",
        "subject-02",
        "partner-01",
    ):
        assert marker not in text


def test_explicit_review_is_required() -> None:
    report = run(approval="publish loan-v1:2")
    assert report["status"] == "review_required"
    assert "proofs" not in report


@pytest.mark.parametrize(
    ("baseline_digest", "protected_digest", "status"),
    [
        ("a" * 64, "a" * 64, "clean"),
        ("a" * 64, "b" * 64, "inconclusive"),
        ("a" * 64, None, "inconclusive"),
        (None, "a" * 64, "inconclusive"),
    ],
)
def test_observed_fixture_identity(
    baseline_digest: str | None, protected_digest: str | None, status: str
) -> None:
    redactor = PathRedactor()
    baseline = replace(
        observation(RAW, redactor, protected=False), fixture_sha256=baseline_digest
    )
    protected = observation(CLEAN, redactor, protected=True)
    assert protected.audit is not None
    context = protected.audit.context.model_copy(
        update={"fixture_sha256": protected_digest}
    )
    entry = protected.audit.model_copy(update={"context": context})
    entry = entry.model_copy(update={"current_hash": entry_hash(entry)})
    report = summarize(
        baseline, replace(protected, audit=entry, fixture_sha256=protected_digest)
    )
    assert report["fixture_sha256"] == baseline_digest
    assert report["protected_fixture_sha256"] == protected_digest
    assert report["status"] == status
    if status == "inconclusive":
        assert report["reason"] == "fixture_unverified_or_mismatched"
        assert not report["resolved"]


def test_legacy_audit_entry_preserves_canonical_bytes() -> None:
    entry = observation(CLEAN, PathRedactor(), protected=True).audit
    assert entry is not None
    legacy = json.loads(canonical(entry))
    del legacy["context"]["fixture_sha256"]
    encoded = json.dumps(legacy, sort_keys=True, separators=(",", ":"))
    decoded = Entry.model_validate_json(encoded)
    assert decoded.context.fixture_sha256 is None
    assert canonical(decoded) == encoded


def test_remaining_and_new_findings() -> None:
    redactor = PathRedactor()
    raw = observation(RAW, redactor, protected=False)
    protected = observation(
        {**CLEAN, "phone": 1, "pan": "extra"}, redactor, protected=True
    )
    report = summarize(raw, protected)
    assert report["status"] == "findings"
    assert not report["resolved"]
    assert "phone" in str(report["persists"]) and "pan" in str(report["new"])


@pytest.mark.parametrize(
    "field",
    [
        "case_id",
        "service_id",
        "operation",
        "route",
        "partner_id",
        "subject_id",
        "purpose",
        "fixture_revision",
        "fixture_sha256",
        "spec_revision",
        "spec_sha256",
        "classifier_revision",
        "policy_id",
        "policy_version",
    ],
)
def test_scenario_mismatch(field: str) -> None:
    redactor = PathRedactor()
    raw = observation(RAW, redactor, protected=False)
    protected = observation(CLEAN, redactor, protected=True)
    changed = replace(SCENARIO, **{field: "different"})
    result = summarize(raw, replace(protected, scenario=changed))
    assert result["status"] == "inconclusive" and not result["resolved"]


def test_opaque_paths_need_matching_scope() -> None:
    redactor = PathRedactor()
    raw = observation({**RAW, "secret-marker": "hidden"}, redactor, protected=False)
    other = observation(CLEAN, PathRedactor(), protected=True)
    assert summarize(raw, other)["reason"] == "opaque_scope_mismatch"
    assert "secret-marker" not in str(summarize(raw, other))
    assert summarize(raw, replace(other, scope=""))["status"] == "inconclusive"


@pytest.mark.parametrize(
    "reason",
    ["timeout", "denied_or_failed", "unsupported_content", "invalid_response_or_audit"],
)
def test_failed_replay_is_inconclusive(reason: str) -> None:
    redactor = PathRedactor()
    raw = observation(RAW, redactor, protected=False)
    failed = Observation(
        SCENARIO,
        Result("leaky", "incomplete", reason, 0, str(uuid4())),
        redactor.scope_id,
        None,
    )
    report = summarize(raw, failed)
    assert report["status"] == "inconclusive" and not report["resolved"]


def test_schema_and_evidence_failures() -> None:
    redactor = PathRedactor()
    raw = observation(RAW, redactor, protected=False)
    clean = observation(CLEAN, redactor, protected=True)
    for value in (
        {"name": "Synthetic"},
        {**CLEAN, "name": None},
        {"loan_status": "pending"},
    ):
        assert (
            summarize(raw, observation(value, redactor, protected=True))["status"]
            == "inconclusive"
        )
    assert summarize(raw, replace(clean, audit=None))["reason"] == "unverified_transfer"
    assert summarize(raw, raw)["status"] == "inconclusive"
    assert (
        summarize(observation(CLEAN, redactor, protected=False), clean)["status"]
        == "inconclusive"
    )
    assert clean.audit is not None
    assert (
        summarize(
            raw,
            replace(
                clean, audit=clean.audit.model_copy(update={"current_hash": GENESIS})
            ),
        )["reason"]
        == "unverified_transfer"
    )
    missing_action = clean.audit.model_copy(
        update={"event": clean.audit.event.model_copy(update={"fields": ()})}
    )
    missing_action = missing_action.model_copy(
        update={"current_hash": entry_hash(missing_action)}
    )
    assert (
        summarize(raw, replace(clean, audit=missing_action))["reason"]
        == "unverified_removal"
    )
    event = clean.audit.event.model_copy(update={"policy_version": 2})
    wrong = clean.audit.model_copy(update={"event": event})
    wrong = wrong.model_copy(update={"current_hash": entry_hash(wrong)})
    assert (
        summarize(raw, replace(clean, audit=wrong))["reason"]
        == "authorization_mismatch"
    )


def test_actual_timeout_and_fixture_mismatch(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    with control_api(tmp_path) as api:
        journal = Journal(tmp_path / "trusted.sqlite3", token_bytes(32))
        journal.initialize("demo-lender")
        policy = PolicyView.model_validate(api.send("policies", "admin")[0])

        with Session(api.engine, expire_on_commit=False) as db:
            proof = ProofSession(db, journal, SPEC, CASES, "0" * 64, "leaky", policy)
            with pytest.raises(PermissionError):
                asyncio.run(proof.baseline(api.tokens["partner"]))
            raw = asyncio.run(proof.baseline(api.tokens["scanner"]))
            assert raw.result.status == "incomplete"

            async def timeout(request: httpx.Request) -> httpx.Response:
                raise httpx.ReadTimeout("synthetic")

            client = httpx.AsyncClient

            def factory(**kwargs: Any) -> httpx.AsyncClient:
                return client(transport=httpx.MockTransport(timeout), **kwargs)

            monkeypatch.setattr(httpx, "AsyncClient", factory)
            protected = asyncio.run(proof.replay(8000, api.sessions["partner"]))
            assert (
                protected.result.status == "incomplete"
                and protected.result.reason == "timeout"
            )
            assert summarize(raw, protected)["status"] == "inconclusive"


@pytest.mark.parametrize(
    "status,body",
    [
        (403, CLEAN),
        (502, CLEAN),
        (200, CLEAN),
        (200, {"loan_status": "pending"}),
        (200, {"name": None}),
        (200, ["unexpected"]),
    ],
)
def test_bad_gateway_response_never_closes(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, status: int, body: object
) -> None:
    with control_api(tmp_path) as api:
        journal = Journal(tmp_path / "trusted.sqlite3", token_bytes(32))
        journal.initialize("demo-lender")
        policy = PolicyView.model_validate(api.send("policies", "admin")[0])
        client = httpx.AsyncClient

        def handler(request: httpx.Request) -> httpx.Response:
            return httpx.Response(
                status, json=body, headers={"x-transfer-id": str(uuid4())}
            )

        def factory(**kwargs: Any) -> httpx.AsyncClient:
            return client(transport=httpx.MockTransport(handler), **kwargs)

        monkeypatch.setattr(httpx, "AsyncClient", factory)
        with Session(api.engine, expire_on_commit=False) as db:
            proof = ProofSession(db, journal, SPEC, CASES, "0" * 64, "leaky", policy)
            protected = asyncio.run(proof.replay(8000, api.sessions["partner"]))
            assert protected.result.status == "incomplete"
            assert protected.audit is None
