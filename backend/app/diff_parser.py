"""Parse GitHub patch fragments without inferring unobserved file contents."""

import re
from dataclasses import dataclass, field

_HEADER = re.compile(
    r"@@ -([0-9]{1,10})(?:,([0-9]{1,10}))? \+([0-9]{1,10})(?:,([0-9]{1,10}))? @@.*"
)


@dataclass(frozen=True)
class Line:
    text: str
    old: int | None
    new: int | None


@dataclass
class Hunk:
    header: str
    old_start: int
    old_count: int
    new_start: int
    new_count: int
    lines: list[Line] = field(default_factory=list)
    complete: bool = False

    @property
    def excerpt(self) -> str:
        return "\n".join([self.header, *(line.text for line in self.lines)])


def parse_patch(patch: str) -> tuple[list[Hunk], bool]:
    """Return observed hunks and whether all input and line counts were valid."""
    hunks = []
    valid = True
    current = None
    for text in patch.removesuffix("\n").split("\n"):
        if match := _HEADER.fullmatch(text):
            old, old_count, new, new_count = (int(n or "1") for n in match.groups())
            current = Hunk(text, old, old_count, new, new_count)
            hunks.append(current)
            continue
        if text == r"\ No newline at end of file" and current and current.lines:
            continue
        if current is None or not text or text[0] not in " +-":
            valid = False
            if current:
                current.complete = False
            current = None
            continue
        before, after = text[0] != "+", text[0] != "-"
        if (before and (not old_count or not old)) or (
            after and (not new_count or not new)
        ):
            valid = current.complete = False
            current = None
            continue
        current.lines.append(
            Line(text, old if before else None, new if after else None)
        )
        old += before
        new += after
        old_count -= before
        new_count -= after
        current.complete = old_count == new_count == 0
    return hunks, valid and bool(hunks) and all(h.complete for h in hunks)


def sections(hunk: Hunk, limit: int = 1100):
    """Keep complete lines and original coordinates in each window of a large hunk."""
    if len(hunk.excerpt) <= limit:
        yield hunk
        return
    old, new = hunk.old_start, hunk.new_start
    offset = 0
    while offset < len(hunk.lines):
        start = offset
        size = 0
        while offset < len(hunk.lines):
            length = len(hunk.lines[offset].text) + 1
            if size and size + length > limit:
                break
            size += length
            offset += 1
        lines = hunk.lines[start:offset]
        before = sum(line.old is not None for line in lines)
        after = sum(line.new is not None for line in lines)
        yield Hunk(hunk.header, old, before, new, after, lines, hunk.complete)
        old += before
        new += after
