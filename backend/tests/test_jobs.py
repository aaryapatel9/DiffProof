import asyncio

import httpx
import pytest

from app.config import Settings
from app.github_client import GitHubError
from app.jobs import Jobs
from app.main import create_app
from app.routes import markdown


@pytest.fixture
def anyio_backend():
    return "asyncio"


@pytest.mark.anyio
async def test_quota_skips_live_requests_until_reset(monkeypatch):
    calls = []
    now = 100

    async def analyze(key, url, *args):
        calls.append(url)
        if url:
            raise GitHubError("GITHUB_RATE_LIMITED", 150)
        return {"status": "completed"}

    monkeypatch.setattr("app.jobs.analyze", analyze)
    monkeypatch.setattr("app.jobs.time", lambda: now)
    jobs = Jobs(Settings(_env_file=None, github_token=None))

    async def run(url):
        key = jobs.submit(url)
        await asyncio.gather(*jobs.tasks)
        return jobs.records[key]

    for _ in range(2):
        error = (await run("live"))["error"]
        assert error["retry_at"] == 150 and not error["authenticated"]
    assert (await run(None))["status"] == "completed"
    assert calls == ["live", None]
    now = 151
    await run("live")
    assert calls == ["live", None, "live"]


@pytest.mark.anyio
async def test_api():
    app = create_app(Settings(_env_file=None, llm_api_key=None))
    async with httpx.AsyncClient(
        transport=httpx.ASGITransport(app=app), base_url="http://test/api/v1/analyses"
    ) as client:
        assert (
            await client.post("http://test/api/v1/analyses", json={"pr_url": "bad"})
        ).status_code == 422
        assert (
            await client.post(
                "http://test/api/v1/analyses",
                json={"pr_url": "https://github.com/a/b/pull/1"},
            )
        ).status_code == 503
        assert (await client.get("missing")).status_code == 404
        start = await client.post("sample")
        assert start.status_code == 202
        key = start.json()["id"]
        assert (await client.get(key + "/report.json")).status_code == 409
        await asyncio.sleep(0)
        job = (await client.get(key)).json()
        assert job["status"] == "completed" and job["processed"] == 5
        assert job["report"]["summary"]["supported"] == 2
        assert job["report"]["summary"]["not_verifiable"] == 1
        assert job["report"]["evidence"][-1]["kind"] == "DIFF_HUNK"
        assert (await client.get(key + "/report.json")).json() == job["report"]
        md = (await client.get(key + "/report.md")).text
        for claim in job["report"]["claims"]:
            assert claim["id"] in md and claim["verdict"] in md
        job["report"]["claims"][0]["reason"] = "example\r\n<script>\n# Heading"
        assert "\n    <script>\n    # Heading" in markdown(job["report"])


@pytest.mark.anyio
async def test_slot_release_and_expiry(monkeypatch):
    gate = asyncio.Event()

    async def fail(*args):
        await gate.wait()
        raise TimeoutError

    monkeypatch.setattr("app.jobs.analyze", fail)
    jobs = Jobs(Settings(_env_file=None, max_concurrent_analyses=1))
    keys = [jobs.submit(None) for _ in range(50)]
    assert jobs.submit(None) is None
    await asyncio.sleep(0)
    assert jobs.records[keys[-1]]["status"] == "queued"
    gate.set()
    await asyncio.gather(*jobs.tasks)
    assert jobs.records[keys[-1]]["error"]["code"] == "DEADLINE_EXCEEDED"
    jobs.expires[keys[0]] = 0
    jobs.prune()
    assert keys[0] not in jobs.records


@pytest.mark.anyio
async def test_retry_endpoint_reuses_job_and_rejects_empty_retry(monkeypatch):
    from types import SimpleNamespace

    calls = []
    url = "https://github.com/a/b/pull/7"
    state = SimpleNamespace(snapshot={"pr": {"pr_url": url}})

    async def analyze(key, source, settings, progress, retry, save):
        calls.append((source, retry))
        if not retry:
            save(state)
        return {"status": "completed" if retry else "partial", "id": key}

    monkeypatch.setattr("app.jobs.analyze", analyze)
    app = create_app(Settings(_env_file=None, llm_api_key="fake", llm_provider="groq"))
    async with httpx.AsyncClient(
        transport=httpx.ASGITransport(app=app), base_url="http://test"
    ) as client:
        root = "/api/v1/analyses"
        start = await client.post(root, json={"pr_url": url})
        key = start.json()["id"]
        await asyncio.sleep(0)
        retried = await client.post(f"{root}/{key}/retry")
        assert retried.status_code == 202 and retried.json()["id"] != key
        await asyncio.sleep(0)
        assert calls == [(url, None), (url, state)]
        assert (
            await client.post(root + "/" + retried.json()["id"] + "/retry")
        ).status_code == 409
        assert (await client.post(root + "/missing/retry")).status_code == 404
