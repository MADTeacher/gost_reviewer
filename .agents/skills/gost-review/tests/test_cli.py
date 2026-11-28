"""The command as a whole: files it cannot check, where the results go — and, where Microsoft Word
is installed, the pages as Word lays them out."""
import contextlib
import io
import json
import shutil
import tempfile
import unittest
import zipfile
from pathlib import Path
from unittest import mock

import tests  # noqa: F401  (puts scripts/ on sys.path)
from tests import helpers as h
from gostreview import cli, render
from gostreview.rules_meta import RULES, rules_markdown

NO_WORD = "нужны Microsoft Word и PyMuPDF"
JSON_KEYS = ["file", "kind", "pages", "pages_exact", "major", "minor", "findings", "unchecked",
             "word_usage", "notes", "images"]
FINDING_KEYS = ["rule", "severity", "title", "message", "page", "page_exact", "where", "quote"]


class Temp(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.dir = Path(self.tmp.name)

    def tearDown(self):
        self.tmp.cleanup()

    def file(self, name="work.docx", data=None) -> Path:
        """A correct course work under ``name`` (or ``data``) in the temporary folder."""
        target = self.dir / name
        target.write_bytes(h.course_work_bytes() if data is None else data)
        return target


def command(*args) -> tuple[int, str, str]:
    """(exit code, stdout, stderr) of the command with these arguments."""
    out, err = io.StringIO(), io.StringIO()
    with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
        code = cli.main([str(arg) for arg in args])
    return code, out.getvalue(), err.getvalue()


class InputErrors(Temp):
    def test_file_that_is_not_there(self):
        with self.assertRaisesRegex(cli.InputError, "файл не найден"):
            cli.review(self.dir / "нет-такого.docx", layout=False)

    def test_format_that_is_not_supported(self):
        with self.assertRaisesRegex(cli.InputError, "поддерживаются файлы"):
            cli.review(self.file("work.odt", b"not a word file"), layout=False)

    def test_kind_that_is_not_known(self):
        with self.assertRaisesRegex(cli.InputError, "--kind: одно из"):
            cli.review(self.file(), "diploma", layout=False)

    def test_file_that_is_not_a_word_document(self):
        with self.assertRaisesRegex(cli.InputError, "не читается как документ Word"):
            cli.review(self.file(data=b"just text saved as .docx"), layout=False)
        target = self.dir / "archive.docx"                     # a zip archive, but not a Word package
        with zipfile.ZipFile(target, "w") as archive:
            archive.writestr("readme.txt", "hello")
        with self.assertRaisesRegex(cli.InputError, "не читается как документ Word"):
            cli.review(target, layout=False)

    def test_damaged_part_of_the_package(self):
        data = h.package(h.course_work(), styles_xml="<w:styles>")     # a part that is not XML
        with self.assertRaisesRegex(cli.InputError, "не читается как документ Word"):
            cli.review(self.file(data=data), layout=False)

    def test_file_of_pictures_only(self):
        with self.assertRaisesRegex(cli.InputError, "только изображения"):
            cli.review(self.file(data=h.package([h.picture()], page_numbers=False)), layout=False)


class Results(Temp):
    def test_the_report_goes_to_the_work_directory(self):
        work = self.dir / "out"
        code, out, err = command(self.file(), "--no-render", "--work-dir", work)
        self.assertEqual((code, err), (0, ""))
        self.assertEqual([p.name for p in work.iterdir()], ["report.md"])     # no copy of the work
        self.assertIn("Отчёт:", out)
        self.assertIn("грубых 0, мелких 0", out)
        report = (work / "report.md").read_text(encoding="utf-8")
        self.assertTrue(report.startswith("# Проверка оформления: work.docx"))
        self.assertIn("## Использование средств Word", report)

    def test_without_a_work_directory_the_report_is_printed(self):
        code, out, _err = command(self.file(), "--no-render")
        self.assertEqual(code, 0)
        self.assertTrue(out.startswith("# Проверка оформления: work.docx"))
        self.assertIn("## Использование средств Word", out)
        self.assertEqual([p.name for p in self.dir.iterdir()], ["work.docx"])   # nothing is left behind

    def test_report_in_another_file(self):
        target = self.dir / "deep" / "otchet.md"
        code, out, _err = command(self.file(), "--no-render", "--out", target)
        self.assertEqual(code, 0)
        self.assertTrue(target.is_file())
        self.assertIn("Отчёт:", out)

    def test_json_of_a_correct_work(self):
        code, out, _err = command(self.file(), "--no-render", "--json")
        self.assertEqual(code, 0)
        data = json.loads(out)
        self.assertEqual(sorted(data), sorted(JSON_KEYS))
        self.assertEqual(data["kind"], "course")
        self.assertEqual((data["major"], data["minor"], data["findings"], data["images"]), (0, 0, [], []))
        rows = {row["id"]: row for row in data["word_usage"]}
        self.assertEqual(list(rows), [f"W-{n:02d}" for n in range(1, 12)])
        self.assertEqual([rows[key]["verdict"] for key in ("W-01", "W-03", "W-04", "W-09")],
                         ["нет", "да", "да", "—"])       # «—»: the work has no formulas at all
        self.assertTrue(data["unchecked"] and set(data["unchecked"]) <= set(RULES))

    def test_json_tells_every_finding_with_its_place(self):
        code, out, _err = command(self.file(data=h.course_work_bytes(page_numbers=False)), "--no-render", "--json")
        data = json.loads(out)
        self.assertEqual(data["major"], 1)
        item = data["findings"][0]
        self.assertEqual(sorted(item), sorted(FINDING_KEYS))
        self.assertEqual((item["rule"], item["severity"], item["title"]),
                         ("NUM-01", "major", RULES["NUM-01"]["title"]))
        self.assertTrue(item["message"])

    def test_kind_by_argument(self):
        code, out, _err = command(self.file(data=h.work_bytes("lab")), "--no-render", "--kind", "course", "--json")
        data = json.loads(out)
        self.assertEqual((code, data["kind"], data["major"]), (0, "course", 1))
        self.assertEqual([item["rule"] for item in data["findings"]], ["TTL-02"])

    def test_document_with_macros_is_not_opened_in_word(self):
        code, out, _err = command(self.file("work.docm"), "--json")
        data = json.loads(out)
        self.assertEqual((code, data["pages_exact"], data["major"]), (0, False, 0))
        self.assertTrue(any("макросами" in note for note in data["notes"]), data["notes"])

    def test_rules_table(self):
        code, out, _err = command("--rules")
        self.assertEqual((code, out), (0, rules_markdown() + "\n"))


class ExitCodes(Temp):
    def test_nothing_to_check(self):
        with self.assertRaises(SystemExit) as raised:
            command()
        self.assertEqual(raised.exception.code, 2)

    def test_file_that_cannot_be_read(self):
        code, _out, err = command(self.dir / "нет.docx", "--no-render")
        self.assertEqual((code, err.strip()), (2, f"ОШИБКА: файл не найден: {self.dir / 'нет.docx'}"))
        code, _out, err = command(self.file(data=b"not a word file"), "--no-render")
        self.assertEqual(code, 2)
        self.assertIn("ОШИБКА: «work.docx»: файл не читается как документ Word", err)

    def test_failure_inside_is_one_line(self):
        with mock.patch.object(cli, "_read", side_effect=RuntimeError("внутренняя ошибка")):
            code, _out, err = command(self.file(), "--no-render")
        self.assertEqual((code, err.strip()),
                         (1, "ОШИБКА: не удалось проверить файл (RuntimeError: внутренняя ошибка)"))


@unittest.skipUnless(render.word_installed() and render.pymupdf_available(), NO_WORD)
class ThroughWord(Temp):
    """The pages as Word lays them out: the rules of the page level switch on, a correct work stays clean."""

    def test_every_kind_is_clean_on_real_pages(self):
        for kind in ("course", "lab", "practice", "thesis"):
            with self.subTest(kind=kind):
                result = cli.review(self.file(f"{kind}.docx", h.work_bytes(kind)))
                self.assertEqual(h.found(result.ctx), set())
                self.assertEqual((result.doc.pages, result.doc.pages_exact), (7 + (kind == "thesis"), True))
                self.assertTrue(all(block.page for block in result.doc.blocks))

    def test_the_styles_of_the_template(self):
        result = cli.review(self.file(data=h.course_work_bytes(template=True)))
        self.assertEqual((h.found(result.ctx), result.doc.pages), (set(), 7))

    def test_assignment_sheet_of_the_older_blanks_on_real_pages(self):
        """The sheet opens with the same three lines as the title sheet (here on each of its pages):
        on the pages they are on their own pages, not on page 1."""
        title = h.title_page("thesis")
        parts = title + h.old_assignment_sheet() + h.work("thesis")[len(title) + len(h.ASSIGNMENT_LINES):]
        # the sheet takes three pages here, two more than in the ordinary thesis
        parts = h.with_contents(parts, tuple((text, page + 3, level) for text, page, level in h.TOC_ENTRIES))
        result = cli.review(self.file(data=h.package(parts)))
        self.assertEqual(h.found(result.ctx), set())
        self.assertEqual([b.page for b in result.doc.blocks if b.visible.startswith("МИНИСТЕРСТВО")], [1, 2, 3, 4])
        self.assertEqual((result.doc.pages, result.doc.pages_exact), (10, True))
        self.assertEqual([b.page for b in result.doc.blocks if b.visible == "Задание принял к исполнению"], [4])

    def test_a_part_left_on_the_title_sheet(self):
        """«РЕФЕРАТ» typed under the lines of the title sheet does not begin a page of its own."""
        title = h.title_page("thesis")
        parts = title + [h.centered("РЕФЕРАТ", bold=True)] + h.work("thesis")[len(title):]
        result = cli.review(self.file(data=h.package(parts)))
        self.assertIn("M HD-11", h.found(result.ctx))

    def test_the_title_sheet_of_a_referat(self):
        """On the blank of a реферат «РЕФЕРАТ» stands on the title sheet itself: nothing to remark."""
        parts = h.referat_title() + h.work("course")[len(h.title_page()):]
        result = cli.review(self.file(data=h.package(parts)))
        self.assertEqual(h.found(result.ctx), set())

    def test_images_of_the_pages(self):
        result = cli.review(self.file(), png=True)
        try:
            self.assertEqual([Path(p).name for p in result.images], [f"page-{n:02d}.png" for n in range(1, 8)])
            self.assertTrue(all(Path(p).stat().st_size > 1000 for p in result.images))
            self.assertFalse(list(result.work_dir.glob("*.docx")) or list(result.work_dir.glob("*.pdf")))
        finally:
            shutil.rmtree(result.work_dir, ignore_errors=True)      # the command leaves the images to the agent

    def test_nothing_of_the_work_stays_in_the_work_directory(self):
        result = cli.review(self.file(), work_dir=self.dir / "out")
        self.assertEqual((result.images, [p.name for p in (self.dir / "out").iterdir()]), ([], []))
