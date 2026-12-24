import asyncio
import json
from pathlib import Path

import httpx
import pytest

from app.config import Settings
from app.groq import ProviderError
from app.schemas import Extraction
from evals.dataset import VERSION, load, replay
from evals.run import LimitedGroq, compare, offline
from evals.scoring import score


def test_saved_live_scores_reproduce_without_api_calls():
    path = Path(__file__).parents[1] / "evals" / "heldout-smoke.json"
    saved = json.loads(path.read_text(encoding="utf8"))
    assert saved["dataset"] == VERSION
    assert saved["usage"]["requests"] <= saved["request_cap"]
    cases = {c["id"]: c for c in load("inputs")}
    labels = load("labels")
    rows = saved["records"]
    for row in rows:
        case = cases[row["id"]]
        assert case["split"] == saved["split"]
        snapshot = asyncio.run(replay(case))
        assert snapshot["snapshot_id"] == row["snapshot_id"]
    for mode in ("pipeline", "baseline"):
        records = [{**r, "labels": labels[r["id"]], "claims": r[mode]} for r in rows]
        assert score(records) == saved["scores"][mode]


def test_offline_no_model_scores():
    assert asyncio.run(offline())["model_metrics"] is None


def provider(handler, cap):
    return LimitedGroq(
        Settings(_env_file=None, llm_api_key="fake", llm_provider="groq"),
        cap,
        httpx.MockTransport(handler),
    )


def completion(data):
    return httpx.Response(
        200, json={"choices": [{"message": {"content": json.dumps(data)}}]}
    )


def test_attempt_budget_includes_repairs():
    requests = []

    def handler(request):
        requests.append(request)
        return completion({})

    model = provider(handler, 1)
    with pytest.raises(ProviderError, match="REQUEST_BUDGET_EXHAUSTED"):
        asyncio.run(model.generate(system="test", payload={}, schema=Extraction))
    assert len(requests) == model.calls == 1


def test_blind_shared_extraction():
    data = []

    def handler(request):
        payload = json.loads(json.loads(request.content)["messages"][1]["content"])
        assert "gold_" not in str(payload) and "rationale" not in str(payload)
        data.append(payload)
        if "body" in payload:
            return completion(
                {
                    "claims": [
                        {
                            "statement": "All CI checks passed",
                            "source_quote": "All CI checks passed",
                            "source_field": "body",
                            "category": "CI",
                        }
                    ],
                    "limit_reached": False,
                }
            )
        assert set(payload["claims"][0]) == {"claim_id", "statement"}
        return completion(
            {
                "answers": [
                    {
                        "claim_id": "C001",
                        "verdict": "SUPPORTED",
                        "evidence_ids": ["E999"],
                    }
                ]
            }
        )

    case = next(c for c in load("inputs") if c["split"] == "heldout")
    result = asyncio.run(compare(case, provider(handler, 6), 6, 30))
    assert len(data) == 2
    assert result["pipeline"][0]["verdict"] == "CONTRADICTED"
    assert result["baseline"][0]["evidence_ids"] == ["E999"]
