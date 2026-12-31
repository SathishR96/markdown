"""Turns cleaned lines into an ordered list of headings and content blocks."""
from __future__ import annotations

import re
from dataclasses import dataclass, field

from .common import (CONTINUED, GAP_NONE, RULE, SETEXT, TABLE_ROW, Line, Options, Removed,
                     bold_heading, clean_title, continues, explicit_heading, interrupted, render)
from .lists import GLYPHS, Hierarchy, corroborated, parse_marker
from .tables import cells, is_delim, merge_html, merge_pipe

FENCE = re.compile(r"^\s*(`{3,}|~{3,})")
IMAGE = re.compile(r"^\s*(?:\[?!\[[^\]]*\]\([^)]*\)(?:\]\([^)]*\))?\s*|<img\b[^>]*>\s*)+$", re.I)
GLYPH_HEADING = re.compile(rf"^\s*#{{1,6}}\s+(?=[{GLYPHS}])")


@dataclass
class Block:
    type: str
    text: str
    start: int              # index into lines
    end: int
    level: int = 0          # headings only
    rows: list[str] = field(default_factory=list)   # pipe tables only
    root: bool = True


class BlockParser:
    def __init__(self, lines: list[Line], options: Options, removed: list[Removed]):
        self.L, self.opt, self.removed = lines, options, removed
        for ln in lines:                       # "## • item" is an item, not a heading
            if not ln.protected:
                ln.text = GLYPH_HEADING.sub("", ln.text)
        self.markers = {i: m for i, ln in enumerate(lines)
                        if not ln.protected and not ln.blank and not RULE.match(ln.text)
                        and (m := parse_marker(ln.text))}
        self.last_level = 0
        self.blocks: list[Block] = []

    # -- predicates --------------------------------------------------------
    def _blank(self, i: int) -> bool:
        return not 0 <= i < len(self.L) or (self.L[i].blank and not self.L[i].protected)

    def _is_item(self, i: int) -> bool:
        m = self.markers.get(i)
        return bool(m) and (not m.weak or corroborated(i, self.markers))

    def _is_table(self, i: int) -> bool:
        L = self.L
        t = L[i].text
        if L[i].protected:
            return False
        if TABLE_ROW.match(t) and (len(cells(t)) > 1 or is_delim(t)):
            return True
        if re.match(r"^\s*\+[-=+:]{3,}\+\s*$", t):
            return True
        return ("|" in t and i + 1 < len(L) and is_delim(L[i + 1].text)
                and len(cells(t)) == len(cells(L[i + 1].text)))

    def _is_bold_heading(self, i: int) -> str | None:
        if not self.opt.bold_as_header or not self._blank(i - 1):
            return None
        title = bold_heading(self.L[i].text)
        if not title:
            return None
        j = i + 1
        while j < len(self.L) and self._blank(j):
            j += 1
        # Nothing under it: an emphasised statement, not a sub-header.
        if j >= len(self.L) or (explicit_heading(self.L[j].text) and not self.L[j].protected):
            return None
        return title

    def _setext(self, i: int) -> bool:
        if i + 1 >= len(self.L) or self.L[i + 1].protected or not self._blank(i - 1):
            return False
        m = SETEXT.match(self.L[i + 1].text)
        t = self.L[i].text.strip()
        if not m or "|" in t or IMAGE.match(t) or not any(c.isalnum() for c in t):
            return False
        return m.group(1)[0] == "=" or (len(t) <= 100 and t[-1] not in ".,;:!")

    def _starts_block(self, i: int) -> bool:
        """Can line i interrupt a paragraph?"""
        ln = self.L[i]
        t = ln.text
        if ln.protected or explicit_heading(t) or RULE.match(t) or t.lstrip().startswith(">") \
                or self._is_table(i):
            return True
        m = self.markers.get(i)
        if not m or m.options[0][0] == "b:–":
            return False
        if m.options[0][0][0] == "b" and not m.weak:
            return True
        return m.options[0][1] == (1,) and self._is_item(i) or corroborated(i, self.markers, 12)

    # -- main loop ---------------------------------------------------------
    def run(self) -> list[Block]:
        L, i = self.L, 0
        while i < len(L):
            ln = L[i]
            if self._blank(i):
                i += 1
                continue
            t = ln.text
            if ln.protected:
                i = self._protected(i)
                continue
            head = explicit_heading(t)
            if head:
                self._heading(i, i, *head)
                i += 1
            elif self._setext(i) and not self._is_item(i):
                level = 1 if L[i + 1].text.strip()[0] == "=" else 2
                self._heading(i, i + 1, level, clean_title(t))
                i += 2
            elif RULE.match(t) or SETEXT.match(t):
                self.removed.append(Removed(ln.no, "rule", t))
                i += 1
            elif title := self._is_bold_heading(i):
                self._heading(i, i, min(self.last_level + 1, 7), title, real=False)
                i += 1
            elif self._is_table(i):
                i = self._table(i)
            elif self._is_item(i):
                i = self._list(i)
            elif t.lstrip().startswith(">"):
                i = self._quote(i)
            elif re.match(r"^(?: {4}|\t)", t) and self._blank(i - 1):
                j = i
                while j + 1 < len(L) and (self._blank(j + 1) or re.match(r"^(?: {4}|\t)", L[j + 1].text)):
                    j += 1
                while self._blank(j):
                    j -= 1
                i = self._add("code", i, j)
            else:
                i = self._paragraph(i)
        return self._merge()

    def _add(self, kind: str, start: int, end: int, text: str | None = None, **kw) -> int:
        text = render(self.L[start:end + 1]) if text is None else text
        self.blocks.append(Block(kind, text, start, end, **kw))
        return end + 1

    def _heading(self, i: int, end: int, level: int, title: str, real: bool = True) -> None:
        if not title:
            self.removed.append(Removed(self.L[i].no, "junk", self.L[i].text))
            return
        if CONTINUED.search(title):
            base = CONTINUED.sub("", title).casefold()
            if any(b.type == "heading" and b.text.casefold() == base for b in self.blocks):
                self.removed.append(Removed(self.L[i].no, "continuation_label", self.L[i].text))
                self.L[i].gap = 2
                return
        if real:
            self.last_level = level
        self.blocks.append(Block("heading", title, i, end, level))

    def _protected(self, i: int) -> int:
        L = self.L
        t = L[i].text
        m = FENCE.match(t)
        j = i
        if m:
            close = re.compile(r"^\s*" + re.escape(m.group(1)[0]) + "{%d,}\\s*$" % len(m.group(1)))
            j = i + 1
            while not close.match(L[j].text):
                j += 1
            return self._add("code", i, j)
        if t.strip().startswith("$$"):
            j = i + 1
            while not L[j].text.rstrip().endswith("$$"):
                j += 1
            return self._add("math", i, j)
        if re.match(r"^\s*<table\b", t, re.I):
            depth = 0
            while True:
                depth += len(re.findall(r"<table\b", L[j].text, re.I))
                depth -= len(re.findall(r"</table\s*>", L[j].text, re.I))
                if depth <= 0 or j + 1 == len(L) or not L[j + 1].protected:
                    return self._add("table", i, j)
                j += 1
        while j + 1 < len(L) and L[j + 1].protected:      # quoted fence
            j += 1
        return self._add("code", i, j)

    def _table(self, i: int) -> int:
        L = self.L
        closed = bool(TABLE_ROW.match(L[i].text))
        rows: list[str] = []
        j = i
        while j < len(L) and not L[j].protected and not L[j].blank:
            t = L[j].text
            if rows and (explicit_heading(t) or not ("|" in t or t.lstrip().startswith("+"))):
                break
            if closed and t.lstrip().startswith("|") and not t.rstrip().endswith("|"):
                # A cell with a line break in it: glue the row back together.
                end = self._row_end(j)
                if end is not None:
                    rows.append(" ".join(x.text.strip() for x in L[j:end + 1] if not x.blank))
                    j = end + 1
                    continue
            rows.append(t)
            j += 1
        return self._add("table", i, j - 1, "\n".join(rows), rows=rows)

    def _row_end(self, j: int) -> int | None:
        for k in range(j + 1, min(j + 8, len(self.L))):
            t = self.L[k].text
            if self.L[k].protected or t.lstrip().startswith("|") and len(cells(t)) > 1 \
                    or explicit_heading(t):
                return None
            if t.rstrip().endswith("|"):
                return k
        return None

    def _quote(self, i: int) -> int:
        j = i
        while j + 1 < len(self.L) and not self._blank(j + 1) and (
                self.L[j + 1].text.lstrip().startswith(">") or not self._starts_block(j + 1)):
            j += 1
        return self._add("quote", i, j)

    def _paragraph(self, i: int) -> int:
        j = i
        while j + 1 < len(self.L) and not self._blank(j + 1) and not self._starts_block(j + 1):
            j += 1
        kind = "image" if all(IMAGE.match(x.text) for x in self.L[i:j + 1]) else "paragraph"
        return self._add(kind, i, j)

    # -- lists ---------------------------------------------------------------
    def _list(self, i: int) -> int:
        L, n = self.L, len(self.L)
        tree = Hierarchy()
        starts: list[int] = []
        last = i                                # last line that belongs to the list
        j = i
        while j < n:
            if self._blank(j):
                j += 1
                continue
            ln, t = L[j], L[j].text
            after_blank = j > i and self._blank(j - 1)
            indent = len(t[:len(t) - len(t.lstrip())].expandtabs(4))
            m = self.markers.get(j)
            if m and (not m.weak or tree.accepts(m) or corroborated(j, self.markers)):
                depth = tree.place(m, after_blank, lambda lv, at=j: self._returns(at, lv))
                if depth == 0:
                    starts.append(j)
                last = j
                j += 1
                continue
            inside = indent >= tree.stack[0].indent + 2
            if ln.protected:
                if not inside:
                    break
                while j < n and L[j].protected:
                    last, j = j, j + 1
                continue
            if explicit_heading(t) or RULE.match(t):
                break
            if not inside:
                if self._is_table(j) or t.lstrip().startswith(">"):
                    break
                if after_blank:
                    if not (interrupted(L[last + 1:j]) and continues(L[last].text, t)):
                        break
            last = j
            j += 1

        bounds = starts + [last + 1]
        if self.opt.list_mode == "list":
            bounds = [starts[0], last + 1]
        for a, b in zip(bounds, bounds[1:]):
            end = b - 1
            while self._blank(end) and end > a:
                end -= 1
            head = L[a].text
            dedent = len(head) - len(head.lstrip(" \t"))
            kind = "list" if self.opt.list_mode == "list" else "list_item"
            self._add(kind, a, end, render(L[a:end + 1], dedent))
        return last + 1

    def _returns(self, i: int, level) -> bool:
        """Does the marker style of `level` come back before the list ends?"""
        for j in range(i + 1, min(i + 200, len(self.L))):
            ln = self.L[j]
            if ln.protected or ln.blank:
                continue
            m = self.markers.get(j)
            if m:
                if abs(m.indent - level.indent) <= 1 and any(
                        k == level.kind and (not v or v[0] == level.value[0] + 1)
                        for k, v in m.options):
                    return True
            elif explicit_heading(ln.text) or (
                    self._blank(j - 1) and not ln.text[0].isspace() and not self.L[j - 1].gap):
                return False
        return False

    # -- repairs across removed noise ------------------------------------------
    def _merge(self) -> list[Block]:
        out: list[Block] = []
        for b in self.blocks:
            a = out[-1] if out else None
            if a and self._join(a, b):
                a.end = b.end
            else:
                out.append(b)
        return out

    def _join(self, a: Block, b: Block) -> bool:
        between = self.L[a.end + 1:b.start]
        gap = max((x.gap for x in between), default=GAP_NONE)
        if a.type == b.type == "table":
            if a.rows and b.rows:
                got = merge_pipe(a.rows, b.rows, gap)
                if not got:
                    return False
                a.rows, dropped = got
                a.text = "\n".join(a.rows)
                for k in dropped:
                    self.removed.append(Removed(self.L[b.start].no + k, "repeated_table_header", b.rows[k]))
                return True
            if not a.rows and not b.rows:
                got = merge_html(a.text, b.text, gap)
                if not got:
                    return False
                a.text, dropped = got
                if dropped:
                    self.removed.append(Removed(self.L[b.start].no, "repeated_table_header", dropped))
                return True
            return False
        if a.type == b.type == "paragraph" and interrupted(between):
            if continues(a.text.rsplit("\n", 1)[-1], b.text.split("\n", 1)[0]):
                a.text += "\n" + b.text
                return True
        return False
