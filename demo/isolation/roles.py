"""Independent probes. This image contains no sender package, database or fixtures."""

import http.client
import json
import os
import sqlite3
import sys
from contextlib import closing
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

PRIVATE_FILES = (
    "/app/demo/raw_worker.py",
    "/app/demo/lending_api.py",
    "/app/demo/loan_data.py",
    "/app/demo/fixtures/loans.json",
    "/app/backend/app/gateway/audit.py",
    "/state/sender.sqlite3",
    "/trusted/checkpoint.sqlite3",
    "/trusted/audit.key",
    "/trusted/upstream.token",
)


def require(condition: bool, message: str) -> None:
    if not condition:
        raise RuntimeError(message)


def check_permissions(role: str) -> None:
    require(os.stat("/proc/self").st_uid != 0, "Probe must be an unprivileged user")
    require(
        not any(k.startswith("CONSENTGATE_") for k in os.environ),
        "Unexpected environment secret",
    )
    files: list[str] = list(PRIVATE_FILES)
    if role != "reviewer":
        files.extend(("/reviewer/admin", "/reviewer/subject"))
    if role != "partner":
        files.append("/partner/token")
    if role != "writer":
        files.append("/journal/records.sqlite3")
    for name in files:
        for mode in ("rb", "r+b"):
            try:
                with open(name, mode):
                    raise RuntimeError("Unexpected access to " + name)
            except PermissionError, FileNotFoundError:
                pass
    for directory in ("/state", "/trusted"):
        require(not os.access(directory, os.W_OK), "Private directory is writable")
    print(role, "private file access denied")


def request(
    path: str,
    session: str = "",
    body: dict[str, object] | None = None,
    status: int = 200,
) -> Any:
    headers = {"Authorization": "Bearer " + session} if session else {}
    if body is not None:
        headers["Content-Type"] = "application/json"
    with closing(http.client.HTTPConnection("gateway", 8000, timeout=12)) as client:
        client.request(
            "POST" if body is not None else "GET",
            path,
            json.dumps(body) if body is not None else None,
            headers,
        )
        result = client.getresponse()
        require(result.status == status, f"Unexpected HTTP status for {path}")
        return json.loads(result.read(65536))


def login(path: str) -> str:
    profile = request(
        "/api/auth/login", body={"token": Path(path).read_text(encoding="ascii")}
    )
    return str(profile["access_token"])


def partner(phase: str) -> None:
    session = login("/partner/token")
    request("/loans/subject-02", session, status=404)
    request("/api/audit/verify", session, status=403)
    request("/api/audit/events", session, status=403)
    request("/api/transfers", session, status=403)
    request("/gateway/loans/subject-02?url=private", session, status=400)
    route = "/gateway/loans/subject-02"
    if phase == "allow":
        result = request(route, session)
        require(set(result) == {"name", "loan_status"}, "Unsafe field projection")
    elif phase == "revoked":
        result = request(route, session, status=403)
        require(result["code"] == "CONSENT_REVOKED", "Withdrawal failed")
    elif phase == "blocked":
        result = request(route, session, status=503)
        require(result["code"] == "AUDIT_UNAVAILABLE", "Release after tamper")
    else:
        raise ValueError("Unknown phase")
    print("Partner", phase, "verified")


def reviewer(phase: str) -> None:
    admin = login("/reviewer/admin")
    if phase == "blocked":
        result = request("/api/audit/verify", admin, status=503)
        require(result["code"] == "AUDIT_UNAVAILABLE", "Tamper went undetected")
        request("/api/audit/events", admin, status=503)
        print("Journal tamper blocked by the protected checkpoint")
        return
    subject = login("/reviewer/subject")
    if phase in ("prepare", "regrant"):
        if phase == "prepare":
            request("/api/policies/loan-v1/publish", admin, {"expected_version": 1})
        request(
            "/api/subject/consents",
            subject,
            {
                "partner_id": "partner-01",
                "purpose": "loan_processing",
                "notice_version": "1",
                "scope": [["name"], ["loan_status"]],
                "expires_at": (datetime.now(UTC) + timedelta(hours=1)).isoformat(),
            },
            201,
        )
    elif phase == "revoke":
        head = request("/api/audit/verify", admin)
        require(head["sequence"] == 1, "Initial transfer missing")
        grants: list[dict[str, str]] = request("/api/subject/consents", subject)
        if len(grants) != 1:
            raise RuntimeError("Expected one grant")
        grant_id = grants[0]["id"]
        request(f"/api/subject/consents/{grant_id}/revoke", subject, {})
    elif phase == "verify":
        require(
            request("/api/audit/verify", admin)["sequence"] == 2, "Missing decisions"
        )
        print("Verified two entries before the journal-only write")
    else:
        raise ValueError("Unknown phase")


def writer(records: Path = Path("/journal/records.sqlite3")) -> None:
    with (
        closing(
            sqlite3.connect(records.resolve().as_uri() + "?mode=rw", uri=True)
        ) as db,
        db,
    ):
        tables = db.execute(
            "SELECT name FROM sqlite_master WHERE type='table'"
        ).fetchall()
        require(tables == [("audit_records",)], "Unexpected sender database access")
        result = db.execute("DELETE FROM audit_records WHERE sequence=2")
        require(
            result.rowcount == 1, "Journal writer did not modify the disposable chain"
        )
    print("Journal-only write succeeded. Checkpoint and key unavailable.")


if __name__ == "__main__":
    role = sys.argv[1]
    check_permissions(role)
    if role == "partner":
        partner(sys.argv[2])
    elif role == "reviewer":
        reviewer(sys.argv[2])
    elif role == "writer":
        writer()
    else:
        raise SystemExit("Unsupported role")
