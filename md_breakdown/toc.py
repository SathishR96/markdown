"""Table-of-contents removal. A TOC title alone is never enough: the lines under
it must also look like TOC entries, so a real "Contents" section survives."""
from __future__ import annotations

import re

from .common import SETEXT, TABLE_ROW, Line, bold_heading, explicit_heading, plain
from .lists import parse_marker

TITLE = re.compile(
    r"^(?:\d+\.?\s*)?(?:(?:table|list) of contents?|contents|toc|index|in this (?:document|article|page)"
    r"|on this page|(?:list|table) of (?:figures|tables|illustrations|appendices|exhibits)"
    r"|inhaltsverzeichnis|table des mati[eè]res|[ií]ndice|sommaire)"
    r"\s*(?:[(\[]?\s*(?:continued|cont[’']?d\.?)\s*[)\]]?)?\s*:?$", re.I)
PLACEHOLDER = re.compile(r"^\s*(?:\[\[?_?TOC_?\]?\]|\$\{toc\}|\{:toc\}|@\[toc\].*)\s*$", re.I)
_PAGE = r"(?:\d{1,4}|[ivxlc]{1,7}|[A-Z]-?\d{1,3})"
LEADER = re.compile(rf"(?:(?:\.\s?){{4,}}|…[\s.…]*|(?:·\s?){{4,}})\s*{_PAGE}?\s*$", re.I)
TRAILING = re.compile(rf"^(.*[^\W\d_].*?)(?:\s+|\t){_PAGE}$")
ANCHOR = re.compile(rf"^\[.+\]\(#[^)]*\)[\s.…|]*{_PAGE}?$")


def norm(text: str) -> str:
    text = LEADER.sub("", plain(text))
    text = re.sub(r"^\s*(?:(?:section|chapter|part)\s+)?(?:\d+(?:\.\d+)*|[ivxlc]+|[a-z])[.):]?\s+(?=\S)",
                  "", text, flags=re.I)
    return re.sub(r"[\W_]+", "", text).casefold()


def _body(text: str) -> str:
    m = parse_marker(text)
    return (m.body if m else text).strip().strip("*_ ")


class TocFinder:
    def __init__(self, lines: list[Line], drop):
        self.lines, self.drop = lines, drop
        self.last_heading: dict[str, int] = {}
        for i, ln in enumerate(lines):
            if self._is_heading(i) and (key := norm(ln.text)):
                self.last_heading[key] = i

    def _is_heading(self, i: int) -> bool:
        ln = self.lines[i]
        if ln.protected or ln.blank:
            return False
        if explicit_heading(ln.text) or bold_heading(ln.text):
            return True
        nxt = self.lines[i + 1] if i + 1 < len(self.lines) else None
        return bool(nxt and SETEXT.match(nxt.text) and not nxt.protected
                    and not parse_marker(ln.text) and "|" not in ln.text)

    def _next(self, i: int) -> int | None:
        return next((j for j in range(i + 1, len(self.lines)) if not self.lines[j].blank), None)

    def _later(self, text: str, i: int) -> bool:
        key = norm(text)
        return bool(key) and self.last_heading.get(key, -1) > i

    def _strength(self, i: int) -> str:
        """'hard' / 'soft' evidence, 'weak' filler, or '' = not part of a TOC."""
        ln = self.lines[i]
        text = ln.text
        if TABLE_ROW.match(text):
            cells = [c.strip() for c in text.strip().strip("|").split("|")]
            filled = [c for c in cells if c]
            if not filled or all(re.fullmatch(r":?-+:?", c) for c in filled):
                return "weak"
            if any(ANCHOR.match(c) for c in filled) or any(LEADER.search(c) for c in filled) \
                    or any(self._later(c, i) for c in filled):
                return "hard"
            if len(filled) > 1 and re.fullmatch(_PAGE, plain(filled[-1])):
                return "soft"
            return "weak"
        body = _body(text)
        visible = plain(body)
        trail = TRAILING.match(visible)
        if explicit_heading(text):
            if LEADER.search(visible):
                return "hard"
            if trail and not self._later(text, i) and self._later(trail.group(1), i):
                return "hard"
            nxt = self._next(i)
            if self._later(text, i) and nxt is not None and explicit_heading(self.lines[nxt].text):
                return "hard"
            return ""
        if LEADER.search(visible) or ANCHOR.match(body) or self._later(visible, i) \
                or (trail and self._later(trail.group(1), i)):
            return "hard"
        if bold_heading(text):
            return ""
        if trail and len(visible) <= 160 and visible.count(". ") <= 1:
            return "soft"
        if len(visible) <= 90 and visible[-1:] not in tuple(".;:?!,"):
            return "weak"
        return ""

    def run(self) -> None:
        L, i = self.lines, 0
        while i < len(L):
            ln = L[i]
            if ln.protected or ln.blank:
                i += 1
                continue
            if PLACEHOLDER.match(ln.text):
                self.drop(i, "toc")
            elif len(ln.text) < 80 and TITLE.match(plain(ln.text).strip(" :-")):
                end = self._titled(i)
                if end is not None:
                    self._erase(i, end)
                    i = end
            else:
                end = self._untitled(i)
                if end is not None:
                    self._erase(i, end)
                    i = end
            i += 1

    def _erase(self, start: int, end: int) -> None:
        for j in range(start, end + 1):
            self.drop(j, "toc")
            self.lines[j].protected = False

    def _titled(self, i: int) -> int | None:
        L = self.lines
        is_index = plain(L[i].text).casefold().startswith("index")
        hard = soft = total = run = 0
        last = last_total = None
        j = i + 1
        if j < len(L) and SETEXT.match(L[j].text):
            j += 1
        while j < len(L):
            ln = L[j]
            if ln.blank:
                j += 1
                continue
            if ln.protected:
                end = self._html_toc(j)
                if end is None:
                    break
                hard += 2
                total += 2
                last, last_total, j = end, total, end + 1
                continue
            kind = "weak" if TITLE.match(plain(ln.text)) else self._strength(j)
            if not kind:
                break
            total += 1
            if kind == "weak":
                run += 1
                if run > 3:
                    break
            else:
                run = 0
                hard += kind == "hard"
                soft += kind == "soft"
                last, last_total = j, total
            j += 1
        if last is None:
            return None
        strong = hard + soft
        if strong < 0.5 * last_total or not (strong >= 2 or hard):
            return None
        # "Index" may be a book index, and "Item 12" lists may be real content.
        if hard == 0 and (is_index or strong < 3):
            return None
        return last

    def _html_toc(self, i: int) -> int | None:
        L = self.lines
        if not re.match(r"^\s*<table\b", L[i].text, re.I):
            return None
        end = i
        while end + 1 < len(L) and L[end + 1].protected \
                and not re.search(r"</table\s*>\s*$", L[end].text, re.I):
            end += 1
        blob = " ".join(ln.text for ln in L[i:end + 1])
        rows = re.findall(r"<tr\b.*?</tr\s*>", blob, re.I | re.S)
        hits = 0
        for row in rows:
            cells = [plain(c) for c in re.findall(r"<t[dh]\b[^>]*>(.*?)</t[dh]\s*>", row, re.I | re.S)]
            cells = [c for c in cells if c]
            hits += bool(cells and (re.fullmatch(_PAGE, cells[-1])
                                    or any(self._later(c, end) for c in cells)))
        return end if rows and hits >= max(2, 0.5 * len(rows)) else None

    def _untitled(self, i: int) -> int | None:
        """Three or more entries in a row with dot leaders or in-page links."""
        L = self.lines

        def entry(j: int) -> bool:
            if L[j].protected:
                return False
            body = _body(re.sub(r"^\s*#{1,6}\s+", "", L[j].text))
            m = LEADER.search(plain(body))
            return bool((m and re.search(r"\w\s*$", m.group(0)) and plain(body)[:m.start()].strip())
                        or ANCHOR.match(body))

        if not entry(i):
            return None
        count, links, last, j = 1, bool(ANCHOR.match(_body(L[i].text))), i, i + 1
        while j < len(L):
            if not L[j].blank:
                if not entry(j):
                    break
                count, last = count + 1, j
            j += 1
        if count < 3 or (links and count < 5 and i > 0.3 * len(L)):
            return None
        return last
