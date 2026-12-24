"""Collect a bounded snapshot, discarding observations if the PR changes."""

import asyncio
import hashlib
import json
from dataclasses import asdict
from datetime import UTC, datetime

from .config import Settings
from .context import add_context
from .diff_parser import parse_patch, sections
from .github_client import GitHub, GitHubError
from .schemas import PullRequestMetadata
from .test_inventory import inventory


def digest(value):
    return hashlib.sha256(
        json.dumps(value, sort_keys=True, separators=(",", ":")).encode()
    ).hexdigest()


def identity(data):
    return data["head"]["sha"], data["base"]["sha"], data["title"], data["body"]


def index_files(rows, settings, coverage, add, url):
    remaining = settings.max_total_patch_chars
    for row in sorted(rows, key=lambda r: r["filename"]):
        path = row["filename"]
        stats = {
            "path": path,
            "previous_path": row.get("previous_filename"),
            "status": row["status"],
        }
        patch = row.get("patch")
        add(
            "FILE_STATS",
            url,
            **stats,
            additions=row["additions"],
            deletions=row["deletions"],
        )
        if not patch:
            coverage["patches_missing"].append(path)
            continue
        fragment = patch[: min(settings.max_patch_chars, remaining)]
        remaining -= len(fragment)
        truncated = len(fragment) < len(patch)
        if truncated:
            coverage["patches_truncated"].append(path)
            # Never treat a cut line as a complete observation.
            fragment = fragment.rpartition("\n")[0]
        hunks, valid = parse_patch(fragment)
        if not truncated and (
            not valid
            or sum(line.old is None for h in hunks for line in h.lines)
            != row["additions"]
            or sum(line.new is None for h in hunks for line in h.lines)
            != row["deletions"]
        ):
            coverage["patches_incomplete"].append(path)
        for h in hunks:
            for part in sections(h):
                split = part is not h
                excerpt = (
                    "\n".join(line.text for line in part.lines) if split else h.excerpt
                )
                add(
                    "DIFF_HUNK",
                    url,
                    **stats,
                    **asdict(part),
                    excerpt=excerpt,
                    section=split,
                )


async def collect(api):
    cfg = api.settings
    data = await api.metadata()
    head, base, title, body = identity(data)
    pr = PullRequestMetadata(
        pr_url=api.url,
        title=title,
        body=body[: cfg.max_description_chars] if body else body,
        head_sha=head,
        base_sha=base,
        changed_files=data["changed_files"],
    )
    files, file_state = await api.pages(
        api.pull + "/files", cfg.max_files, pr.changed_files
    )
    commit = f"commits/{head}"
    checks, check_state = await api.pages(commit + "/check-runs", cfg.max_checks)
    try:
        legacy = await api.get(commit + "/status")
        legacy_state = "complete" if legacy["sha"] == head else "wrong_sha"
    except GitHubError as exc:
        legacy_state = str(exc)
    if identity(await api.metadata()) != identity(data):
        return None

    evidence = []

    def add(kind, source_url, **fields):
        evidence.append(
            dict(
                id=f"E{len(evidence) + 1:03}",
                kind=kind,
                source_url=source_url,
                **fields,
            )
        )

    if len({f["filename"] for f in files}) != len(files):
        file_state = "duplicate"
    coverage = {
        "files_reported": pr.changed_files,
        "files_retrieved": len(files),
        "files_complete": file_state == "complete",
        "files_retrieval": file_state,
        "patches_missing": [],
        "patches_truncated": [],
        "patches_incomplete": [],
        "description_truncated": body != pr.body,
        "legacy_retrieval": legacy_state,
    }
    add(
        "PR_METADATA",
        api.url,
        changed_files=pr.changed_files,
        additions=data["additions"],
        deletions=data["deletions"],
        head_sha=head,
    )
    index_files(files, cfg, coverage, add, api.url + "/files")
    for item in inventory(files, coverage):
        add("TEST_INVENTORY", api.url + "/files", **item)
    await add_context(api, files, coverage, add)
    seen = set()
    for run in sorted(checks, key=lambda r: r["id"]):
        if run["head_sha"] != head or run["id"] in seen:
            check_state = "partial"
            continue
        seen.add(run["id"])
        add(
            "CHECK_RUN",
            api.url + "/checks",
            run_id=run["id"],
            head_sha=head,
            name=run["name"],
            status=run["status"],
            conclusion=run["conclusion"],
            started_at=run.get("started_at"),
            completed_at=run.get("completed_at"),
        )
    coverage["checks_retrieval"] = (
        check_state if seen or check_state != "complete" else "empty"
    )
    coverage["checks_retrieved"] = len(seen)
    if legacy_state == "complete":
        if legacy["total_count"]:
            add(
                "COMBINED_STATUS",
                api.url + "/checks",
                head_sha=head,
                state=legacy["state"],
                total_count=legacy["total_count"],
            )
        else:
            coverage["legacy_retrieval"] = "empty"
    metadata = dict(
        **pr.model_dump(),
        author=(data.get("user") or {}).get("login"),
        state=data["state"],
        updated_at=data["updated_at"],
    )
    key = {
        "url": api.url,
        "head": head,
        "base": base,
        "title": title,
        "description_hash": digest(body),
        "evidence_hash": digest(evidence),
        "coverage": coverage,
    }
    return {
        "snapshot_id": digest(key),
        "retrieved_at": datetime.now(UTC).isoformat(),
        "pr": metadata,
        "coverage": coverage,
        "evidence": evidence,
    }


async def fetch_snapshot(url: str, settings: Settings, transport=None):
    api = GitHub(url, settings, transport)
    try:
        async with api.client, asyncio.timeout(settings.analysis_timeout_seconds):
            for _ in range(2):
                result = await collect(api)
                if result is not None:
                    return result
            raise GitHubError("SNAPSHOT_CHANGED")
    except TimeoutError:
        raise GitHubError("DEADLINE_EXCEEDED") from None
    except (KeyError, TypeError, ValueError, AttributeError):
        raise GitHubError("GITHUB_UNAVAILABLE") from None
