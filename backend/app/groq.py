"""Groq structured completions. Never propagate response text in errors."""

import asyncio
import json
import math
import re
from time import monotonic

import httpx
from pydantic import ValidationError

from .config import Settings
from .provider import T

ENDPOINT = "https://api.groq.com/openai/v1/chat/completions"


class ProviderError(Exception):
    pass


def seconds(value: str) -> float:
    match = re.fullmatch(r"(?:(\d+)m)?(\d+(?:\.\d+)?)(ms|s)?", value.strip())
    if not match:
        return 0
    return 60 * float(match[1] or 0) + float(match[2]) / (
        1000 if match[3] == "ms" else 1
    )


class Groq:
    supports_batches = True

    def __init__(self, settings: Settings, transport=None):
        if settings.llm_provider.lower() != "groq" or not settings.llm_api_key:
            raise ProviderError(
                "Configure LLM_PROVIDER=groq and LLM_API_KEY in backend/.env"
            )
        self.key = settings.llm_api_key
        self.model = settings.llm_model or "openai/gpt-oss-20b"
        self.transport = transport
        self.calls = 0
        self.input_tokens = self.output_tokens = None
        self.deadline = monotonic() + settings.analysis_timeout_seconds
        self.next_call = self.reset = 0.0
        self.remaining = None
        self.rate_limits = 0
        self.waited = 0.0
        self.on_wait = None

    async def pace(self, budget: int):
        now = monotonic()
        until = self.next_call
        if self.remaining is not None and self.remaining < budget:
            until = max(until, self.reset)
        delay = until - now
        if delay <= 0:
            return
        if until + 5 >= self.deadline:
            raise ProviderError("LLM_RATE_LIMITED")
        if self.on_wait:
            self.on_wait(math.ceil(delay))
        await asyncio.sleep(delay)
        self.waited += delay
        if self.on_wait:
            self.on_wait(0)

    async def generate(
        self, *, system: str, payload: dict[str, object], schema: type[T]
    ) -> T:
        messages = [
            {"role": "system", "content": system},
            {
                "role": "user",
                "content": json.dumps(
                    payload, separators=(",", ":"), ensure_ascii=False
                ),
            },
        ]
        body = {
            "model": self.model,
            "messages": messages,
            "temperature": 0,
            "max_completion_tokens": 3072 if schema.__name__ == "Extraction" else 1536,
            "response_format": {
                "type": "json_schema",
                "json_schema": {
                    "name": schema.__name__,
                    "strict": True,
                    "schema": schema.model_json_schema(),
                },
            },
        }
        if self.model.startswith("openai/gpt-oss-"):
            body["reasoning_effort"] = "low"
        budget = len(json.dumps(body)) // 3 + body["max_completion_tokens"]
        headers = {"Authorization": f"Bearer {self.key.get_secret_value()}"}
        repaired = False
        async with httpx.AsyncClient(
            transport=self.transport, timeout=httpx.Timeout(45, connect=5)
        ) as client:
            for attempt in range(3):
                await self.pace(budget)
                self.calls += 1
                delay = 0.5 * 2**attempt
                try:
                    response = await client.post(ENDPOINT, json=body, headers=headers)
                except httpx.TransportError:
                    error = "LLM_UNAVAILABLE"
                else:
                    status = response.status_code
                    remaining = response.headers.get("x-ratelimit-remaining-tokens", "")
                    self.remaining = int(remaining) if remaining.isdecimal() else None
                    self.reset = monotonic() + seconds(
                        response.headers.get("x-ratelimit-reset-tokens", "")
                    )
                    if status == 429:
                        self.rate_limits += 1
                        self.next_call = (
                            monotonic()
                            + max(
                                2**attempt,
                                seconds(response.headers.get("retry-after", "")),
                            )
                            + 0.25
                        )
                        if attempt == 2:
                            raise ProviderError("LLM_RATE_LIMITED")
                        continue
                    if status == 400:
                        try:
                            code = response.json()["error"]["code"]
                        except (KeyError, ValueError, TypeError):
                            code = None
                        if code != "json_validate_failed":
                            raise ProviderError("LLM_HTTP_400")
                    if status in (200, 400):
                        try:
                            data = response.json()
                            usage = data.get("usage") or {}
                            if isinstance(usage, dict):
                                for key, attr in [
                                    ("prompt_tokens", "input_tokens"),
                                    ("completion_tokens", "output_tokens"),
                                ]:
                                    if isinstance(usage.get(key), int):
                                        setattr(
                                            self,
                                            attr,
                                            (getattr(self, attr) or 0) + usage[key],
                                        )
                            content = data["choices"][0]["message"]["content"]
                            return schema.model_validate_json(content)
                        except (
                            KeyError,
                            AttributeError,
                            IndexError,
                            TypeError,
                            ValidationError,
                            ValueError,
                        ):
                            if repaired or attempt == 2:
                                raise ProviderError("LLM_INVALID_OUTPUT") from None
                            repaired = True
                            messages[0]["content"] += (
                                " Regenerate using only valid JSON matching the schema."
                            )
                            continue
                    if status < 500:
                        raise ProviderError(f"LLM_HTTP_{status}")
                    error = "LLM_UNAVAILABLE"
                    retry = response.headers.get("retry-after")
                    if retry:
                        if not retry.isdecimal() or len(retry) > 2 or int(retry) > 10:
                            raise ProviderError(error)
                        delay = max(delay, int(retry))
                if attempt == 2:
                    raise ProviderError(error)
                await asyncio.sleep(delay)
        raise ProviderError("LLM_UNAVAILABLE")
