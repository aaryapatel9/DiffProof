"""Synthetic review example. No external requests or live provider required."""

from .inspect_claims import sample
from .schemas import Claim, Extraction, Verdict

CLAIMS = [
    ("Rejects expired session tokens.", "FUNCTIONALITY"),
    ("All CI checks passed.", "CI"),
    ("Reduced authentication latency by 40%.", "PERFORMANCE"),
    ("Added tests/session.test.ts.", "TESTING"),
    ("The session code is cleaner.", "OTHER"),
]


def demo_snapshot():
    data = sample()
    data["snapshot_id"] = "synthetic-session-v2"
    data["pr"].update(
        title="Improve session token validation",
        state="open",
        body=" ".join(text for text, _ in CLAIMS),
    )
    data["coverage"].update(
        files_reported=2, files_retrieved=2, files_complete=True, checks_retrieved=1
    )
    data["evidence"].extend(
        [
            {
                "id": "E003",
                "kind": "FILE_STATS",
                "path": "tests/session.test.ts",
                "status": "added",
                "additions": 9,
                "deletions": 0,
            },
            {
                "id": "E004",
                "kind": "DIFF_HUNK",
                "path": "src/auth/session.ts",
                "status": "modified",
                "complete": True,
                "old_start": 42,
                "old_count": 2,
                "new_start": 42,
                "new_count": 3,
                "excerpt": "@@ -42,2 +42,3 @@ validateSession\n const session = decode(token);\n+if (session.expiresAt <= Date.now()) return null;\n return session;",
            },
        ]
    )
    data["evidence"][0].update(additions=10, deletions=0)
    return data


class DemoProvider:
    async def generate(self, *, system, payload, schema):
        if schema is Extraction:
            return Extraction(
                claims=[
                    Claim(
                        source_field="body",
                        source_quote=text,
                        statement=text,
                        category=category,
                    )
                    for text, category in CLAIMS
                ],
                limit_reached=False,
            )
        supported = payload["category"] == "FUNCTIONALITY"
        return schema(
            verdict=Verdict.SUPPORTED if supported else Verdict.NOT_VERIFIABLE,
            reason="The new expiry check returns null when the session has expired."
            if supported
            else "Cleaner is a subjective judgment without a stated measurement.",
            evidence_ids=["E004"] if supported else [],
            limitations=[],
            recommended_action=None,
        )
