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
    words = set(re.findall(r"[a-z]{2,}|\d+", split.lower())) - _STOP
    return words | {
        word.removesuffix("ing").removesuffix("s") for word in words if len(word) > 4
    }


def code_score(query: set[str], excerpt: str) -> int:
    # Prefer changed implementation over prose that merely repeats the claim.
    additions = "\n".join(
        line[1:]
        for line in excerpt.splitlines()
        if line.startswith("+") and not line[1:].lstrip().startswith(("//", "#", "*"))
    )
    score = 2 * len(query & tokens(excerpt)) + 3 * len(query & tokens(additions))
    if (
        query
        & {
            "filter",
            "inclusive",
            "range",
            "boundary",
            "boundaries",
        }
        and query & tokens(additions)
        and re.search(r"[<>]=?\s+\w+", additions)
        and re.search(r"\b(continue|return|filter)\b", additions)
    ):
        score += 10
    return score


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
            score = len(query & tokens(path)) + code_score(
                query, row.get("excerpt", "")[:2000]
            )
            if path and path in claim.statement:
                score += 6
            if tokens(path) & {"test", "tests", "spec"}:
                score += 6 if claim.category == "TESTING" else -8
            if score <= 0:
                continue
            if kind == "DIFF_HUNK":
                score += 2
        is_test = bool(tokens(path) & {"test", "tests", "spec"})
        prefer_implementation = claim.category in {
            "BUG_FIX",
            "FUNCTIONALITY",
            "COMPATIBILITY",
            "SECURITY",
            "PERFORMANCE",
        }
        ranked.append(((prefer_implementation and is_test, -score), row["id"], row))
    selected = {}
    for _, key, row in sorted(ranked, key=lambda item: item[:2]):
        if key not in selected:
            selected[key] = preview(row)
        if len(selected) == 6:
            break
    return list(selected.values())
