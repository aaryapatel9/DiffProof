import asyncio
import json
import re
from math import ceil
from time import time

import httpx

from .config import Settings
from .urls import parse_pr_url


class GitHubError(Exception):
    """Only expose stable error codes to callers."""

    def __init__(self, code, retry_at=None):
        super().__init__(code)
        self.retry_at = retry_at


def retry_time(headers):
    now = ceil(time())
    retry = headers.get("retry-after", "")
    reset = headers.get("x-ratelimit-reset", "")
    deadlines = []
    if re.fullmatch(r"[0-9]{1,5}", retry):
        deadlines.append(now + int(retry))
    if headers.get("x-ratelimit-remaining") == "0" and re.fullmatch(
        r"[0-9]{1,10}", reset
    ):
        deadlines.append(int(reset))
    deadline = max(deadlines, default=0)
    return deadline if now < deadline <= now + 86400 else now + 60


class GitHub:
    def __init__(self, url: str, settings: Settings, transport=None):
        ref = parse_pr_url(url)
        self.url = ref.url
        self.pull = f"pulls/{ref.number}"
        self.settings = settings
        self.retry_at = 0
        headers = {
            "Accept": "application/vnd.github+json",
            "X-GitHub-Api-Version": settings.github_api_version or "2026-03-10",
        }
        if settings.github_token:
            headers["Authorization"] = (
                f"Bearer {settings.github_token.get_secret_value()}"
            )
        self.client = httpx.AsyncClient(
            base_url=f"https://api.github.com/repos/{ref.owner}/{ref.repo}/",
            headers=headers,
            transport=transport,
            follow_redirects=False,
            timeout=httpx.Timeout(20, connect=5),
        )

    async def get(self, path: str, **params):
        if self.retry_at > time():
            raise GitHubError("GITHUB_RATE_LIMITED", self.retry_at)
        if not path.startswith(("pulls/", "commits/")) and not re.fullmatch(
            r"git/blobs/[a-f0-9]{40}", path
        ):
            raise ValueError("Unexpected GitHub resource")
        for attempt in range(3):
            delay = 0.25 * 2**attempt
            error = "GITHUB_UNAVAILABLE"
            try:
                async with self.client.stream("GET", path, params=params) as response:
                    status = response.status_code
                    if status == 200:
                        data = bytearray()
                        async for chunk in response.aiter_bytes(65536):
                            if (
                                len(data) + len(chunk)
                                > self.settings.max_response_bytes
                            ):
                                raise GitHubError("SOURCE_TOO_LARGE")
                            data.extend(chunk)
                        return json.loads(data)
                    retry = response.headers.get("retry-after")
                    if status == 429 or (
                        status == 403
                        and (
                            retry
                            or response.headers.get("x-ratelimit-remaining") == "0"
                        )
                    ):
                        self.retry_at = retry_time(response.headers)
                        raise GitHubError("GITHUB_RATE_LIMITED", self.retry_at)
                    elif status == 401:
                        raise GitHubError("GITHUB_UNAUTHORIZED")
                    elif status in (403, 404):
                        raise GitHubError("PR_NOT_FOUND_OR_PRIVATE")
                    elif status < 500:
                        raise GitHubError(error)
                    if retry:
                        if not retry.isdecimal() or len(retry) > 2 or int(retry) > 10:
                            raise GitHubError(error)
                        delay = max(delay, int(retry))
            except httpx.TransportError:
                pass
            except (ValueError, RecursionError):
                raise GitHubError(error) from None
            if attempt == 2:
                raise GitHubError(error)
            await asyncio.sleep(delay)

    async def metadata(self):
        data = await self.get(self.pull)
        if data["base"]["repo"]["private"] is not False:
            raise GitHubError("PR_NOT_FOUND_OR_PRIVATE")
        return data

    async def pages(self, path: str, limit: int, expected: int | None = None):
        """Keep partial results if a later page fails. Never follow Link URLs."""
        rows = []
        size = min(100, limit)
        for page in range(1, 31):
            try:
                data = await self.get(path, page=page, per_page=size)
            except GitHubError as exc:
                return rows, str(exc)
            if expected is None:
                expected = data["total_count"]
            if isinstance(data, dict):
                if expected != data["total_count"]:
                    return rows, "count_changed"
                data = data["check_runs"]
            rows.extend(data[: limit - len(rows)])
            if len(rows) >= expected or len(rows) >= limit or len(data) < size:
                break
        return rows, "complete" if len(rows) == expected else "partial"
