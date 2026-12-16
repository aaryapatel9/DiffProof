import re
from dataclasses import dataclass
from urllib.parse import urlsplit

_PATH = re.compile(r"/([a-zA-Z0-9-]+)/([a-zA-Z0-9_.-]+)/pull/([1-9][0-9]*)/?")
_INVALID = "Expected https://github.com/OWNER/REPO/pull/NUMBER"


@dataclass(frozen=True)
class PullRequestRef:
    owner: str
    repo: str
    number: int

    @property
    def url(self) -> str:
        return f"https://github.com/{self.owner}/{self.repo}/pull/{self.number}"


def parse_pr_url(value: str) -> PullRequestRef:
    """Extract identifiers only. Never send the supplied URL to an HTTP client."""
    if len(value) > 2048 or re.search(r"[\x00-\x20\x7f\\]", value):
        raise ValueError(_INVALID)
    parts = urlsplit(value)
    if parts.scheme != "https" or parts.netloc.lower() != "github.com":
        raise ValueError(_INVALID)
    match = _PATH.fullmatch(parts.path)
    if not match or match[2] in {".", ".."}:
        raise ValueError(_INVALID)
    return PullRequestRef(match[1], match[2], int(match[3]))
