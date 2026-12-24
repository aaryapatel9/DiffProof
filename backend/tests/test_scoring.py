from evals.scoring import percentile, score


def example():
    return {
        "id": "case",
        "pr": {"body": "x y z"},
        "ids": ["E001", "E002"],
        "labels": [
            {
                "gold_statement": "x",
                "gold_verdict": "SUPPORTED",
                "gold_evidence_ids": [["E001"], ["E002"]],
            },
            {
                "gold_statement": "y",
                "gold_verdict": "INSUFFICIENT_EVIDENCE",
                "gold_evidence_ids": [],
            },
            {
                "gold_statement": "z",
                "gold_verdict": "CONTRADICTED",
                "gold_evidence_ids": [],
            },
        ],
        "claims": [
            {
                "statement": "x.",
                "verdict": "SUPPORTED",
                "source_quote": "x",
                "source_field": "body",
                "evidence_ids": ["E002", "E999"],
            },
            {
                "statement": "y",
                "verdict": "CONTRADICTED",
                "source_quote": "wrong",
                "source_field": "body",
                "evidence_ids": [],
            },
        ],
    }


def test_duplicate_missing_and_bad_citation():
    record = example()
    record["claims"].append(record["claims"][1])
    result = score([record])
    assert result["extraction"]["precision"]["numerator"] == 2
    assert result["extraction"]["quote_validity"]["value"] == 0.3333
    assert result["matched_only"]["accuracy"]["value"] == 0.5
    assert result["end_to_end"]["accuracy"]["value"] == 0.3333
    assert result["end_to_end"]["confusion"]["CONTRADICTED"]["MISSED"] == 1
    assert result["end_to_end"]["unsupported_confidence"]["value"] == 1
    assert (
        result["citation_validity"]["value"]
        == result["citation_precision"]["value"]
        == 0.5
    )
    assert result["evidence_recall"]["value"] == 1


def test_no_predictions_and_failure():
    case = example()
    case["claims"] = []
    result = score([case])
    assert result["matched_only"]["accuracy"]["value"] is None
    assert result["citation_validity"]["value"] is None
    assert result["end_to_end"]["accuracy"]["value"] == 0
    case = example()
    case["claims"][0]["verdict"] = None
    assert score([case])["end_to_end"]["verification_errors"] == 1
    assert percentile([3, 2, 1], 0.95) == 3
