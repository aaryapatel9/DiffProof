"""Conservative factual checks. None leaves the claim for semantic review."""

import re

from .schemas import Claim, Verdict, Verification
from .test_inventory import COUNT

_FAILURES = {"failure", "timed_out", "startup_failure", "action_required", "cancelled"}


def _decision(matches: bool, reason: str, rows: list[dict]) -> Verification:
    return Verification(
        verdict=Verdict.SUPPORTED if matches else Verdict.CONTRADICTED,
        reason=reason,
        evidence_ids=[row["id"] for row in rows],
        limitations=[],
        recommended_action=None,
    )


def _normalize(text: str) -> str:
    return re.sub(r"(?i)^this pr ", "", text.strip().removesuffix("."))


def check_claim(claim: Claim, snapshot: dict) -> Verification | None:
    text = _normalize(claim.source_quote)
    count_match = COUNT.fullmatch(_normalize(claim.statement))
    if (
        count_match
        and COUNT.match(text)
        and COUNT.match(text)[0].lower() == count_match[0].lower()
    ):
        inventories = [r for r in snapshot["evidence"] if r["kind"] == "TEST_INVENTORY"]
        actual = sum(r["cases"] for r in inventories)
        if inventories and actual == int(count_match[1]):
            return Verification(
                verdict=Verdict.SUPPORTED,
                reason=f"Found {actual} static test cases including literal table rows in new test files.",
                evidence_ids=[r["id"] for r in inventories],
                limitations=[
                    "Static count only. Execution, coverage and regression effectiveness were not measured."
                ],
                recommended_action=None,
            )
    # Do not turn a model paraphrase into a stronger factual assertion.
    if text != _normalize(claim.statement):
        return None
    rows = snapshot["evidence"]
    head = snapshot["pr"]["head_sha"]
    meta = [r for r in rows if r["kind"] == "PR_METADATA" and r["head_sha"] == head]
    count = re.fullmatch(r"(?i)(?:changed|changes) (\d{1,9}) files?", text)
    metric = re.fullmatch(r"(?i)(\d{1,9}) (additions?|deletions?|files? changed)", text)
    if (count or metric) and len(meta) == 1:
        key = "changed_files"
        if metric and not metric[2].lower().startswith("file"):
            key = metric[2].lower().rstrip("s") + "s"
        actual = meta[0][key]
        return _decision(
            actual == int((count or metric)[1]),
            f"GitHub reports {actual} {key.replace('_', ' ')}.",
            meta,
        )

    change = re.fullmatch(
        r"(?i:added|adds|removed|removes|deleted|deletes|renamed|renames) (?:file )?\x60?([-\w./]+)\x60?(?: to \x60?([-\w./]+)\x60?)?",
        text,
    )
    if change:
        if not any(mark in text for mark in ("/", ".", "`", " file ")):
            return None
        verb = text.split()[0].lower()
        rename = verb.startswith("rename")
        if rename != bool(change[2]):
            return None
        path = change[2] or change[1]
        files = [r for r in rows if r["kind"] == "FILE_STATS" and r["path"] == path]
        if len(files) != 1:
            return None
        row = files[0]
        expected = (
            "renamed" if rename else "added" if verb.startswith("add") else "removed"
        )
        if row["status"] not in {"renamed", "added", "removed", "modified"}:
            return None
        matches = row["status"] == expected and (
            not rename or row["previous_path"] == change[1]
        )
        return _decision(
            matches,
            f"GitHub file status is {row['status']} for the exact destination path.",
            files,
        )

    runs = [r for r in rows if r["kind"] == "CHECK_RUN" and r["head_sha"] == head]
    complete = snapshot["coverage"]["checks_retrieval"] == "complete"
    if text.lower() in {"all ci checks passed", "all observed check runs passed"}:
        for run in runs:
            if run["status"] == "completed" and run["conclusion"] in _FAILURES:
                return _decision(
                    False, "An observed check did not pass on this commit.", [run]
                )
        if (
            text.lower() == "all observed check runs passed"
            and complete
            and runs
            and all(
                r["status"] == "completed" and r["conclusion"] == "success"
                for r in runs
            )
        ):
            return _decision(
                True, "Every observed check run succeeded on this commit.", runs
            )
    named = re.fullmatch(r"(?:(?i:check) )?\x60?([-\w./]+)\x60? (passed|failed)", text)
    if named and complete:
        if named[1].lower() in {
            "test",
            "tests",
            "ci",
            "checks",
        } and not text.lower().startswith("check "):
            return None
        selected = [r for r in runs if r["name"] == named[1]]
        if len(selected) == 1 and selected[0]["status"] == "completed":
            conclusion = selected[0]["conclusion"]
            if conclusion in ("success", "failure"):
                return _decision(
                    (named[2] == "passed") == (conclusion == "success"),
                    f"The named check concluded with {conclusion}.",
                    selected,
                )
    return None
