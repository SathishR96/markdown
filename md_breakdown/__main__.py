"""CLI: python -m md_breakdown input.md [-o out.json]"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

from . import breakdown


def main() -> int:
    p = argparse.ArgumentParser(prog="md_breakdown", description="Break markdown into JSON.")
    p.add_argument("input", help="markdown file, or - for stdin")
    p.add_argument("-o", "--output", help="write JSON here instead of stdout")
    p.add_argument("--flat", action="store_true", help="one record per content, not a tree")
    p.add_argument("--show-removed", action="store_true", help="also list every removed line and why")
    p.add_argument("--list-mode", choices=["item", "list"], default="item",
                   help="one content per main pointer (default) or per whole list")
    p.add_argument("--no-bold-headers", action="store_true",
                   help="keep stand-alone **bold lines** as paragraphs")
    p.add_argument("--noise", action="append", default=[], metavar="REGEX",
                   help="extra noise pattern, repeatable")
    a = p.parse_args()
    raw = sys.stdin.buffer.read() if a.input == "-" else Path(a.input).read_bytes()
    result = breakdown(raw.decode("utf-8-sig"), list_mode=a.list_mode,
                       bold_as_header=not a.no_bold_headers, noise_patterns=a.noise)
    if a.flat:
        data = result.to_rows()
        if a.show_removed:
            data = {"rows": data, "removed": [vars(r) for r in result.removed]}
    else:
        data = result.to_dict(a.show_removed)
    out = json.dumps(data, ensure_ascii=False, indent=2) + "\n"
    if a.output:
        Path(a.output).write_text(out, encoding="utf-8")
    else:
        sys.stdout.buffer.write(out.encode("utf-8"))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
