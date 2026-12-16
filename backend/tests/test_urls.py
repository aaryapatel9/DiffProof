import pytest

from app.urls import PullRequestRef, parse_pr_url


@pytest.mark.parametrize("suffix", ["", "/", "?q=1", "#anchor", "/?x=1#files"])
def test_normalize(suffix):
    ref = parse_pr_url("https://GITHUB.com/a-b/Foo_bar.js/pull/123" + suffix)
    assert ref == PullRequestRef("a-b", "Foo_bar.js", 123)
    assert ref.url == "https://github.com/a-b/Foo_bar.js/pull/123"


@pytest.mark.parametrize(
    "url",
    [
        "http://github.com/a/b/pull/1",
        "https://github.com.evil.org/a/b/pull/1",
        "https://user@github.com/a/b/pull/1",
        "https://github.com:443/a/b/pull/1",
        "https://127.0.0.1/a/b/pull/1",
        "https://github.com/a/b%2Fc/pull/1",
        "https://github.com/a/../pull/1",
        "https://github.com/a/b/pull/1/files",
        "https://github.com/a/b/pull/0",
        "https://github.com/a/b/pull/-1",
        "https://github.com/a/b/pull/1\n",
        "https://github.com/a/b/pull/1?" + "x" * 2048,
    ],
)
def test_invalid_url(url):
    with pytest.raises(ValueError):
        parse_pr_url(url)
