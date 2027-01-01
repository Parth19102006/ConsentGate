import asyncio
import json
from datetime import UTC, datetime, timedelta
from pathlib import Path

import httpx
import pytest
from alembic.config import Config
from backend.app.db import open_database
from backend.app.gateway.proxy import ORIGIN, PrivateTransport
from backend.app.models import ApiService, ConsentGrant, Finding, Policy, ScanRun
from demo.identities import Identities
from demo.lending_api import DEMO
from demo.runner import Cases, private_service, run
from demo.seed import seed
from sqlalchemy import URL, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from alembic import command


def test_demo_runner() -> None:
    run()


def test_saved_cases_and_intended_contract() -> None:
    manifest = Cases.model_validate_json((DEMO / "cases/loans.json").read_bytes())
    cases = {case.id: case.subject_ref for case in manifest.cases}
    assert len(set(cases.values())) == 6
    assert cases.keys() == {"clean", "leaky", "nested", "array", "malformed", "error"}
    spec = json.loads((DEMO / "openapi/lending.json").read_text(encoding="utf-8"))
    operation = spec["paths"]["/loans/{subject_ref}"]["get"]
    assert operation["operationId"] == manifest.operation_id
    schema = operation["responses"]["200"]["content"]["application/json"]["schema"]
    assert schema["additionalProperties"] is False
    assert (
        set(schema["properties"]) == set(schema["required"]) == {"name", "loan_status"}
    )
    scanner = Identities().scanner
    with (
        private_service(scanner) as port,
        httpx.Client(
            base_url=f"http://127.0.0.1:{port}",
            trust_env=False,
            timeout=3,
            headers={"Authorization": f"Bearer {scanner}"},
        ) as client,
    ):
        responses = {name: client.get(f"/loans/{ref}") for name, ref in cases.items()}
        for case in manifest.cases:
            assert responses[case.id].status_code == case.expected_status
            assert responses[case.id].headers["content-type"] == "application/json"

        async def check_pipe() -> None:
            async with httpx.AsyncClient(
                base_url=ORIGIN,
                transport=PrivateTransport(scanner),
                trust_env=False,
            ) as pipe:
                for case in manifest.cases:
                    reply = await pipe.get(
                        f"/loans/{case.subject_ref}",
                        headers={"Authorization": f"Bearer {scanner}"},
                    )
                    expected = responses[case.id]
                    assert reply.status_code == expected.status_code
                    assert reply.content == expected.content
                denied = await pipe.get("/loans/subject-02")
                assert denied.status_code == 403 and not denied.content

        asyncio.run(check_pipe())
        clean = responses["clean"].json()
        leaky = responses["leaky"].json()
        assert set(clean) == {"name", "loan_status"}
        assert set(leaky) - set(clean) == {"phone", "pan", "internal_notes"}
        assert (
            responses["nested"].json()["customer"]["address"]["city"] == "Example City"
        )
        assert responses["array"].json()["accounts"] == [
            {"balance": 50},
            {"balance": None},
        ]
        with pytest.raises(json.JSONDecodeError):
            responses["malformed"].json()
        assert responses["error"].status_code == 503
        assert client.get("/loans/unknown").status_code == 404
        assert client.post("/loans/subject-02").status_code == 405
        assert client.get("/openapi.json").status_code == 404


def test_raw_rejects_wrong_roles_and_ambiguous_credentials() -> None:
    ids = Identities()
    assert len({ids.scanner, ids.partner, ids.subject, ids.admin}) == 4
    with (
        private_service(ids.scanner) as port,
        httpx.Client(
            base_url=f"http://127.0.0.1:{port}",
            trust_env=False,
            timeout=3,
        ) as client,
    ):
        for token in (ids.admin, ids.partner, ids.subject, ""):
            headers = {"X-Role": "scanner"}
            if token:
                headers["Authorization"] = f"Bearer {token}"
            for ref in ("subject-02", "subject-05", "subject-06", "unknown"):
                result = client.get(f"/loans/{ref}", headers=headers)
                assert result.status_code == 403
                assert result.content == b""
        header = ("Authorization", f"Bearer {ids.scanner}")
        assert (
            client.get("/loans/subject-02", headers=[header, header]).status_code == 403
        )
        assert client.get("/loans/subject-02", headers=[header]).status_code == 200


def test_seed_scope_and_session(tmp_path: Path) -> None:
    url = URL.create("sqlite", database=str(tmp_path / "sender.sqlite3"))
    config = Config("alembic.ini")
    config.attributes["database_url"] = url
    command.upgrade(config, "head")
    engine = open_database(url)
    ids = Identities()
    try:
        with Session(engine) as db, db.begin():
            origin = "http://127.0.0.1:8001"
            with pytest.raises(PermissionError):
                seed(db, ids, ids.partner, origin)
            seed(db, ids, ids.admin, origin)
            assert ids.authorize_partner(db, ids.partner, "getLoan", "loan_processing")
            assert not ids.authorize_partner(db, ids.partner, "getLoan", "marketing")
            assert not ids.authorize_partner(
                db, ids.partner, "other", "loan_processing"
            )
            assert not ids.authorize_partner(
                db, ids.admin, "getLoan", "loan_processing"
            )
            assert ids.subject_session(db, ids.subject) == "subject-02"
            assert ids.subject_session(db, ids.partner) is None
            expired = Identities(expires=datetime.now(UTC) - timedelta(seconds=1))
            assert expired.subject_session(db, expired.subject) is None
            service = db.scalars(select(ApiService)).one()
            assert service.staging_approved and service.upstream_origin == origin
            assert db.scalars(select(ConsentGrant)).one().subject_ref == "subject-02"
            assert db.scalars(select(Policy)).one().status == "draft"
        with Session(engine) as db, db.begin():
            db.add(
                ScanRun(
                    id="run",
                    service_id="lending",
                    case_id="leaky",
                    stage="raw",
                    status="complete",
                )
            )
            db.flush()
            db.add(
                Finding(
                    id="finding",
                    run_id="run",
                    path=("phone",),
                    discrepancy="extra",
                    observed_type="string",
                    status="open",
                )
            )
        with Session(engine) as db:
            assert db.scalars(select(Finding)).one().run_id == "run"
            db.add(
                ScanRun(
                    id="orphan",
                    service_id="missing",
                    case_id="clean",
                    stage="raw",
                    status="complete",
                )
            )
            with pytest.raises(IntegrityError):
                db.flush()
        stored = (tmp_path / "sender.sqlite3").read_bytes()
        for token in (ids.admin, ids.partner, ids.subject, ids.scanner):
            assert token.encode() not in stored
        assert b"Synthetic review" not in stored
    finally:
        engine.dispose()
