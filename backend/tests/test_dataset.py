import asyncio
from collections import Counter

from app.schemas import Verdict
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
