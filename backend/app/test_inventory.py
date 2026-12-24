"""Static evidence from complete new JS/TS test files. Never execute repository code."""

import re

import tree_sitter_typescript as ts
from tree_sitter import Language, Parser

TEST_PATH = re.compile(
    r"(?:^|[./_-])(?:tests?|specs?|__tests__)(?:[./_-]|$)", re.IGNORECASE
)
COUNT = re.compile(
    r"(?i)^(?:this pr )?(?:added|adds|introduces?|introduced) (\d{1,6}) (?:(?:new|regression|unit|integration) )*tests?\b"
)


def declarations(source: str):
    root = Parser(Language(ts.language_typescript())).parse(source.encode()).root_node
    if root.has_error:
        # The TS grammar can reject nested import types in call type arguments.
        # Erase only that type argument, preserving runtime code and line offsets.
        normalized = re.sub(
            r"""<\s*typeof import\(["'][^"'\r\n]+["']\)\s*>(?=\()""", "", source
        )
        if normalized.count("\n") != source.count("\n") or normalized == source:
            return None
        root = (
            Parser(Language(ts.language_typescript()))
            .parse(normalized.encode())
            .root_node
        )
        if root.has_error:
            return None
    found = []
    stack = [root]
    while stack:
        node = stack.pop()
        stack.extend(reversed(node.named_children))
        if node.type != "call_expression":
            continue
        fn = node.child_by_field_name("function")
        if not fn:
            continue
        name = fn.text
        count = 1
        if fn.type == "call_expression":
            target = fn.child_by_field_name("function")
            if not target or target.text not in (b"test.each", b"it.each"):
                continue
            args = fn.child_by_field_name("arguments").named_children
            if len(args) != 1 or args[0].type != "array":
                return None
            rows = [n for n in args[0].named_children if n.type != "comment"]
            if not rows or any(n.type == "spread_element" for n in rows):
                return None
            count = len(rows)
        elif name in (b"test.each", b"it.each"):
            continue
        elif name not in (b"it", b"test"):
            if name.startswith((b"it.", b"test.", b"describe.")):
                return None
            continue
        if node.parent.type != "expression_statement":
            return None
        parent = node.parent
        while parent:
            if parent.type in {
                "for_statement",
                "for_in_statement",
                "while_statement",
                "if_statement",
                "do_statement",
            }:
                return None
            if (
                parent.type == "call_expression"
                and parent.child_by_field_name("function").text != b"describe"
            ):
                return None
            parent = parent.parent
        found.append((node.start_point.row + 1, count))
    return found


def inventory(rows, coverage):
    if not coverage.get("files_complete") or any(
        coverage.get(k)
        for k in ("patches_missing", "patches_incomplete", "patches_truncated")
    ):
        return []
    items = []
    for row in rows:
        path = row["filename"]
        if not TEST_PATH.search(path):
            continue
        if row["status"] != "added" or not path.endswith(
            (".js", ".ts", ".mjs", ".cjs")
        ):
            return []
        source = "\n".join(
            line[1:] for line in row["patch"].split("\n") if line.startswith("+")
        )
        cases = declarations(source)
        if cases is None:
            return []
        if cases:
            items.append(
                {
                    "path": path,
                    "cases": sum(n for _, n in cases),
                    "excerpt": "\n".join(
                        f"Line {line}: {n} case(s)" for line, n in cases
                    ),
                }
            )
    return items
