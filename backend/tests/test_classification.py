import asyncio
import json
from dataclasses import asdict
from hashlib import sha256
from typing import Any

import httpx
import pytest
from backend.app.core.classification import REVISION, classify, valid_checksum
from backend.app.models import Finding, ScanRun
from backend.app.scanner.service import scan
from demo.evaluate import FIXTURES, evaluate, examples
from demo.identities import Identities
from demo.lending_api import DEMO
from demo.runner import demo_database, private_service
from sqlalchemy import select

SPEC = (DEMO / "openapi/lending.json").read_bytes()
CASES = (DEMO / "cases/loans.json").read_bytes()


@pytest.mark.parametrize(
    ("label", "value", "category", "disposition"),
    [
        ("applicantName", "Example Applicant", "name", "likely_personal"),
        ("company_name", "Example Company", "business", "non_personal"),
        ("company_name", "sample@example.invalid", "email", "likely_personal"),
        ("username_suffix", "demo", "unknown", "unknown"),
        ("surname", "Synthetic", "name", "likely_personal"),
        ("email_address", "demo@example.invalid", "email", "personal"),
        ("contact_email", "not-an-email", "email", "unknown"),
        ("mobile_no", "+91 60000 00000", "phone", "personal"),
        ("phone", "5000000000", "phone", "unknown"),
        ("cust_mob", "7000000000", "phone", "likely_personal"),
        ("cust_mob", "tablet", "phone", "unknown"),
        ("pan", "ABCPX0000Z", "pan", "personal"),
        ("pan", "ABCPX0000", "pan", "unknown"),
        ("aadhar", "2000 0000 0009", "aadhaar", "personal"),
        ("aadhaar", "200000000008", "aadhaar", "unknown"),
        ("aadhaar", "100000000001", "aadhaar", "unknown"),
        ("client_ip", "192.0.2.13", "ip", "personal"),
        ("ip", "2001:db8::1", "ip", "personal"),
        ("ip", "999.2.2.2", "ip", "unknown"),
        ("address", "Example Road", "address", "likely_personal"),
        ("dob", "2000-02-29", "dob", "personal"),
        ("date_of_birth", "2001-02-29", "dob", "unknown"),
        ("created_at", "2000-02-29", "date", "unknown"),
        ("bank_account_number", "000001111122", "financial", "personal"),
        ("account", "unknown", "financial", "unknown"),
        ("customer_id", 42, "identifier", "likely_personal"),
        ("id", "opaque", "identifier", "unknown"),
        ("internal_notes", "Manual review", "free_text", "unknown"),
        ("notes", "Send to example@example.invalid", "free_text", "likely_personal"),
        ("memo", "Called 8000000000 about ABCPX0000Z", "free_text", "likely_personal"),
        ("value", None, "unknown", "unknown"),
        ("phone", True, "unknown", "unknown"),
        ("details", {"sample": "demo"}, "unknown", "unknown"),
        ("value", ["sample"], "unknown", "unknown"),
    ],
)
def test_signal_rules(
    label: str, value: object, category: str, disposition: str
) -> None:
    result = classify(label, value)
    assert result.category == category
    assert result.classification == disposition
    assert result.confidence in {"high", "medium", "low"}
    assert result.explanation and result.remediation and result.source
    assert result == classify(label, value)


def test_checksum_and_invalid_samples() -> None:
    assert valid_checksum("200000000009")
    assert not valid_checksum("200000000008")
    assert not valid_checksum("20000000000")
    assert not valid_checksum("20000000000X")
    assert classify("uidai", "200000000007").evidence_code == "invalid_format"
    assert classify("free_text", "x" * 2049).classification == "unknown"
    assert classify("item", 10**100).classification == "unknown"


def test_evidence_is_constant_and_sanitized() -> None:
    sample = "private-synthetic-marker"
    result = classify(sample, f"Text {sample}@example.invalid")
    assert result.classification == "likely_personal"
    assert sample not in json.dumps(asdict(result))
    assert sample not in str(result)
    assert classify("notes", "example@example.invalid") == classify(
        "notes", "another@example.invalid"
    )


def test_heldout_metrics_and_split() -> None:
    dev = examples.validate_json((FIXTURES / "development.json").read_bytes())
    heldout = examples.validate_json((FIXTURES / "heldout.json").read_bytes())
    assert len(dev) == len(heldout) == 36
    assert len({row[0] for row in dev + heldout}) == 72
    assert not {json.dumps(row[1:3]) for row in dev} & {
        json.dumps(row[1:3]) for row in heldout
    }
    report = evaluate()
    assert report["total"] == 36
    assert report["counts"] == {
        "personal": 20,
        "non_personal": 10,
        "ambiguous": 6,
        "ambiguous_unknown": 6,
        "tp": 17,
        "fp": 3,
        "fn": 3,
        "tn": 7,
        "unknown": 11,
    }
    assert report["precision"] == report["recall"] == report["f1"] == 0.85
    assert report["error_ids"] == {
        "fp": ["H25", "H26", "H27"],
        "fn": ["H02", "H13", "H20"],
        "category_mismatch": [],
    }
    assert "example.invalid" not in json.dumps(report)


def test_release_split_is_independent() -> None:
    release = examples.validate_json((FIXTURES / "release.json").read_bytes())
    earlier = [
        row
        for name in ("development.json", "heldout.json")
        for row in examples.validate_json((FIXTURES / name).read_bytes())
    ]
    assert len(release) == 60
    assert len({row[0] for row in release + earlier}) == 132
    assert not {json.dumps(row[1:3]) for row in release} & {
        json.dumps(row[1:3]) for row in earlier
    }


def test_live_scan_evidence() -> None:
    ids = Identities()
    with private_service(ids.scanner) as port:
        origin = f"http://127.0.0.1:{port}"
        with demo_database(ids, origin) as db:
            results = asyncio.run(
                scan(
                    db, origin=origin, scanner_token=ids.scanner, cases=CASES, spec=SPEC
                )
            )
            assert [result.finding_count for result in results] == [0, 3, 3, 4, 0, 0]
            for run in db.scalars(select(ScanRun)):
                if run.status == "incomplete":
                    assert run.classifier_revision is None
                    continue
                assert run.classifier_revision == REVISION
                assert run.coverage is not None
                assert run.coverage["spec_sha256"] == sha256(SPEC).hexdigest()
            rows = db.scalars(select(Finding)).all()
            assert len(rows) == 10
            for row in rows:
                assert row.confidence is None
                assert row.confidence_band in {"high", "medium", "low"}
                assert row.evidence is not None
                assert row.evidence.keys() == {"source", "explanation", "remediation"}
                assert row.evidence_code
            by_path = {tuple(row.path): row for row in rows}
            assert by_path[("pan",)].classification == "personal"
            assert by_path[("phone",)].classification == "unknown"
            assert by_path[("internal_notes",)].category == "free_text"
            assert by_path[("customer", "address", "city")].category == "address"
            assert by_path[("accounts", None, "balance")].category == "mixed"
            assert by_path[("accounts", None, "balance")].classification == "unknown"


def test_transient_labels_mixed_arrays_and_privacy(
    monkeypatch: pytest.MonkeyPatch, caplog: pytest.LogCaptureFixture
) -> None:
    ids = Identities()
    origin = "http://127.0.0.1:8001"
    original = httpx.AsyncClient
    marker = "private-synthetic-marker"
    body = json.dumps(
        {
            "name": marker,
            "loan_status": "pending",
            "cust_mob": "6000000000",
            "company_name": "Demo Industries",
            marker: "private@example.invalid",
            "accounts": [{"email": "demo@example.invalid"}, {"email": "not-a-format"}],
        }
    ).encode()

    async def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(
            200,
            headers={"content-type": "application/json"},
            stream=httpx.ByteStream(body),
        )

    def client(**kwargs: Any) -> httpx.AsyncClient:
        return original(transport=httpx.MockTransport(handler), **kwargs)

    monkeypatch.setattr(httpx, "AsyncClient", client)
    with demo_database(ids, origin) as db:
        for _ in range(2):
            results = asyncio.run(
                scan(
                    db, origin=origin, scanner_token=ids.scanner, cases=CASES, spec=SPEC
                )
            )
            assert results[0].status == "findings"
        runs = db.scalars(select(ScanRun).where(ScanRun.case_id == "clean")).all()
        assert len(runs) == 2
        assert runs[0].coverage == runs[1].coverage
        findings = db.scalars(select(Finding).where(Finding.run_id == runs[0].id)).all()
        assert any(row.category == "phone" for row in findings)
        assert any(row.classification == "non_personal" for row in findings)
        assert any(row.evidence_code == "mixed_samples" for row in findings)
        assert any(row.category == "email" for row in findings)
        assert len({tuple(row.path) for row in findings}) == len(findings)
        for table in ("scan_runs", "findings"):
            rows = db.connection().exec_driver_sql(f"SELECT * FROM {table}").all()
            for secret in (
                marker,
                "cust_mob",
                "company_name",
                "demo@example.invalid",
                "private@example.invalid",
                "6000000000",
                ids.scanner,
            ):
                assert secret not in str(rows)
                assert secret not in caplog.text
