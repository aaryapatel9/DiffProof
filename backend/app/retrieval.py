"""Deterministic lexical retrieval. Only small, redacted previews leave the process."""

import re

from .claim_extractor import redact
from .schemas import Claim

_STOP = {
    "the",
    "and",
    "for",
    "from",
    "with",
    "this",
    "that",
    "adds",
    "added",
    "update",
    "updates",
    "change",
    "changes",
    "changed",
    "into",
    "all",
    "files",
    "file",
}


def tokens(text: str) -> set[str]:
    split = re.sub(r"([a-z])([A-Z])", r"\1 \2", text)
    return set(re.findall(r"[a-z]{2,}|\d+", split.lower())) - _STOP


def preview(row: dict) -> dict:
    result = {}
    for key, value in row.items():
        if key in {"lines", "source_url", "header"}:
            continue
        if isinstance(value, str):
            clean = redact(value)
            size = 2000 if key == "excerpt" else 240
            if len(clean) > size:
                result["excerpt_truncated"] = True
            value = clean[:size]
        result[key] = value
    return result


def retrieve(claim: Claim, snapshot: dict) -> list[dict]:
    query = tokens(claim.statement)
    ranked = []
    for row in snapshot["evidence"]:
        kind = row["kind"]
        path = row.get("path", "")
        if kind in {"CHECK_RUN", "COMBINED_STATUS"}:
            if (
                claim.category not in {"CI", "TESTING"}
                or row["head_sha"] != snapshot["pr"]["head_sha"]
            ):
                continue
            score = 2 + 4 * len(query & tokens(row.get("name", "")))
            if row.get("conclusion") == "failure":
                score += 1
        elif kind == "PR_METADATA":
            if claim.category != "METRICS":
                continue
            score = 3
        else:
            score = 3 * len(query & tokens(path)) + len(
                query & tokens(row.get("excerpt", "")[:2000])
            )
            if path and path in claim.statement:
                score += 6
            if claim.category == "TESTING" and tokens(path) & {"test", "tests", "spec"}:
                score += 4
            if not score:
                continue
            if kind == "DIFF_HUNK":
                score += 2
        ranked.append((-score, row["id"], row))
    selected = {}
    for _, key, row in sorted(ranked, key=lambda item: item[:2]):
        if key not in selected:
            selected[key] = preview(row)
        if len(selected) == 6:
            break
    return list(selected.values())
