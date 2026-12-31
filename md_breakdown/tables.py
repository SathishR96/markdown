"""Table parsing helpers and cross-page merging."""
from __future__ import annotations

import re

from .common import GAP_PAGE, plain

DELIM = re.compile(r"^\s*\|?\s*:?-+:?\s*(?:\|\s*:?-+:?\s*)*\|?\s*$")
_TR = re.compile(r"<tr\b.*?</tr\s*>", re.I | re.S)
_CELL = re.compile(r"<t[dh]\b([^>]*)>(.*?)</t[dh]\s*>", re.I | re.S)


def is_delim(text: str) -> bool:
    return "|" in text and "-" in text and bool(DELIM.match(text))


def cells(row: str) -> list[str]:
    row = row.strip()
    # A pipe inside `code` or after a backslash does not split cells.
    row = re.sub(r"`[^`]*`", lambda m: m.group(0).replace("|", "\0"), row)
    row = row.replace("\\|", "\0")
    row = row[1:] if row.startswith("|") else row
    row = row[:-1] if row.endswith("|") else row
    return [c.strip().replace("\0", "|") for c in row.split("|")]


def _norm(row: list[str]) -> list[str]:
    return [re.sub(r"\s+", " ", plain(CONT.sub("", c))).casefold() for c in row]


CONT = re.compile(r"\s*\((?:continued|cont[’']?d\.?)\)\s*", re.I)


def _numeric(cell: str) -> bool:
    c = plain(cell)
    return any(ch.isdigit() for ch in c) and not re.search(r"[^\W\d_]{4,}", c)


def _same_table(head_a: list[str], body_a: list[list[str]], first_b: list[str]) -> bool:
    """Is B's top row (promoted to a header by the converter) really data of A?"""
    if not any(first_b):
        return True
    for col, cell in enumerate(first_b):
        data = [r[col] for r in body_a if col < len(r) and r[col]]
        if not data or not cell:
            continue
        numeric = sum(map(_numeric, data)) >= 0.7 * len(data)
        if numeric and not _numeric(cell) and re.search(r"[^\W\d_]{3,}", plain(cell)):
            return False       # text above a number column: a header, so a new table
    return True


def merge_pipe(a: list[str], b: list[str], gap: int) -> tuple[list[str], list[int]] | None:
    """Merge table rows of B into A. Returns (rows, indexes of B rows dropped)."""
    if a[0].lstrip().startswith("+") or b[0].lstrip().startswith("+"):
        return None
    has_head_a = len(a) > 1 and is_delim(a[1])
    head_a = cells(a[0])
    width = len(head_a)
    if len(b) == 1 and is_delim(b[0]):
        return None
    lead = 1 if is_delim(b[0]) else 0           # delimiter with no header above it
    has_head_b = not lead and len(b) > 1 and is_delim(b[1])
    first = cells(b[lead])
    if len(first) != width:
        return None
    if has_head_a and _norm(first) == _norm(head_a):
        dropped = [0, 1] if has_head_b else list(range(lead + 1))
    elif not has_head_b:
        dropped = list(range(lead))
    elif gap == GAP_PAGE:
        body = [cells(r) for r in a[2 if has_head_a else 0:]]
        if not _same_table(head_a, body, first):
            return None
        dropped = [1] if any(first) else [0, 1]
    elif not any(first):
        dropped = [0, 1]
    else:
        return None
    return a + [r for k, r in enumerate(b) if k not in dropped], dropped


def _html_row(tr: str) -> list[str]:
    row: list[str] = []
    for attrs, text in _CELL.findall(tr):
        span = re.search(r"colspan\s*=\s*[\"']?(\d{1,3})", attrs, re.I)
        row.append(" ".join(plain(text).split()))
        row.extend([""] * (int(span.group(1)) - 1 if span else 0))
    return row


def merge_html(a: str, b: str, gap: int) -> tuple[str, str] | None:
    """Merge HTML table B into A. Returns (merged, dropped header row)."""
    if len(re.findall(r"<table\b", a + b, re.I)) != 2:
        return None                             # nested tables: leave alone
    rows_a, rows_b = _TR.findall(a), _TR.findall(b)
    if not rows_a or not rows_b:
        return None
    head_a, first_b = _html_row(rows_a[0]), _html_row(rows_b[0])
    if len(head_a) != len(first_b):
        return None
    dropped = ""
    if _norm(head_a) == _norm(first_b):
        dropped = rows_b.pop(0)
    elif gap != GAP_PAGE or not _same_table(head_a, [_html_row(r) for r in rows_a[1:]], first_b):
        return None
    elif re.search(r"<th\b", rows_b[0], re.I) and re.search(r"<th\b", rows_a[0], re.I) \
            and not any(map(_numeric, first_b)):
        return None                             # B declares its own header
    at = list(re.finditer(r"</tr\s*>", a, re.I))[-1].end()
    sep = "\n" if "\n" in a else ""
    return a[:at] + "".join(sep + r for r in rows_b) + a[at:], dropped
