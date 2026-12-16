from .schemas import PullRequestMetadata, Sample

SAMPLE = Sample(
    synthetic=True,
    pr=PullRequestMetadata(
        pr_url="https://github.com/example/demo/pull/123",
        title="Reject expired sessions",
        body="Adds an expiry check and regression tests. Reduces latency by 40%.",
        head_sha="a" * 40,
        base_sha="b" * 40,
        changed_files=2,
    ),
)
