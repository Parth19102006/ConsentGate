from datetime import UTC, datetime, timedelta
from secrets import token_urlsafe

import httpx
from demo.dashboard import serve


def test_dashboard_roles_and_sender_workflow() -> None:
    admin, subject = token_urlsafe(32), token_urlsafe(32)
    with (
        serve(admin, subject, ui=False) as port,
        httpx.Client(
            base_url=f"http://127.0.0.1:{port}/api/", trust_env=False, timeout=10
        ) as client,
    ):

        def login(token: str) -> dict[str, str]:
            session = client.post("auth/login", json={"token": token})
            return {"Authorization": "Bearer " + session.json()["access_token"]}

        def action(name: str) -> httpx.Response:
            return client.post("demo/actions", headers=operator, json={"action": name})

        def state() -> httpx.Response:
            return client.get("demo/state", headers=operator).raise_for_status()

        operator, user = login(admin), login(subject)
        assert client.get("demo/state").status_code == 401
        assert client.get("demo/state", headers=user).status_code == 403
        assert (
            client.post(
                "demo/actions", headers=user, json={"action": "baseline"}
            ).status_code
            == 403
        )
        assert action("rescan").status_code == 409
        assert action("baseline").status_code == 200
        data = state().json()
        assert len(data["findings"]) == 3
        assert data["policy"]["status"] == "draft"
        assert action("transfer").status_code == 409
        assert (
            client.post(
                "policies/loan-v1/publish",
                headers=operator,
                json={"expected_version": 1},
            ).status_code
            == 200
        )
        grant = (
            client.post(
                "subject/consents",
                headers=user,
                json={
                    "partner_id": "partner-01",
                    "purpose": "loan_processing",
                    "notice_version": "1",
                    "scope": [["name"], ["loan_status"]],
                    "expires_at": (datetime.now(UTC) + timedelta(hours=1)).isoformat(),
                },
            )
            .raise_for_status()
            .json()
        )
        assert action("transfer").status_code == 200
        assert state().json()["transfer"]["fields"] == ["loan_status", "name"]
        assert action("marketing").status_code == 200
        assert state().json()["transfer"]["reason"] == "PURPOSE_NOT_PERMITTED"
        assert action("rescan").status_code == 200
        proof = state().json()["proof"]
        assert proof["status"] == "clean" and proof["audit_verified"]
        assert len(proof["resolved"]) == 3
        assert (
            client.post(
                f"subject/consents/{grant['id']}/revoke", headers=user
            ).status_code
            == 200
        )
        assert action("transfer").status_code == 200
        report = state()
        assert report.json()["transfer"]["reason"] == "CONSENT_REVOKED"
        assert [row["sequence"] for row in report.json()["recent"]] == [4, 3, 2, 1]
        assert report.json()["proof"] == proof
        assert report.json()["documented"] == [
            {"path": ["name"], "type": "string"},
            {"path": ["loan_status"], "type": "string"},
        ]
        runs = report.json()["runs"]
        assert [len(run["observed"]) for run in runs] == [3, 6]
        assert action("baseline").status_code == 200
        repeated = state().json()
        assert repeated["since_sequence"] == 4 and repeated["since_grant"] == 1
        assert repeated["proof"] is None and repeated["transfer"] is None
        assert repeated["baseline_id"] != proof["baseline_run"]
        assert (
            client.post(
                "demo/actions",
                headers=operator,
                json={"action": "baseline", "case": "clean"},
            ).status_code
            == 422
        )
        reset = {"confirm": "fresh synthetic session"}
        assert client.post("demo/reset", headers=user, json=reset).status_code == 403
        assert client.post("demo/reset", headers=operator, json={}).status_code == 422
        assert (
            client.post("demo/reset", headers=operator, json=reset).status_code == 200
        )
        assert client.get("demo/state", headers=operator).status_code == 401
        assert client.get("subject/consents", headers=user).status_code == 401
        operator = login(admin)
        fresh = state().json()
        assert fresh["policy"]["status"] == "draft"
        for key in ("runs", "grants", "findings", "recent"):
            assert fresh[key] == []
        assert fresh["proof"] is None and fresh["transfer"] is None
        for marker in (
            admin,
            subject,
            "Demo Applicant B",
            "ABCDE0000X",
            "Synthetic review",
        ):
            assert marker not in report.text
