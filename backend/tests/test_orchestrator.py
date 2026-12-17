import asyncio

from app.config import Settings
from app.groq import ProviderError
from app.inspect_claims import sample
from app.orchestrator import analyze, build_report
from app.schemas import Claim, Extraction


def test_offline():
    stages = []
    result = asyncio.run(
        analyze(
            "id",
            None,
            Settings(_env_file=None, llm_api_key=None, max_claims=12),
            lambda stage, *args: stages.append(stage),
        )
    )
    assert result["synthetic"] and result["telemetry"]["llm_calls"] == 0
    assert result["summary"]["insufficient_evidence"] == 1
    assert stages[0] == "fetching" and stages[-1] == "finalizing"
    assert result["status"] == "completed"


class Broken:
    async def generate(self, *, system, payload, schema):
        if schema is Extraction:
            return Extraction(
                claims=[
                    Claim(
                        source_field="body",
                        source_quote=text,
                        statement=text,
                        category="OTHER",
                    )
                    for text in ("Changed 2 files.", "Reduced latency by 40%.")
                ],
                limit_reached=False,
            )
        raise ProviderError("LLM_UNAVAILABLE")


def test_partial_error():
    result = asyncio.run(build_report("id", sample(), Broken(), 12, lambda *args: None))
    assert result["status"] == "partial"
    assert (
        result["summary"]["supported"] == result["summary"]["verification_errors"] == 1
    )
    assert result["claims"][1]["verdict"] is None
    assert [r["id"] for r in result["evidence"]] == ["E001"]
