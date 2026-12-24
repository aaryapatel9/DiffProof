"""Replay versioned GitHub responses through the production snapshot builder."""

import json
from pathlib import Path

import httpx

from app.config import Settings
from app.schemas import Claim, Verdict
from app.snapshot import fetch_snapshot

VERSION = "v1"
ROOT = Path(__file__).parent / "fixtures" / VERSION
HEAD = "a" * 40


def load(name):
    return json.loads((ROOT / f"{name}.json").read_text(encoding="utf8"))


async def replay(case):
    files = case["files"]

    def handle(request):
        path = request.url.path
        if path.endswith("/files"):
            data = files
        elif path.endswith("/check-runs"):
            if case["checks"] is None:
                return httpx.Response(403)
            runs = [
                {
                    "id": i,
                    "name": name,
                    "head_sha": HEAD,
                    "status": "in_progress" if result == "pending" else "completed",
                    "conclusion": None if result == "pending" else result,
                }
                for i, (name, result) in enumerate(case["checks"], 1)
            ]
            data = {"total_count": len(runs), "check_runs": runs}
        elif path.endswith("/status"):
            data = {"total_count": 0, "sha": HEAD}
        elif path.endswith("/pulls/1"):
            data = {
                "title": case["title"],
                "body": case["body"],
                "head": {"sha": HEAD},
                "base": {"repo": {"private": False}, "sha": "b" * 40},
                "state": "open",
                "changed_files": case.get("reported", len(files)),
                "additions": case.get("additions", sum(f["additions"] for f in files)),
                "deletions": sum(f["deletions"] for f in files),
                "updated_at": "2026-01-01T00:00:00Z",
            }
        else:
            raise ValueError(path)
        return httpx.Response(200, json=data)

    snapshot = await fetch_snapshot(
        f"https://github.com/example/{case['id']}/pull/1",
        Settings(_env_file=None, github_token=None, max_files=max(1, len(files))),
        httpx.MockTransport(handle),
    )
    snapshot["retrieved_at"] = "2026-01-01T00:00:00Z"
    return snapshot


def validate(snapshot, labels):
    ids = {r["id"] for r in snapshot["evidence"]}
    for row in labels:
        claim = Claim(
            source_field="body",
            source_quote=row["source_quote"],
            statement=row["gold_statement"],
            category=row["category"],
        )
        choices = row["gold_evidence_ids"]
        verdict = Verdict(row["gold_verdict"])
        if claim.source_quote not in snapshot["pr"]["body"] or not row["rationale"]:
            raise ValueError("Missing quote or rationale")
        if any(not choice or not set(choice) <= ids for choice in choices):
            raise ValueError("Invalid reference evidence")
        if verdict in (Verdict.SUPPORTED, Verdict.CONTRADICTED) and not choices:
            raise ValueError("Missing reference evidence")
