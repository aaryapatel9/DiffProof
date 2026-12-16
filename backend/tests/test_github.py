import httpx
import pytest

from app.config import Settings
from app.github_client import GitHub, GitHubError

pytestmark = pytest.mark.anyio
URL = "https://github.com/demo/demo/pull/1"


@pytest.fixture
def anyio_backend():
    return "asyncio"


def github(handler, **kw):
    return GitHub(
        URL,
        Settings(_env_file=None, github_token="test", **kw),
        httpx.MockTransport(handler),
    )


async def test_paging():
    def handler(req):
        assert req.url.host == "api.github.com"
        assert req.headers["authorization"] == "Bearer test"
        page = int(req.url.params["page"])
        return httpx.Response(200, json=list(range((page - 1) * 100, page * 100)))

    api = github(handler)
    async with api.client:
        rows, state = await api.pages("pulls/1/files", 101, 200)
    assert rows == list(range(101)) and state == "partial"


@pytest.mark.parametrize(
    "code,headers,error",
    [
        (403, {}, "PR_NOT_FOUND_OR_PRIVATE"),
        (403, {"x-ratelimit-remaining": "0"}, "GITHUB_RATE_LIMITED"),
        (302, {"Location": "https://example.com"}, "GITHUB_UNAVAILABLE"),
        (200, {}, "SOURCE_TOO_LARGE"),
        (429, {"Retry-After": "60"}, "GITHUB_RATE_LIMITED"),
    ],
)
async def test_errors(code, headers, error):
    api = github(
        lambda req: httpx.Response(code, headers=headers, json={"foo": "bar"}),
        max_response_bytes=3,
    )
    async with api.client:
        with pytest.raises(GitHubError, match=error):
            await api.metadata()


async def test_retries(monkeypatch):
    delays = []

    async def sleep(seconds):
        delays.append(seconds)

    monkeypatch.setattr("app.github_client.asyncio.sleep", sleep)

    def timeout(req):
        raise httpx.ReadTimeout("timeout")

    api = github(timeout)
    async with api.client:
        with pytest.raises(GitHubError, match="GITHUB_UNAVAILABLE"):
            await api.metadata()
    assert delays == [0.25, 0.5]


async def test_reject_private():
    api = github(
        lambda req: httpx.Response(200, json={"base": {"repo": {"private": True}}})
    )
    async with api.client:
        with pytest.raises(GitHubError, match="PR_NOT_FOUND_OR_PRIVATE"):
            await api.metadata()
