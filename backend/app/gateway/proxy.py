"""A fixed HTTPX upstream with a private, non-listening process transport."""

import asyncio
import json
import os
import re
import sys
from dataclasses import dataclass
from pathlib import Path

import httpx

from ..scanner.json_data import InvalidData, decode, mapping

ORIGIN = "http://lending.internal"
MAX_BYTES = 64 * 1024
TIMEOUT = 3.0


@dataclass(frozen=True)
class FetchedLoan:
    body: dict[str, object]
    fixture_sha256: str | None


class PrivateTransport(httpx.AsyncBaseTransport):
    """Run one lending request in a child with only private anonymous pipes."""

    def __init__(self, token: str, *, fixture_sha256: str | None = None) -> None:
        self._token = token
        self.fixture_sha256 = fixture_sha256

    async def handle_async_request(self, request: httpx.Request) -> httpx.Response:
        if (
            request.method != "GET"
            or str(request.url) != ORIGIN + request.url.path
            or not re.fullmatch(r"/loans/subject-[0-9]{2}", request.url.path)
        ):
            raise InvalidData("Invalid private request")
        # Child inherits no application secrets, session tokens or proxy settings.
        env = {
            name: os.environ[name]
            for name in ("SystemRoot", "WINDIR")
            if name in os.environ
        }
        env["CONSENTGATE_UPSTREAM_TOKEN"] = self._token
        if self.fixture_sha256 is not None:
            env["CONSENTGATE_FIXTURE_SHA256"] = self.fixture_sha256
        process = await asyncio.create_subprocess_exec(
            sys.executable,
            "-m",
            "demo.raw_worker",
            cwd=Path(__file__).resolve().parents[3],
            env=env,
            stdin=asyncio.subprocess.PIPE,
            stdout=asyncio.subprocess.PIPE,
            stderr=asyncio.subprocess.DEVNULL,
        )
        try:
            if process.stdin is None or process.stdout is None:
                raise InvalidData("Private channel unavailable")
            message = json.dumps(
                {
                    "path": request.url.path,
                    "authorization": request.headers.get("authorization", ""),
                }
            ).encode()
            process.stdin.write(message)
            await process.stdin.drain()
            process.stdin.close()
            metadata = mapping(decode(await process.stdout.readline(), 1024))
            data = bytearray()
            while chunk := await process.stdout.read(8192):
                if len(data) + len(chunk) > MAX_BYTES:
                    raise InvalidData("Oversized upstream response")
                data.extend(chunk)
            if await process.wait() != 0:
                raise InvalidData("Upstream failed")
            status, media = metadata.get("status"), metadata.get("media")
            if type(status) is not int or not isinstance(media, str):
                raise InvalidData("Invalid response metadata")
            actual = metadata.get("fixture_sha256")
            if self.fixture_sha256 is not None and (
                not isinstance(actual, str)
                or not re.fullmatch(r"[0-9a-f]{64}", actual)
                or actual != self.fixture_sha256
            ):
                raise InvalidData("Unverified fixture")
            return httpx.Response(
                status,
                headers={"content-type": media},
                stream=httpx.ByteStream(bytes(data)),
                extensions={
                    "verified_fixture_sha256": actual if self.fixture_sha256 else None
                },
            )
        finally:
            if process.returncode is None:
                process.kill()
                await process.wait()


async def fetch(
    subject_ref: str, token: str, transport: httpx.AsyncBaseTransport
) -> FetchedLoan:
    if not re.fullmatch(r"subject-[0-9]{2}", subject_ref):
        raise InvalidData("Invalid subject")
    async with (
        asyncio.timeout(TIMEOUT),
        httpx.AsyncClient(
            base_url=ORIGIN,
            transport=transport,
            timeout=TIMEOUT,
            trust_env=False,
            follow_redirects=False,
            headers={
                "Authorization": f"Bearer {token}",
                "Accept": "application/json",
                "Accept-Encoding": "identity",
            },
        ) as client,
        client.stream("GET", f"/loans/{subject_ref}") as response,
    ):
        media = response.headers.get("content-type", "").strip().lower()
        if (
            response.status_code != 200
            or not re.fullmatch(r"application/json(?:\s*;\s*charset=utf-8)?", media)
            or response.headers.get("content-encoding", "identity").lower()
            != "identity"
        ):
            raise InvalidData("Unsupported upstream response")
        body = bytearray()
        async for chunk in response.aiter_bytes():
            if len(body) + len(chunk) > MAX_BYTES:
                raise InvalidData("Oversized upstream response")
            body.extend(chunk)
        actual = response.extensions.get("verified_fixture_sha256")
        return FetchedLoan(
            mapping(decode(bytes(body), MAX_BYTES)),
            actual
            if isinstance(transport, PrivateTransport) and isinstance(actual, str)
            else None,
        )
