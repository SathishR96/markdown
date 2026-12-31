# md_breakdown

Turns noisy markdown (typically converted from PDF or Word) into ordered JSON:
header → sub-headers → contents. Python 3.10+, no dependencies.

```python
from md_breakdown import breakdown

result = breakdown(markdown_text)
result.to_dict()    # nested tree
result.to_rows()    # flat: one record per content, with header / sub_header / path
result.removed      # every line that was dropped, with line number and reason
```

```powershell
python -m md_breakdown examples/messy.md -o out.json
```

CLI options: `--flat`, `--show-removed`, `--list-mode item|list`, `--no-bold-headers`,
`--noise REGEX` (repeatable). The Python equivalents are `list_mode`, `bold_as_header`
and `noise_patterns`.

## Output

```json
{
  "title": "Vendor Management Policy",
  "content": [],
  "sections": [
    {
      "order": 2, "header": "2. Responsibilities", "level": 2, "line": 35,
      "content": [
        {"order": 1, "type": "paragraph", "content": "The owners must:", "lines": [37, 37]},
        {"order": 2, "type": "list_item", "content": "1. Review contracts\na. Check ...", "lines": [39, 42]}
      ],
      "sub_headers": []
    }
  ]
}
```

- `order` restarts under each header; `lines` points back to the source.
- `title` is set when exactly one H1 sits above all other headings. Text before the
  first header goes in the top-level `content`.
- Types: `paragraph`, `list_item` (or `list`), `table`, `code`, `quote`, `math`, `image`.

## Rules

| Input | Result |
|---|---|
| Main pointer with sub-pointers | One content, at any depth. Works without indentation too, from marker style (`1.` > `a.` > `i.`, `•` > `o`, `1` > `1.1`) |
| Table over several pages | One content. Repeated headers are dropped; a data row the converter turned into a header is restored |
| Paragraph or pointer cut by a page break | Joined when the first half is an unfinished sentence |
| Table of contents | Removed if the lines under the title really look like TOC entries |
| Page headers and footers | Removed when they repeat next to page breaks or page numbers |
| Junk | Symbol-only lines, OCR debris, HTML comments, `(cid:n)`, stray fences, rules, front matter |

Code, math and HTML tables are never noise-filtered.

## Known limits

- Header/footer detection needs page markers or page numbers. Without either, only
  repeated legal lines ("Confidential", "© 2024 ...") are removed; use `noise_patterns`.
- Headings must be marked (`#`, underline, `<h2>` or a bold line). Plain-text headings
  are read as paragraphs or list items.
- Misspelled or garbled words inside a real sentence are left alone.
- After a page break, tables with the same column count are merged unless the second
  one's header clearly differs in kind (text above a number column).

## Tests

```powershell
python -m unittest discover -s tests
```
