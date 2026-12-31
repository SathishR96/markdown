"""Line-level clean-up: artefacts, page markers, running headers/footers, junk."""
from __future__ import annotations

import re
from collections import defaultdict

from .common import (CAPTION, CONTINUED, GAP_NOISE, GAP_PAGE, RULE, SETEXT, TABLE_ROW,
                     Line, Options, Removed, explicit_heading, plain)
from .lists import parse_marker

FENCE = re.compile(r"^\s*(?:>\s*)*(`{3,}|~{3,})(.*)$")

PAGE_BREAK = re.compile(
    r"""^\s*(?:
        <!--\s*(?:page\s*[-_]?\s*(?:break|number|header|footer|\d+)|pagebreak|new\s*page)\b.*?-->
      | \{\d+\}-{5,}                                   # marker
      | \\(?:pagebreak|newpage|clearpage)\b(?:\{\})?
      | <(div|p|br|hr)\b[^>]*page-break[^>]*>(?:\s*</\1>)?
      | -{3,}\s*(?:page\s*break|end\s+of\s+page(?:\s*\d+)?)\s*-{3,}
    )\s*$""", re.I | re.X)

PAGE_NUMBER = re.compile(
    r"""^(?:
        [\[(]?\s*(?:page|pg\.?)\s*[|:\-]?\s*\d{1,4}(?:\s*(?:of|/)\s*\d{1,4})?\s*[\])]?
      | [-–—]+\s*(?:page\s*)?\d{1,4}(?:\s*(?:of|/)\s*\d{1,4})?\s*[-–—]+
      | \d{1,4}\s*\|\s*page
      | \d{1,4}\s+of\s+\d{1,4}
    )$""", re.I | re.X)
BARE_NUMBER = re.compile(r"^(\d{1,4})(?:\s*/\s*\d{1,4})?$")

BOILERPLATE = re.compile(
    r"confidential|proprietary|all rights reserved|©|\(c\)\s*\d{4}|copyright"
    r"|internal use only|do not (?:copy|distribute)|^\W*draft\W*$|^\W*watermark\W*$", re.I)
# "Step 1", "Step 2" on successive pages count up like page numbers but are content
COUNTED_LABEL = re.compile(
    r"^(?:step|phase|stage|part|section|chapter|article|clause|question|q|item|task|day|week"
    r"|module|lesson|unit|exercise|example|case|option|level|appendix|annex|schedule|note"
    r"|table|figure|fig|exhibit)\b", re.I)
BACK_LINK = re.compile(r"^\W*\[[^\]]*(?:back to top|return to top|back to (?:the )?"
                       r"(?:table of )?contents)[^\]]*\]\(#[^)]*\)\W*$", re.I)
ONLY_TAGS = re.compile(
    r"^\s*(?:</?(?:div|p|br|center|span|a|font|section|article|header|footer|hr)\b[^>]*>\s*)+$",
    re.I)
EMPTY_ANCHOR = re.compile(r"<(a|span)\b[^>]*\b(?:id|name)\s*=[^>]*>\s*</\1>", re.I)
INVISIBLE = re.compile("[\u200b\u2060\ufeff\u00ad\x00-\x08\x0b\x0e-\x1f\x7f]")
CID = re.compile(r"\(cid:\d+\)")


class Cleaner:
    def __init__(self, options: Options):
        self.options = options
        self.removed: list[Removed] = []
        self.lines: list[Line] = []

    # -- helpers ---------------------------------------------------------
    def drop(self, i: int, reason: str, gap: int = GAP_NOISE) -> None:
        ln = self.lines[i]
        if not ln.blank:
            self.removed.append(Removed(ln.no, reason, ln.text))
        ln.text, ln.gap = "", max(ln.gap, gap)

    def _open(self):
        """Indexes of non-blank lines that noise rules may touch."""
        return [i for i, ln in enumerate(self.lines) if not ln.protected and not ln.blank]

    def _standalone(self, i: int) -> bool:
        L = self.lines
        return (i == 0 or L[i - 1].blank) and (i + 1 == len(L) or L[i + 1].blank)

    # -- pipeline --------------------------------------------------------
    def run(self, markdown: str) -> list[Line]:
        self._load(markdown)
        self._front_matter()
        self._protect()
        self._comments_and_artifacts()
        self._pages()
        self._junk()
        return self.lines

    def _load(self, markdown: str) -> None:
        text = markdown.replace("\r\n", "\n").replace("\r", "\n")
        for no, raw in enumerate(text.split("\n"), 1):
            parts = raw.split("\f")
            for k, part in enumerate(parts):
                if k:
                    self.lines.append(Line(no, "", gap=GAP_PAGE))
                self.lines.append(Line(no, part.rstrip()))
        if self.lines:
            self.lines[0].text = self.lines[0].text.lstrip("\ufeff")

    def _front_matter(self) -> None:
        L = self.lines
        if not L or L[0].text.strip() != "---":
            return
        for end in range(1, min(len(L), 200)):
            if L[end].text.strip() in ("---", "..."):
                body = [ln.text for ln in L[1:end] if not ln.blank]
                if body and re.match(r"^[\w.-]+\s*:(\s|$)", body[0]) and all(
                        re.match(r"^([\w.\- ]+:(\s|$)|\s|-\s|#)", t) for t in body):
                    for i in range(end + 1):
                        self.drop(i, "front_matter")
                return

    def _protect(self) -> None:
        """Mark fenced code, $$ math and HTML tables. Unclosed ones stay open text,
        so a stray fence cannot swallow the rest of the document."""
        L, i, n = self.lines, 0, len(self.lines)
        no_close: set[str] = set()
        table_end = self._table_ends()
        while i < n:
            t = L[i].text
            end = None
            m = FENCE.match(t)
            if m and not (m.group(1)[0] == "`" and "`" in m.group(2)):
                mark = m.group(1)
                if mark not in no_close:
                    close = re.compile(r"^\s*(?:>\s*)*" + re.escape(mark[0]) +
                                       "{%d,}\\s*$" % len(mark))
                    end = next((j for j in range(i + 1, n) if close.match(L[j].text)), None)
                    if end is None:
                        no_close.add(mark)
                if end is None:
                    self.drop(i, "unclosed_fence")
            elif t.strip().startswith("$$") and "$$" not in t.strip()[2:]:
                end = next((j for j in range(i + 1, min(n, i + 60))
                            if L[j].text.rstrip().endswith("$$")), None)
            elif re.match(r"^\s*<table\b", t, re.I):
                end = table_end.get(i)
            if end is not None:
                for j in range(i, end + 1):
                    L[j].protected = True
                i = end
            i += 1

    def _table_ends(self) -> dict[int, int]:
        """Line of the closing tag for the first <table> opened on each line."""
        ends: dict[int, int] = {}
        stack: list[tuple[int, bool]] = []
        for i, ln in enumerate(self.lines):
            first = True
            for tag in re.finditer(r"<(/?)table\b", ln.text, re.I):
                if not tag.group(1):
                    stack.append((i, first))
                    first = False
                elif stack:
                    at, is_first = stack.pop()
                    if is_first:
                        ends[at] = i
        return ends

    def _comments_and_artifacts(self) -> None:
        L = self.lines
        last_close = max((j for j, ln in enumerate(L) if "-->" in ln.text), default=-1)
        extra = [re.compile(p) for p in self.options.noise_patterns]
        i = 0
        while i < len(L):
            ln = L[i]
            if ln.protected or ln.blank:
                i += 1
                continue
            if any(p.search(ln.text) for p in extra):
                self.drop(i, "custom_pattern")
            elif PAGE_BREAK.match(ln.text):
                self.drop(i, "page_marker", GAP_PAGE)
            elif ln.text.lstrip().startswith("<!--") and "-->" not in ln.text:
                end = next((j for j in range(i + 1, last_close + 1) if "-->" in L[j].text), None)
                if end is None:
                    self.drop(i, "comment")
                else:
                    tail = L[end].text.split("-->", 1)[1]
                    for j in range(i, end + 1):
                        self.drop(j, "comment")
                    if tail.strip():
                        L[end].text = tail
                    i = end
            else:
                new = ln.text
                if "`" not in new:
                    new = re.sub(r"<!--.*?-->", "", new)
                    new = EMPTY_ANCHOR.sub("", new)
                new = CID.sub("", INVISIBLE.sub("", new)).replace("\ufffd", "").rstrip()
                if new != ln.text:
                    if new.strip():
                        ln.text = new
                    else:
                        self.drop(i, "artifact")
            i += 1

    # -- running headers / footers ---------------------------------------
    def _pages(self) -> None:
        L = self.lines
        # 1. explicit page numbers ("Page 3 of 9", "- 3 -")
        for i in self._open():
            if PAGE_NUMBER.match(plain(L[i].text)):
                self.drop(i, "page_number", GAP_PAGE)
        # 2. bare numbers that count upwards through the document
        bare = [(i, int(m.group(1))) for i in self._open()
                if self._standalone(i) and (m := BARE_NUMBER.match(L[i].text.strip(" *_")))]
        for i in _longest_count(bare):
            self.drop(i, "page_number", GAP_PAGE)

        # 3. lines next to a page boundary
        tops: dict[int, int] = {}      # line index -> page
        bottoms: dict[int, int] = {}
        page, i, n = 0, 0, len(L)
        self._edge(-1, 1, tops, 0)
        while i < n:
            if L[i].gap == GAP_PAGE:
                j = i
                while j + 1 < n and L[j + 1].blank:   # one boundary, many markers
                    j += 1
                self._edge(i, -1, bottoms, page)
                page += 1
                self._edge(j, 1, tops, page)
                i = j
            i += 1
        self._edge(n, -1, bottoms, page)

        if page:
            for zone in (tops, bottoms):
                for i in zone:
                    if not L[i].blank and BARE_NUMBER.match(L[i].text.strip(" *_")):
                        self.drop(i, "page_number", GAP_PAGE)
                self._running(zone, page + 1)

        # 4. repeated legal boilerplate / watermarks anywhere
        seen: dict[str, list[int]] = defaultdict(list)
        for i in self._open():
            t = plain(L[i].text)
            if len(t) <= 160 and BOILERPLATE.search(t) and self._standalone(i) \
                    and not explicit_heading(L[i].text) and not _structural(L[i].text):
                seen[_page_key(t)[0]].append(i)
        for idx in seen.values():
            if len(idx) > 1:
                for i in idx:
                    self.drop(i, "header_footer", GAP_PAGE)

    def _edge(self, start: int, step: int, zone: dict[int, int], page: int) -> None:
        """Record up to three text lines next to a page boundary."""
        i, found = start + step, 0
        while 0 <= i < len(self.lines) and found < 3:
            ln = self.lines[i]
            if ln.protected or _structural(ln.text):
                return
            if ln.gap == GAP_PAGE and found:
                return
            if not ln.blank and not RULE.match(ln.text):
                zone.setdefault(i, page)
                found += 1
            i += step

    def _running(self, zone: dict[int, int], pages: int) -> None:
        groups: dict[tuple, list[tuple[int, int, int | None]]] = defaultdict(list)
        for i, page in zone.items():
            text = self.lines[i].text
            if self.lines[i].blank or len(text) > 160:
                continue
            if explicit_heading(text):
                groups[("h", plain(text).casefold())].append((i, page, None))
            else:
                key, num = _page_key(plain(text))
                groups[("t", key)].append((i, page, num))
        for (kind, key), hits in groups.items():
            hits.sort()
            distinct = len({p for _, p, _ in hits})
            if kind == "h":
                # A running title: keep the first one, it is a real heading.
                if distinct >= 3 and distinct >= 0.4 * pages:
                    for i, _, _ in hits[1:]:
                        self.drop(i, "header_footer", GAP_PAGE)
                continue
            nums = [x for _, _, x in hits if x is not None]
            if nums and len(set(nums)) > 1:
                if distinct < 3 or COUNTED_LABEL.match(key) or any(b <= a for a, b in zip(nums, nums[1:])):
                    continue
            if distinct >= (2 if pages <= 3 else 3):
                for i, _, _ in hits:
                    self.drop(i, "header_footer", GAP_PAGE)

    # -- junk --------------------------------------------------------------
    def _junk(self) -> None:
        L = self.lines
        for i in self._open():
            t = L[i].text
            if BACK_LINK.match(t):
                self.drop(i, "navigation")
            elif ONLY_TAGS.match(t):
                self.drop(i, "layout_html")
            elif CAPTION.match(plain(t)) and CONTINUED.search(plain(t)) and len(t) < 160:
                self.drop(i, "continuation_label", GAP_PAGE)
            elif _is_junk(t):
                if SETEXT.match(t) or RULE.match(t):
                    continue               # the block parser decides
                self.drop(i, "junk")


def _structural(text: str) -> bool:
    return bool(TABLE_ROW.match(text) or parse_marker(text) or text.lstrip().startswith(">"))


def _page_key(text: str) -> tuple[str, int | None]:
    """Text with its page number masked, and that number."""
    text = re.sub(r"\s+", " ", text).casefold()
    m = (re.search(r"\bpage\s*[|:]?\s*(\d{1,4})(?:\s*(?:of|/)\s*\d{1,4})?", text)
         or re.search(r"(?<![\d.,/-])(\d{1,4})$", text) or re.match(r"(\d{1,4})(?=\s*[|\-–—])", text))
    if not m:
        return text, None
    return text[:m.start()] + "#" + text[m.end():], int(m.group(1))


def _longest_count(items: list[tuple[int, int]]) -> list[int]:
    """Longest run of numbers rising by 1 or 2; empty if shorter than three."""
    best: dict[int, list[int]] = {}
    top: list[int] = []
    for i, v in items:
        prev = max((best.get(v - 1, []), best.get(v - 2, [])), key=len)
        chain = prev + [i]
        if len(chain) >= len(best.get(v, [])):
            best[v] = chain
        if len(chain) > len(top):
            top = chain
    return top if len(top) >= 3 else []


def _is_junk(text: str) -> bool:
    t = text.strip()
    if TABLE_ROW.match(t) or t.startswith("$") or t.startswith("![") or t == ">":
        return False
    if re.match(r"^\+[-=+:]+\+$", t):              # grid-table border
        return False
    if re.fullmatch(r"\|?\s*:?-+:?\s*(\|\s*:?-+:?\s*)+\|?", t):
        return False                               # table delimiter row
    if re.fullmatch(r"#{1,6}", t):
        return True
    if re.search(r"`[^`]+`", t):
        return False                               # inline code may be all symbols
    # Markdown's own marks ("####", "**") say nothing about the text
    solid = re.sub(r"\s", "", plain(t)) or re.sub(r"\s", "", t)
    alnum = sum(c.isalnum() for c in solid)
    if not alnum:
        return True
    if len(solid) >= 5 and len(set(solid)) == 1:
        return True                                # "xxxxxxx"
    # OCR debris: mostly symbols and not one real word
    return (len(solid) >= 5 and alnum / len(solid) < 0.4
            and not re.search(r"[^\W\d_]{3,}", t) and "`" not in t and "](" not in t)
