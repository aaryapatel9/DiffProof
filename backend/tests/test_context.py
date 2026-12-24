from app.context import windows


def test_pinned_context():
    patch = "@@ -2 +2 @@\n-old\n+new"
    rows = windows("header\nnew\ntail", patch)
    assert rows[0]["excerpt"] == " header\n-old\n+new\n tail"
    assert windows("header\nunexpected\ntail", patch) == []
    assert not windows("header\nnew\ntail", "@@ -2 +2 @@\n-old")
