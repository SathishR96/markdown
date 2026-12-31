import random
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
from md_breakdown import breakdown  # noqa: E402


def texts(md, **kw):
    return [r["content"] for r in breakdown(md, **kw).to_rows()]


def types(md, **kw):
    return [r["type"] for r in breakdown(md, **kw).to_rows()]


def headers(md, **kw):
    out = []

    def walk(secs):
        for s in secs:
            out.append(s["header"])
            walk(s["sub_headers"])
    walk(breakdown(md, **kw).sections)
    return out


class Structure(unittest.TestCase):
    def test_tree_and_order(self):
        r = breakdown("# T\n\nintro\n\n## A\n\np1\n\np2\n\n### A1\n\np3\n\n## B\n\np4\n")
        self.assertEqual(r.title, "T")
        self.assertEqual([c["content"] for c in r.content], ["intro"])
        a, b = r.sections
        self.assertEqual([(c["order"], c["content"]) for c in a["content"]], [(1, "p1"), (2, "p2")])
        self.assertEqual(a["sub_headers"][0]["content"][0]["content"], "p3")
        self.assertEqual((b["header"], b["order"]), ("B", 2))

    def test_flat_rows(self):
        row = breakdown("# T\n## A\n### A1\n#### A2\nx").to_rows()[0]
        self.assertEqual((row["header"], row["sub_header"], row["path"]), ("A", "A2", ["A", "A1", "A2"]))

    def test_heading_styles(self):
        md = "Title\n=====\n\nx\n\nSub\n---\n\ny\n\n##Tight\n\nz\n\n<h3>Html</h3>\n\nw\n\n**Bold one**\n\nv\n\n## **Dec** ##\n\nu"
        r = breakdown(md)
        self.assertEqual(r.title, "Title")
        self.assertEqual(headers(md), ["Sub", "Tight", "Html", "Bold one", "Dec"])

    def test_headings_never_in_content(self):
        for c in texts((ROOT / "examples/messy.md").read_text("utf-8")):
            self.assertNotRegex(c, r"(?m)^#")

    def test_bold_not_header(self):
        md = "## A\n\n**Important.**\n\ntext\n\n**Last words**\n\n## B\n\nx"
        self.assertEqual(headers(md), ["A", "B"])
        self.assertEqual(headers("## A\n\n**X**\n\nt", bold_as_header=False), ["A"])

    def test_no_headings_and_empty(self):
        self.assertEqual(texts("one\n\ntwo"), ["one", "two"])
        self.assertEqual(texts(""), [])
        self.assertEqual(texts("\n \n"), [])

    def test_exact_content(self):
        p = "Line *one* with `a|b`  and [l](u)\nsecond   line &amp; more"
        self.assertEqual(texts("## H\n\n" + p), [p])

    def test_hash_in_code(self):
        code = "```py\n# not a heading\n\n12\nPage 3\n```"
        self.assertEqual(texts("## H\n\n" + code), [code])

    def test_unclosed_fence_does_not_swallow(self):
        self.assertEqual(headers("## A\n\n~~~~~~\n\nx\n\n## B\n\ny"), ["A", "B"])


class Lists(unittest.TestCase):
    def check(self, md, expected, **kw):
        self.assertEqual(texts(md, **kw), expected)

    def test_indented(self):
        self.check("- a\n  - a1\n    - a2\n  - a3\n- b", ["- a\n  - a1\n    - a2\n  - a3", "- b"])

    def test_flattened_letters(self):
        self.check("1. A\na. x\nb. y\n2. B\na. z", ["1. A\na. x\nb. y", "2. B\na. z"])

    def test_flattened_three_levels(self):
        self.check("1. A\na) x\ni) p\nii) q\nb) y\n2. B", ["1. A\na) x\ni) p\nii) q\nb) y", "2. B"])

    def test_flattened_bullets_under_numbers(self):
        self.check("1. A\n\n- x\n\n- y\n\n2. B\n\n- z",
                   ["1. A\n\n- x\n\n- y", "2. B\n\n- z"])

    def test_dotted_numbers(self):
        self.check("1. A\n1.1 x\n1.1.1 y\n1.2 z\n2. B\n2.1 w",
                   ["1. A\n1.1 x\n1.1.1 y\n1.2 z", "2. B\n2.1 w"])

    def test_pdf_glyphs(self):
        self.check("• A\no x\no y\n• B\n▪ z", ["• A\no x\no y", "• B\n▪ z"])

    def test_converter_double_markers(self):
        self.check("- 1. A\n- a) x\n- b) y\n- 2. B", ["- 1. A\n- a) x\n- b) y", "- 2. B"])

    def test_paragraph_and_code_inside_item(self):
        md = "1. A\n\n   more\n\n   ```\n   # c\n   ```\n2. B"
        self.check(md, ["1. A\n\n   more\n\n   ```\n   # c\n   ```", "2. B"])

    def test_two_lists_stay_apart(self):
        self.check("1. A\n2. B\n\n- x\n- y", ["1. A", "2. B", "- x", "- y"])

    def test_across_page_break(self):
        self.check("1. A\n   - x\n\nPage 1 of 2\n\n   - y\n2. B", ["1. A\n   - x\n   - y", "2. B"])

    def test_item_text_across_page_break(self):
        self.check("- the item runs\n\nPage 1 of 2\n\nover the page\n  - sub\n- b",
                   ["- the item runs\nover the page\n  - sub", "- b"])

    def test_list_mode(self):
        self.check("p\n\n- a\n  - b\n- c", ["p", "- a\n  - b\n- c"], list_mode="list")

    def test_not_a_list(self):
        for p in ("A. Smith wrote this.", "3.5 million people came.", "1986. That was the year."):
            self.assertEqual(types(p), ["paragraph"], p)


class Tables(unittest.TestCase):
    T = "| N | V |\n|---|---|\n| a | 1 |"

    def test_repeated_header(self):
        self.assertEqual(texts(self.T + "\n\nPage 1\n\n| N | V |\n|---|---|\n| b | 2 |"),
                         [self.T + "\n| b | 2 |"])

    def test_first_row_promoted_to_header(self):
        self.assertEqual(texts(self.T + "\n\n<!-- PageBreak -->\n\n| b | 2 |\n|---|---|\n| c | 3 |"),
                         [self.T + "\n| b | 2 |\n| c | 3 |"])

    def test_headless_and_three_pages(self):
        self.assertEqual(texts(self.T + "\n\nPage 1\n\n| b | 2 |\n\nPage 2\n\n| c | 3 |"),
                         [self.T + "\n| b | 2 |\n| c | 3 |"])

    def test_continued_label(self):
        md = "Table 1: X\n\n" + self.T + "\n\nPage 1\n\nTable 1: X (continued)\n\n| N | V |\n|---|---|\n| b | 2 |"
        self.assertEqual(texts(md), ["Table 1: X", self.T + "\n| b | 2 |"])

    def test_continued_heading(self):
        md = "## S\n\n" + self.T + "\n\nPage 1\n\n## S (continued)\n\n| b | 2 |"
        self.assertEqual(texts(md), [self.T + "\n| b | 2 |"])
        self.assertEqual(headers(md), ["S"])

    def test_different_tables_stay_apart(self):
        other = "| Name | Count |\n|---|---|\n| z | 9 |"
        self.assertEqual(texts(self.T + "\n\nPage 1\n\n" + other), [self.T, other])
        self.assertEqual(texts(self.T + "\n\ntext\n\n" + self.T), [self.T, "text", self.T])

    def test_broken_cell(self):
        self.assertEqual(texts("| N | V |\n|---|---|\n| a\nb | 1 |\n| c | 2 |"),
                         ["| N | V |\n|---|---|\n| a b | 1 |\n| c | 2 |"])

    def test_html(self):
        a = "<table>\n<tr><th>N</th><th>V</th></tr>\n<tr><td>a</td><td>1</td></tr>\n</table>"
        b = "<table>\n<tr><th>N</th><th>V</th></tr>\n<tr><td>b</td><td>2</td></tr>\n</table>"
        self.assertEqual(texts(a + "\n\nPage 1\n\n" + b),
                         [a.replace("\n</table>", "\n<tr><td>b</td><td>2</td></tr>\n</table>")])


class Toc(unittest.TestCase):
    BODY = "\n\n# Intro\n\nhello\n\n# Scope\n\nworld"

    def ok(self, toc):
        md = toc + self.BODY
        self.assertEqual(texts(md), ["hello", "world"], toc)
        self.assertEqual(headers(md), ["Intro", "Scope"], toc)

    def test_styles(self):
        for toc in ("# Table of Contents\n\nIntro .... 1\n\nScope .... 2",
                    "**Contents**\n\n- [Intro](#intro)\n- [Scope](#scope)",
                    "CONTENTS\n\n1. Intro\n2. Scope",
                    "## Contents\n\n| Section | Page |\n|---|---|\n| Intro | 1 |\n| Scope | 2 |",
                    "Table of Contents\n\n# Intro ...... 1\n\n# Scope ...... 2",
                    "## Contents\n\nIntro 1\n\nPage 1 of 9\n\nScope 4",
                    "## Contents\n\n<table><tr><td>Intro</td><td>1</td></tr>\n<tr><td>Scope</td><td>2</td></tr></table>",
                    "Intro ..... 1\nScope ..... 2\nOther ..... 3", "[TOC]"):
            self.ok(toc)

    def test_real_contents_section_is_kept(self):
        md = "## Contents\n\nThe box holds these parts.\n\n- one charger\n- one cable"
        self.assertEqual(len(texts(md)), 3)
        self.assertEqual(headers(md), ["Contents"])


class Noise(unittest.TestCase):
    def test_header_footer(self):
        page = "ACME LTD\n\nBody {0} ends here.\n\nMore {0}.\n\nRef 77/A\n\n\f"
        md = "".join(page.format(w) for w in ("alpha", "beta", "gamma"))
        self.assertEqual(texts(md), [f"{a} {w}{b}" for w in ("alpha", "beta", "gamma")
                                     for a, b in (("Body", " ends here."), ("More", "."))])

    def test_footer_with_own_page_number(self):
        md = "\f".join(f"Text {w}.\n\nAcme Manual {n}\n" for n, w in enumerate(("a", "b", "c"), 7))
        self.assertEqual(texts(md), ["Text a.", "Text b.", "Text c."])

    def test_step_labels_at_page_tops_kept(self):
        md = "\f".join(f"Step {n}\n\nDo {w}.\n" for n, w in enumerate("abc", 1))
        self.assertEqual(texts(md), ["Step 1", "Do a.", "Step 2", "Do b.", "Step 3", "Do c."])

    def test_running_heading_keeps_first(self):
        md = "\f".join(f"# Acme Manual\n\nText {w}.\n" for w in "abcd")
        self.assertEqual(headers(md), ["Acme Manual"])

    def test_bare_page_numbers(self):
        self.assertEqual(texts("a.\n\n1\n\nb.\n\n2\n\nc.\n\n3\n\nd."), ["a.", "b.", "c.", "d."])
        self.assertEqual(texts("The answer is\n\n42\n\ndone."), ["The answer is", "42", "done."])

    def test_paragraph_joined_across_page(self):
        self.assertEqual(texts("It runs\n\n- 3 -\n\nover pages."), ["It runs\nover pages."])
        self.assertEqual(texts("It ends.\n\n- 3 -\n\nNew one."), ["It ends.", "New one."])

    def test_junk(self):
        md = "ok\n\n□□□ ���\n\n.....\n\nxxxxxxxx\n\n#@!%^ &*( a\n\n<!-- c\nd -->\n\n<br>\n\n---\n\n(cid:12)fine"
        self.assertEqual(texts(md), ["ok", "fine"])

    def test_real_content_is_not_junk(self):
        for p in ("$x = y$", "x + y = z", "வணக்கம் உலகம்", "- N/A", "2024", "`{}[]();`"):
            self.assertEqual(texts(p), [p])

    def test_repeated_answers_kept(self):
        md = "".join(f"## H{c}\n\nNot applicable.\n\n" for c in "abcd")
        self.assertEqual(texts(md), ["Not applicable."] * 4)

    def test_boilerplate(self):
        self.assertEqual(texts("a.\n\nCONFIDENTIAL\n\nb.\n\nCONFIDENTIAL\n\nc."), ["a.", "b.", "c."])

    def test_custom(self):
        self.assertEqual(texts("a\n\nScanned by X\n\nb", noise_patterns=["^Scanned by"]), ["a", "b"])


class Whole(unittest.TestCase):
    def test_messy_example(self):
        rows = breakdown((ROOT / "examples/messy.md").read_text("utf-8")).to_rows()
        self.assertEqual([(r["path"][-1], r["order"], r["type"], r["content"]) for r in rows], [
            ("1. Introduction", 1, "paragraph",
             "This policy explains how vendors are selected and\nmanaged. It applies to every "
             "department that\nbuys goods or services."),
            ("1. Introduction", 2, "paragraph", "Second paragraph with **bold** text."),
            ("2. Responsibilities", 1, "paragraph", "The owners must:"),
            ("2. Responsibilities", 2, "list_item",
             "1. Review contracts\na. Check the liability clause\nb. Check the renewal date\n"
             "   - at least 90 days ahead"),
            ("2. Responsibilities", 3, "list_item", "2. Approve spend"),
            ("2. Responsibilities", 4, "list_item",
             "• Track performance\no Monthly scorecard\no Quarterly review"),
            ("2. Responsibilities", 5, "list_item", "• Escalate issues"),
            ("2.1 Procurement", 1, "paragraph", "Procurement signs last."),
            ("3. Rate Card", 1, "table",
             "| Role | Region | Rate |\n|------|--------|------|\n| Engineer | EU | 100 |\n"
             "| Analyst | EU | 80 |\n| Manager | US | 150 |\n| Director | US | 220 |\n"
             "| Partner | US | 300 |"),
            ("3. Rate Card", 2, "paragraph", "Rates exclude tax."),
        ])

    def test_nothing_is_lost_silently(self):
        """Every source line is a header, inside a content, or reported removed."""
        pieces = ["# H one", "## H two", "**Bold**", "para {w}", "para {w},", "- a {w}", "  - b {w}",
                  "1. c {w}", "a. d {w}", "1.1 e {w}", "• f {w}", "o g {w}", "| x {w} | 1 |", "|---|---|",
                  "| N | V |", "", "", "", "---", "===", "```", "~~~", "$$", "Page 3", "7", "\f", "> q {w}",
                  "<table>", "<tr><td>{w}</td></tr>", "</table>", "<!-- x", "y -->", "Contents",
                  "z {w} .... 4", "    code {w}", "![i](u)", "CONFIDENTIAL", "???", "| half {w}", "tail {w} |",
                  "## H two (continued)", "\t- t {w}", "`" * 4 + "x", "+---+", "## • item {w}"]
        rng = random.Random(7)
        for _ in range(4000):
            md = "\n".join(rng.choice(pieces).format(w=f"w{k}q") for k in range(rng.randint(1, 30)))
            r = breakdown(md)
            kept = "\n".join(x["content"] for x in r.to_rows()) + "\n" + "\n".join(headers(md)) \
                + "\n" + (r.title or "")
            gone = "\n".join(x.text for x in r.removed)
            for k in range(30):
                if f"w{k}q" in md:
                    n = kept.count(f"w{k}q")
                    self.assertTrue(n == 1 or (n == 0 and f"w{k}q" in gone), (k, n, md))

    def test_large_input_is_fast(self):
        import time
        md = (ROOT / "examples/messy.md").read_text("utf-8").split("---\n", 2)[2] * 300
        t = time.perf_counter()
        breakdown(md)
        breakdown("```\n" * 1 + "a|b\n" * 20000)
        breakdown("- a\n1. b\n" * 10000)
        breakdown("<!-- x\n" * 20000)
        breakdown("<table>\n" * 20000)
        breakdown("* " * 20000)          # used to overflow the stack
        self.assertLess(time.perf_counter() - t, 20)


if __name__ == "__main__":
    unittest.main()
