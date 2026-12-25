import asyncio
from collections import Counter

from app.rules import check_claim
from app.schemas import Claim, Verdict
from evals.dataset import load, replay, validate


def test_fixture_integrity():
    cases = load("inputs")
    labels = load("labels")
    assert len({c["id"] for c in cases}) == len(cases)
    assert set(labels) == {c["id"] for c in cases if c["split"] != "extraction"}
    counts = Counter()
    for case in cases:
        snapshot = asyncio.run(replay(case))
        assert asyncio.run(replay(case)) == snapshot
        if case["split"] == "extraction":
            assert case["id"] in load("extraction")
            continue
        gold = labels[case["id"]]
        validate(snapshot, gold)
        counts.update(row["gold_verdict"] for row in gold)
        assert "gold_" not in str(snapshot)
    assert len(labels) >= 8 and sum(counts.values()) >= 24
    assert all(counts[v.value] >= 5 for v in Verdict)


def test_v1_reference_claims_agree_with_applicable_rules():
    """Check rule outputs in isolation, without treating labels as extraction results."""
    labels = load("labels")
    checked = 0
    for case in load("inputs"):
        if case["id"] not in labels:
            continue
        snapshot = asyncio.run(replay(case))
        for row in labels[case["id"]]:
            claim = Claim(
                source_field="body",
                source_quote=row["source_quote"],
                statement=row["gold_statement"],
                category=row["category"],
            )
            decision = check_claim(claim, snapshot)
            if decision is None:
                continue
            checked += 1
            assert decision.verdict.value == row["gold_verdict"], claim.statement
            assert decision.evidence_ids in row["gold_evidence_ids"], claim.statement
    assert checked >= 11
