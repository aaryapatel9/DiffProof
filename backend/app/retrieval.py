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
        # Semantic verification accepts code for behavioral claims. CI and
        # exact file operations are handled separately by deterministic rules.
        if kind != "DIFF_HUNK" and not (
            claim.category == "METRICS" and kind in {"FILE_STATS", "PR_METADATA"}
        ):
            continue
        if kind == "PR_METADATA":
            score = 3
        else:
            score = len(query & tokens(path)) + 3 * len(
                query & tokens(row.get("excerpt", "")[:2000])
            )
            if path and path in claim.statement:
                score += 6
            if tokens(path) & {"test", "tests", "spec"}:
                score += 4 if claim.category == "TESTING" else -4
            if score <= 0:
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
