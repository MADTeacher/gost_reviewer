"""The verdicts of the express run: what the code itself decides of a work — a clean fixture
must come out with no findings and no warnings of the code, and the faults planted into the
same fixture must be found, with their places. The journal the verdicts write must load clean."""
import tempfile
import unittest
from pathlib import Path

import tests  # noqa: F401  (puts scripts/ on sys.path)
from tests import pdfmk as mk
from gostreview import extract as extraction, journal as journals, verdicts
from gostreview.verdicts import FINDING, NA, OK, UNVERIFIED

try:
    HAVE_PDF = mk.available()
except ImportError:
    HAVE_PDF = False
NEED = "нужны PyMuPDF и шрифт с кириллицой"


def faults(work) -> None:
    """Measurable faults planted into the sheets of an extracted work."""
    for page, sheet in work.sheets.items():
        if edges := sheet.get("edges"):
            if page > 2:
                edges["left"], edges["top"] = 2.0, 1.0          # PG-02: fields too narrow
        if page == 4 and sheet.get("steps"):
            sheet["steps"] = {"1,15": 20}                        # FT-05: the step of the lines
        if number := sheet.get("number"):
            if page == 4:
                number["place"], number["align"] = "вверху", "справа"   # NUM-02


@unittest.skipUnless(HAVE_PDF, NEED)
class Clean(unittest.TestCase):
    """A clean course work: everything the code says of it is in order, or honestly not checked."""

    @classmethod
    def setUpClass(cls):
        cls.tmp = tempfile.TemporaryDirectory()
        cls.dir = Path(cls.tmp.name)
        cls.pdf = mk.work_pdf(cls.dir / "course.pdf", "course")
        cls.work = extraction.extract(cls.pdf, None, cls.dir / "w", png=False)
        cls.verdicts = verdicts.compute(cls.work)

    @classmethod
    def tearDownClass(cls):
        cls.tmp.cleanup()

    def test_no_findings_no_doubts_no_warnings(self):
        self.assertEqual([one for one in self.verdicts.lines if one.status == FINDING], [])
        self.assertEqual(self.verdicts.doubts, [])
        self.assertEqual(self.verdicts.warnings, [])

    def test_the_kind_of_the_work_is_read_of_the_first_pages(self):
        self.assertEqual(self.verdicts.kind, "course")

    def test_every_rule_the_code_holds_is_spoken_of(self):
        ctx = verdicts.Context(self.work)
        have = {(one.page, one.rule) for one in self.verdicts.lines}
        for page in ctx.pages:
            for rule in ctx.looked[page]:
                if verdicts.RULES[rule]["express"] == "auto":
                    self.assertIn((page, rule), have, (page, rule))
        for rule in ctx.work_rules:
            if verdicts.RULES[rule]["express"] == "auto":
                self.assertIn((None, rule), have, rule)

    def test_what_is_not_decided_says_why(self):
        """Only what honestly needs the Word file stays unverified — nothing else."""
        rules = {one.rule for one in self.verdicts.lines if one.status == UNVERIFIED}
        self.assertLessEqual(rules, {"FT-14", "PG-03"}, rules)
        for one in self.verdicts.lines:
            if one.status == UNVERIFIED:
                self.assertIn("файл Word не читался", one.words)

    def test_the_journal_loads_with_no_problems(self):
        files = verdicts.write_journal(self.work, self.verdicts, audit=[])
        self.assertEqual([p.name for p in files], ["pages-auto.md", "eye.md"])
        self.assertEqual(journals.load(self.dir / "w").problems, [])

    def test_every_decision_line_is_where_the_rule_is_looked_at(self):
        """A page rule in the block of the whole work — or a whole-work rule in a page block —
        would not pass the journal; the verdicts keep to the places themselves."""
        ctx = verdicts.Context(self.work)
        for one in self.verdicts.lines:
            if one.page is None:
                self.assertIn(one.rule, ctx.work_rules, one.rule)
            else:
                self.assertIn(one.rule, ctx.looked[one.page], (one.page, one.rule))


@unittest.skipUnless(HAVE_PDF, NEED)
class Faults(unittest.TestCase):
    """The same work with faults planted into its sheets: each must be found, with its place."""

    @classmethod
    def setUpClass(cls):
        cls.tmp = tempfile.TemporaryDirectory()
        cls.dir = Path(cls.tmp.name)
        cls.pdf = mk.work_pdf(cls.dir / "course.pdf", "course")
        cls.work = extraction.extract(cls.pdf, None, cls.dir / "broken", png=False)
        faults(cls.work)
        cls.verdicts = verdicts.compute(cls.work)

    @classmethod
    def tearDownClass(cls):
        cls.tmp.cleanup()

    def test_the_faults_are_found(self):
        found = {(one.rule, one.page) for one in self.verdicts.lines if one.status == FINDING}
        self.assertLessEqual({("PG-02", 3), ("FT-05", 4), ("NUM-02", 4)}, found)
        self.assertIn("2,0 см вместо 3,0",
                      next(one for one in self.verdicts.lines
                           if one.rule == "PG-02" and one.status == FINDING).words)
        self.assertIn("1,15", next(one for one in self.verdicts.lines
                                   if one.rule == "FT-05" and one.status == FINDING).words)

    def test_the_journal_of_a_broken_work_still_loads(self):
        verdicts.write_journal(self.work, self.verdicts, audit=[])
        self.assertEqual(journals.load(self.dir / "broken").problems, [])


@unittest.skipUnless(HAVE_PDF, NEED)
class SpoiledContents(unittest.TestCase):
    """The contents names other pages than its parts stand on: TOC-03 must be said. This branch
    once hid a NameError («min(w)») — the mismatch is the very case that ran it."""

    @classmethod
    def setUpClass(cls):
        cls.tmp = tempfile.TemporaryDirectory()
        cls.dir = Path(cls.tmp.name)

        class OtherPages(mk.Work):
            def contents(self):
                # typed by hand: short leaders, the lines do not end at one edge — the page layer
                # glues them into paragraphs of two and three lines
                self.w.new_page()
                self.w.centred("СОДЕРЖАНИЕ", bold=True)
                for title, page, level in self.h.TOC_ENTRIES:
                    self.w.line(f"{title}{'.' * 20}{page + 2}", x=mk.LEFT + level * 0.7 * mk.CM)

        cls.work = extraction.extract(OtherPages().build(cls.dir / "work.pdf"), None,
                                      cls.dir / "w", png=False)
        cls.verdicts = verdicts.compute(cls.work)

    @classmethod
    def tearDownClass(cls):
        cls.tmp.cleanup()

    def test_the_mismatch_is_said(self):
        line = next(one for one in self.verdicts.lines
                    if one.rule == "TOC-03" and one.status == FINDING)
        self.assertIsNone(line.page)                     # a rule of the whole work
        self.assertIn("ВВЕДЕНИЕ", line.words)            # «ВВЕДЕНИЕ» — 5, фактически 3
        self.assertIn("— 5, фактически 3", line.words)

    def test_the_rest_of_the_contents_is_judged_as_usual(self):
        said = {(one.rule, one.status) for one in self.verdicts.lines
                if one.rule.startswith("TOC")}
        self.assertIn(("TOC-02", OK), said)              # every part is named
        self.assertIn(("TOC-04", OK), said)              # the named pages still go ascending
        self.assertIn(("TOC-05", OK), said)              # every entry stands in the work
        self.assertNotIn(("TOC-03", OK), said)

    def test_the_journal_of_a_broken_work_still_loads(self):
        verdicts.write_journal(self.work, self.verdicts, audit=[])
        self.assertEqual(journals.load(self.dir / "w").problems, [])


@unittest.skipUnless(HAVE_PDF, NEED)
class TornUnit(unittest.TestCase):
    """A paragraph whose line ends with a number and whose next line begins with its unit of
    measure: TYP-05 must be said with both parts. The mark is planted as the index makes it —
    the check once crashed unpacking that triple as a pair."""

    @classmethod
    def setUpClass(cls):
        cls.tmp = tempfile.TemporaryDirectory()
        cls.dir = Path(cls.tmp.name)
        cls.pdf = mk.work_pdf(cls.dir / "course.pdf", "course")
        cls.work = extraction.extract(cls.pdf, None, cls.dir / "torn", png=False)
        unit = next(u for u in cls.work.index.units
                    if u.page > 1 and not u.in_table and not u.marks)
        unit.marks["torn"] = [(0, "20", "мм")]
        cls.page = unit.page
        cls.verdicts = verdicts.compute(cls.work)

    @classmethod
    def tearDownClass(cls):
        cls.tmp.cleanup()

    def test_typ05_is_said_with_both_parts(self):
        said = [one for one in self.verdicts.lines
                if one.rule == "TYP-05" and one.status == FINDING and one.page == self.page]
        self.assertTrue(said)
        self.assertIn("20 | мм", said[0].quote)
