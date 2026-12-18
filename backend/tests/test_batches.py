import asyncio

from app.claim_extractor import LocatedClaim
from app.groq import ProviderError
from app.schemas import Verdict
from app.verifier import batches, verify_group


def pair(i):
    return LocatedClaim(
        id=f"C{i}",
        source_field="body",
        statement="Adds validation",
        source_quote="Adds validation",
        category="FUNCTIONALITY",
        source_offset=0,
    ), [{"id": f"E{i}", "kind": "DIFF_HUNK", "excerpt": "+validate()"}]


def test_batch_bounds():
    groups = list(batches([pair(i) for i in range(12)]))
    assert [len(g) for g in groups] == [4, 4, 4]


def test_batch_isolation_and_missing_id():
    class Fake:
        async def generate(self, *, schema, payload, system):
            assert len(payload["evidence"]) == 3
            return schema.model_validate_json(
                '{"results":[{"claim_id":"C2","verdict":"SUPPORTED","reason":"Added","limitations":[],"recommended_action":null,"evidence_ids":["E1"]},{"claim_id":"C1","verdict":"SUPPORTED","reason":"Added","limitations":[],"recommended_action":null,"evidence_ids":["E1"]}]}'
            )

    result = asyncio.run(verify_group([pair(1), pair(2), pair(3)], {}, Fake()))
    assert result["C1"].verdict == Verdict.SUPPORTED
    assert result["C2"].verdict == Verdict.INSUFFICIENT_EVIDENCE
    assert isinstance(result["C3"], ProviderError)
