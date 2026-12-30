"""Review a synthetic draft, publish explicitly, and repeat an authorized replay."""

import asyncio
import json
from datetime import UTC, datetime, timedelta
from hashlib import sha256
from pathlib import Path
from secrets import token_bytes, token_urlsafe
from tempfile import TemporaryDirectory

import httpx
from alembic.config import Config
from backend.app.db import open_database
from backend.app.gateway.audit import Journal
from backend.app.gateway.proxy import PrivateTransport
from backend.app.gateway.service import Gateway
from backend.app.main import create_app
from backend.app.proof import ProofSession, summarize
from backend.app.registry import PolicyView
from demo.control import PRINCIPALS, provision
from demo.lending_api import DEMO
from demo.runner import ROOT, loopback_server
from demo.seed import ORGANIZATION
from sqlalchemy import URL
from sqlalchemy.orm import Session

from alembic import command


def run(*, approval: str | None = None) -> dict[str, object]:
    tokens = {role: token_urlsafe(32) for role in PRINCIPALS}
    fixture_sha = sha256((DEMO / "fixtures/loans.json").read_bytes()).hexdigest()
    with TemporaryDirectory() as directory:
        root = Path(directory)
        url = URL.create("sqlite", database=str(root / "sender.sqlite3"))
        config = Config(str(ROOT / "backend/alembic.ini"))
        config.attributes["database_url"] = url
        command.upgrade(config, "head")
        engine = open_database(url)
        try:
            with Session(engine) as db, db.begin():
                provision(db, tokens)
            journal = Journal(root / "trusted.sqlite3", token_bytes(32))
            journal.initialize(ORGANIZATION)
            secret = token_urlsafe(32)
            gateway = Gateway(
                journal, secret, PrivateTransport(secret, fixture_sha256=fixture_sha)
            )
            with (
                loopback_server(create_app(engine, gateway)) as port,
                httpx.Client(
                    base_url=f"http://127.0.0.1:{port}", trust_env=False, timeout=8
                ) as client,
                Session(engine, expire_on_commit=False) as db,
            ):

                def login(role: str) -> dict[str, str]:
                    result = client.post(
                        "/api/auth/login", json={"token": tokens[role]}
                    )
                    result.raise_for_status()
                    return {"Authorization": "Bearer " + result.json()["access_token"]}

                admin = login("admin")
                drafts = client.get("/api/policies", headers=admin)
                drafts.raise_for_status()
                policy = PolicyView.model_validate(drafts.json()[0])
                proof = ProofSession(
                    db,
                    journal,
                    (DEMO / "openapi/lending.json").read_bytes(),
                    (DEMO / "cases/loans.json").read_bytes(),
                    fixture_sha,
                    "leaky",
                    policy,
                )
                gateway.redactor = proof.redactor
                baseline = asyncio.run(proof.baseline(tokens["scanner"]))
                if baseline.comparison is None or not baseline.comparison.findings:
                    return {"status": "inconclusive", "reason": "baseline_unavailable"}
                review = {
                    "case": proof.case.id,
                    "policy": policy.model_dump(mode="json"),
                    "recommendations": [
                        {"path": finding.path, "action": "strip"}
                        for finding in sorted(baseline.comparison.findings, key=str)
                    ],
                }
                if approval is None:
                    print(json.dumps(review, indent=2))
                    approval = input(
                        "Type publish loan-v1:1 to approve this draft: "
                    ).strip()
                if (
                    approval != f"publish {policy.id}:{policy.version}"
                    or policy.status != "draft"
                ):
                    return {"status": "review_required", "review": review}
                published = client.post(
                    f"/api/policies/{policy.id}/publish",
                    headers=admin,
                    json={"expected_version": policy.version},
                )
                published.raise_for_status()
                subject, partner = login("subject"), login("partner")
                grant = client.post(
                    "/api/subject/consents",
                    headers=subject,
                    json={
                        "partner_id": policy.partner_id,
                        "purpose": policy.purpose,
                        "notice_version": "1",
                        "scope": [["name"], ["loan_status"]],
                        "expires_at": (
                            datetime.now(UTC) + timedelta(hours=1)
                        ).isoformat(),
                    },
                )
                grant.raise_for_status()
                token = partner["Authorization"].removeprefix("Bearer ")
                reports = [
                    summarize(baseline, asyncio.run(proof.replay(port, token)))
                    for _ in range(2)
                ]
                route = f"/gateway/loans/{proof.case.subject_ref}"
                wrong = client.get(
                    route, headers=partner, params={"purpose": "marketing"}
                )
                client.post(
                    f"/api/subject/consents/{grant.json()['id']}/revoke",
                    headers=subject,
                ).raise_for_status()
                revoked = client.get(route, headers=partner)
                negatives = {
                    "marketing": wrong.json()["code"],
                    "revoked": revoked.json()["code"],
                }
                if (wrong.status_code, revoked.status_code) != (
                    403,
                    403,
                ) or negatives != {
                    "marketing": "PURPOSE_NOT_PERMITTED",
                    "revoked": "CONSENT_REVOKED",
                }:
                    raise RuntimeError("Negative controls failed")
                verified = client.get("/api/audit/verify", headers=admin)
                verified.raise_for_status()
                return {
                    "proofs": reports,
                    "negative_controls": negatives,
                    "verified_sequence": verified.json()["sequence"],
                }
        finally:
            engine.dispose()


if __name__ == "__main__":
    print(json.dumps(run(), indent=2))
