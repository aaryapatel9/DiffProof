"""Read-only CLI for inspecting the evidence collected before verification."""

import argparse
import asyncio
import json

from .config import Settings
from .github_client import GitHubError
from .snapshot import fetch_snapshot


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("pr_url")
    parser.add_argument(
        "--full", action="store_true", help="Include patch excerpts and line numbers"
    )
    args = parser.parse_args()
    try:
        result = asyncio.run(fetch_snapshot(args.pr_url, Settings()))
    except GitHubError as exc:
        parser.exit(1, f"{exc}\n")
    except ValueError:
        parser.error("Check the GitHub pull request URL and environment settings.")
    if not args.full:
        evidence = result.pop("evidence")
        result["evidence_counts"] = {
            kind: sum(e["kind"] == kind for e in evidence)
            for kind in sorted({e["kind"] for e in evidence})
        }
        result["pr"].pop("body")
    print(json.dumps(result, indent=2))


if __name__ == "__main__":
    main()
