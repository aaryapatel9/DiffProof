import json
import sys

import pytest

from app import inspect_pr


@pytest.mark.parametrize("full", [False, True])
def test_output(monkeypatch, capsys, full):
    async def fake_fetch(url, settings):
        return {
            "pr": {"body": "sample"},
            "evidence": [{"kind": "DIFF_HUNK", "excerpt": "+test"}],
        }

    monkeypatch.setattr(inspect_pr, "fetch_snapshot", fake_fetch)
    monkeypatch.setattr(
        sys,
        "argv",
        ["inspect_pr", "https://github.com/demo/demo/pull/1"]
        + (["--full"] if full else []),
    )
    inspect_pr.main()
    result = json.loads(capsys.readouterr().out)
    if full:
        assert result["evidence"][0]["excerpt"] == "+test"
    else:
        assert result["evidence_counts"] == {"DIFF_HUNK": 1}
        assert "body" not in result["pr"] and "evidence" not in result
