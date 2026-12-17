"""Inspect extracted claims and deterministic checks before semantic verification."""

import argparse
import asyncio
import json

from .claim_extractor import PROMPT_VERSION, extract_claims
from .config import Settings
from .github_client import GitHubError
from .groq import Groq, ProviderError
from .provider import StructuredProvider
from .rules import check_claim
from .schemas import Claim
from .snapshot import fetch_snapshot


class SampleProvider:
    async def generate(self, *, system, payload, schema):
        return schema(
            claims=[
                Claim(
                    source_field="body",
                    source_quote=text,
                    statement=text,
                    category=category,
                )
                for text, category in [
                    ("Changed 2 files.", "METRICS"),
                    ("All CI checks passed.", "CI"),
                    ("Reduced latency by 40%.", "PERFORMANCE"),
                ]
            ],
            limit_reached=False,
        )


def sample():
    return {
        "snapshot_id": "synthetic-phase3-v1",
        "pr": {
            "head_sha": "a" * 40,
            "title": "Session update",
            "body": "Changed 2 files. All CI checks passed. Reduced latency by 40%.",
        },
        "coverage": {"description_truncated": False, "checks_retrieval": "complete"},
        "evidence": [
            {
                "id": "E001",
                "kind": "PR_METADATA",
                "changed_files": 2,
                "additions": 10,
                "deletions": 3,
                "head_sha": "a" * 40,
            },
            {
                "id": "E002",
                "kind": "CHECK_RUN",
                "name": "lint",
                "status": "completed",
                "conclusion": "failure",
                "head_sha": "a" * 40,
            },
        ],
    }


async def inspect(snapshot: dict, provider: StructuredProvider, limit: int):
    batch = await extract_claims(snapshot, provider, limit)
    claims = []
    cited = set()
    for claim in batch.claims:
        result = check_claim(claim, snapshot)
        if result:
            cited.update(result.evidence_ids)
        claims.append(
            {
                **claim.model_dump(),
                "method": "rule" if result else "pending_semantic_review",
                "verification": result.model_dump() if result else None,
            }
        )
    return {
        "snapshot_id": snapshot["snapshot_id"],
        "head_sha": snapshot["pr"]["head_sha"],
        "coverage": snapshot["coverage"],
        "prompt_version": PROMPT_VERSION,
        "extraction_warnings": batch.warnings,
        "claims": claims,
        "evidence": [r for r in snapshot["evidence"] if r["id"] in cited],
    }


async def run(url: str | None):
    if url is None:
        return {"synthetic": True, **await inspect(sample(), SampleProvider(), 12)}
    settings = Settings()
    provider = Groq(settings)
    async with asyncio.timeout(settings.analysis_timeout_seconds):
        snapshot = await fetch_snapshot(url, settings)
        result = await inspect(snapshot, provider, settings.max_claims)
    return {
        "synthetic": False,
        "pr_url": snapshot["pr"]["pr_url"],
        "model": provider.model,
        "llm_calls": provider.calls,
        **result,
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument(
        "--sample",
        action="store_true",
        help="Use a fixed synthetic example without network calls",
    )
    mode.add_argument(
        "--live",
        metavar="URL",
        help="Send the public PR title and description to Groq (may incur charges)",
    )
    args = parser.parse_args()
    try:
        result = asyncio.run(run(args.live))
    except (GitHubError, ProviderError) as exc:
        parser.exit(1, f"{exc}\n")
    except TimeoutError:
        parser.exit(1, "DEADLINE_EXCEEDED\n")
    except ValueError:
        parser.error("Check your GitHub PR URL and environment settings.")
    print(json.dumps(result, indent=2))


if __name__ == "__main__":
    main()
