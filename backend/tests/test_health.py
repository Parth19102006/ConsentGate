import asyncio

from httpx import ASGITransport, AsyncClient

from app.main import app


def test_health() -> None:
    asyncio.run(check_health())


async def check_health() -> None:
    async with AsyncClient(
        transport=ASGITransport(app=app), base_url="http://test"
    ) as client:
        response = await client.get("/api/health")
        assert response.status_code == 200
        assert response.json() == {"status": "ok"}
        assert (await client.get("/gateway/loans/example")).status_code == 404
