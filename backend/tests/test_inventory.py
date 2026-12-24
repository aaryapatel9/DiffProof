from app.rules import check_claim
from app.schemas import Claim, Verdict
from app.test_inventory import declarations, inventory


def test_parameterized():
    assert declarations('const m = f<typeof import("pkg")>();\nit("works",fn)') == [
        (2, 1)
    ]
    assert declarations(
        "// it('fake')\nit.each([{x:1}, {x:2}])('case',fn);\ntest('other',fn)"
    ) == [(2, 2), (3, 1)]
    assert declarations("it.each(rows)('case',fn)") is None
    assert declarations("it.each([...rows])('case',fn)") is None


def test_count_requires_complete_source():
    files = [
        {
            "filename": "foo.test.ts",
            "status": "added",
            "patch": "@@ -0,0 +1 @@\n+it('one',fn)",
        }
    ]
    assert inventory(files, {"files_complete": False}) == []
    rows = inventory(files, {"files_complete": True})
    c = Claim(
        statement="Added 1 regression test",
        source_quote="Added 1 regression test covering sessions",
        source_field="body",
        category="TESTING",
    )
    result = check_claim(
        c, {"evidence": [{"id": "E1", "kind": "TEST_INVENTORY", **rows[0]}]}
    )
    assert result.verdict == Verdict.SUPPORTED and result.evidence_ids == ["E1"]
