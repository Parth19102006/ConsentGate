"""Exercise the built demo in an isolated process with no published port."""

from secrets import token_urlsafe

import httpx
from demo.dashboard import serve
from demo.measure import require, run


def check_startup() -> None:
    admin, subject, receiver = (token_urlsafe(32) for _ in range(3))
    with (
        serve(admin, subject, receiver_credential=receiver) as port,
        httpx.Client(
            base_url=f"http://127.0.0.1:{port}", trust_env=False, timeout=15
        ) as client,
    ):
        require("ConsentGate" in client.get("/").raise_for_status().text, "UI")
        require(client.get("/api/health").json() == {"status": "ok"}, "Health")
        require(client.get("/loans/subject-02").status_code == 404, "Raw route")
        require(client.get("/api/demo/state").status_code == 401, "Anonymous access")
        require(
            client.post("/api/receiver/login", json={"token": receiver}).is_success,
            "Receiver login",
        )
        token = client.post("/api/auth/login", json={"token": admin}).raise_for_status()
        headers = {"Authorization": "Bearer " + token.json()["access_token"]}
        client.post(
            "/api/demo/actions", headers=headers, json={"action": "baseline"}
        ).raise_for_status()
        client.post(
            "/api/demo/reset",
            headers=headers,
            json={"confirm": "fresh synthetic session"},
        ).raise_for_status()
        require(
            client.get("/api/demo/state", headers=headers).status_code == 401,
            "Previous session",
        )
        token = client.post("/api/auth/login", json={"token": admin}).raise_for_status()
        headers = {"Authorization": "Bearer " + token.json()["access_token"]}
        state = client.get("/api/demo/state", headers=headers).raise_for_status().json()
        require(not state["runs"] and not state["grants"], "Fresh workspace")


if __name__ == "__main__":
    check_startup()
    run(timing=False)
    print("Built UI, reset, sender and receiver checks passed.")
