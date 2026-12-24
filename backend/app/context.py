"""Compare adjacent source lines against the exact GitHub head blob."""

import base64
import re

from .diff_parser import parse_patch
from .github_client import GitHubError


def windows(source, patch):
    lines = source.split("\n")
    hunks, valid = parse_patch(patch)
    if not valid:
        return []
    output = []
    previous = 0
    for i, h in enumerate(hunks):
        at = h.new_start - int(h.new_count > 0)
        observed = [line.text[1:] for line in h.lines if line.new is not None]
        if at < previous or at > len(lines) or lines[at : at + h.new_count] != observed:
            return []
        next_at = (
            hunks[i + 1].new_start - int(hunks[i + 1].new_count > 0)
            if i + 1 < len(hunks)
            else len(lines)
        )
        # Reconstruct the old side from the patch, never from an assumed base branch tip.
        for index, line in enumerate(h.lines):
            if line.text.startswith(" "):
                continue
            if index and not h.lines[index - 1].text.startswith(" "):
                continue
            start = max(0, index - 4)
            end = min(len(h.lines), index + 9)
            prefix = lines[max(previous, at - 5) : at] if start == 0 else []
            suffix = (
                lines[at + h.new_count : min(next_at, at + h.new_count + 5)]
                if end == len(h.lines)
                else []
            )
            text = "\n".join(
                [" " + s for s in prefix]
                + [v.text for v in h.lines[start:end]]
                + [" " + s for s in suffix]
            )
            if len(text) <= 1500:
                output.append(
                    {
                        "excerpt": text,
                        "old_start": max(
                            1,
                            h.old_start
                            - len(prefix)
                            + sum(v.old is not None for v in h.lines[:start]),
                        ),
                        "new_start": max(
                            1,
                            h.new_start
                            - len(prefix)
                            + sum(v.new is not None for v in h.lines[:start]),
                        ),
                    }
                )
            if len(output) >= 12:
                break
        previous = at + h.new_count
    return output


async def add_context(api, files, coverage, add):
    skipped = set(
        coverage["patches_truncated"]
        + coverage["patches_incomplete"]
        + coverage["patches_missing"]
    )
    candidates = [
        r
        for r in files
        if r["status"] == "modified"
        and r["filename"] not in skipped
        and re.fullmatch("[0-9a-f]{40}", r.get("sha") or "")
        and r["filename"].endswith(
            (".py", ".ts", ".js", ".tsx", ".jsx", ".go", ".rs", ".java")
        )
    ]
    available = 0
    for row in candidates[:3]:
        sha = row["sha"]
        try:
            blob = await api.get("git/blobs/" + sha)
            if (
                blob["sha"] != sha
                or blob["encoding"] != "base64"
                or blob["size"] > 200_000
            ):
                continue
            source = base64.b64decode(blob["content"]).decode("utf-8")
            if "\0" in source:
                continue
            sections = windows(source, row["patch"])
        except (GitHubError, KeyError, TypeError, ValueError):
            continue
        if sections:
            available += 1
        for section in sections:
            add(
                "SOURCE_CONTEXT",
                api.url + "/files",
                path=row["filename"],
                blob_sha=sha,
                **section,
            )
    coverage.update(context_files=available, context_candidates=len(candidates))
