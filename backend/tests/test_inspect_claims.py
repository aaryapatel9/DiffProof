import asyncio
import json

import httpx

from app.config import Settings
from app.groq import Groq
from app.inspect_claims import inspect, run, sample


def test_example():
    result = json.loads(json.dumps(asyncio.run(run(None))))
    assert result["synthetic"] and not result["extraction_warnings"]
    first, second, third = result["claims"]
    assert first["verification"]["verdict"] == "SUPPORTED"
    assert second["verification"]["verdict"] == "CONTRADICTED"
    assert third["verification"] is None
    assert third["method"] == "pending_semantic_review"
    assert [e["id"] for e in result["evidence"]] == ["E001", "E002"]


def test_extraction_transport_to_rule():
    def handler(request):
        payload = json.loads(json.loads(request.content)["messages"][1]["content"])
        assert set(payload) == {"title", "body", "max_claims"}
        claim = {
            "statement": "Changed 2 files.",
            "category": "METRICS",
            "source_quote": "Changed 2 files.",
            "source_field": "body",
        }
        content = json.dumps({"claims": [claim], "limit_reached": False})
        return httpx.Response(
            200, json={"choices": [{"message": {"content": content}}]}
        )

    cfg = Settings(_env_file=None, llm_api_key="fake", llm_provider="groq")
    provider = Groq(cfg, httpx.MockTransport(handler))
    result = asyncio.run(inspect(sample(), provider, 12))
    assert result["claims"][0]["verification"]["evidence_ids"] == ["E001"]
    assert provider.calls == 1
