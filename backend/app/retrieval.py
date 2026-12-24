"""Deterministic lexical retrieval. Only small, redacted previews leave the process."""

import itertools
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
    preserve = bool(
        query & {"preserved", "preserves", "unchanged", "retained", "existing"}
    )
    aliases = {
        "organization": "org",
        "repository": "repo",
        "configuration": "config",
        "authentication": "auth",
        "database": "db",
        "request": "req",
        "response": "res",
    }
    query.update(short for word, short in aliases.items() if word in query)
    specific = query - {
        "filter",
        "filtering",
        "preserved",
        "preserves",
        "unchanged",
        "retained",
        "existing",
        "before",
        "after",
    }
    words = re.findall(r"[a-z]{3,}", claim.statement.lower())
    phrases = {
        a + b.rstrip("s")
        for a, b in itertools.pairwise(words)
        if a not in _STOP and b not in _STOP
    }
    ranked = []
    for row in snapshot["evidence"]:
        kind = row["kind"]
        path = row.get("path", "")
        # Semantic verification accepts code for behavioral claims. CI and
        # exact file operations are handled separately by deterministic rules.
        if kind not in {"DIFF_HUNK", "SOURCE_CONTEXT"} and not (
            claim.category == "METRICS" and kind in {"FILE_STATS", "PR_METADATA"}
        ):
            continue
        if kind == "PR_METADATA":
            score = 3
        else:
            score = len(query & tokens(path)) + code_score(
                query, row.get("excerpt", "")[:2000]
            )
            identifiers = re.sub(
                "[^a-z]+", " ", row.get("excerpt", "")[:2000].lower().replace("_", "")
            )
            score += 22 * sum(phrase in identifiers for phrase in phrases)
            # Prefer distinctive API names and key identifiers over incidental
            # mentions of inputs shared by many sections.
            if any(
                name.lower() in identifiers
                for name in re.findall(r"`(\w+)`", claim.statement)
            ):
                score += 25
            if "key" in query and "key" in tokens(row.get("excerpt", "")):
                score += 15
            if preserve:
                matches = specific & tokens(row.get("excerpt", ""))
                if not matches:
                    continue
                score += 12 * len(matches)
            if "previously" in query and any(
                line.startswith("-") for line in row.get("excerpt", "").splitlines()
            ):
                score += 12
            if path and path in claim.statement:
                score += 6
            if tokens(path) & {"test", "tests", "spec"}:
                score += 6 if claim.category == "TESTING" else -8
            if score <= 0:
                continue
            if kind == "DIFF_HUNK":
                score += 2
            if kind == "SOURCE_CONTEXT" and query & {
                "previously",
                "before",
                "preserved",
                "unchanged",
                "retained",
                "existing",
            }:
                score += 2
            if claim.category == "DOCUMENTATION" and path.lower().endswith(
                (".md", ".rst", ".txt")
            ):
                score += 12
        is_test = bool(tokens(path) & {"test", "tests", "spec"})
        prefer_implementation = claim.category in {
            "BUG_FIX",
            "FUNCTIONALITY",
            "COMPATIBILITY",
            "SECURITY",
            "PERFORMANCE",
        }
        secondary = (prefer_implementation and is_test) or (
            claim.category == "TESTING" and not is_test
        )
        ranked.append(((secondary, -score), row["id"], row))
    selected = {}
    ordered = sorted(ranked, key=lambda item: item[:2])
    if preserve and ordered:
        tests = [
            r
            for r in ordered
            if tokens(r[2].get("path", "")) & {"test", "tests", "spec"}
        ]
        if tests:
            ordered.insert(1, tests[0])
    for _, key, row in ordered:
        if key not in selected:
            selected[key] = preview(row)
        if len(selected) == 6:
            break
    return list(selected.values())
