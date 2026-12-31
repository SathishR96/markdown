"""List markers and the main-pointer / sub-pointer hierarchy."""
from __future__ import annotations

import re
from dataclasses import dataclass, field

GLYPHS = "•●○◦▪■▫□◆◇❖‣⁃·➢➤►▶✓✔✗✘§\uf0b7\uf0a7\uf0d8\uf0fc\uf076"
SUB_GLYPHS = set("○◦▪■▫□⁃o–\uf0a7")

_BULLET = re.compile(rf"^([ \t]*)(?:([-*+–o])[ \t]+|([{GLYPHS}])[ \t]*)(\S.*)$")
_NUMBER = re.compile(r"^([ \t]*)(\(?)(\d{1,3})\\?([.)])[ \t]+(\S.*)$")
_DOTTED = re.compile(r"^([ \t]*)(\d{1,3}(?:\.\d{1,3})+)\\?[.)]?[ \t]+(\S.*)$")
_LETTER = re.compile(r"^([ \t]*)(\(?)([A-Za-z]|[ivxlc]{2,7}|[IVXLC]{2,7})\\?([.)])[ \t]+(\S.*)$")
_ROMAN = re.compile(r"^(?:xc|xl|l?x{0,3})(?:ix|iv|v?i{0,3})$")


@dataclass
class Marker:
    indent: int
    # Possible readings, best first: "i." is roman 1 or letter 9.
    options: list[tuple[str, tuple[int, ...]]]
    # Weak markers ("A. Smith", "3.5 million") need a neighbour to be believed.
    weak: bool = False
    body: str = ""


@dataclass
class Level:
    indent: int
    kind: str
    value: tuple[int, ...]
    child_kinds: frozenset[str] = frozenset()   # styles seen one level down


def _width(ws: str) -> int:
    return len(ws.expandtabs(4))


def _roman(s: str) -> int:
    vals = {"i": 1, "v": 5, "x": 10, "l": 50, "c": 100}
    nums = [vals[c] for c in s]
    return sum(-a if b > a else a for a, b in zip(nums, nums[1:] + [0]))


def parse_marker(text: str, nested: bool = False) -> Marker | None:
    m = _BULLET.match(text)
    if m:
        glyph, body = m.group(2) or m.group(3), m.group(4)
        indent = _width(m.group(1))
        if glyph in "-*+" and not nested:
            # Converters often write "- • text", "- 1. text", "- a) text"
            inner = parse_marker(body, nested=True)
            if inner and not inner.weak and inner.options[0][0] not in ("b:-", "b:*", "b:+"):
                return Marker(indent, inner.options, body=inner.body)
        return Marker(indent, [("b:" + glyph, ())], weak=glyph in "o–", body=body)
    m = _NUMBER.match(text)
    if m:
        return Marker(_width(m.group(1)), [("n:" + m.group(2) + m.group(4), (int(m.group(3)),))],
                      body=m.group(5))
    m = _DOTTED.match(text)
    if m:
        value = tuple(int(x) for x in m.group(2).split("."))
        return Marker(_width(m.group(1)), [(f"d:{len(value)}", value)], weak=True, body=m.group(3))
    m = _LETTER.match(text)
    if m:
        raw, delim = m.group(3), m.group(2) + m.group(4)
        case = "l" if raw.islower() else "u"
        opts = []
        if _ROMAN.match(raw.lower()):
            opts.append((f"r{case}:{delim}", (_roman(raw.lower()),)))
        if len(raw) == 1:
            letter = (f"a{case}:{delim}", (ord(raw.lower()) - 96,))
            opts.insert(1 if raw.lower() == "i" else 0, letter)
        if not opts:
            return None
        weak = (case == "u" and delim == ".") or opts[0][1] != (1,)
        return Marker(_width(m.group(1)), opts, weak=weak, body=m.group(5))
    return None


def _next_to(a: tuple[str, tuple[int, ...]], b: tuple[str, tuple[int, ...]]) -> bool:
    """Is reading `b` the one right after (or first child of) reading `a`?"""
    (ka, va), (kb, vb) = a, b
    if ka[0] == "d" and kb[0] == "d":
        return (len(va) == len(vb) and va[:-1] == vb[:-1] and vb[-1] == va[-1] + 1) \
            or vb == va + (1,)
    if ka != kb:
        return False
    return not va or vb[0] == va[0] + 1


def corroborated(i: int, markers: dict[int, Marker], reach: int = 80) -> bool:
    """A weak marker counts as a list item only if a neighbour carries on its count."""
    me = markers[i]
    for j in range(i - reach, i + reach + 1):
        other = markers.get(j)
        if j == i or other is None:
            continue
        a, b = (me, other) if j > i else (other, me)
        if any(_next_to(x, y) for x in a.options for y in b.options):
            return True
    return False


class Hierarchy:
    """Assigns a depth to each item. Uses indentation when there is any, and
    marker style (1. > a. > i., • > o, 1 > 1.1) when the converter flattened it."""

    def __init__(self) -> None:
        self.stack: list[Level] = []

    def accepts(self, m: Marker) -> bool:
        """Does a weak marker fit what is already open?"""
        for lv in self.stack:
            for kind, value in m.options:
                if _next_to((lv.kind, lv.value), (kind, value)):
                    return True
                if kind[0] == "d" and lv.value and value[:len(lv.value)] == lv.value \
                        and len(value) > len(lv.value) and lv.kind[0] in "nd":
                    return True
        return m.options[0][0] == "b:o" and bool(self.stack)

    def _reading(self, m: Marker) -> tuple[str, tuple[int, ...]]:
        for lv in reversed(self.stack):
            for opt in m.options:
                if opt[1] and _next_to((lv.kind, lv.value), opt):
                    return opt
        return m.options[0]

    def place(self, m: Marker, after_blank: bool, parent_returns) -> int:
        """Depth of the item (0 = main pointer). `parent_returns(level)` tells
        whether the level's marker style shows up again later in the list."""
        kind, value = self._reading(m)
        st = self.stack

        def push(depth: int) -> int:
            seen = st[depth].child_kinds if depth < len(st) and st[depth].kind == kind \
                else frozenset()
            del st[depth:]
            if st:
                st[-1].child_kinds |= {kind}
            st.append(Level(m.indent, kind, value, seen))
            return depth

        if not st:
            return push(0)

        if kind[0] == "d":                       # 1 > 1.1 > 1.1.1
            for d in range(len(st) - 1, -1, -1):
                lv = st[d]
                if lv.kind[0] in "nd" and len(lv.value) < len(value) \
                        and value[:len(lv.value)] == lv.value:
                    return push(d + 1)
                if lv.kind == kind:
                    return push(d)
            return push(0)

        depth = len(st)
        while depth and st[depth - 1].indent > m.indent + 1:
            depth -= 1
        if depth == 0:
            return push(0)
        top = st[depth - 1]
        if m.indent >= top.indent + 2:
            return push(depth)

        for d in range(depth - 1, -1, -1):       # sibling of an open level
            if st[d].kind == kind and abs(st[d].indent - m.indent) <= 1:
                return push(d)

        # New marker style at the same indent: sub-pointer or a new list?
        ordered_top = top.kind[0] != "b"
        returns = parent_returns(top)
        if kind[0] == "b" and ordered_top:
            child = returns or kind in top.child_kinds or not after_blank
        elif kind[0] == "b":
            child = returns or (kind[2:] in SUB_GLYPHS and top.kind[2:] not in SUB_GLYPHS)
        else:
            child = value == (1,) and (returns or (ordered_top and kind[:2] != top.kind[:2]))
        if child:
            return push(depth)
        while depth and abs(st[depth - 1].indent - m.indent) <= 1:
            depth -= 1
        return push(depth)
