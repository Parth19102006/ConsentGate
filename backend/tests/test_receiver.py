import json
from collections.abc import Callable
from pathlib import Path
from secrets import token_bytes, token_urlsafe
from tempfile import TemporaryDirectory
from time import time
from uuid import uuid4

import httpx
import pytest
from demo.dashboard import serve
from demo.receiver import Receiver
from fastapi import HTTPException
from sqlalchemy import URL, delete
from sqlalchemy.orm import Session

from app.contracts import Reason
from app.db import open_database
from app.gateway.audit import AuditFailure, Entry, Journal
from app.gateway.envelope import RECEIVER, TTL, Exchange
from app.models import AuditRecord, Base
from app.receiver.guard import Guard
from app.receiver.manifest import Manifest, publish, save

BODY: dict[str, object] = {"name": "Synthetic marker", "loan_status": "pending"}


def manifest(*names: str) -> Manifest:
    return Manifest.model_validate(
        {
            "fields": [
                {"path": [name], "type": "string", "required": True} for name in names
            ]
        }
    )


def test_envelope_binds_exact_scope_and_projection() -> None:
    exchange = Exchange(token_bytes(32))
    now = int(time())
    identifier = uuid4()
    header = exchange.sign(identifier, 1, BODY, now)
    assert (
        exchange.verify(header, dict(reversed(BODY.items())), now).transfer_id
        == identifier
    )
    assert "Synthetic marker" not in header and "pending" not in header
    for changes in (
        {"receiver": "other"},
        {"sender": "other"},
        {"purpose": "marketing"},
        {"operation": "other"},
        {"key_id": "other"},
        {"policy_version": 2},
        {"projection": {"name": "string"}},
        {"signature": "0" * 64},
        {"transfer_id": str(uuid4())},
        {"schema_revision": "2.0.0"},
    ):
        with pytest.raises(ValueError):
            exchange.verify(json.dumps(json.loads(header) | changes), BODY, now)
    for instant in (now - 1, now + TTL):
        with pytest.raises(ValueError):
            exchange.verify(header, BODY, instant)
    with pytest.raises(ValueError):
        exchange.verify(header, {**BODY, "loan_status": "different"}, now)
    with pytest.raises(ValueError):
        Exchange(token_bytes(32)).verify(header, BODY, now)


def test_independent_manifest_projection_and_audit(tmp_path: Path) -> None:
    engine = open_database(URL.create("sqlite", database=str(tmp_path / "receiver.db")))
    Base.metadata.create_all(engine)
    journal = Journal(tmp_path / "head.db", token_bytes(32))
    journal.initialize(RECEIVER)
    exchange = Exchange(token_bytes(32))
    guard = Guard(journal, exchange)
    with Session(engine) as db:

        def deliver(payload: dict[str, object]) -> tuple[Entry, dict[str, str]]:
            return guard.receive(
                db, exchange.sign(uuid4(), 1, payload, int(time())), payload
            )

        assert deliver(BODY)[1] == {}
        with db.begin():
            save(db, manifest("name", "loan_status"), 0)
        assert deliver(BODY)[1] == {}
        with db.begin():
            publish(db, 1)
        assert deliver(BODY)[1] == BODY
        invalid_cases: list[dict[str, object]] = [
            {"name": "Synthetic"},
            {**BODY, "name": 42},
            {**BODY, "name": None},
        ]
        for invalid in invalid_cases:
            row, projection = deliver(invalid)
            assert (
                not projection and row.event.reason == Reason.RECEIVER_MANIFEST_MISMATCH
            )
        with db.begin():
            save(db, manifest("name"), 1)
        assert deliver(BODY)[1] == BODY
        with db.begin():
            publish(db, 2)
        header = exchange.sign(uuid4(), 1, BODY, int(time()))
        row, projection = guard.receive(db, header, BODY)
        assert projection == {"name": BODY["name"]}
        assert row.context.receipt is not None
        assert row.context.receipt.status == "quarantined"
        assert row.event.fields[1].action == "strip"
        entry, projection = guard.receive(db, header, BODY)
        assert not projection and entry.event.reason == Reason.REPLAY_DETECTED
        entry, projection = guard.receive(db, "", BODY)
        assert not projection and entry.event.reason == Reason.ENVELOPE_INVALID
        assert entry.context.receipt is not None and not entry.context.receipt.verified
        with db.begin():
            reviewed = guard.review(
                db, row.event_id, "Outside approved scope", "operator"
            )
            receipt = reviewed.context.receipt
            assert receipt is not None and receipt.review_of == row.event_id
            assert receipt.note == "Outside approved scope"
            assert receipt.resolution == "kept_withheld" and receipt.reviewer_id
        with pytest.raises(ValueError), db.begin():
            guard.review(db, row.event_id, "Manifest needs review", "operator")
        with db.begin():
            db.execute(delete(AuditRecord).where(AuditRecord.sequence == 1))
        with pytest.raises(AuditFailure):
            deliver(BODY)
    engine.dispose()
    for file in tmp_path.glob("*.db"):
        assert b"Synthetic marker" not in file.read_bytes()
        assert b"pending" not in file.read_bytes()


def test_receiver_worker_shutdown_and_restart(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    for _ in range(3):
        with TemporaryDirectory(dir=tmp_path) as directory:
            operator = token_urlsafe(32)
            bridge = Receiver(Path(directory), operator, token_bytes(32))
            try:
                login = bridge.call("/api/receiver/login", {"token": operator})
                assert login.status_code == 200
                token = "Bearer " + json.loads(bytes(login.body))["access_token"]
                worker = bridge.process
                assert worker is not None
                worker.kill()
                worker.wait(timeout=5)
                assert worker.stdin is not None and worker.stdout is not None
                source, sink = worker.stdin, worker.stdout

                def broken_close(close: Callable[[], None] = source.close) -> None:
                    try:
                        close()
                    finally:
                        raise BrokenPipeError("Synthetic pipe failure")

                monkeypatch.setattr(source, "close", broken_close)
                with pytest.raises(HTTPException) as fault:
                    bridge.call("/api/receiver/events", authorization=token)
                assert fault.value.status_code == 503 and bridge.process is None
                assert fault.value.detail == "RECEIVER_UNAVAILABLE"
                assert source.closed and sink.closed
                bridge.stop(abort=True)
                with monkeypatch.context() as patch:
                    patch.setattr("demo.receiver.CALL_TIMEOUT", 0.0)
                    with pytest.raises(HTTPException) as timeout:
                        bridge.call("/api/receiver/events", authorization=token)
                    assert timeout.value.status_code == 503 and bridge.process is None
                    assert timeout.value.detail == "RECEIVER_UNAVAILABLE"
                assert (
                    bridge.call("/api/receiver/events", authorization=token).status_code
                    == 200
                )
                worker = bridge.process
                assert worker is not None
            finally:
                bridge.close()
            assert worker.returncode == 0
            bridge.close()
        assert not Path(directory).exists()


def test_receiver_close_reports_unexpected_exit(tmp_path: Path) -> None:
    with TemporaryDirectory(dir=tmp_path) as directory:
        operator = token_urlsafe(32)
        bridge = Receiver(Path(directory), operator, token_bytes(32))
        assert (
            bridge.call("/api/receiver/login", {"token": operator}).status_code == 200
        )
        worker = bridge.process
        assert worker is not None
        worker.kill()
        worker.wait(timeout=5)
        with pytest.raises(RuntimeError, match="did not shut down cleanly"):
            bridge.close()
        assert bridge.process is None
        bridge.close()
    assert not Path(directory).exists()


def test_receiver_role_isolation_and_validation() -> None:
    admin, subject, receiver = (token_urlsafe(32) for _ in range(3))
    with (
        serve(admin, subject, ui=False, receiver_credential=receiver) as port,
        httpx.Client(
            base_url=f"http://127.0.0.1:{port}/api/", trust_env=False, timeout=15
        ) as client,
    ):

        def login(path: str, credential: str) -> dict[str, str]:
            session = client.post(path, json={"token": credential}).raise_for_status()
            return {"Authorization": "Bearer " + session.json()["access_token"]}

        sender = login("auth/login", admin)
        operator = login("receiver/login", receiver)
        review = {"event_id": str(uuid4()), "note": "Outside approved scope"}
        assert (
            client.post(
                "receiver/quarantine/review", headers=sender, json=review
            ).status_code
            == 401
        )
        assert (
            client.post(
                "receiver/quarantine/review",
                headers=operator,
                json={**review, "note": "Synthetic marker"},
            ).status_code
            == 422
        )
        assert (
            client.post(
                "receiver/quarantine/review", headers=operator, json=review
            ).status_code
            == 409
        )
        assert client.get("receiver/events", headers=sender).status_code == 401
        assert client.get("demo/state", headers=operator).status_code == 401
        assert (
            client.post("receiver/receive", headers=operator, json={}).status_code
            == 404
        )
        assert (
            client.post(
                "receiver/manifests/publish", json={"expected_version": 1}
            ).status_code
            == 401
        )
        draft = manifest("name").model_dump(mode="json")
        assert (
            client.post(
                "receiver/manifests/validate",
                headers=operator,
                json={**draft, "sender": "other"},
            ).status_code
            == 422
        )
        assert (
            client.post(
                "receiver/manifests",
                headers=operator,
                json={"manifest": draft, "expected_version": 0},
            ).status_code
            == 200
        )
        assert (
            client.post(
                "receiver/manifests/publish",
                headers=operator,
                json={"expected_version": 2},
            ).status_code
            == 409
        )
        assert (
            client.post(
                "receiver/manifests/publish",
                headers=operator,
                json={"expected_version": 1},
            ).status_code
            == 200
        )
        assert client.get("receiver/manifests", headers=operator).json()[0]["published"]
        assert (
            client.post("receiver/logout", headers=operator, json={}).status_code == 204
        )
        assert client.get("receiver/events", headers=operator).status_code == 401
        operator = login("receiver/login", receiver)
        assert (
            client.post(
                "demo/reset",
                headers=sender,
                json={"confirm": "fresh synthetic session"},
            ).status_code
            == 200
        )
        assert client.get("receiver/events", headers=operator).status_code == 401
        operator = login("receiver/login", receiver)
        assert client.get("receiver/manifests", headers=operator).json() == []
