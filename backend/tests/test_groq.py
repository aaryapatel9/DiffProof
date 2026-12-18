import asyncio
import json

import httpx
import pytest

from app.config import Settings
from app.groq import ENDPOINT, Groq, ProviderError
from app.schemas import Extraction


def run(handler):
    provider = Groq(
        Settings(_env_file=None, llm_provider="groq", llm_api_key="fake"),
        httpx.MockTransport(handler),
    )
    return asyncio.run(
        provider.generate(
            system="extract", payload={"title": "input"}, schema=Extraction
        )
    )


def reply(content):
    return httpx.Response(200, json={"choices": [{"message": {"content": content}}]})


def test_repair():
    calls = []

    def handler(req):
        assert str(req.url) == ENDPOINT
        assert req.headers["authorization"] == "Bearer fake"
        data = json.loads(req.content)
        assert data["response_format"]["json_schema"]["strict"]
        calls.append(data["messages"][0]["content"])
        return reply(
            "bad" if len(calls) == 1 else '{"claims":[],"limit_reached":false}'
        )

    assert run(handler).claims == []
    assert len(calls) == 2 and calls[0] != calls[1]


def test_invalid_twice():
    with pytest.raises(ProviderError, match="LLM_INVALID_OUTPUT"):
        run(lambda req: reply("{}"))


def test_repair_provider_schema_rejection():
    replies = iter(
        [
            httpx.Response(400, json={"error": {"code": "json_validate_failed"}}),
            reply('{"claims":[],"limit_reached":false}'),
        ]
    )
    assert not run(lambda req: next(replies)).claims


@pytest.mark.parametrize("status", [401, 503])
def test_safe_failure(status):
    with pytest.raises(ProviderError) as caught:
        run(
            lambda req: httpx.Response(
                status, text="private content", headers={"Retry-After": "90"}
            )
        )
    assert "private content" not in str(caught.value)


def test_no_key():
    with pytest.raises(ProviderError):
        Groq(Settings(_env_file=None, llm_api_key=None))


def test_long_retry_after(monkeypatch):
    waits = []

    async def sleep(delay):
        waits.append(delay)

    monkeypatch.setattr(asyncio, "sleep", sleep)
    replies = iter(
        [
            httpx.Response(429, headers={"retry-after": "22.5"}),
            reply('{"claims":[],"limit_reached":false}'),
        ]
    )
    run(lambda req: next(replies))
    assert len(waits) == 1 and 22.5 <= waits[0] <= 23


def test_daily_limit_does_not_loop():
    calls = []

    def handler(req):
        calls.append(req)
        return httpx.Response(429, headers={"retry-after": "86400"})

    with pytest.raises(ProviderError, match="LLM_RATE_LIMITED"):
        run(handler)
    assert len(calls) == 1
