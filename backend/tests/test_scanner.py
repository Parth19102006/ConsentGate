import asyncio
import json
from typing import Any

import httpx
import pytest
from backend.app.models import ApiService, Finding, ScanRun
from backend.app.scanner.comparator import Difference, compare
from backend.app.scanner.openapi import ROUTE, parse_spec
from backend.app.scanner.service import MAX_BYTES, Result, scan
from demo.identities import Identities
from demo.lending_api import DEMO
from demo.runner import demo_database, private_service
from sqlalchemy import select
from sqlalchemy.orm import Session

SPEC = (DEMO / "openapi/lending.json").read_bytes()
CASES = (DEMO / "cases/loans.json").read_bytes()
ORIGIN = "http://127.0.0.1:8001"


def with_schema(schema: object, definitions: dict[str, object] | None = None) -> bytes:
    document = json.loads(SPEC)
    operation = document["paths"][ROUTE]["get"]
    operation["responses"]["200"]["content"]["application/json"]["schema"] = schema
    document["components"]["schemas"] = definitions or {}
    return json.dumps(document).encode()


def execute(
    db: Session,
    token: str,
    origin: str = ORIGIN,
    spec: bytes = SPEC,
    cases: bytes = CASES,
) -> list[Result]:
    return asyncio.run(
        scan(db, origin=origin, scanner_token=token, cases=cases, spec=spec)
    )


def test_live_baseline_replay() -> None:
    identities = Identities()
    baseline = json.loads((DEMO / "fixtures/baseline.json").read_bytes())
    with private_service(identities.scanner) as port:
        origin = f"http://127.0.0.1:{port}"
        with demo_database(identities, origin) as db:
            previous: set[str] = set()
            for attempt in range(2):
                results = execute(db, identities.scanner, origin)
                assert len(results) == len(baseline)
                keys: set[str] = set()
                for result in results:
                    expected = baseline[result.case_id]
                    assert result.status == expected["status"]
                    assert result.reason == expected["reason"]
                    run = db.scalars(
                        select(ScanRun).where(ScanRun.case_id == result.case_id)
                    ).all()[attempt]
                    findings = db.scalars(
                        select(Finding).where(Finding.run_id == run.id)
                    ).all()
                    assert result.finding_count == len(findings)
                    assert {tuple(row.path) for row in findings} == {
                        tuple(path) for path in expected["paths"]
                    }
                    for row in findings:
                        assert row.discrepancy == "extra"
                        assert row.finding_key is not None
                        keys.add(row.finding_key)
                    if result.status == "incomplete":
                        assert run.coverage is None
                    else:
                        assert run.coverage is not None
                        assert run.coverage["expected"]
                        assert run.coverage["observed"]
                assert len(keys) == 10
                if attempt:
                    assert keys == previous
                previous = keys
            assert len(db.scalars(select(ScanRun)).all()) == 12
            assert len(db.scalars(select(Finding)).all()) == 20


def test_optional_required_and_types() -> None:
    schema = {
        "type": "object",
        "required": ["name"],
        "properties": {"name": {"type": "string"}, "loan_status": {"type": "string"}},
        "additionalProperties": False,
    }
    rule = parse_spec(with_schema(schema), "1.0.0").schema
    assert compare(rule, {"name": "Example"}).findings == set()
    assert compare(rule, {"loan_status": None}).findings == {
        Difference(("name",), "missing_required", None, "string"),
        Difference(("loan_status",), "type_mismatch", "null", "string"),
    }
    assert compare(rule, {"name": True}).findings == {
        Difference(("name",), "type_mismatch", "boolean", "string")
    }


@pytest.mark.parametrize("extra", [True, {"type": "string"}])
def test_open_object(extra: object) -> None:
    rule = parse_spec(
        with_schema({"type": "object", "additionalProperties": extra}), "1.0.0"
    ).schema
    assert not compare(rule, {"phone": "example"}).findings
    if extra is not True:
        assert compare(rule, {"phone": 1}).findings == {
            Difference(("phone",), "type_mismatch", "integer", "string")
        }


def test_reference_composition_and_arrays() -> None:
    item = {
        "type": "object",
        "properties": {"balance": {"type": ["number", "null"]}},
        "required": ["balance"],
        "additionalProperties": False,
    }
    spec = with_schema(
        {
            "allOf": [
                {
                    "type": "object",
                    "required": ["accounts"],
                    "properties": {
                        "accounts": {
                            "type": "array",
                            "items": {"$ref": "#/components/schemas/Item"},
                        }
                    },
                },
                {"type": "object", "properties": {"name": {"type": "string"}}},
            ]
        },
        {"Item": item},
    )
    rule = parse_spec(spec, "1.0.0").schema
    assert not compare(rule, {"accounts": [{"balance": 1}, {"balance": None}]}).findings
    assert compare(
        rule, {"accounts": [{}, {"balance": True}, {"balance": 1, "pan": "x"}]}
    ).findings == {
        Difference(("accounts", None, "balance"), "missing_required", None, "number"),
        Difference(("accounts", None, "balance"), "type_mismatch", "boolean", "number"),
        Difference(("accounts", None, "pan"), "extra", "string", None),
    }


def test_scope_rejected_before_network(monkeypatch: pytest.MonkeyPatch) -> None:
    def unexpected(*args: object, **kwargs: object) -> None:
        pytest.fail("Unexpected network access")

    monkeypatch.setattr(httpx, "AsyncClient", unexpected)
    ids = Identities()
    with demo_database(ids, ORIGIN) as db:
        for origin in (
            "https://127.0.0.1:8001",
            "http://localhost:8001",
            "http://127.0.0.1:8002",
            ORIGIN + "/path",
            ORIGIN + "@example.invalid",
        ):
            with pytest.raises(PermissionError):
                execute(db, ids.scanner, origin)
        for field, value in (
            ("id", "unknown"),
            ("id", "array"),
            ("subject_ref", "subject-02"),
            ("subject_ref", "../loans"),
            ("method", "POST"),
            ("query", {"unexpected": "value"}),
        ):
            data = json.loads(CASES)
            data["cases"][0][field] = value
            with pytest.raises(PermissionError):
                execute(db, ids.scanner, cases=json.dumps(data).encode())
        with pytest.raises(PermissionError):
            execute(
                db,
                ids.scanner,
                cases=CASES.replace(b'"id": "clean"', b'"id": "clean", "id": "clean"'),
            )
        service = db.get(ApiService, "lending")
        assert service is not None
        service.staging_approved = False
        with pytest.raises(PermissionError):
            execute(db, ids.scanner)
        assert not db.scalars(select(ScanRun)).all()


def test_bad_specs_are_incomplete_without_network(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    def unexpected(*args: object, **kwargs: object) -> None:
        pytest.fail("Unexpected network access")

    monkeypatch.setattr(httpx, "AsyncClient", unexpected)
    ids = Identities()
    cycle = {"$ref": "#/components/schemas/Cycle"}
    with demo_database(ids, ORIGIN) as db:
        for spec in (
            b"{",
            b'{"openapi":"3.1.0","openapi":"3.1.0"}',
            with_schema({"oneOf": [{"type": "string"}]}),
            with_schema({"type": "string", "nullable": True}),
            with_schema({"type": "array"}),
            with_schema({"type": "object", "required": ["name", "name"]}),
            with_schema({"type": "object", "additionalProperties": "false"}),
            SPEC.replace(b'"title"', b'"invalid_title"'),
            with_schema({"$ref": "https://example.invalid/schema"}),
            with_schema(cycle, {"Cycle": cycle}),
            SPEC.replace(b'"get"', b'"post"'),
            SPEC.replace(b"application/json", b"text/html"),
            SPEC.replace(b'"200"', b'"2XX"'),
        ):
            results = execute(db, ids.scanner, spec=spec)
            assert len(results) == 6
            assert all(
                row.status == "incomplete" and row.finding_count == 0 for row in results
            )
        assert not db.scalars(select(Finding)).all()


def test_bounded_failures_and_redaction(monkeypatch: pytest.MonkeyPatch) -> None:
    ids = Identities()
    requests: list[str] = []
    original = httpx.AsyncClient
    responses = [
        httpx.Response(302, headers={"location": "http://example.invalid/"}),
        httpx.Response(200, headers={"content-type": "text/plain"}, content=b"{}"),
        httpx.Response(
            200,
            headers={"content-type": "application/json"},
            content=b" " * (MAX_BYTES + 1),
        ),
        httpx.Response(
            200,
            headers={"content-type": "application/json", "content-encoding": "gzip"},
            stream=httpx.ByteStream(b"invalid"),
        ),
        httpx.Response(200, json={"name": "Example", "loan_status": "pending"}),
        httpx.Response(200, json={"name": "Example", "loan_status": "pending"}),
    ]

    async def handler(request: httpx.Request) -> httpx.Response:
        requests.append(request.url.path)
        assert request.method == "GET"
        assert request.url.host == "127.0.0.1"
        assert request.headers["authorization"] == f"Bearer {ids.scanner}"
        response = responses[len(requests) - 1]
        if request.url.path.endswith("04"):
            return response
        return httpx.Response(
            response.status_code,
            headers=response.headers,
            stream=httpx.ByteStream(response.content),
        )

    def client(**kwargs: Any) -> httpx.AsyncClient:
        assert kwargs["follow_redirects"] is False and kwargs["trust_env"] is False
        return original(transport=httpx.MockTransport(handler), **kwargs)

    monkeypatch.setattr(httpx, "AsyncClient", client)
    with demo_database(ids, ORIGIN) as db:
        results = execute(db, ids.scanner)
        assert len(requests) == 6
        assert [row.reason for row in results] == [
            "redirect",
            "unsupported_content",
            "body_limit",
            "unsupported_content",
            "unexpected_fixture",
            "unexpected_status",
        ]
        assert all(row.status == "incomplete" for row in results)
        assert not db.scalars(select(Finding)).all()


def test_timeout_is_incomplete(monkeypatch: pytest.MonkeyPatch) -> None:
    ids = Identities()
    original = httpx.AsyncClient

    async def handler(request: httpx.Request) -> httpx.Response:
        if request.url.path.endswith("01"):
            raise httpx.ReadTimeout("synthetic timeout")
        await asyncio.sleep(1)
        raise AssertionError("Deadline did not stop request")

    def client(**kwargs: Any) -> httpx.AsyncClient:
        return original(transport=httpx.MockTransport(handler), **kwargs)

    monkeypatch.setattr(httpx, "AsyncClient", client)
    monkeypatch.setattr("backend.app.scanner.service.TIMEOUT", 0.05)
    with demo_database(ids, ORIGIN) as db:
        results = execute(db, ids.scanner)
        assert len(results) == 6
        assert all(
            row.status == "incomplete" and row.reason == "timeout" for row in results
        )
        assert not db.scalars(select(Finding)).all()


def test_redacted_coverage_and_json_limits(monkeypatch: pytest.MonkeyPatch) -> None:
    ids = Identities()
    marker = "private-fixture-marker"
    original = httpx.AsyncClient
    bodies = [
        json.dumps({"name": marker, "loan_status": "pending", marker: marker}).encode(),
        b"[" * 25 + b"null" + b"]" * 25,
        b'{"name":"example","name":"duplicate"}',
        b'{"name":NaN}',
        b"{",
        b"{}",
    ]

    async def handler(request: httpx.Request) -> httpx.Response:
        index = int(request.url.path[-1]) - 1
        return httpx.Response(
            200,
            headers={"content-type": "application/json"},
            stream=httpx.ByteStream(bodies[index]),
        )

    def client(**kwargs: Any) -> httpx.AsyncClient:
        return original(transport=httpx.MockTransport(handler), **kwargs)

    monkeypatch.setattr(httpx, "AsyncClient", client)
    with demo_database(ids, ORIGIN) as db:
        results = execute(db, ids.scanner)
        assert results[0].status == "findings"
        assert all(result.status == "incomplete" for result in results[1:])
        finding = db.scalars(select(Finding)).one()
        assert finding.path == ["[redacted]"]
        for run in db.scalars(select(ScanRun)):
            assert marker not in json.dumps(run.coverage)
            assert ids.scanner not in json.dumps(run.coverage)
        assert marker not in str(results)
        for table in ("scan_runs", "findings"):
            stored = db.connection().exec_driver_sql(f"SELECT * FROM {table}").all()
            assert marker not in str(stored)
            assert ids.scanner not in str(stored)
