import asyncio
from time import monotonic

import pytest

from app.claim_extractor import LocatedClaim
from app.groq import ProviderError
from app.reconsider import Rankings, reconsider
from app.schemas import Verdict
from app.verifier import insufficient


@pytest.mark.parametrize("choice", ["E002", "invented", "error"])
def test_reconsider_uses_new_records_only(choice):
    class Fake:
        deadline = monotonic() + 60

        async def generate(self, *, system, payload, schema):
            if schema is Rankings:
                assert set(payload["excerpts"]) == {"E002"}
                if choice == "error":
                    raise ProviderError("LLM_RATE_LIMITED")
                return Rankings.model_validate(
                    {"rankings": [{"claim_id": "C001", "ranked_ids": [choice]}]}
                )
            assert payload["evidence"][0]["id"] == "E002"
            return schema(
                verdict=Verdict.SUPPORTED,
                reason="Added",
                limitations=[],
                recommended_action=None,
                evidence_ids=["E002"],
            )

    claim = LocatedClaim(
        id="C001",
        statement="Adds expiry",
        source_field="title",
        source_quote="Adds expiry",
        category="FUNCTIONALITY",
        source_offset=0,
    )
    rows = [
        {"kind": "DIFF_HUNK", "id": i, "excerpt": "+expiry"} for i in ("E001", "E002")
    ]
    original = insufficient("Not enough detail")
    results = {claim.id: original}
    asyncio.run(
        reconsider(
            {"evidence": rows, "coverage": {}},
            [(claim, rows)],
            {claim.id: {"E001"}},
            results,
            Fake(),
            lambda *args: None,
        )
    )
    if choice == "E002":
        assert results[claim.id].evidence_ids == ["E002"]
    else:
        assert results[claim.id] is original
