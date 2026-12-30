"""Private lending service. It receives one request over stdin and opens no socket."""

import asyncio
import json
import os
import re
import sys

import httpx
from backend.app.gateway.proxy import MAX_BYTES, ORIGIN
from demo.lending_api import lending_api


async def run() -> None:
    request = json.loads(sys.stdin.buffer.read(1024))
    path = request["path"]
    if not re.fullmatch(r"/loans/subject-[0-9]{2}", path):
        raise ValueError("Invalid private route")
    app = lending_api(
        os.environ["CONSENTGATE_UPSTREAM_TOKEN"],
        fixture_sha256=os.getenv("CONSENTGATE_FIXTURE_SHA256"),
    )
    async with httpx.AsyncClient(
        base_url=ORIGIN,
        transport=httpx.ASGITransport(app=app),
        trust_env=False,
        follow_redirects=False,
    ) as client:
        response = await client.get(
            path, headers={"Authorization": request["authorization"]}
        )
    if len(response.content) > MAX_BYTES:
        raise ValueError("Invalid response size")
    metadata = {
        "status": response.status_code,
        "media": response.headers.get("content-type", ""),
        "fixture_sha256": app.state.fixture_sha256,
    }
    sys.stdout.buffer.write(json.dumps(metadata).encode() + b"\n" + response.content)


if __name__ == "__main__":
    asyncio.run(run())
