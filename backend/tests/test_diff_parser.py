import pytest

from app.diff_parser import parse_patch


def test_offsets_and_marker():
    hunks, valid = parse_patch(
        "@@ -3,2 +5,3 @@ fn\n same\n-old\n+new\n+extra\n\\ No newline at end of file\n@@ -9 +12,0 @@\n-gone"
    )
    assert valid
    assert [(line.old, line.new) for h in hunks for line in h.lines] == [
        (3, 5),
        (4, None),
        (None, 6),
        (None, 7),
        (9, None),
    ]
    assert hunks[1].excerpt == "@@ -9 +12,0 @@\n-gone"


def test_new_file():
    hunks, valid = parse_patch("@@ -0,0 +1 @@\n+first\n")
    assert valid and hunks[0].lines[0].new == 1


@pytest.mark.parametrize(
    "patch",
    [
        "",
        "binary",
        "@@ broken\n+x",
        "@@ -1 +1 @@\n-old",
        "@@ -1 +1 @@\n same\n+x",
        "@@ -1 +1 @@\n?bad",
    ],
)
def test_incomplete(patch):
    assert not parse_patch(patch)[1]
