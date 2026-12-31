"""Shared types, patterns and small text helpers."""
from __future__ import annotations

import re
from dataclasses import dataclass, field

# How a line that is now blank came to be blank.
GAP_NONE, GAP_NOISE, GAP_PAGE = 0, 1, 2


@dataclass
class Line:
    no: int                  # 1-based line number in the source
    text: str
    protected: bool = False  # code / math / HTML table: never noise-filtered
    gap: int = GAP_NONE

    @property
    def blank(self) -> bool:
        return not self.text.strip()


@dataclass
class Removed:
    line: int
    reason: str
    text: str


@dataclass
class Options:
    # "item": each main pointer, with all its sub-pointers, is one content.
    # "list": the whole list is one content.
    list_mode: str = "item"
    # Treat a stand-alone **bold line** as a sub-header.
    bold_as_header: bool = True
    # Extra regexes; an unprotected line that matches one (re.search) is noise.
    noise_patterns: list[str] = field(default_factory=list)

    def __post_init__(self) -> None:
        if self.list_mode not in ("item", "list"):
            raise ValueError("list_mode must be 'item' or 'list'")
        if isinstance(self.noise_patterns, str):
            raise TypeError("noise_patterns must be a list of regex strings")


ATX = re.compile(r"^ {0,3}(#{1,6})(?:[ \t]+(.*)|)$")
ATX_TIGHT = re.compile(r"^ {0,3}(#{2,6})([^\s#].*)$")      # "##Title"
HTML_HEADING = re.compile(r"^\s*<h([1-6])\b[^>]*>(.*?)</h\1>\s*$", re.I)
SETEXT = re.compile(r"^ {0,3}(=+|-{2,})\s*$")
RULE = re.compile(r"^ {0,3}(?:(?:-[ \t]*){3,}|(?:\*[ \t]*){3,}|(?:_[ \t]*){3,})$")
BOLD_LINE = re.compile(r"^(\*\*|__)(?=\S)((?:(?!\1).)+)(?<=\S)\1:?\s*$")
CAPTION = re.compile(r"^(?:table|figure|fig\.?|exhibit|chart)\s+[\dA-Z]", re.I)
CONTINUED = re.compile(
    r"\s*[-–—:]?\s*[(\[]?\s*(?:continued|cont[’']?d\.?|cont\.)\s*[)\]]?\s*$", re.I)
TABLE_ROW = re.compile(r"^\s*\|.*\|\s*$")


def clean_title(text: str) -> str:
    """Heading text without markdown decoration."""
    text = re.sub(r"\s+#+\s*$", "", text)
    text = re.sub(r"\s*\{[#.][^}]*\}\s*$", "", text)
    text = re.sub(r"</?(?:a|span|b|strong|i|em|u|font|br)\b[^>]*>", "", text, flags=re.I)
    text = text.strip()
    for mark in ("***", "**", "__", "*", "_"):
        n = len(mark)
        if len(text) > 2 * n and text.startswith(mark) and text.endswith(mark) \
                and mark not in text[n:-n]:
            text = text[n:-n].strip()
    text = re.sub(r"\*\*(.+?)\*\*", r"\1", text)
    return re.sub(r"\\([\\`*_{}\[\]()#+\-.!|])", r"\1", text).strip()


def explicit_heading(text: str) -> tuple[int, str] | None:
    """ATX or single-line HTML heading as (level, title)."""
    m = ATX.match(text) or ATX_TIGHT.match(text)
    if m:
        title = m.group(2) or ""
        return len(m.group(1)), "" if not title.strip("# \t") else clean_title(title)
    m = HTML_HEADING.match(text)
    if m:
        return int(m.group(1)), clean_title(m.group(2))
    return None


def bold_heading(text: str) -> str | None:
    """Title of a line that is entirely bold and reads like a sub-header."""
    m = BOLD_LINE.match(text.rstrip())
    if not m:
        return None
    title = clean_title(m.group(2))
    if (not any(c.isalnum() for c in title) or len(title) > 120
            or len(title.split()) > 15 or title[-1] in ".,;!" or CAPTION.match(title)):
        return None
    return title


def plain(text: str) -> str:
    """Rough visible text: links, emphasis, tags and heading marks removed."""
    text = re.sub(r"^\s*#{1,6}\s*", "", text)
    text = re.sub(r"!?\[([^\]]*)\]\([^)]*\)", r"\1", text)
    text = re.sub(r"<[^>]+>", "", text)
    return re.sub(r"[*_`\\]", "", text).strip()


_CONNECTORS = {"and", "or", "the", "a", "an", "of", "to", "in", "for", "with",
               "by", "on", "at", "from", "that", "which", "is", "are", "as"}


def continues(prev: str, nxt: str) -> bool:
    """Does `nxt` look like the rest of a sentence that `prev` left open?"""
    prev = plain(prev).rstrip("\"'”’)] ")
    nxt = plain(nxt).lstrip("\"'“‘([ ")
    if not prev or not nxt or prev[-1] in ".!?:;。！？।":
        return False
    first = nxt[0]
    if first.islower() or prev[-1] in ",-–":
        return True
    if prev.split()[-1].lower() in _CONNECTORS:
        return True
    # Scripts without letter case (Tamil, Hindi, Chinese...)
    return first.isalpha() and not first.isupper() and len(prev) > 40


def interrupted(between: list[Line]) -> bool:
    """Did removed noise (rather than the author's blank line) cause this break?
    Page furniture is normally set off by blank lines; other junk is not."""
    gap = max((x.gap for x in between), default=GAP_NONE)
    return gap == GAP_PAGE or (gap == GAP_NOISE and all(x.gap for x in between))


def render(lines: list[Line], dedent: int = 0) -> str:
    """Original text of `lines`, minus the holes that noise removal left."""
    out: list[str] = []
    pending = 0
    hole = False
    for ln in lines:
        if ln.blank and not ln.protected:
            pending += 1
            hole = hole or bool(ln.gap)
            continue
        if out and pending and not hole:
            out.extend([""] * pending)
        pending, hole = 0, False
        lead = len(ln.text) - len(ln.text.lstrip(" \t"))
        out.append(ln.text[min(dedent, lead):])
    return "\n".join(out)
