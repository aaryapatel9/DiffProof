import json

import pytest
from pydantic import ValidationError

from app.schemas import AnalysisRequest, Verification


def test_request():
    url = "https://github.com/a/b/pull/1"
    assert AnalysisRequest(pr_url=url + "#files").pr_url == url
    with pytest.raises(ValidationError):
        AnalysisRequest(pr_url="https://example.org/a/b/pull/1")


@pytest.mark.parametrize("verdict", ["SUPPORTED", "CONTRADICTED"])
def test_direct_verdict_requires_selected_evidence(verdict):
    data = {
        "verdict": verdict,
        "reason": "Example",
        "evidence_ids": [],
        "limitations": [],
        "recommended_action": None,
    }
    with pytest.raises(ValidationError):
        Verification.model_validate_json(json.dumps(data))
    data["evidence_ids"] = ["E001"]
    result = Verification.model_validate_json(json.dumps(data))
    result.validate_selection({"E001"})
    with pytest.raises(ValueError):
        result.validate_selection({"E002"})
