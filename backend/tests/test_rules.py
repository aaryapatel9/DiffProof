import pytest

from app.rules import check_claim
from app.schemas import Claim, Verdict


def check(text, *rows, state="complete", statement=None):
    claim = Claim(
        source_field="body",
        source_quote=text,
        statement=statement or text,
        category="OTHER",
    )
    snapshot = {
        "pr": {"head_sha": "head"},
        "coverage": {"checks_retrieval": state},
        "evidence": list(rows),
    }
    return check_claim(claim, snapshot)


META = {
    "kind": "PR_METADATA",
    "id": "E001",
    "head_sha": "head",
    "changed_files": 2,
    "additions": 8,
    "deletions": 15,
}
RUN = {
    "kind": "CHECK_RUN",
    "id": "E002",
    "head_sha": "head",
    "name": "lint",
    "status": "completed",
    "conclusion": "success",
}
FILE = {
    "kind": "FILE_STATS",
    "id": "E003",
    "status": "renamed",
    "path": "new.py",
    "previous_path": "old.py",
}


@pytest.mark.parametrize(
    "text,expected",
    [
        ("Changed 2 files", True),
        ("3 files changed", False),
        ("15 additions", False),
        ("15 deletions", True),
        ("Renamed old.py to new.py", True),
        ("Deleted new.py", False),
        ("lint passed", True),
        ("All observed check runs passed", True),
    ],
)
def test_decisions(text, expected):
    result = check(text, META, RUN, FILE)
    assert result.verdict == (Verdict.SUPPORTED if expected else Verdict.CONTRADICTED)
    assert len(result.evidence_ids) == 1


@pytest.mark.parametrize(
    "text",
    [
        "All CI checks passed",
        "Added other.py",
        "No breaking changes",
        "40% faster",
        "Changed 2 files yesterday",
        "8 commits",
        "Tests passed",
    ],
)
def test_abstain(text):
    assert check(text, META, RUN, FILE) is None


def test_no_evidence_or_ambiguous():
    assert check("Tests passed", dict(RUN, name="Tests")) is None
    assert check("Added tests", dict(FILE, path="tests", status="added")) is None
    assert check("All observed check runs passed") is None
    assert check("lint passed", RUN, RUN) is None
    assert check("lint passed", dict(RUN, head_sha="old")) is None
    assert check("lint passed", dict(RUN, status="pending")) is None
    assert check("lint passed", RUN, state="partial") is None
    assert check("Not changed 2 files", META, statement="changed 2 files") is None


def test_failed_run():
    result = check(
        "All CI checks passed", dict(RUN, conclusion="failure"), state="partial"
    )
    assert result.verdict == Verdict.CONTRADICTED and result.evidence_ids == ["E002"]
