"""The rule book: every rule carries all a finding needs and says where it is looked at, the reference
files are what the code writes, and the kinds of the work are described the same way in the code and
in the specification."""
import re
import unittest
from pathlib import Path

import tests  # noqa: F401  (puts scripts/ on sys.path)
from gostreview import extract as extraction
from gostreview.rules_meta import (CHECKLIST, DECISIONS, DECISIONS_OF_THE_WORK, GEN, GROUPS, LAYERS, LOOK,
                                   M, PLACES, R, RULES, T, TRACED, U, WORK, checklist_markdown, looked_here,
                                   places, rules_markdown)
from gostreview.spec import KIND_LABELS, kind_spec, kinds_markdown, load, placeholders
from gostreview.textutil import STRUCT_TITLES

SPEC = load()
REFERENCES = Path(__file__).resolve().parent.parent / "references"
GOSTS = ("ГОСТ 7.32-2017", "ГОСТ Р 2.105-2019", "ГОСТ Р 7.0.100-2018")


class RuleBook(unittest.TestCase):
    def test_every_rule_is_complete(self):
        groups = {code for code, _title in GROUPS}
        self.assertEqual(len(RULES), 143)
        for rid, rule in RULES.items():
            with self.subTest(rule=rid):
                self.assertEqual(rid.split("-")[0], rule["group"])
                self.assertIn(rule["group"], groups)
                self.assertIn(rule["sev"], ("major", "minor"))
                self.assertIn(rule["layers"], LAYERS)
                for key in ("title", "req", "fix"):
                    self.assertTrue(rule[key].strip(), key)
                self.assertTrue(rule["src"], "the rule names where it comes from")
                for source in rule["src"]:
                    self.assertTrue(source.startswith(GOSTS + (U, T, R, M, GEN)), source)

    def test_rule_ids_are_numbered_without_gaps(self):
        by_group: dict[str, list[int]] = {}
        for rid in RULES:
            group, number = rid.split("-")
            by_group.setdefault(group, []).append(int(number))
        for group, numbers in by_group.items():
            self.assertEqual(numbers, list(range(1, len(numbers) + 1)), group)

    def test_every_rule_stands_in_the_table_with_its_source(self):
        text = rules_markdown(SPEC)
        for code, title in GROUPS:
            self.assertIn(f"## {code}. {title}", text)
        for rid, rule in RULES.items():
            row = next((line for line in text.splitlines() if line.startswith(f"| {rid} |")), "")
            self.assertTrue(row, rid)
            self.assertIn("грубое" if rule["sev"] == "major" else "мелкое", row)
            for cell in (rule["title"], rule["req"], "; ".join(rule["src"])):
                self.assertIn(cell.replace("|", "/"), row)

    def test_the_reference_file_is_what_the_code_writes(self):
        on_disk = (REFERENCES / "rules.md").read_text(encoding="utf-8").replace("\r\n", "\n")
        self.assertEqual(on_disk.strip(), rules_markdown().strip())

    def test_the_checklist_is_what_the_code_writes(self):
        on_disk = (REFERENCES / "page_checklist.md").read_text(encoding="utf-8").replace("\r\n", "\n")
        self.assertEqual(on_disk, checklist_markdown())

    def test_the_decisions_no_source_fixes_reach_the_one_who_checks(self):
        """A decision made instead of a source (what counts as the GUAP blank, «Выводы» as a
        conclusion…) stands under the table of its section of the check-list — the one who checks a
        page reads nothing else — and, in full, at the end of rules.md."""
        titles = [title for title, _intro, _rules in CHECKLIST]
        text = checklist_markdown()
        rules = rules_markdown(SPEC)
        self.assertIn("## Решения, не зафиксированные в источниках", rules)
        for title, lines in DECISIONS.items():
            with self.subTest(section=title):
                self.assertIn(title, titles)                      # a section that exists, or it is not printed
                section = text.split(f"## {title}\n", 1)[1].split("\n## ", 1)[0]
                for line in lines:
                    self.assertIn(f"- {line}", section)           # on the page
                    self.assertIn(f"- {line}", rules)             # and in the rule book
        for line in DECISIONS_OF_THE_WORK:
            self.assertIn(f"- {line}", rules)

    def test_the_rules_that_disagree_with_a_source_say_so(self):
        notes = [(rid, rule["note"]) for rid, rule in RULES.items() if rule["note"]]
        self.assertTrue(notes)
        text = rules_markdown(SPEC)
        for rid, note in notes:
            self.assertIn(f"- **{rid}**: {note}", text)

    def test_every_rule_says_where_it_is_looked_at_and_what_there_should_be(self):
        """Page rules, rules of the whole work and rules read off the signs search finds: every rule
        of the base in one of them — a rule is looked at on pages or over the whole work, never
        both — and a line in the check-list for each."""
        on_pages = {rid for group in PLACES.values() for rid in group} | set(TRACED)
        self.assertEqual(on_pages | set(WORK), set(RULES))
        self.assertFalse(on_pages & set(WORK))
        self.assertEqual(len(WORK), len(set(WORK)))
        self.assertEqual(sorted(LOOK), sorted(RULES))
        text = checklist_markdown()
        for rid, (what, should) in LOOK.items():
            with self.subTest(rule=rid):
                self.assertTrue(what.strip() and should.strip())
                self.assertIn(f"**{rid}**", text)


class Where(unittest.TestCase):
    """What a page is, decides what rules are looked at on it (``places`` → ``looked_here``)."""

    def page(self, **profile) -> dict:
        mine = {"page": 7, "label": "раздел 1.2", "front": False, "terms": False, "rendered": True,
                "blank": False, "number": True, "text": 25, "cells": 0, "listing": 0, "struct": [],
                "appendix": [], "headings": [], "part": False, "pictures": [], "fig_captions": 0,
                "tables": 0, "tab_captions": 0, "cont": 0, "toc": 0, "sources": 0, "formulas": 0,
                "lists": 0, "notes": 0, "traces": {}}
        mine.update(profile)
        return mine

    def test_a_page_of_text(self):
        self.assertEqual(places(self.page()), ["page", "number", "text"])
        rules = looked_here(self.page(traces={"двойной пробел": 2, "дефис между словами": 1}))
        self.assertIn("PG-02", rules)            # the indent of the text
        self.assertIn("NUM-02", rules)          # the number of the page
        self.assertNotIn("TTL-01", rules)       # nothing of the title sheet
        self.assertNotIn("FIG-01", rules)       # no picture here
        self.assertEqual([rid for rid in rules if rid.startswith("TYP")], ["TYP-01", "TYP-04"])   # what search found
        self.assertNotIn("ST-01", rules)        # the parts of the work are looked at over the whole work

    def test_what_a_page_has_decides_what_is_looked_at(self):
        full = self.page(struct=["ВВЕДЕНИЕ"], headings=[["1", 1, 3]], pictures=[1], fig_captions=1, tables=1,
                         cells=6, tab_captions=1, formulas=[1], appendix=["А"], toc=5, sources=2, lists=1,
                         notes=1, listing=3, part=True)
        self.assertEqual(places(full), ["page", "number", "text", "struct", "heading", "toc", "figure", "figcap",
                                        "formula", "appendix", "sources", "listing", "list", "note", "table", "part"])
        for rule in ("HD-01", "HD-04", "FIG-01", "FIG-02", "TAB-01", "EQ-01", "APP-01", "TOC-07", "SRC-01",
                     "LST-03", "LST-01", "LST-02", "HD-11"):
            self.assertIn(rule, looked_here(full), rule)
        # a table is a table when its cells are seen, or only its name
        self.assertIn("table", places(self.page(cells=4)))
        self.assertIn("table", places(self.page(tab_captions=1)))
        self.assertNotIn("table", places(self.page()))

    def test_the_first_page_is_the_title_sheet_the_next_ones_are_the_front_of_the_work(self):
        first = looked_here(self.page(page=1, label="начало работы", front=True, text=0, number=False))
        for rule in ("TTL-01", "TTL-03", "NUM-03", "PG-01"):
            self.assertIn(rule, first, rule)
        self.assertNotIn("NUM-02", first)       # a title sheet carries no printed number: nothing to look at
        self.assertNotIn("NUM-01", first)
        self.assertNotIn("PG-02", first)        # no text of the work on it
        second = looked_here(self.page(page=2, label="начало работы", front=True, text=3))
        self.assertNotIn("TTL-01", second)
        self.assertNotIn("PG-02", second)       # the assignment sheet and the abstract are forms, not text
        self.assertIn("NUM-02", second)         # their number is looked at all the same
        self.assertIn("NUM-01", looked_here(self.page(page=2, label="начало работы", front=True, number=False)))
        self.assertIn("ST-08", looked_here(self.page(page=5, label="термины и определения", terms=True)))

    def test_a_blank_page_and_a_page_without_a_number(self):
        blank = looked_here(self.page(blank=True, text=0, number=False, cells=0))
        self.assertIn("PG-05", blank)
        self.assertNotIn("PG-02", blank)          # no text — no indent to look at
        self.assertIn("NUM-01", looked_here(self.page(number=False)))
        self.assertNotIn("NUM-01", looked_here(self.page()))
        self.assertNotIn("NUM-01", looked_here(self.page(rendered=False)))   # a file that was not rendered
        self.assertNotIn("NUM-02", looked_here(self.page(rendered=False)))

    def test_the_rules_are_in_the_order_of_the_base(self):
        rules = looked_here(self.page(struct=["ЗАКЛЮЧЕНИЕ"], pictures=[1], tables=1))
        self.assertEqual(rules, [rid for rid in RULES if rid in rules])
        self.assertEqual(len(rules), len(set(rules)))

    def test_a_listing_in_an_appendix(self):
        """The font and the size of the code in an appendix are not demanded of it: LST-03 is not
        looked at there, and on a page of nothing but the heading of the appendix, the code and the
        table round it — neither are the rules of the text; those of the place of the text on the
        sheet stay."""
        code = self.page(label="приложение Г", text=1, plain=0, listing=50, appendix=[["Г", 1]], part=True)
        self.assertEqual(places(code), ["page", "number", "layout", "appendix", "code", "part"])
        for rule in ("APP-02", "APP-03", "LST-04", "PG-01", "PG-02", "PG-06", "PG-07", "PG-08", "NUM-02"):
            self.assertIn(rule, looked_here(code), rule)
        for rule in ("LST-03", "FT-01", "FT-03", "FT-04"):
            self.assertNotIn(rule, looked_here(code), rule)
        # words of explanation beside the code: the rules of the text are looked at — for the words
        words = looked_here(self.page(label="приложение В", text=4, plain=3, listing=50))
        self.assertIn("FT-03", words)
        self.assertNotIn("LST-03", words)
        self.assertIn("LST-03", looked_here(self.page(listing=20)))         # a listing in the main text
        # the next page of the appendix: the code alone, without a heading
        self.assertEqual(places(self.page(label="приложение Г", text=0, plain=0, listing=50)),
                         ["page", "number", "code"])

    def test_what_cannot_be_looked_at_here(self):
        from gostreview.rules_meta import without
        self.assertTrue(without("CLN-01", docx=False, rendered=True))     # the comments of the file
        self.assertTrue(without("PG-05", docx=True, rendered=False))      # the pages are not rendered
        self.assertIsNone(without("PG-02", docx=True, rendered=True))
        self.assertIsNone(without("HD-04", docx=False, rendered=True))    # a heading is seen on the page
        self.assertIsNone(without("FIG-13", docx=False, rendered=True))   # a picture is looked at, not measured


class Kinds(unittest.TestCase):
    def test_the_kinds_of_the_command_are_the_kinds_of_the_specification(self):
        self.assertEqual(tuple(SPEC["kinds"]), tuple(name for name, _label in KIND_LABELS))
        self.assertEqual(set(SPEC["kinds"]), set(extraction.KINDS))

    def test_every_kind_says_how_it_is_checked(self):
        for kind, spec in SPEC["kinds"].items():
            with self.subTest(kind=kind):
                self.assertIn(spec["label"].lower(), kind_spec(SPEC, kind)["label"].lower())
                self.assertIn(spec["toc"], ("always", "if_long"))
                self.assertIn(spec["sources"], ("major", "minor"))
                self.assertIsInstance(spec["assignment"], bool)
                self.assertTrue(spec["detect"] and spec["title"]["work_type"] and spec["title"]["lines"])
                for key in ("required_parts", "optional_parts"):
                    self.assertTrue(all(part in STRUCT_TITLES for part in spec[key]), key)
                if spec["toc"] == "if_long":
                    self.assertIn(spec["toc_missing"], ("major", "minor"))
                    self.assertEqual(spec["new_page"]["sev"], "minor")
                    self.assertGreaterEqual(spec["new_page"]["min_pages"], 2)

    def test_the_table_of_differences_names_every_kind_and_rule(self):
        text = kinds_markdown(SPEC)
        for _name, label in KIND_LABELS:
            self.assertIn(label, text)
        for rule in ("ST-01", "ST-02", "ST-03", "ST-05", "HD-01", "HD-02", "HD-03", "HD-11"):
            self.assertIn(rule, text)
        self.assertIn(f"от {SPEC['toc_min_pages']} страниц", text)
        # the heading row and seven rules
        self.assertEqual(len([line for line in text.splitlines() if line.startswith("| ")]), 8)

    def test_placeholders_are_regular_expressions_with_a_comment(self):
        found = placeholders(SPEC)
        self.assertTrue(found)
        for pattern, comment in found:
            self.assertTrue(comment.strip())
            self.assertEqual(pattern.flags & re.MULTILINE, 0)


if __name__ == "__main__":
    unittest.main()
