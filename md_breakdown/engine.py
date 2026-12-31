"""Public API: markdown in, ordered header / sub-header / content tree out."""
from __future__ import annotations

import json
from typing import Any

from .blocks import Block, BlockParser
from .common import Options, Removed
from .noise import Cleaner
from .toc import TocFinder


class Breakdown:
    """Result of `breakdown()`."""

    def __init__(self, title: str | None, content: list[dict], sections: list[dict],
                 removed: list[Removed]):
        self.title, self.content, self.sections, self.removed = title, content, sections, removed

    def to_dict(self, include_removed: bool = False) -> dict[str, Any]:
        out: dict[str, Any] = {"title": self.title, "content": self.content,
                               "sections": self.sections}
        if include_removed:
            out["removed"] = [vars(r) for r in self.removed]
        return out

    def to_json(self, include_removed: bool = False, indent: int | None = 2) -> str:
        return json.dumps(self.to_dict(include_removed), ensure_ascii=False, indent=indent)

    def to_rows(self) -> list[dict[str, Any]]:
        """One flat record per content. `order` counts within its own header."""
        rows: list[dict[str, Any]] = []

        def emit(path: list[str], items: list[dict]) -> None:
            for c in items:
                rows.append({"position": len(rows) + 1,
                             "title": self.title,
                             "header": path[0] if path else None,
                             "sub_header": path[-1] if len(path) > 1 else None,
                             "path": path, **c})

        def walk(sec: dict, path: list[str]) -> None:
            path = path + [sec["header"]]
            emit(path, sec["content"])
            for child in sec["sub_headers"]:
                walk(child, path)

        emit([], self.content)
        for sec in self.sections:
            walk(sec, [])
        return rows


def breakdown(markdown: str, options: Options | None = None, **kwargs: Any) -> Breakdown:
    """Break `markdown` into headers, sub-headers and ordered contents.

    Keyword arguments are `Options` fields, e.g. ``list_mode="list"``.
    """
    if not isinstance(markdown, str):
        raise TypeError("markdown must be a str")
    if options is not None and kwargs:
        raise TypeError("pass either options or keyword arguments, not both")
    options = options or Options(**kwargs)

    cleaner = Cleaner(options)
    lines = cleaner.run(markdown)
    TocFinder(lines, cleaner.drop).run()
    blocks = BlockParser(lines, options, cleaner.removed).run()
    removed = sorted(cleaner.removed, key=lambda r: r.line)

    heads = [b for b in blocks if b.type == "heading"]
    title = None
    # A single H1 above all other headings is the document title.
    if len(heads) > 1 and heads[0].level == 1 and all(h.level > 1 for h in heads[1:]):
        title = heads[0].text

    root: dict[str, Any] = {"content": [], "sub_headers": []}
    stack: list[tuple[int, dict]] = [(0, root)]
    for b in blocks:
        if b.type == "heading":
            if title is not None and b is heads[0]:
                continue
            while stack[-1][0] >= b.level:
                stack.pop()
            siblings = stack[-1][1]["sub_headers"]
            node = {"order": len(siblings) + 1, "header": b.text, "level": b.level,
                    "line": lines[b.start].no, "content": [], "sub_headers": []}
            siblings.append(node)
            stack.append((b.level, node))
        else:
            _append(stack[-1][1]["content"], b, lines)
    return Breakdown(title, root["content"], root["sub_headers"], removed)


def _append(content: list[dict], b: Block, lines) -> None:
    content.append({"order": len(content) + 1, "type": b.type, "content": b.text,
                    "lines": [lines[b.start].no, lines[b.end].no]})
