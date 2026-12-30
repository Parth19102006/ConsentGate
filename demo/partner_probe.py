"""Independent HTTP client with the partner credential and gateway port only."""

import sys

import httpx


def probe(port: int, credential: str, expected: str) -> None:
    with httpx.Client(
        base_url=f"http://127.0.0.1:{port}",
        trust_env=False,
        follow_redirects=False,
        timeout=8,
    ) as client:
        session = client.post("/api/auth/login", json={"token": credential})
        session.raise_for_status()
        client.headers["Authorization"] = "Bearer " + session.json()["access_token"]
        if client.get("/loans/subject-02").status_code != 404:
            raise RuntimeError("Raw route exposed")
        if client.get("/api/transfers").status_code != 403:
            raise RuntimeError("Partner can read administrative evidence")
        result = client.get("/gateway/loans/subject-02")
        if expected == "allow":
            if result.status_code != 200 or set(result.json()) != {
                "name",
                "loan_status",
            }:
                raise RuntimeError("Unexpected projection")
        elif (
            result.status_code != 403 or result.json().get("code") != "CONSENT_REVOKED"
        ):
            raise RuntimeError("Revocation check failed")
        client.post("/api/auth/logout").raise_for_status()


if __name__ == "__main__":
    probe(int(sys.argv[1]), sys.stdin.readline().strip(), sys.argv[2])
