"""Serve one private lending request over stdin and stdout without a listener."""

import json
import os
import re
import sys

from demo.loan_data import Lending


def run() -> None:
    request = json.loads(sys.stdin.buffer.read(1024))
    path = request["path"]
    if not re.fullmatch(r"/loans/subject-[0-9]{2}", path):
        raise ValueError("Invalid private route")
    service = Lending(
        os.environ["CONSENTGATE_UPSTREAM_TOKEN"],
        os.getenv("CONSENTGATE_FIXTURE_SHA256"),
    )
    response = service.get(
        path.removeprefix("/loans/"), [request["authorization"].encode()]
    )
    metadata = {
        "status": response.status,
        "media": "application/json" if response.body else "",
        "fixture_sha256": service.digest,
    }
    sys.stdout.buffer.write(json.dumps(metadata).encode() + b"\n" + response.body)


if __name__ == "__main__":
    run()
