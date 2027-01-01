import asyncio
from collections.abc import Generator
from concurrent.futures import ThreadPoolExecutor
from contextlib import contextmanager
from datetime import UTC, datetime, timedelta
from pathlib import Path
from secrets import token_urlsafe
from typing import Any

import httpx
import pytest
from alembic.config import Config
from demo.control import PRINCIPALS, provision
from demo.seed import ORGANIZATION
from sqlalchemy import URL, Engine, select
from sqlalchemy.orm import Session

from alembic import command
from app.auth import digest
from app.db import open_database
from app.main import create_app
from app.models import (
    ConsentEvent,
    ConsentGrant,
    Credential,
    LoginSession,
    Partner,
    PartnerAccess,
    Policy,
    Subject,
)

DECISION = {
    "service_id": "lending",
    "subject_ref": "subject-02",
    "purpose": "loan_processing",
    "operation_id": "getLoan",
    "method": "GET",
    "route": "/loans/{subject_ref}",
    "paths": [["name"], ["loan_status"], ["phone"], ["pan"], ["internal_notes"]],
}
DRAFT = {
    "service_id": "lending",
    "partner_id": "partner-01",
    "purpose": "loan_processing",
    "operation_id": "getLoan",
    "method": "GET",
    "route": "/loans/{subject_ref}",
    "fields": [
        {"path": ["name"], "action": "allow"},
        {"path": ["loan_status"], "action": "mask"},
    ],
    "required": [["name"]],
    "default_action": "strip",
}
GRANT = {
    "partner_id": "partner-01",
    "purpose": "loan_processing",
    "notice_version": "1",
    "scope": [["name"], ["loan_status"]],
}


class Api:
    def __init__(self, engine: Engine, tokens: dict[str, str]) -> None:
        self.app = create_app(engine)
        self.engine = engine
        self.tokens = tokens
        self.sessions: dict[str, str] = {}

    def send(
        self,
        path: str,
        role: str = "",
        body: object = None,
        status: int = 200,
        *,
        headers: list[tuple[str, str]] | None = None,
    ) -> Any:
        async def call() -> httpx.Response:
            async with httpx.AsyncClient(
                transport=httpx.ASGITransport(app=self.app), base_url="http://test"
            ) as client:
                auth = headers or []
                if role:
                    auth.append(("Authorization", "Bearer " + self.sessions[role]))
                if body is None:
                    return await client.get("/api/" + path, headers=auth)
                return await client.post("/api/" + path, json=body, headers=auth)

        response = asyncio.run(call())
        assert response.status_code == status, (path, response.status_code)
        assert response.headers["cache-control"] == "no-store"
        if status == 204:
            return None
        data = response.json()
        if status >= 400:
            assert set(data) == {"trace_id", "code"}
        return data

    def login(self, role: str) -> None:
        result = self.send("auth/login", body={"token": self.tokens[role]})
        self.sessions[role] = result["access_token"]

    def grant(self, role: str = "subject", **changes: object) -> Any:
        return self.send("subject/consents", role, grant_body(**changes), 201)


def grant_body(**changes: object) -> dict[str, object]:
    expiry = (datetime.now(UTC) + timedelta(hours=1)).isoformat()
    return {**GRANT, "expires_at": expiry, **changes}


@contextmanager
def control_api(tmp_path: Path) -> Generator[Api]:
    url = URL.create("sqlite", database=str(tmp_path / "control.sqlite3"))
    config = Config("alembic.ini")
    config.attributes["database_url"] = url
    command.upgrade(config, "head")
    engine = open_database(url)
    tokens = {role: token_urlsafe(32) for role in PRINCIPALS}
    try:
        with Session(engine) as db, db.begin():
            provision(db, tokens)
        test_api = Api(engine, tokens)
        for role in tokens:
            test_api.login(role)
        yield test_api
    finally:
        engine.dispose()


@pytest.fixture
def api(tmp_path: Path) -> Generator[Api]:
    with control_api(tmp_path) as client:
        yield client


def test_normal_api_has_no_demo_reset_or_receiver(api: Api) -> None:
    api.send("demo/reset", "admin", {"confirm": "fresh synthetic session"}, 404)
    api.send("demo/state", "admin", status=404)
    api.send("receiver/events", "admin", status=404)


def test_next_request_after_revocation(api: Api) -> None:
    assert api.send("subject/consents", "subject") == []
    assert api.send("subject/notices", "subject")[0]["fields"] == GRANT["scope"]
    assert (
        api.send("partners/decision", "partner", DECISION)["reason"]
        == "CONSENT_MISSING"
    )
    grant = api.grant()
    assert grant["version"] == 1 and grant["status"] == "active"
    assert (
        api.send("partners/decision", "partner", DECISION)["reason"]
        == "POLICY_UNAVAILABLE"
    )
    api.send("policies/loan-v1/publish", "admin", {"expected_version": 1})
    allowed = api.send("partners/decision", "partner", DECISION)
    assert allowed["outcome"] == "allow"
    assert [field["action"] for field in allowed["fields"]] == [
        "allow",
        "allow",
        "strip",
        "strip",
        "strip",
    ]
    assert (
        api.send("partners/decision", "partner", {**DECISION, "purpose": "marketing"})[
            "reason"
        ]
        == "PURPOSE_NOT_PERMITTED"
    )
    assert (
        api.send(
            "partners/decision", "partner", {**DECISION, "subject_ref": "subject-03"}
        )["reason"]
        == "SUBJECT_NOT_AUTHORIZED"
    )
    path = f"subject/consents/{grant['id']}/revoke"
    revoked = api.send(path, "subject", {})
    assert revoked["status"] == "revoked"
    assert (
        api.send("partners/decision", "partner", DECISION)["reason"]
        == "CONSENT_REVOKED"
    )
    assert api.send(path, "subject", {}) == revoked
    assert api.grant()["version"] == 2
    assert (
        api.send("partners/decision", "partner", {**DECISION, "consent_version": 1})[
            "reason"
        ]
        == "CONSENT_VERSION_MISMATCH"
    )
    assert api.send("partners/decision", "partner", DECISION)["outcome"] == "allow"
    with Session(api.engine) as db:
        events = db.scalars(
            select(ConsentEvent).where(ConsentEvent.grant_id == grant["id"])
        ).all()
        assert sorted(event.action for event in events) == ["grant", "revoke"]


def test_policy_history_and_validation(api: Api) -> None:
    api.grant()
    assert api.send("policies/validate", "admin", DRAFT) == DRAFT
    assert len(api.send("policies", "admin")) == 1
    api.send("policies/loan-v1/publish", "admin", {"expected_version": 1})
    draft = api.send("policies", "admin", DRAFT, 201)
    assert draft["version"] == 2 and draft["status"] == "draft"
    path = f"policies/{draft['id']}"
    api.send(path + "/publish", "admin", {"expected_version": 1}, 409)
    assert api.send("partners/decision", "partner", DECISION)["policy_version"] == 1
    api.send(path + "/publish", "admin", {"expected_version": 2})
    history = api.send("policies/loan-v1/versions", "admin")
    assert [(row["version"], row["status"]) for row in history] == [
        (2, "published"),
        (1, "retired"),
    ]
    assert (
        api.send("partners/decision", "partner", {**DECISION, "policy_version": 1})[
            "reason"
        ]
        == "POLICY_VERSION_MISMATCH"
    )
    result = api.send(
        "partners/decision",
        "partner",
        {**DECISION, "paths": [["name"], ["loan_status"], ["private-key"]]},
    )
    assert result["fields"][1]["action"] == "mask"
    assert result["fields"][2]["path"] == ["[redacted]"]
    assert result["fields"][2]["action"] == "strip"
    for changes in (
        {"default_action": "allow"},
        {"fields": [{"path": ["*"], "action": "allow"}]},
        {"required": [["phone"]]},
        {"purpose": "marketing"},
        {"route": "/loans/*"},
    ):
        api.send("policies", "admin", {**DRAFT, **changes}, 422)
    api.send("policies", "admin", {**DRAFT, "partner_id": "other"}, 403)
    with Session(api.engine) as db, db.begin():
        policy = db.get(Policy, draft["id"])
        assert policy is not None
        policy.fields = [{"path": ["*"], "action": "allow"}]
    assert (
        api.send("partners/decision", "partner", DECISION)["reason"]
        == "POLICY_UNAVAILABLE"
    )


def test_role_boundaries_and_session_security(
    api: Api, caplog: pytest.LogCaptureFixture
) -> None:
    for path, body in (
        ("policies", DRAFT),
        ("policies/loan-v1/publish", {"expected_version": 1}),
        ("subject/consents", grant_body()),
        ("partners/decision", DECISION),
    ):
        api.send(path, body=body, status=401, headers=[("X-Role", "admin")])
    for role in ("partner", "subject", "scanner"):
        api.send("policies", role, DRAFT, 403)
    for role in ("partner", "admin", "scanner"):
        api.send("subject/consents", role, grant_body(), 403)
    api.send("partners/decision", "subject", DECISION, 403)
    api.send("auth/login", body={"token": token_urlsafe(32)}, status=401)
    api.send("auth/login", body={"token": "bad", "role": "admin"}, status=422)
    api.send(
        "auth/me",
        status=401,
        headers=[("Authorization", "Bearer " + api.tokens["admin"])],
    )
    header = ("Authorization", "Bearer " + api.sessions["subject"])
    api.send("auth/me", status=401, headers=[header, header])
    api.send("auth/logout", "admin", {}, 204)
    api.send("auth/me", "admin", status=401)
    with Session(api.engine) as db, db.begin():
        row = db.get(LoginSession, digest(api.sessions["subject"]))
        assert row is not None
        row.expires_at = datetime.now(UTC).replace(tzinfo=None) - timedelta(seconds=1)
    api.send("subject/consents", "subject", status=401)
    for secret in (*api.tokens.values(), *api.sessions.values()):
        assert secret not in caplog.text
        with api.engine.connect() as connection:
            for table in ("credentials", "login_sessions"):
                assert secret not in str(
                    connection.exec_driver_sql(f"SELECT * FROM {table}").all()
                )


def test_other_subject_and_partner_cannot_use_grant(api: Api) -> None:
    grant = api.grant()
    api.send("policies/loan-v1/publish", "admin", {"expected_version": 1})
    with Session(api.engine) as db, db.begin():
        db.add(
            Partner(
                id="other",
                organization_id=ORGANIZATION,
                credential_ref="other-cred",
                purpose="loan_processing",
                operation_id="getLoan",
            )
        )
        db.flush()
        db.add(
            PartnerAccess(
                partner_id="other", subject_ref="subject-02", service_id="lending"
            )
        )
        for role, principal, org in (
            ("subject", "demo-identity-3", ORGANIZATION),
            ("partner", "other-cred", ORGANIZATION),
            ("admin", "admin-other", "other-org"),
        ):
            key = "other-" + role
            api.tokens[key] = token_urlsafe(32)
            db.add(
                Credential(
                    id=key,
                    role=role,
                    principal=principal,
                    organization_id=org,
                    digest=digest(api.tokens[key]),
                    active=True,
                )
            )
    for key in ("other-subject", "other-partner", "other-admin"):
        api.login(key)
    assert api.send("subject/consents", "other-subject") == []
    api.send(f"subject/consents/{grant['id']}/revoke", "other-subject", {}, 404)
    api.send("subject/consents", "other-subject", grant_body(), 403)
    assert (
        api.send("partners/decision", "other-partner", DECISION)["reason"]
        == "CONSENT_MISSING"
    )
    assert api.send("policies", "other-admin") == []
    api.send("policies", "other-admin", DRAFT, 403)
    api.send("policies/loan-v1/versions", "other-admin", status=404)
    assert api.send("partners/decision", "partner", DECISION)["outcome"] == "allow"
    with Session(api.engine) as db, db.begin():
        owner = db.get(Subject, "subject-02")
        assert owner is not None
        owner.organization_id = "other-org"
    api.send("subject/consents", "subject", status=403)
    assert (
        api.send("partners/decision", "partner", DECISION)["reason"]
        == "SUBJECT_NOT_AUTHORIZED"
    )


def test_invalid_scope_and_expiry(api: Api) -> None:
    invalid: tuple[dict[str, object], ...] = (
        {"subject_ref": "subject-03"},
        {"purpose": "marketing"},
        {"notice_version": "2"},
        {"scope": []},
        {"scope": [["*"]]},
        {"scope": [["name"], ["name"]]},
        {"scope": [["phone"]]},
        {"expires_at": "2030-01-01T00:00:00"},
        {"expires_at": "2000-01-01T00:00:00Z"},
        {"expires_at": "2099-01-01T00:00:00Z"},
    )
    for changes in invalid:
        api.send("subject/consents", "subject", grant_body(**changes), 422)
    api.grant(scope=[["name"]])
    api.send("subject/consents", "subject", grant_body(), 409)
    assert len(api.send("subject/consents", "subject")) == 1


def test_concurrent_revokes_record_one_event(api: Api) -> None:
    grant = api.grant()
    path = f"subject/consents/{grant['id']}/revoke"
    with ThreadPoolExecutor(max_workers=2) as pool:
        first = pool.submit(api.send, path, "subject", {})
        second = pool.submit(api.send, path, "subject", {})
        assert first.result() == second.result()
    with Session(api.engine) as db:
        events = db.scalars(
            select(ConsentEvent).where(ConsentEvent.grant_id == grant["id"])
        )
        assert sorted(row.action for row in events) == ["grant", "revoke"]
    assert (
        api.send("partners/decision", "partner", DECISION)["reason"]
        == "CONSENT_REVOKED"
    )


def test_expired_grant_and_disabled_identity(api: Api) -> None:
    grant = api.grant()
    api.send("policies/loan-v1/publish", "admin", {"expected_version": 1})
    with Session(api.engine) as db, db.begin():
        row = db.get(ConsentGrant, grant["id"])
        assert row is not None
        row.granted_at -= timedelta(hours=2)
        row.expires_at -= timedelta(hours=2)
    assert api.send("subject/consents", "subject")[0]["status"] == "expired"
    assert (
        api.send("partners/decision", "partner", DECISION)["reason"]
        == "CONSENT_EXPIRED"
    )
    assert api.grant()["version"] == 2
    with Session(api.engine) as db, db.begin():
        credential = db.scalar(select(Credential).where(Credential.role == "admin"))
        assert credential is not None
        credential.active = False
    api.send("policies", "admin", DRAFT, 401)
    api.send("auth/login", body={"token": api.tokens["admin"]}, status=401)


def test_provisioning_rejects_duplicate_credentials_and_reseeding(api: Api) -> None:
    with Session(api.engine) as db:
        with pytest.raises(ValueError, match="distinct"):
            provision(db, {key: api.tokens["subject"] for key in PRINCIPALS})
        with pytest.raises(ValueError, match="empty"):
            provision(db, api.tokens)
