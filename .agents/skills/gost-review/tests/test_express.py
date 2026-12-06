"""The eye pass of the express run: the crops, the audit, the digest — and the report that says
the run was express. The vendored copy of the scripts in the express skill must not drift from
the package of this skill: the sync test fails until ``python tests/sync_express.py`` is run."""
import re
import tempfile
import unittest
from pathlib import Path

import tests  # noqa: F401  (puts scripts/ on sys.path)
from tests import pdfmk as mk
from tests.sync_express import VENDORED_REFERENCES
from gostreview import build_report, express, extract as extraction, journal as journals, verdicts

try:
    HAVE_PDF = mk.available()
except ImportError:
    HAVE_PDF = False
NEED = "нужны PyMuPDF и шрифт с кириллицой"
SKILL = Path(__file__).resolve().parents[1]
EXPRESS_SKILL = SKILL.parent / "gost-review-express"
LOW = 36                                    # dpi of the page pictures in the tests: small and quick


@unittest.skipUnless(HAVE_PDF, NEED)
class EyePass(unittest.TestCase):
    """One command gathers the whole eye pass of a clean course work."""

    @classmethod
    def setUpClass(cls):
        cls.tmp = tempfile.TemporaryDirectory()
        cls.dir = Path(cls.tmp.name)
        cls.pdf = mk.work_pdf(cls.dir / "course.pdf", "course")
        cls.work = extraction.extract(cls.pdf, None, cls.dir / "w", png=True, dpi=LOW)
        cls.summary = express.prepare(cls.work, audit_n=1, seed=11, dpi=LOW)

    @classmethod
    def tearDownClass(cls):
        cls.tmp.cleanup()

    def test_the_summary_names_what_was_done(self):
        self.assertEqual(self.summary["kind"], "course")
        self.assertEqual(self.summary["audit"], express.pick_audit(
            verdicts.Context(self.work), verdicts.compute(self.work), 1, 11)[0])
        self.assertEqual(self.summary["seed"], 11)
        self.assertEqual(self.summary["decided"]["замечание"], 0)

    def test_the_files_are_written(self):
        root = self.dir / "w"
        self.assertTrue((root / "express" / "eye-digest.md").is_file())
        self.assertTrue((root / "journal" / "pages-auto.md").is_file())
        self.assertTrue((root / "journal" / "eye.md").is_file())
        crops = sorted((root / "express").glob("crop-*.png"))
        self.assertGreaterEqual(len(crops), 2, [p.name for p in crops])     # a figure and a table
        for crop in crops:
            self.assertGreater(crop.stat().st_size, 100)

    def test_the_digest_names_the_crop_and_the_rule(self):
        text = (self.dir / "w" / "express" / "eye-digest.md").read_text(encoding="utf-8")
        crop = sorted((self.dir / "w" / "express").glob("crop-*fig*.png"))[0].name
        self.assertIn(crop, text)
        self.assertIn("FIG-13", text)
        self.assertIn(f"(зерно 11)", text)

    def test_work_json_tells_the_run_was_express(self):
        data = extraction.read_work(self.dir / "w")
        self.assertEqual(data["express"]["seed"], 11)
        self.assertEqual(data["express"]["audit"], self.summary["audit"])

    def test_the_audit_leaves_the_pages_the_eye_already_sees(self):
        """A page of the control audit is one the one who looks would not open otherwise."""
        mine = set(self.summary["agent_pages"])
        for page in self.summary["audit"]:
            self.assertNotIn(page, mine)

    def test_the_report_says_the_mode(self):
        """With the journal answered as the one who looks answers it, the report carries the line
        of the express run."""
        path = self.dir / "w" / "journal" / "eye.md"
        text = path.read_text(encoding="utf-8")
        text = text.replace("картинка:\n", "картинка: смотрел\n")
        text = re.sub(r"под вопросом: ([A-Z]+-\d+) — экспресс: решает проверяющий, замените строку решением \([^)]*\)",
                      r"в порядке: \1 — решено проверяющим", text)
        # the rules of the picture the crops were cut for
        text = text.replace("Смотреть: Титульный лист (с. 1).\nкартинка: смотрел",
                            "Смотреть: Титульный лист (с. 1).\nкартинка: смотрел\n"
                            "в порядке: TTL-06 — титул сверен с бланком ГУАП")
        text = text.replace("Смотреть: Каждый лист; Текст листа; Рисунки; Таблицы.\nкартинка: смотрел",
                            "Смотреть: Каждый лист; Текст листа; Рисунки; Таблицы.\nкартинка: смотрел\n"
                            "в порядке: FIG-13, FIG-14, FIG-15, FIG-16, FIG-17 — рисунок в порядке\n"
                            "в порядке: TAB-11, TAB-12, TAB-13 — таблица в порядке")
        path.write_text(text, encoding="utf-8")
        got = journals.load(self.dir / "w")
        self.assertEqual(got.problems, [], got.problems)
        markdown, _data = build_report.build(self.dir / "w", got)
        self.assertIn("**Режим:** экспресс", markdown)
        self.assertIn(f"зерно {self.summary['seed']}", markdown)


class Sync(unittest.TestCase):
    """The express skill holds its own copy of the scripts; it must be the very package of this
    skill. Run ``python tests/sync_express.py`` here when this test fails."""

    def test_the_copy_has_not_drifted(self):
        self.assertTrue(EXPRESS_SKILL.is_dir(),
                        f"нет каталога экспресс-навыка: {EXPRESS_SKILL}")
        mine = sorted(p.relative_to(SKILL).as_posix() for p in (SKILL / "scripts").rglob("*")
                      if "__pycache__" not in p.parts and p.is_file())
        theirs = sorted(p.relative_to(EXPRESS_SKILL).as_posix()
                        for p in EXPRESS_SKILL.rglob("*")
                        if "__pycache__" not in p.parts and p.is_file()
                        and p.relative_to(EXPRESS_SKILL).as_posix() != "SKILL.md"
                        and not p.relative_to(EXPRESS_SKILL).as_posix().startswith("references/eye_prompt.md"))
        expected = sorted(mine + [f"references/{name}" for name in VENDORED_REFERENCES])
        self.assertEqual(theirs, expected,
                         "состав копии не тот — запустите python tests/sync_express.py")
        for rel in mine:
            self.assertEqual((EXPRESS_SKILL / rel).read_bytes(), (SKILL / rel).read_bytes(),
                             f"{rel} разошёлся с пакетом навыка — запустите python tests/sync_express.py")
        for name in VENDORED_REFERENCES:
            self.assertEqual((EXPRESS_SKILL / "references" / name).read_bytes(),
                             (SKILL / "references" / name).read_bytes(),
                             f"references/{name} разошёлся — запустите python tests/sync_express.py")
