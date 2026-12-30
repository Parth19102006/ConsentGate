import asyncio
import json
import sqlite3
from collections.abc import Generator
from concurrent.futures import ThreadPoolExecutor
from contextlib import contextmanager
from hashlib import sha256
from pathlib import Path
from secrets import token_bytes, token_urlsafe
from threading import Event
from typing import Any

import httpx
import pytest
from backend.tests.test_control import DRAFT, Api, control_api
from demo.isolation.roles import writer
from demo.seed import ORGANIZATION
from sqlalchemy import URL, select
from sqlalchemy import event as sql_event
from sqlalchemy.orm import Session

from app.contracts import FieldDecision, Reason
from app.db import open_database
from app.gateway.audit import GENESIS, AuditFailure, Journal
from app.gateway.projection import project
from app.gateway.proxy import MAX_BYTES, ORIGIN
from app.gateway.service import Gateway
from app.main import create_app
from app.models import ApiService, AuditRecord, Base
from app.scanner.comparator import PathRedactor
from app.scanner.json_data import InvalidData

PATH = "/gateway/loans/subject-02"
BODY = {"name": "Demo Applicant B", "loan_status": "pending"}
RAW = {
    **BODY,
    "phone": "0000000000",
    "pan": "ABCDE0000X",
    "internal_notes": "Synthetic review",
}


@pytest.fixture
def gateway_api(tmp_path: Path) -> Generator[Api]:
    with control_api(tmp_path) as api:
        journal = Journal(tmp_path / "trusted.sqlite3", token_bytes(32))
        journal.initialize(ORGANIZATION)
        api.app = create_app(api.engine, Gateway(journal, token_urlsafe(32)))
        yield api


def get(
    api: Api, path: str = PATH, role: str = "partner", **kwargs: Any
) -> httpx.Response:
    async def call() -> httpx.Response:
        async with httpx.AsyncClient(
            transport=httpx.ASGITransport(app=api.app), base_url="http://gateway"
        ) as client:
            headers = {"Authorization": f"Bearer {api.sessions[role]}"} if role else {}
            headers.update(kwargs.pop("headers", {}))
            return await client.get(path, headers=headers, **kwargs)

    return asyncio.run(call())


def authorize(api: Api) -> str:
    grant = api.grant()
    api.send("policies/loan-v1/publish", "admin", {"expected_version": 1})
    return str(grant["id"])


def response(body: object = RAW) -> httpx.Response:
    return httpx.Response(
        200,
        headers={"content-type": "application/json"},
        stream=httpx.ByteStream(json.dumps(body).encode()),
    )


def test_real_private_worker_and_verified_feed(gateway_api: Api) -> None:
    api = gateway_api
    grant_id = authorize(api)
    result = get(api)
    assert result.status_code == 200 and result.json() == BODY
    assert result.headers["cache-control"] == "no-store"
    assert "set-cookie" not in result.headers
    api.send(f"subject/consents/{grant_id}/revoke", "subject", {})
    refused = get(api)
    assert refused.status_code == 403 and refused.json()["code"] == "CONSENT_REVOKED"
    head = api.send("audit/verify", "admin")
    assert head["sequence"] == 2
    events = api.send("audit/events", "admin")["items"]
    assert [entry["sequence"] for entry in events] == [1, 2]
    assert events[0]["event"]["transfer_id"] == result.headers["x-transfer-id"]
    assert events[0]["event"]["outcome"] == "allow"
    assert events[1]["event"]["outcome"] == "deny"
    assert events[0]["event"]["partner_id"] == events[1]["event"]["partner_id"]
    assert events[0]["context"]["subject_id"] == events[1]["context"]["subject_id"]
    assert events[0]["context"]["grant_id"] == events[1]["context"]["grant_id"]
    assert events[0]["context"]["policy_id"] == events[1]["context"]["policy_id"]
    previous = GENESIS
    for entry in events:
        assert entry["previous_hash"] == previous
        previous = entry.pop("current_hash")
        canonical = json.dumps(
            entry, sort_keys=True, separators=(",", ":"), ensure_ascii=True
        )
        assert previous == sha256(canonical.encode()).hexdigest()
    assert head["current_hash"] == previous
    for value in (
        *RAW.values(),
        "subject-02",
        "partner-01",
        "demo-partner",
        grant_id,
        *api.tokens.values(),
        *api.sessions.values(),
    ):
        # Compare entire JSON strings. The synthetic phone is a substring
        # of the required 64-zero genesis hash.
        assert json.dumps(value) not in json.dumps(events)
    first = api.send("transfers?limit=1", "admin")
    assert first["next_after"] == 1 and len(first["items"]) == 1
    second = api.send("transfers?after=1&limit=1", "admin")
    assert (
        second["next_after"] is None
        and second["items"][0]["reason"] == "CONSENT_REVOKED"
    )
    assert (
        len(api.send("transfers?outcome=deny&reason=CONSENT_REVOKED", "admin")["items"])
        == 1
    )
    api.send("transfers?limit=101", "admin", status=422)
    api.send("audit/verify", "partner", status=403)
    api.send("audit/events", "subject", status=403)
    api.send("transfers", status=401)


def test_denial_before_fetch(gateway_api: Api) -> None:
    api = gateway_api

    def unexpected(request: httpx.Request) -> httpx.Response:
        pytest.fail("Upstream contacted before authorization")

    api.app.state.gateway.transport = httpx.MockTransport(unexpected)
    assert get(api, role="").status_code == 401
    for role in ("admin", "subject", "scanner"):
        assert get(api, role=role).status_code == 403
    assert get(api).json()["code"] == "CONSENT_MISSING"
    grant = api.grant()
    assert get(api).json()["code"] == "POLICY_UNAVAILABLE"
    api.send("policies/loan-v1/publish", "admin", {"expected_version": 1})
    assert (
        get(api, "/gateway/loans/subject-03").json()["code"] == "SUBJECT_NOT_AUTHORIZED"
    )
    assert (
        get(api, PATH + "?purpose=marketing").json()["code"] == "PURPOSE_NOT_PERMITTED"
    )
    for path in (
        PATH + "?url=http://example.invalid",
        PATH + "?purpose=loan_processing&purpose=marketing",
        "/gateway/loans/subject-%30%32",
        "/gateway/loans/../loans/test",
        "/loans/subject-02",
    ):
        assert get(api, path).status_code in (400, 404)
    assert get(api, headers={"X-Partner-Id": "forged"}).status_code == 400
    assert get(api, headers={"X-Purpose": "marketing"}).status_code == 400
    with Session(api.engine) as db, db.begin():
        service = db.get(ApiService, "lending")
        assert service is not None
        service.upstream_origin = "http://example.invalid"
    assert get(api).status_code == 403
    api.send(f"subject/consents/{grant['id']}/revoke", "subject", {})
    assert get(api).json()["code"] == "CONSENT_REVOKED"


def test_mask_redaction_and_header_isolation(
    gateway_api: Api, caplog: pytest.LogCaptureFixture
) -> None:
    api = gateway_api
    api.grant()
    draft = api.send("policies", "admin", DRAFT, 201)
    api.send(f"policies/{draft['id']}/publish", "admin", {"expected_version": 2})
    gateway: Gateway = api.app.state.gateway
    marker = "private-marker"

    def handler(request: httpx.Request) -> httpx.Response:
        assert (
            request.method == "GET" and str(request.url) == ORIGIN + "/loans/subject-02"
        )
        assert "cookie" not in request.headers
        assert "x-forwarded-for" not in request.headers
        assert "x-subject" not in request.headers
        assert request.headers["authorization"] != f"Bearer {api.sessions['partner']}"
        assert marker not in str(request.headers)
        return response(
            {
                **RAW,
                marker + "-A": "synthetic",
                marker + "-B": "other",
                "customer": {"address": {marker: "hidden"}},
                "accounts": [{marker + "-A": 0}, {marker + "-B": 1}],
            }
        )

    gateway.transport = httpx.MockTransport(handler)
    result = get(
        api,
        headers={"X-Forwarded-For": "192.0.2.1", "Cookie": marker, "X-Subject": marker},
    )
    assert result.json() == {"name": BODY["name"], "loan_status": "[masked]"}
    events = api.send("audit/events", "admin")["items"]
    paths = [row["path"] for row in events[0]["event"]["fields"]]
    opaque = [path for path in paths if str(path[-1]).startswith("[redacted:")]
    assert len(opaque) == 5 and len({tuple(path) for path in opaque}) == 5
    assert marker not in str(events) and marker not in caplog.text
    assert "synthetic" not in str(events).lower()


@pytest.mark.parametrize(
    "case",
    [
        "redirect",
        "charset",
        "error",
        "mime",
        "encoding",
        "oversize",
        "depth",
        "bad-json",
        "duplicate",
        "null",
        "missing",
        "type",
        "array",
        "timeout",
        "transport",
    ],
)
def test_upstream_failures(gateway_api: Api, case: str) -> None:
    api = gateway_api
    authorize(api)

    def handler(request: httpx.Request) -> httpx.Response:
        if case == "timeout":
            raise httpx.ReadTimeout("untrusted-error-body")
        if case == "transport":
            raise httpx.ConnectError("untrusted-error-body")
        if case == "redirect":
            return httpx.Response(302, headers={"location": "https://example.invalid/"})
        if case == "error":
            return httpx.Response(500, content=b"untrusted-error-body")
        if case == "charset":
            return httpx.Response(
                200,
                headers={"content-type": "application/json; charset=utf-16"},
                content=json.dumps(BODY).encode(),
            )
        if case == "mime":
            return httpx.Response(
                200,
                headers={"content-type": "text/html"},
                content=b"untrusted-error-body",
            )
        if case == "encoding":
            return httpx.Response(
                200,
                headers={
                    "content-type": "application/json",
                    "content-encoding": "gzip",
                },
                stream=httpx.ByteStream(b"untrusted-error-body"),
            )
        if case == "null":
            return response({**BODY, "name": None})
        if case == "missing":
            return response({"name": "untrusted-error-body"})
        if case == "type":
            return response({**BODY, "loan_status": {"secret": "untrusted-error-body"}})
        if case == "array":
            return response([BODY])
        raw = {
            "oversize": b" " * (MAX_BYTES + 1),
            "depth": b"[" * 25 + b"null" + b"]" * 25,
            "bad-json": b'{"name":"untrusted-error-body"',
            "duplicate": (
                b'{"name":"untrusted-error-body","name":"other","loan_status":"pending"}'
            ),
        }[case]
        return httpx.Response(
            200,
            headers={"content-type": "application/json"},
            stream=httpx.ByteStream(raw),
        )

    api.app.state.gateway.transport = httpx.MockTransport(handler)
    result = get(api)
    assert (
        result.status_code == 502
        and result.json()["code"] == "INVALID_UPSTREAM_RESPONSE"
    )
    assert "untrusted-error-body" not in result.text
    event = api.send("transfers", "admin")["items"][0]
    assert event["outcome"] == "deny" and not event["fields"]
    assert "untrusted-error-body" not in str(event)


@pytest.mark.parametrize("change", ["revoke", "policy", "logout"])
def test_changes_in_flight(gateway_api: Api, change: str) -> None:
    api = gateway_api
    grant = authorize(api)
    started, continue_fetch = Event(), Event()

    def handler(request: httpx.Request) -> httpx.Response:
        started.set()
        assert continue_fetch.wait(5)
        return response()

    api.app.state.gateway.transport = httpx.MockTransport(handler)
    with ThreadPoolExecutor(max_workers=1) as pool:
        pending = pool.submit(get, api)
        assert started.wait(5)
        if change == "revoke":
            api.send(f"subject/consents/{grant}/revoke", "subject", {})
            reason = "CONSENT_REVOKED"
        elif change == "policy":
            draft = api.send("policies", "admin", DRAFT, 201)
            api.send(
                f"policies/{draft['id']}/publish", "admin", {"expected_version": 2}
            )
            reason = "AUTHORIZATION_CHANGED"
        else:
            api.send("auth/logout", "partner", {}, 204)
            reason = "PARTNER_NOT_AUTHORIZED"
        continue_fetch.set()
        result = pending.result(timeout=5)
    assert result.status_code == 403 and result.json()["code"] == reason
    assert api.send("transfers", "admin")["items"][0]["outcome"] == "deny"


def test_concurrent_append(gateway_api: Api) -> None:
    api = gateway_api
    authorize(api)
    api.app.state.gateway.transport = httpx.MockTransport(lambda request: response())
    with ThreadPoolExecutor(max_workers=4) as pool:
        pending = [pool.submit(get, api) for _ in range(8)]
        results = [future.result() for future in pending]
    assert all(row.status_code == 200 for row in results)
    assert api.send("audit/verify", "admin")["sequence"] == 8
    entries = api.send("audit/events", "admin")["items"]
    assert [row["sequence"] for row in entries] == list(range(1, 9))
    assert len({entry["event"]["transfer_id"] for entry in entries}) == 8


@pytest.mark.parametrize(
    "mutation", ["edit", "delete", "reorder", "truncate", "checkpoint", "rehash"]
)
def test_tamper_denies_release(gateway_api: Api, mutation: str) -> None:
    api = gateway_api
    authorize(api)
    gateway: Gateway = api.app.state.gateway
    gateway.transport = httpx.MockTransport(lambda request: response())
    assert get(api).status_code == get(api).status_code == 200
    if mutation == "checkpoint":
        with sqlite3.connect(gateway.journal.checkpoint) as store:
            store.execute("UPDATE heads SET signature='invalid'")
    else:
        with Session(api.engine) as db, db.begin():
            records = db.scalars(
                select(AuditRecord).order_by(AuditRecord.sequence)
            ).all()
            if mutation == "edit":
                records[0].body = records[0].body.replace("ALLOW", "FIELD_NOT_ALLOWED")
            elif mutation == "delete":
                db.delete(records[0])
            elif mutation == "reorder":
                records[0].body, records[1].body = records[1].body, records[0].body
            elif mutation == "rehash":
                # A forged tail with a self-consistent digest still conflicts
                # with the trusted head outside this database.
                tail = json.loads(records[1].body)
                tail.pop("current_hash")
                tail["event"]["latency_ms"] += 1
                raw = json.dumps(tail, sort_keys=True, separators=(",", ":"))
                tail["current_hash"] = sha256(raw.encode()).hexdigest()
                records[1].body = json.dumps(
                    tail, sort_keys=True, separators=(",", ":")
                )
            else:
                db.delete(records[1])
    api.send("audit/verify", "admin", status=503)
    api.send("audit/events", "admin", status=503)
    result = get(api)
    assert result.status_code == 503 and result.json()["code"] == "AUDIT_UNAVAILABLE"


def test_rollback_and_checkpoint_failure(
    gateway_api: Api, monkeypatch: pytest.MonkeyPatch
) -> None:
    api = gateway_api
    authorize(api)
    gateway: Gateway = api.app.state.gateway
    gateway.transport = httpx.MockTransport(lambda request: response())
    original = gateway.journal.append

    def fail(*args: Any, **kwargs: Any) -> None:
        original(*args, **kwargs)
        raise AuditFailure("Synthetic failure after flush")

    monkeypatch.setattr(gateway.journal, "append", fail)
    assert get(api).status_code == 503
    assert api.send("audit/verify", "admin")["sequence"] == 0
    monkeypatch.setattr(gateway.journal, "append", original)
    assert get(api).status_code == 200
    assert api.send("audit/verify", "admin")["sequence"] == 1
    gateway.journal.checkpoint.unlink()
    assert get(api).status_code == 503
    assert not gateway.journal.checkpoint.exists()


def test_database_commit_failure(
    gateway_api: Api, monkeypatch: pytest.MonkeyPatch
) -> None:
    api = gateway_api
    authorize(api)
    gateway: Gateway = api.app.state.gateway
    gateway.transport = httpx.MockTransport(lambda request: response())

    def fail_commit(db: Session) -> None:
        raise AuditFailure("Commit failed")

    original = gateway.journal.append

    def interrupt(db: Session, *args: Any, **kwargs: Any) -> None:
        original(db, *args, **kwargs)
        sql_event.listen(db, "before_commit", fail_commit)

    monkeypatch.setattr(gateway.journal, "append", interrupt)
    result = get(api)
    monkeypatch.setattr(gateway.journal, "append", original)
    assert result.status_code == 503 and result.json()["code"] == "AUDIT_UNAVAILABLE"
    assert api.send("audit/verify", "admin")["sequence"] == 0
    assert get(api).status_code == 200


def test_checkpoint_commit_failure(
    gateway_api: Api, monkeypatch: pytest.MonkeyPatch
) -> None:
    api = gateway_api
    authorize(api)
    gateway: Gateway = api.app.state.gateway
    gateway.transport = httpx.MockTransport(lambda request: response())
    original = gateway.journal.locked_head

    @contextmanager
    def interrupted(organization: str) -> Generator[object]:
        with original(organization) as transaction:
            yield transaction
            raise sqlite3.OperationalError("Checkpoint commit failed")

    monkeypatch.setattr(gateway.journal, "locked_head", interrupted)
    result = get(api)
    assert result.status_code == 503 and result.json()["code"] == "AUDIT_UNAVAILABLE"
    monkeypatch.setattr(gateway.journal, "locked_head", original)
    with Session(api.engine) as db:
        assert len(db.scalars(select(AuditRecord)).all()) == 1
    api.send("audit/verify", "admin", status=503)
    assert get(api).status_code == 503


def test_recursive_projection() -> None:
    fields = (
        FieldDecision(path=("customer", "name"), action="allow", reason=Reason.ALLOW),
        FieldDecision(
            path=("accounts", None, "name"), action="mask", reason=Reason.FIELD_MASKED
        ),
    )
    raw: dict[str, object] = {
        "customer": {"name": "Example", "pan": "extra"},
        "accounts": [{"name": "First", "phone": "extra"}, {"name": "Second"}],
    }
    result = project(raw, fields, (("customer", "name"),), PathRedactor())
    assert result.body == {
        "customer": {"name": "Example"},
        "accounts": [{"name": "[masked]"}, {"name": "[masked]"}],
    }
    with pytest.raises(InvalidData):
        project({"customer": {"name": {"pan": "extra"}}}, fields, (), PathRedactor())
    with pytest.raises(InvalidData):
        project(
            {"customer": {"name": "ok"}, "accounts": {"name": "wrong"}},
            fields,
            (),
            PathRedactor(),
        )
    with pytest.raises(InvalidData):
        project(
            {"accounts": [{"name": "First"}, {}]},
            fields,
            (("accounts", None, "name"),),
            PathRedactor(),
        )
    with pytest.raises(InvalidData):
        project({"customer": {"name": "\ud800"}}, fields, (), PathRedactor())


def test_attached_journal_is_separate_from_sender_state(tmp_path: Path) -> None:
    records = tmp_path / "journal.sqlite3"
    journal_db = open_database(URL.create("sqlite", database=str(records)))
    try:
        Base.metadata.tables["audit_records"].create(journal_db)
    finally:
        journal_db.dispose()
    with control_api(tmp_path) as api:
        engine = open_database(api.engine.url, journal_path=records)
        journal = Journal(tmp_path / "checkpoint.sqlite3", token_bytes(32))
        journal.initialize(ORGANIZATION)
        api.app = create_app(
            engine,
            Gateway(
                journal,
                token_urlsafe(32),
                httpx.MockTransport(lambda request: response()),
            ),
        )
        try:
            authorize(api)
            assert get(api).status_code == 200
            assert get(api).status_code == 200
            assert api.send("audit/verify", "admin")["sequence"] == 2
            assert len(api.send("transfers", "admin")["items"]) == 2
            with api.engine.connect() as sender:
                assert (
                    sender.exec_driver_sql(
                        "SELECT count(*) FROM audit_records"
                    ).scalar()
                    == 0
                )
            writer(records)
            api.send("audit/verify", "admin", status=503)
            assert get(api).status_code == 503
            assert len(api.send("subject/consents", "subject")) == 1
        finally:
            engine.dispose()
