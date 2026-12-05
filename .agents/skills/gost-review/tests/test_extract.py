"""Extraction: one file -> a work directory with passports, pictures, the document and the data;
``find`` and ``zoom`` over it; the commands of the command line. The pages are written with
PyMuPDF (``tests/pdfmk.py``); rendering through Word is tested only where Word is installed."""
import contextlib
import io
import json
import os
import struct
import tempfile
import unittest
from datetime import datetime
from pathlib import Path
from unittest import mock

import tests  # noqa: F401  (puts scripts/ on sys.path)
from tests import helpers as h
from tests import pdfmk as mk
from gostreview import cli, render
from gostreview import extract as extraction

try:
    HAVE_PDF = mk.available()
except ImportError:
    HAVE_PDF = False
NEED = "нужны PyMuPDF и шрифт с кириллицой"
NO_WORD = "нужны установленный Microsoft Word и PyMuPDF"
LOW = 36                                    # dpi of the page pictures in the tests: small and quick


def png_size(path) -> tuple[int, int]:
    """The size of a PNG from its header — nothing else is read."""
    data = Path(path).read_bytes()
    return struct.unpack(">II", data[16:24])


def command(*argv: str) -> tuple[int, str, str]:
    """(exit code, what was printed, what was printed to stderr) of one command — the code
    argparse exits with included."""
    out, err = io.StringIO(), io.StringIO()
    with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
        try:
            code = cli.main(list(argv))
        except SystemExit as stop:
            code = stop.code
    return code, out.getvalue(), err.getvalue()


def wide_dpi(sheet: dict) -> int:
    """The resolution ``zoom`` keeps for a strip as wide as the text area of the page: within
    MAX_PX pixels."""
    left, right = sheet["ref"]
    return int(extraction.MAX_PX * 2.54 / (right - left + 2 * extraction.SIDE_CM))


def written(path) -> list[str]:
    return sorted(p.name for p in Path(path).iterdir())


@unittest.skipUnless(HAVE_PDF, NEED)
class Pictures(unittest.TestCase):
    """The pages as pictures, and parts of them enlarged."""

    @classmethod
    def setUpClass(cls):
        cls.tmp = tempfile.TemporaryDirectory()
        cls.dir = Path(cls.tmp.name)
        cls.pdf = mk.work_pdf(cls.dir / "course.pdf")

    @classmethod
    def tearDownClass(cls):
        cls.tmp.cleanup()

    def test_pages_as_pictures(self):
        out = self.dir / "plain"
        made = render.to_png(self.pdf, out, dpi=LOW)
        self.assertEqual([Path(p).name for p in made], [f"page-{n:02d}.png" for n in range(1, 8)])
        width, height = png_size(out / "page-01.png")
        self.assertEqual((round(width * 2.54 / LOW), round(height * 2.54 / LOW)), (21, 30))
        self.assertEqual(png_size(out / "page-07.png"), (width, height))
        self.assertEqual([Path(p).name for p in render.to_png(self.pdf, out, dpi=LOW, pages=[3])],
                         ["page-03.png"])
        self.assertEqual(written(out), [f"page-{n:02d}.png" for n in range(1, 8)])    # rewritten, not doubled

    def test_the_numbers_of_the_rows_stand_in_a_gutter(self):
        from gostreview.pagesheet import Passports
        reader = mk_reader(self.pdf)
        try:
            sheets = Passports(reader, reader.read()).all()
        finally:
            reader.close()
        marks = extraction.marks(sheets[4])
        self.assertEqual([text for _y, text in marks][:2], ["1", "2"])
        self.assertTrue(all(isinstance(y, float) for y, _text in marks))
        marked = render.to_png(self.pdf, self.dir / "marked", dpi=LOW, pages=[4],
                               marks={4: marks})[0]
        plain = png_size(self.dir / "plain" / "page-04.png")
        wide, high = png_size(marked)
        self.assertEqual(high, plain[1])                        # the gutter widens the sheet only
        self.assertAlmostEqual(wide - plain[0], render.GUTTER_CM * LOW / 2.54, delta=1.5)

    def test_a_part_of_a_page_enlarged(self):
        out = self.dir / "crop.png"
        made = render.crop(self.pdf, 5, [5.0, 2.0, 10.0, 5.0], out, dpi=100)
        self.assertEqual(made, str(out))
        width, height = png_size(out)
        self.assertAlmostEqual(width, 5.0 * 100 / 2.54, delta=1.5)
        self.assertAlmostEqual(height, 3.0 * 100 / 2.54, delta=1.5)
        # what is asked beyond the sheet is cut off, not added
        render.crop(self.pdf, 1, [15.0, 25.0, 40.0, 40.0], out, dpi=100)
        width, height = png_size(out)
        self.assertAlmostEqual(width, 6.0 * 100 / 2.54, delta=1.5)
        self.assertAlmostEqual(height, 4.7 * 100 / 2.54, delta=1.5)

    def test_what_cannot_be_cut(self):
        out = self.dir / "nothing.png"
        with self.assertRaises(render.RenderError) as caught:
            render.crop(self.pdf, 8, [1, 1, 2, 2], out)
        self.assertEqual(str(caught.exception), "в отрендеренных страницах нет листа 8 (их 7)")
        with self.assertRaises(render.RenderError) as caught:
            render.crop(self.pdf, 1, [30.0, 1.0, 40.0, 2.0], out)        # beyond the right edge
        self.assertEqual(str(caught.exception), "указанная область не пересекается с листом 1")

    def test_names_and_constants(self):
        self.assertEqual(render.PDF_NAME, "render.pdf")
        self.assertEqual((render.ZOOM_DPI, render.COPY), (300, "gost-review-copy"))
        self.assertEqual(sorted(render.REFUSED), [".docm", ".dotm"])
        self.assertEqual(extraction.WORK, "work.json")


def mk_reader(pdf):
    from gostreview.pdf_model import PdfReader
    return PdfReader(str(pdf))


class RenderChoice(unittest.TestCase):
    """Word first, LibreOffice second, and a stop asking for a PDF made by hand."""

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.dir = Path(self.tmp.name)
        self.src = self.dir / "work.docx"
        self.src.write_bytes(b"PK\x03\x04 not a real package")
        self.work = self.dir / "work"

    def tearDown(self):
        self.tmp.cleanup()

    def test_no_renderer_stops_and_asks_for_a_pdf(self):
        with mock.patch.object(render, "word_installed", return_value=False), \
                mock.patch.object(render, "libreoffice", return_value=None):
            with self.assertRaises(render.NoRenderer) as caught:
                render.to_pdf(self.src, self.work)
        self.assertIn("перевести работу в PDF", str(caught.exception))
        self.assertIn("--no-render", str(caught.exception))

    def test_libreoffice_when_word_fails(self):
        def word_fails(copy, out, timeout):
            raise render.RenderError("Word не смог открыть документ: COMException")

        def office_writes(office, copy, out, work_dir, timeout):
            out.write_bytes(b"%PDF-1.4")

        with mock.patch.object(render, "word_installed", return_value=True), \
                mock.patch.object(render, "_render_with_word", side_effect=word_fails), \
                mock.patch.object(render, "libreoffice", return_value=r"C:\LibreOffice\soffice.exe"), \
                mock.patch.object(render, "_render_with_libreoffice", side_effect=office_writes):
            made = render.to_pdf(self.src, self.work)
        self.assertEqual(Path(made), self.work / "render.pdf")
        self.assertTrue(Path(made).is_file())


@unittest.skipUnless(HAVE_PDF, NEED)
class PdfWork(unittest.TestCase):
    """A work that is a PDF: read as it is, measured, pictured, indexed."""

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.dir = Path(self.tmp.name)
        self.pdf = mk.work_pdf(self.dir / "course.pdf")
        self.work_dir = self.dir / "work"

    def tearDown(self):
        self.tmp.cleanup()

    def extract(self, **options) -> extraction.Work:
        return extraction.extract(self.pdf, work_dir=self.work_dir, dpi=LOW, **options)

    def test_what_is_written_of_the_work(self):
        work = self.extract()
        self.assertEqual(written(self.work_dir), ["document.md", "pages", "passport", "work.json"])
        self.assertEqual(written(self.work_dir / "passport"), [f"page-{n:02d}.md" for n in range(1, 8)])
        self.assertEqual(written(self.work_dir / "pages"), [f"page-{n:02d}.png" for n in range(1, 8)])
        self.assertEqual(len(work.images), 7)
        self.assertEqual((work.pages, work.rendered, work.dpi, work.notes, work.facts), (7, True, LOW, [], None))
        self.assertEqual(work.to_dict(), {
            "file": "course.pdf", "work_dir": str(self.work_dir), "kind": None, "pages": 7, "rendered": True,
            "dpi": LOW, "images": 7, "document": str(self.work_dir / "document.md"),
            "passports": str(self.work_dir / "passport"), "pages_dir": str(self.work_dir / "pages"),
            "notes": []})
        self.assertFalse(list(self.work_dir.glob("gost-review-copy*")))      # a PDF is not copied

    def test_the_document(self):
        self.extract()
        text = (self.work_dir / "document.md").read_text(encoding="utf-8")
        self.assertTrue(text.startswith("# Работа: course.pdf\n\n- 7 страниц — PDF прочитан как есть.\n"
                                        "- Вид работы не задан: о нём говорят признаки в разделе «Начало работы» ниже.\n"))
        self.assertNotIn("## Файл Word", text)
        self.assertNotIn("Что не удалось", text)
        for part in ("## Начало работы", "## Листы, поля, шрифты, интервалы — по всей работе", "## Номера страниц",
                     "## Работа по страницам (одна строка — один лист)", "## Содержание и страницы",
                     "## Найденные признаки набора"):
            self.assertIn(part, text)
        self.assertIn("- **с. 6** (номер «6») — **заключение**; начало: стр. 1 «ЗАКЛЮЧЕНИЕ»", text)

    def test_the_passports_carry_what_the_whole_work_says_of_the_page(self):
        work = self.extract()
        fourth = (self.work_dir / "passport" / "page-04.md").read_text(encoding="utf-8")
        self.assertTrue(fourth.startswith("# Страница 4 из 7\n"))
        self.assertIn("| № | сверху, см | слева | справа | шрифт | интервал | абз. | текст |", fourth)
        self.assertIn("- ¶1; похоже на заголовок (уровень 1): 1 (полужирный, первая строка листа); "
                      "в содержании: с. 4", fourth)
        self.assertIn("## Место страницы в работе\nЧасть работы: основная часть, раздел 1 «1 Название раздела».", fourth)
        self.assertEqual(work.index.for_page(4)["tail"], ["Часть работы: основная часть, раздел 1 "
                                                           "«1 Название раздела»."])

    def test_the_data_of_the_work(self):
        self.extract()
        data = extraction.read_work(self.work_dir)
        self.assertEqual(sorted(data), ["dpi", "file", "images", "index", "kind", "notes", "pages", "pdf", "profile",
                                        "rendered", "rows", "sheets", "source"])
        self.assertEqual((data["source"], data["kind"], data["pages"], data["rendered"], data["dpi"]),
                         ("course.pdf", None, 7, True, LOW))
        self.assertEqual(Path(data["pdf"]).samefile(self.pdf), True)
        self.assertIsNone(data["file"])
        self.assertEqual(sorted(data["sheets"], key=int), [str(n) for n in range(1, 8)])
        self.assertEqual(data["sheets"]["4"]["ref"], [3.0, 19.5])        # the edges of the text area, from the left
        picture = data["sheets"]["5"]["items"][0]                 # [n, kind, top, bottom, x0, x1]
        self.assertEqual(picture[:2], [1, "picture"])
        self.assertAlmostEqual(picture[2], 2.0, delta=0.1)         # where the fixture drew it
        self.assertAlmostEqual(picture[3] - picture[2], 6.0, delta=0.1)
        self.assertAlmostEqual(picture[5] - picture[4], 10.0, delta=0.1)
        self.assertEqual([r[0] for r in data["rows"]["6"] if "ЗАКЛЮЧЕНИЕ" in (r[1] or "")], [1])
        numbered = [u["marks"]["number"] for u in data["index"]["headings"] if u["marks"].get("number")]
        self.assertEqual(numbered, ["1", "1.1"])

    def test_the_kind_given_at_the_start(self):
        work = self.extract(kind="course")
        self.assertEqual((work.doc.kind, work.doc.kind_source), ("course", "argument"))
        self.assertIn("- Вид работы задан при запуске: пояснительная записка к курсовой работе (проекту).",
                      (self.work_dir / "document.md").read_text(encoding="utf-8"))
        self.assertEqual(extraction.read_work(self.work_dir)["kind"], "course")

    def test_without_the_pictures(self):
        work = self.extract(png=False)                              # not asked for — nothing to say
        self.assertEqual((work.images, work.notes), ([], []))
        self.assertEqual(written(self.work_dir), ["document.md", "passport", "work.json"])
        self.assertIsNone(work.to_dict()["pages_dir"])

    def test_what_cannot_be_read(self):
        with self.assertRaises(extraction.InputError) as caught:
            extraction.extract(self.dir / "no.pdf", work_dir=self.work_dir)
        self.assertIn("файл не найден", str(caught.exception))
        other = self.dir / "work.odt"
        other.write_bytes(b"x")
        with self.assertRaises(extraction.InputError) as caught:
            extraction.extract(other, work_dir=self.work_dir)
        self.assertIn("поддерживаются файлы .docx, .doc, .rtf и .pdf", str(caught.exception))
        with self.assertRaises(extraction.InputError) as caught:
            extraction.extract(self.pdf, kind="essay", work_dir=self.work_dir)
        self.assertEqual(str(caught.exception), "--kind: одно из lab, practice, course, thesis")
        broken = self.dir / "broken.pdf"
        broken.write_bytes(b"%PDF-1.7\nnothing that is a page")
        with self.assertRaises(extraction.InputError) as caught:
            extraction.extract(broken, work_dir=self.work_dir)
        self.assertTrue(str(caught.exception).startswith("«broken.pdf»: "), str(caught.exception))

    def test_a_work_directory_used_for_another_work_keeps_nothing_of_it(self):
        (self.work_dir / "passport").mkdir(parents=True)
        (self.work_dir / "pages").mkdir()
        for name in ("passport/page-01.md", "passport/page-08.md", "passport/page-99.md", "pages/page-08.png",
                     "pages/page-12.png", "passport/notes.txt"):
            (self.work_dir / name).write_text("old", encoding="utf-8")
        self.extract()
        self.assertEqual(written(self.work_dir / "passport"),
                         ["notes.txt"] + [f"page-{n:02d}.md" for n in range(1, 8)])
        self.assertEqual(written(self.work_dir / "pages"), [f"page-{n:02d}.png" for n in range(1, 8)])

    def test_find(self):
        self.extract()
        found = extraction.find(self.work_dir, "заключени")
        self.assertEqual([(f["page"], f["row"], f["match"]) for f in found],
                         [(2, 5, "ЗАКЛЮЧЕНИ"), (6, 1, "ЗАКЛЮЧЕНИ")])       # the row of the contents and the heading
        self.assertEqual((found[0]["before"], found[0]["match"]), ("", "ЗАКЛЮЧЕНИ"))
        self.assertTrue(found[0]["after"].startswith("Е......"))          # the leader dots of the contents row
        self.assertTrue(found[0]["after"].endswith("…"))                  # … and they go on beyond the quote
        self.assertEqual([(f["page"], f["row"]) for f in extraction.find(self.work_dir, "источник\\w*", limit=3)],
                         [(2, 6), (3, 20), (3, 20)])
        self.assertEqual(extraction.find(self.work_dir, "такого слова нет"), [])
        with self.assertRaises(extraction.WorkError) as caught:
            extraction.find(self.work_dir, "(open")
        self.assertTrue(str(caught.exception).startswith("неверное выражение поиска"))
        # what stands around is cut at whole words and marked where the row goes on
        place = extraction.find(self.work_dir, "рисун\\w* 1")[0]
        self.assertEqual((place["page"], place["row"], place["before"], place["match"], place["after"]),
                         (4, 21, "Схема объекта показана на ", "рисунке 1", ". Данные сведены в таблицу 1."))
        long = "слово " * 30 + "искомое" + " хвост" * 30
        self.assertEqual(extraction.around(long, long.index("искомое"), long.index("искомое") + 7),
                         ("…" + "слово " * 6, " хвост" * 6 + "…"))

    def test_zoom(self):
        self.extract()
        made = extraction.zoom(self.work_dir, 5, rows=(1, 3))
        self.assertEqual((made["page"], made["rows"]), (5, [1, 3]))
        self.assertEqual(Path(made["path"]).name, "page-05-rows-1-3.png")
        self.assertTrue(Path(made["path"]).is_file())
        sheet = extraction.read_work(self.work_dir)["sheets"]["5"]
        self.assertEqual((sheet["ref"], made["dpi"]), ([3.0, 19.5], wide_dpi(sheet)))
        self.assertEqual(Path(extraction.zoom(self.work_dir, 5, rows=(2, 2))["path"]).name, "page-05-rows-2.png")
        made = extraction.zoom(self.work_dir, 5, box=(2.5, 1.5, 18.5, 9.5))
        self.assertEqual(Path(made["path"]).name, "page-05-box-2_5-1_5-18_5-9_5.png")
        self.assertEqual(made["dpi"], 285)                      # 16 см wide: kept within 1800 pixels
        made = extraction.zoom(self.work_dir, 5, box=(2.5, 1.5, 8.5, 9.5), dpi=600)
        self.assertEqual(made["dpi"], 600)                      # a narrow part keeps what was asked for
        self.assertEqual(written(self.work_dir / "zoom"),
                         ["page-05-box-2_5-1_5-18_5-9_5.png", "page-05-box-2_5-1_5-8_5-9_5.png",
                          "page-05-rows-1-3.png", "page-05-rows-2.png"])
        width, _height = png_size(self.work_dir / "zoom" / "page-05-box-2_5-1_5-18_5-9_5.png")
        self.assertGreater(width, 1790)                         # the strip as wide as asked for …
        self.assertLessEqual(width, extraction.MAX_PX)           # … and never wider than the model looks at

    def test_what_cannot_be_zoomed(self):
        self.extract()
        with self.assertRaises(extraction.WorkError) as caught:
            extraction.zoom(self.work_dir, 5, rows=(1, 500))
        self.assertRegex(str(caught.exception), r"^на листе 5 нет строк 1–500 \(есть 1–\d+\)$")
        with self.assertRaises(extraction.WorkError) as caught:
            extraction.zoom(self.work_dir, 9)
        self.assertEqual(str(caught.exception), "в работе нет листа 9")
        with self.assertRaises(extraction.WorkError) as caught:
            extraction.zoom(self.work_dir, 5, box=(1, 2, 3))
        self.assertIn("четыре числа", str(caught.exception))
        with self.assertRaises(extraction.WorkError) as caught:
            extraction.zoom(self.work_dir, 5, box=(5, 5, 3, 3))
        self.assertIn("левый верхний угол", str(caught.exception))
        with self.assertRaises(extraction.WorkError) as caught:
            extraction.zoom(self.dir, 1)
        self.assertIn("не каталог работы", str(caught.exception))

    def test_the_commands(self):
        code, out, err = command("extract", str(self.pdf), "--work-dir", str(self.work_dir), "--dpi", str(LOW))
        self.assertEqual((code, err), (0, ""))
        self.assertEqual(out, f"Каталог работы: {self.work_dir}\n"
                              "Файл: course.pdf — листов 7; листы отрендерены; вид работы: не задан.\n"
                              "Записано: document.md, work.json, passport/page-NN.md, pages/page-NN.png.\n"
                              f"Дальше: gost_review.py journal \"{self.work_dir}\" — начнёт журнал проверки.\n")
        code, out, _err = command("extract", str(self.pdf), "--work-dir", str(self.work_dir), "--kind", "course",
                                  "--no-png", "--json")
        self.assertEqual(code, 0)
        said = json.loads(out)
        self.assertEqual((said["kind"], said["images"], said["pages_dir"], said["pages"]), ("course", 0, None, 7))
        self.assertEqual(written(self.work_dir / "pages"), [f"page-{n:02d}.png" for n in range(1, 8)])
        code, out, err = command("find", str(self.work_dir), "рисун\\w* 1")
        self.assertEqual((code, err), (0, ""))
        self.assertEqual(out, "Найдено мест: 2.\n"
                              "с. 4, стр. 21: Схема объекта показана на **рисунке 1**. Данные сведены в таблицу 1.\n"
                              "с. 5, стр. 2: **Рисунок 1** — Схема объекта\n")
        code, out, err = command("find", str(self.work_dir), "нет такого текста")
        self.assertEqual((code, out), (0, "Не найдено.\n"))
        code, out, err = command("find", str(self.work_dir), "заключени", "--limit", "1")
        self.assertEqual(out.split("\n")[0], "Найдено мест: 1 (показаны не все — уточните поиск или поднимите --limit).")
        code, out, err = command("find", str(self.work_dir), "заключени", "--json")
        self.assertEqual(json.loads(out)[1]["row"], 1)
        code, out, err = command("zoom", str(self.work_dir), "--page", "5", "--rows", "2-3")
        self.assertEqual(code, 0)
        self.assertEqual(out, f"Увеличено: {self.work_dir / 'zoom' / 'page-05-rows-2-3.png'} — лист 5, "
                              f"строки 2–3, {wide_dpi(extraction.read_work(self.work_dir)['sheets']['5'])} dpi.\n")
        code, out, _err = command("zoom", str(self.work_dir), "--page", "5", "--box", "2,1;8,4", "--dpi", "200")
        self.assertEqual((code, out.split(" — ")[1]), (0, "лист 5, область 2–8 см × 1–4 см, 200 dpi.\n"))

    def test_the_commands_say_what_is_wrong(self):
        code, out, err = command("extract", str(self.dir / "no.pdf"))
        self.assertEqual((code, out, err), (2, "", "ОШИБКА: файл не найден: " + str(self.dir / "no.pdf") + "\n"))
        self.extract()
        code, out, err = command("extract", str(self.pdf), "--kind", "essay")
        self.assertEqual((code, out), (2, ""))                       # argparse refuses the unknown kind itself
        self.assertIn("argument --kind: invalid choice: 'essay'", err)
        code, out, err = command("find", str(self.work_dir), "(open")
        self.assertEqual((code, out, err[:9]), (2, "", "ОШИБКА: н"))
        code, out, err = command("find", str(self.dir), "anything")
        self.assertEqual((code, out), (2, ""))
        self.assertIn("не каталог работы", err)
        for argv, words in ((("--page", "9", "--rows", "1-2"), "в работе нет листа 9"),
                            (("--page", "5", "--rows", "8-3"), "первая строка не больше последней"),
                            (("--page", "5", "--rows", "a-b"), "номера строк паспорта через дефис"),
                            (("--page", "5", "--box", "1,2,3"), "четыре числа через запятую"),
                            (("--page", "5", "--box", "5,5,3,3"), "левый верхний угол")):
            with self.subTest(argv=argv):
                code, out, err = command("zoom", str(self.work_dir), *argv)
                self.assertEqual((code, out), (2, ""))
                self.assertIn(words, err)
        with contextlib.redirect_stderr(io.StringIO()) as err, self.assertRaises(SystemExit) as caught:
            cli.main(["zoom", str(self.work_dir), "--page", "5"])
        self.assertEqual(caught.exception.code, 2)
        self.assertIn("укажите --rows N-M или --box X0,Y0,X1,Y1", err.getvalue())


class FileOnly(unittest.TestCase):
    """A Word file that is not rendered: what the file alone says — paragraphs, styles, facts."""

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.dir = Path(self.tmp.name)
        (self.dir / "course.docx").write_bytes(h.course_work_bytes())
        self.work_dir = self.dir / "work"

    def tearDown(self):
        self.tmp.cleanup()

    def test_what_the_file_alone_gives(self):
        work = extraction.extract(self.dir / "course.docx", work_dir=self.work_dir, png=False, layout=False)
        self.assertEqual((work.rendered, work.images, work.facts is not None), (False, [], True))
        self.assertEqual(work.notes, ["Страницы не отрендерены (--no-render): листы не измерены, "
                                      "номера страниц приблизительные — по разрывам файла."])
        self.assertEqual(written(self.work_dir), ["document.md", "passport", "work.json"])
        self.assertFalse((self.work_dir / "gost-review-copy.docx").exists())     # the copy is gone
        text = (self.work_dir / "document.md").read_text(encoding="utf-8")
        self.assertEqual((work.pages, work.to_dict()["pages"]), (6, 6))
        self.assertIn("- 6 страниц — приблизительно, по разрывам файла: листы не отрендерены и не измерены.\n",
                      text)
        self.assertIn("- Что не удалось:\n  - Страницы не отрендерены (--no-render)", text)
        self.assertIn("## Файл Word", text)
        self.assertIn("| 1 | ВВЕДЕНИЕ | 3 | с. 3 | табуляция |", text)
        self.assertIn("- **с. 3** (номер не виден) — **введение**.", text)      # not «номера нет»: nobody looked
        self.assertIn("## Номера страниц\n\nСтраницы не отрендерены: номеров на листах не видно", text)
        data = extraction.read_work(self.work_dir)
        self.assertEqual((data["rendered"], data["pdf"], data["sheets"]["4"]["ref"]), (False, None, None))
        self.assertEqual([r[0] for r in data["rows"]["3"]], [1, 2, 3, 4, 5])
        fourth = (self.work_dir / "passport" / "page-04.md").read_text(encoding="utf-8")
        self.assertIn("Страницы не отрендерены: есть только то, что объявлено в файле", fourth)
        self.assertIn("Абзацы файла (стиль; как задано в файле; особые признаки; текст):", fourth)
        self.assertIn("- ¶1 — «heading 1»; заголовок по стилю (уровень 1): 1", fourth)

    def test_find_and_zoom_without_pages(self):
        self.test_what_the_file_alone_gives()
        found = extraction.find(self.work_dir, "Цель работы раскрыта")
        self.assertEqual([(f["page"], f["row"], f["match"]) for f in found], [(3, 5, "Цель работы раскрыта")])
        code, out, err = command("find", str(self.work_dir), "Цель работы раскрыта")
        self.assertEqual(out, "Найдено мест: 1.\nс. 3, ¶ 5: **Цель работы раскрыта** в источнике [1]. "
                              "Методика взята из…\n")
        with self.assertRaises(extraction.WorkError) as caught:
            extraction.zoom(self.work_dir, 3, rows=(1, 1))
        self.assertEqual(str(caught.exception), "страницы работы не отрендерены — увеличить нечего")
        code, out, err = command("extract", str(self.dir / "course.docx"), "--work-dir", str(self.work_dir),
                                 "--no-render", "--json")
        self.assertEqual(code, 0)
        self.assertEqual(json.loads(out)["notes"],
                         [f"Каталог «{self.work_dir}» уже содержит результаты проверки — они перезаписываются. "
                          "Каждой проверке — свой каталог: запустите команду без --work-dir.",
                          "Страницы не отрендерены (--no-render): листы не измерены, "
                          "номера страниц приблизительные — по разрывам файла.",
                          "Изображения страниц не построены: нет отрендеренных страниц."])

    def test_a_damaged_word_file(self):
        broken = self.dir / "broken.docx"
        broken.write_bytes(b"PK\x03\x04 not really a package")
        with self.assertRaises(extraction.InputError) as caught:
            extraction.extract(broken, work_dir=self.work_dir, layout=False)
        self.assertIn("файл не читается как документ Word", str(caught.exception))
        self.assertFalse(list(self.work_dir.glob("gost-review-copy*")))


@unittest.skipUnless(HAVE_PDF and render.word_installed() and render.pymupdf_available(), NO_WORD)
class ThroughWord(unittest.TestCase):
    """A Word file rendered through Word: the pages measured, the paragraphs of the file coupled
    with the rows of the pages, the pictures written, the rendering kept for ``zoom``."""

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.dir = Path(self.tmp.name)
        (self.dir / "course.docx").write_bytes(h.course_work_bytes())
        self.work_dir = self.dir / "work"

    def tearDown(self):
        self.tmp.cleanup()

    def test_extract(self):
        code, out, err = command("extract", str(self.dir / "course.docx"), "--work-dir", str(self.work_dir),
                                 "--dpi", str(LOW))
        self.assertEqual((code, err), (0, ""))
        self.assertEqual(out.split("\n")[1], "Файл: course.docx — листов 7; листы отрендерены; вид работы: не задан.")
        self.assertEqual(written(self.work_dir), ["document.md", "pages", "passport", "render.pdf", "work.json"])
        self.assertFalse(list(self.work_dir.glob("gost-review-copy*")))       # Word opened the copy; it is gone
        self.assertFalse(list(self.dir.glob("~$*")))                          # and the teacher's file is untouched
        data = extraction.read_work(self.work_dir)
        self.assertEqual((data["pages"], data["rendered"], Path(data["pdf"]).name), (7, True, "render.pdf"))
        self.assertIsNotNone(data["file"])
        self.assertIn("поле PAGE", (self.work_dir / "document.md").read_text(encoding="utf-8"))
        fourth = (self.work_dir / "passport" / "page-04.md").read_text(encoding="utf-8")
        self.assertIn("¶1 — «heading 1»; заголовок по стилю (уровень 1): 1", fourth)
        self.assertIn("в содержании: с. 4", fourth)
        self.assertIn("Края текста на листе", fourth)
        code, out, _err = command("find", str(self.work_dir), "заключени")
        self.assertEqual([line.split(":")[0] for line in out.strip().split("\n")[1:]], ["с. 2, стр. 5", "с. 6, стр. 1"])
        made = extraction.zoom(self.work_dir, 6, rows=(1, 1))
        self.assertEqual(Path(made["path"]).name, "page-06-rows-1.png")
        self.assertGreater(Path(made["path"]).stat().st_size, 1000)


class RunDir(unittest.TestCase):
    """The directory a check owns when ``--work-dir`` is not given: one per check, so the
    results of the earlier checks are never overwritten."""

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name)
        self.when = datetime(2026, 11, 29, 17, 6, 5)

    def tearDown(self):
        self.tmp.cleanup()

    def test_name(self):
        made = extraction.run_dir(Path("Лежев_ВКР (1).docx"), when=self.when, root=self.root)
        self.assertEqual(made, self.root / "2026-11-29 17-06-05 Лежев_ВКР (1)")
        self.assertFalse(made.exists())                  # only the name; the caller makes the folder

    def test_taken_name_gets_a_number(self):
        extraction.run_dir(Path("work.docx"), when=self.when, root=self.root).mkdir(parents=True)
        second = extraction.run_dir(Path("work.docx"), when=self.when, root=self.root)
        self.assertEqual(second.name, "2026-11-29 17-06-05 work (2)")
        second.mkdir(parents=True)
        self.assertEqual(extraction.run_dir(Path("work.docx"), when=self.when, root=self.root).name,
                         "2026-11-29 17-06-05 work (3)")

    def test_bad_signs_and_long_names(self):
        made = extraction.run_dir(Path('a<b:c"d|e?f*g*h.pdf'), when=self.when, root=self.root)
        self.assertEqual(made.name, "2026-11-29 17-06-05 a_b_c_d_e_f_g_h")
        long = "у" * 100
        made = extraction.run_dir(Path(long + ".pdf"), when=self.when, root=self.root)
        self.assertEqual(made.name, f"2026-11-29 17-06-05 {long[:extraction.MAX_NAME]}")


@unittest.skipUnless(HAVE_PDF, NEED)
class DefaultDir(unittest.TestCase):
    """``extract`` without ``--work-dir`` writes into a directory of its own under the current
    folder; writing into a folder that already holds a check says so in its notes."""

    def test_extract_makes_its_own_dir(self):
        with tempfile.TemporaryDirectory() as tmp:
            pdf = mk.work_pdf(Path(tmp) / "course.pdf")
            old = os.getcwd()
            os.chdir(tmp)
            try:
                work = extraction.extract(pdf, dpi=LOW)
            finally:
                os.chdir(old)
            self.assertEqual(work.work_dir.parent.parent, Path(tmp))
            self.assertEqual(work.work_dir.parent.name, extraction.RUNS)
            self.assertTrue((work.work_dir / extraction.WORK).is_file())

    def test_rerun_into_the_same_dir_warns(self):
        with tempfile.TemporaryDirectory() as tmp:
            pdf = mk.work_pdf(Path(tmp) / "course.pdf")
            first = extraction.extract(pdf, work_dir=Path(tmp) / "w", dpi=LOW)
            self.assertFalse(any("перезаписываются" in note for note in first.notes))
            again = extraction.extract(pdf, work_dir=Path(tmp) / "w", dpi=LOW)
            self.assertTrue(any("перезаписываются" in note for note in again.notes))


if __name__ == "__main__":
    unittest.main()
