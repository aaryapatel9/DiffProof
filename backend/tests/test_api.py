import httpx
import pytest

from app.config import Settings
from app.main import create_app


@pytest.fixture
def anyio_backend():
    return "asyncio"


@pytest.fixture
async def client():
    settings = Settings(_env_file=None, frontend_origin="http://localhost:5173")
    transport = httpx.ASGITransport(app=create_app(settings))
    async with httpx.AsyncClient(transport=transport, base_url="http://test") as api:
        yield api


@pytest.mark.anyio
async def test_health_and_origin(client):
    origin = "http://localhost:5173"
    response = await client.get("/api/v1/health", headers={"Origin": origin})
    assert response.status_code == 200
    assert response.json() == {"status": "ok"}
    assert response.headers["access-control-allow-origin"] == origin
    other = await client.get(
        "/api/v1/health", headers={"Origin": "https://example.org"}
    )
    assert "access-control-allow-origin" not in other.headers


@pytest.mark.anyio
async def test_sample(client):
    response = await client.get("/api/v1/sample")
    assert response.status_code == 200
    sample = response.json()
    assert sample["synthetic"] is True
    assert sample["pr"]["changed_files"] == 2
    assert sample["pr"]["head_sha"] == "a" * 40
