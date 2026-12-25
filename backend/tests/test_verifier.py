import asyncio

import pytest

from app.retrieval import retrieve
from app.schemas import Claim, Verdict, Verification
from app.verifier import verify


def claim(text="Adds tokenExpiry", category="FUNCTIONALITY"):
    return Claim(
        source_field="body", source_quote=text, statement=text, category=category
    )


def test_rank_limit_and_redact():
    rows = [
        {
            "id": f"E{i:03}",
            "kind": "DIFF_HUNK",
            "path": "token.py",
            "excerpt": "+token_expiry gsk_abcdefghijk" + " " * 2200,
            "lines": ["hidden"],
        }
        for i in reversed(range(8))
    ]
    selected = retrieve(claim(), {"evidence": rows + [rows[0]]})
    assert len(selected) == 6 and selected[0]["id"] == "E000"
    assert "gsk_" not in str(selected) and "hidden" not in str(selected)
    assert len(selected[0]["excerpt"]) == 2000


class Fake:
    async def generate(self, **kwargs):
        return Verification(
            verdict=Verdict.SUPPORTED,
            reason="test",
            evidence_ids=["E001"],
            limitations=[],
            recommended_action=None,
        )


def test_code_claim_cannot_select_file_statistics():
    rows = [
        {"kind": "FILE_STATS", "path": "token.py", "id": "E001"},
        {
            "kind": "DIFF_HUNK",
            "id": "E002",
            "path": "session.py",
            "excerpt": "+tokenExpiry",
        },
    ]
    assert [r["id"] for r in retrieve(claim(), {"evidence": rows})] == ["E002"]


@pytest.mark.parametrize(
    "item,statement",
    [
        ({"id": "E002", "kind": "DIFF_HUNK"}, claim()),
        ({"id": "E001", "kind": "FILE_STATS"}, claim()),
        ({"id": "E001", "kind": "DIFF_HUNK", "complete": False}, claim()),
        ({"id": "E001", "kind": "DIFF_HUNK"}, claim("All cases fixed")),
        ({"id": "E001", "kind": "DIFF_HUNK"}, claim("40% faster", "PERFORMANCE")),
        ({"id": "E001", "kind": "DIFF_HUNK"}, claim("Tests passed", "TESTING")),
    ],
)
def test_downgrade(item, statement):
    result = asyncio.run(verify(statement, [item], {"files_complete": False}, Fake()))
    assert result.verdict == Verdict.INSUFFICIENT_EVIDENCE and not result.evidence_ids


def test_grounded():
    result = asyncio.run(
        verify(claim(), [{"id": "E001", "kind": "DIFF_HUNK"}], {}, Fake())
    )
    assert result.verdict == Verdict.SUPPORTED


@pytest.mark.parametrize(
    "statement,assertion,expected",
    [
        (
            "Tests that load() returns `False`",
            "not load()",
            Verdict.INSUFFICIENT_EVIDENCE,
        ),
        (
            "Tests that load() returns False",
            "load() == False",
            Verdict.INSUFFICIENT_EVIDENCE,
        ),
        ("Tests that load() returns True", "load()", Verdict.INSUFFICIENT_EVIDENCE),
        ("Tests that load() returns False", "load() is False", Verdict.SUPPORTED),
        ("Tests that load() returns a falsy value", "not load()", Verdict.SUPPORTED),
    ],
)
def test_exact_boolean_requires_more_than_truthiness(statement, assertion, expected):
    item = {
        "kind": "DIFF_HUNK",
        "id": "E001",
        "path": "test_config.py",
        "excerpt": "+    assert " + assertion,
    }
    result = asyncio.run(verify(claim(statement, "TESTING"), [item], {}, Fake()))
    assert result.verdict == expected


def test_filter_claim_retrieves_changed_bounds_before_comment():
    rows = [
        {
            "kind": "DIFF_HUNK",
            "id": "E001",
            "excerpt": "+// inclusive timestamp filtering before processing",
        },
        {
            "kind": "DIFF_HUNK",
            "id": "E002",
            "excerpt": "+if (timestamp < start || timestamp > end) continue;",
        },
    ]
    assert (
        retrieve(
            claim("Inclusive timestamp filtering before processing"), {"evidence": rows}
        )[0]["id"]
        == "E002"
    )


def test_test_code_alone_does_not_prove_implementation():
    row = {"kind": "DIFF_HUNK", "path": "test/example.test.ts", "id": "E001"}
    result = asyncio.run(verify(claim(), [row], {}, Fake()))
    assert result.verdict == Verdict.INSUFFICIENT_EVIDENCE


@pytest.mark.parametrize(
    "statement", ["Added 18 regression tests", "Preserved forks, branches, and tags"]
)
def test_unproven_totals_and_compounds(statement):
    result = asyncio.run(
        verify(claim(statement), [{"id": "E001", "kind": "DIFF_HUNK"}], {}, Fake())
    )
    assert result.verdict == Verdict.INSUFFICIENT_EVIDENCE


def test_preservation_ranks_subject_and_related_test():
    rows = [
        {
            "kind": "DIFF_HUNK",
            "id": "E001",
            "path": "dates.ts",
            "excerpt": "+filtering dates",
        },
        {
            "kind": "DIFF_HUNK",
            "id": "E002",
            "path": "scope.ts",
            "excerpt": "+scope({org})",
        },
        {
            "kind": "DIFF_HUNK",
            "id": "E003",
            "path": "scope.test.ts",
            "excerpt": "+test('organization access')",
        },
    ]
    assert [
        r["id"]
        for r in retrieve(claim("Preserved organization filtering"), {"evidence": rows})
    ] == ["E002", "E003"]


def test_distinguish_output_field_from_preserved_operation():
    row = {
        "id": "E001",
        "kind": "SOURCE_CONTEXT",
        "excerpt": "+if (date < start) continue;\n repo: item.repository",
    }
    c = claim("Preserved repository filtering")
    assert (
        asyncio.run(verify(c, [row], {}, Fake())).verdict
        == Verdict.INSUFFICIENT_EVIDENCE
    )
    row["excerpt"] = " if (item.repo !== repo) continue;\n+log(item)"
    assert asyncio.run(verify(c, [row], {}, Fake())).verdict == Verdict.SUPPORTED
