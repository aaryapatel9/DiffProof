import httpx
import pytest

from app.config import Settings
from app.github_client import GitHubError
from app.snapshot import fetch_snapshot

pytestmark = pytest.mark.anyio
HEAD = "a" * 40


@pytest.fixture
def anyio_backend():
    return "asyncio"


async def snapshot(titles=("one", "one"), checks=None, **limits):
    names = iter(titles)

    def respond(request):
        path = request.url.path
        if path.endswith("/files"):
            data = [
                {
                    "filename": "b",
                    "previous_filename": "a",
                    "status": "renamed",
                    "additions": 1,
                    "deletions": 1,
                    "patch": "@@ -1 +1 @@\n-old\n+new",
                },
                {"filename": "c", "status": "removed", "additions": 0, "deletions": 1},
            ]
        elif path.endswith("/check-runs"):
            if checks is None:
                return httpx.Response(403)
            data = {"total_count": len(checks), "check_runs": checks}
        elif path.endswith("/status"):
            data = {"sha": HEAD, "total_count": 0, "state": "pending"}
        else:
            data = {
                "title": next(names),
                "body": "test",
                "base": {"sha": "b" * 40, "repo": {"private": False}},
                "head": {"sha": HEAD},
                "state": "open",
                "updated_at": "now",
                "changed_files": 2,
                "additions": 1,
                "deletions": 2,
            }
        return httpx.Response(200, json=data)

    return await fetch_snapshot(
        "https://github.com/example/demo/pull/1",
        Settings(_env_file=None, github_token=None, **limits),
        httpx.MockTransport(respond),
    )


async def test_retry_and_stable_id():
    result = await snapshot(("old", "one", "one", "one"))
    assert result["snapshot_id"] == (await snapshot())["snapshot_id"]
    assert result["coverage"]["patches_missing"] == ["c"]
    assert result["coverage"]["checks_retrieval"] == "PR_NOT_FOUND_OR_PRIVATE"
    hunk = result["evidence"][2]
    assert hunk["previous_path"] == "a" and hunk["path"] == "b"
    assert hunk["lines"][0]["new"] is None


async def test_race():
    with pytest.raises(GitHubError, match="SNAPSHOT_CHANGED"):
        await snapshot(("1", "2", "3", "4"))


async def test_caps():
    result = await snapshot(
        checks=[], max_files=1, max_total_patch_chars=17, max_description_chars=1
    )
    coverage = result["coverage"]
    assert not coverage["files_complete"] and coverage["description_truncated"]
    assert coverage["patches_truncated"] == ["b"]
    assert coverage["checks_retrieval"] == "empty"


async def test_checks_scoped_to_head():
    run = {
        "id": 1,
        "head_sha": HEAD,
        "status": "completed",
        "conclusion": "failure",
        "name": "lint",
    }
    result = await snapshot(checks=[run, dict(run, id=2, head_sha="c" * 40)])
    assert result["coverage"]["checks_retrieval"] == "partial"
    assert result["coverage"]["checks_retrieved"] == 1
    assert result["evidence"][-1]["conclusion"] == "failure"
    other = await snapshot(
        checks=[dict(run, conclusion="success"), dict(run, id=2, head_sha="c" * 40)]
    )
    assert result["snapshot_id"] != other["snapshot_id"]
