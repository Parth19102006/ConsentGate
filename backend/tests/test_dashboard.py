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
        for marker in (
            admin,
            subject,
            "Demo Applicant B",
            "ABCDE0000X",
            "Synthetic review",
        ):
            assert marker not in report.text
