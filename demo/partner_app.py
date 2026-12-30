"""Run the bypass check with only the partner credential and a loopback port."""

import sys

import httpx


def check_isolation(port: int, credential: str) -> None:
    with httpx.Client(trust_env=False, timeout=3) as client:
        response = client.get(
            f"http://127.0.0.1:{port}/loans/subject-02",
            headers={"Authorization": f"Bearer {credential}", "X-Role": "scanner"},
        )
        if response.status_code != 403 or response.content:
            raise RuntimeError("Raw lending service did not deny the partner")


if __name__ == "__main__":
    check_isolation(int(sys.argv[1]), sys.stdin.readline().strip())
