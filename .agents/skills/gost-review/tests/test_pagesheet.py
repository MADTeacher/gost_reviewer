"""The passport of a page: what is measured, how it is shown, and how the paragraphs of the file
are coupled with the rows of the page.

The pages are written with PyMuPDF (``tests/pdfmk.py``); everything that needs them is skipped
where it is not installed or the machine has no serif face with Cyrillic.
"""
import tempfile
import unittest
from pathlib import Path

import tests  # noqa: F401  (puts scripts/ on sys.path)
from tests import helpers as h
from tests import pdfmk as mk
from gostreview import stitch
from gostreview.model import Block, DocxInfo, Document, Seg
from gostreview.pagesheet import Passports, _flags, _share, from_docx, laid, markdown, num, shown, style_code, tighten
from gostreview.pdf_model import PdfReader

try:
    import pymupdf
    HAVE_PDF = mk.available()
except ImportError:
    HAVE_PDF = False

NEED = "нужны PyMuPDF и шрифт с кириллицей"
LONG = ("Рассматриваемая модель опирается на понятие состояния объекта и переходов между ними. "
        "Каждый переход снабжён условием срабатывания и действием, которое выполняется при переходе. "
        "Такое описание позволяет обнаружить недостижимые состояния и лишние переходы на раннем этапе. "
        "Проверка свойств модели выполняется на множестве тестовых сценариев, подготовленных заранее. "
        "По результатам проверки строится отчёт, в котором перечислены найденные особенности модели.")
FIRST = "Цель работы состоит в построении модели состояния объекта"
SECOND = "Задачей работы является программная реализация модели"


def file(*blocks) -> Document:
    """The model of a Word file: no page numbers of its own (``stitch`` finds them)."""
    return Document("work.docx", list(blocks), docx=DocxInfo())


def para(idx: int, text: str, **extra) -> Block:
    return Block(idx, text, [Seg(text, extra.pop("font", None))], **extra)


class Words(unittest.TestCase):
    """What needs no PDF."""

    def test_number_as_written(self):
        self.assertEqual(num(1.25), "1,25")
        self.assertEqual(num(0.004), "0,00")
        self.assertEqual(num(None), "—")
        self.assertEqual(num(3.0, 1), "3,0")

    def test_shown_text(self):
        self.assertEqual(shown("Обычная строка текста"), "Обычная строка текста")
        self.assertEqual(shown("Введение" + "." * 40 + "3"), "Введение……3")
        self.assertEqual(shown("\tОтступ табуляцией"), "⇥Отступ табуляцией")
        self.assertEqual(len(shown("слово " * 100)), 150)
        self.assertTrue(shown("слово " * 100).endswith("…"))

    def test_tighten_keeps_the_signs_of_a_listing(self):
        self.assertEqual(tighten("  },  "), "},")
        self.assertNotEqual(tighten("}"), tighten("},"))

    def test_a_short_italic_word_is_named(self):
        """A tenth of the line in italics is not seen in the share — the words in italics are named."""
        class Row:
            bold = 0.0
            segs = [Seg("Проведённый анализ с использованием нотаций "), Seg("UML и BPMN", italic=True),
                    Seg(" позволил детально спроектировать поведение системы, определить этапы.")]

        main = {"font": None, "size": None}

        def code():
            return style_code({"font": None, "size": None, **_flags(Row())}, main)

        self.assertEqual(code(), "курсивом: UML и BPMN")
        Row.segs = [Seg("Целая строка набрана курсивом", italic=True)]
        self.assertEqual(code(), "курсив")                                 # the share says it by itself
        Row.segs = [Seg("Обычная строка")]
        self.assertEqual(code(), "")

    def test_a_line_step_to_the_precision_of_the_sheet(self):
        # Word lays lines out in whole twips: one and a half comes out as 1,49, 1,50 or 1,51
        for share in (1.49, 1.5, 1.51, 1.01, 1.99):
            self.assertEqual(_share(share), round(share * 20) / 20)
        self.assertEqual(_share(1.47), 1.47)                       # a step of its own keeps its hundredths
        self.assertEqual(_share(0.94), 0.95)
        self.assertEqual(_share(2.38), 2.38)

    def test_how_a_paragraph_lies(self):
        def row(left, right):
            return {"left": left, "right": right}
        self.assertEqual(laid([row(1.25, 0.01), row(0.0, 0.01), row(0.0, 11.6)]),
                         "по ширине, отступ 1-й строки 1,25 см")
        self.assertEqual(laid([row(6.9, 6.9)]), "одна строка, по центру")
        self.assertEqual(laid([row(0.0, 0.0), row(0.0, 0.0)]), "по ширине, без отступа")
        self.assertEqual(laid([row(0.64, 0.64), row(0.0, 0.01)], declared="both"),
                         "по ширине, отступ 1-й строки 0,64 см")
        # the lines after the first begin further right than it: a hanging indent
        self.assertEqual(laid([row(0.0, 0.01), row(0.64, 0.01)]), "по ширине, выступ 0,64 см, слева 0,64 см")
        # a continuation of a paragraph has no first line of its own here
        self.assertEqual(laid([row(0.0, 0.0), row(0.0, 5.0)], goes_before=True), "по ширине")
        self.assertIsNone(laid([]))


@unittest.skipUnless(HAVE_PDF, NEED)
class Measured(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.dir = Path(self.tmp.name)

    def tearDown(self):
        self.tmp.cleanup()

    def passports(self, writer: mk.Writer, doc: Document | None = None) -> Passports:
        reader = PdfReader(writer.save(self.dir / "work.pdf"))
        layout = reader.read()
        if doc is not None:
            stitch.attach(doc, layout)
        return Passports(reader, layout, doc)

    def test_a_page_with_a_heading_paragraphs_a_picture_and_a_table(self):
        w = mk.Writer()
        w.new_page()
        w.centred("ВВЕДЕНИЕ", bold=True)
        w.paragraph(FIRST + " и проверке её на данных.")
        w.picture(h.png(), 10.0, 6.0)
        w.centred("Рисунок 1 — Схема объекта")
        w.line("Таблица 1 — Данные объекта", x=mk.LEFT)
        w.table([["Параметр", "Значение"], ["Скорость", "10"]])
        w.paragraph(LONG)                     # running text: the page shows where its edges are
        kept = len(w.wrap(LONG))
        sheet = self.passports(w).build(1)

        self.assertEqual((sheet["page"], sheet["of"], sheet["size"]), (1, 1, [21.0, 29.7]))
        self.assertEqual((sheet["number"]["value"], sheet["number"]["text"], sheet["number"]["place"]),
                         (1, "1", "внизу"))
        self.assertEqual(sheet["ref"], [3.0, 19.5])          # where the running text begins and ends
        self.assertEqual((sheet["edges"]["left"], sheet["edges"]["top"]), (3.0, 2.0))
        self.assertEqual(sheet["main"], {"font": w.family, "size": mk.SIZE})
        rows = [i for i in sheet["items"] if i["kind"] == "row"]
        self.assertEqual(len(rows), 8 + kept)      # the heading, two lines, the paragraph, the caption,
        first, second = rows[1], rows[2]          # the name of the table, its two rows, the number
        self.assertAlmostEqual(first["left"], 1.25, places=2)      # the first line is indented
        self.assertAlmostEqual(second["left"], 0.0, places=2)
        self.assertAlmostEqual(second["space"], 1.5, places=2)    # one and a half spacing
        self.assertEqual(rows[0]["bold"], 1.0)
        self.assertTrue(rows[-1]["step"] is None and rows[-1]["tag"] == "number")
        self.assertEqual(len(sheet["tables"]), 1)
        table = sheet["tables"][0]
        self.assertEqual((table["rows"], table["cols"], table["borders"], table["first_row"]),
                         (2, 2, "lines", ["Параметр", "Значение"]))
        self.assertEqual([round(x, 1) for x in table["columns"]], [3.0, 9.0])
        picture = next(i for i in sheet["items"] if i["kind"] == "picture")
        self.assertEqual((picture["cm"], picture["px"]), ([10.0, 6.0], [1200, 720]))
        self.assertEqual(picture["dpi"], 305)
        self.assertIn("Параметр │ Значение", [i["text"] for i in rows])

    def test_markdown_of_the_page(self):
        w = mk.Writer()
        w.new_page()
        w.centred("ВВЕДЕНИЕ", bold=True)
        w.paragraph(FIRST + " и проверке её на данных.")
        w.picture(h.png(), 10.0, 6.0)
        w.centred("Рисунок 1 — Схема объекта")
        text = markdown(self.passports(w).build(1))
        for line in ("# Страница 1 из 1", "Лист 21,0 × 29,7 см — A4.",
                     "Номер страницы: «1» внизу по центру", "Края текста на листе",
                     "| № | сверху, см | слева | справа | шрифт | интервал | абз. | текст |",
                     "[рисунок 10,0 × 6,0 см]", "номер страницы: «1»"):
            self.assertIn(line, text)
        heading = next(line for line in text.split("\n") if line.startswith("| 1 | "))
        self.assertIn("полужирный", heading)                     # the heading is bold
        self.assertTrue(text.endswith("\n"))

    def test_a_landscape_sheet_of_its_own(self):
        """A landscape page in a portrait work keeps the edges its own running text shows."""
        w = mk.Writer()
        w.new_page()
        w.paragraph(LONG)
        w.new_page(wide=True)
        wide = mk.HEIGHT - mk.LEFT - mk.RIGHT
        words = LONG.split()
        line, used = [], 0.0
        for word in words:                       # one full line of the wide page
            wide_word = w.regular.text_length(word, fontsize=mk.SIZE)
            if used + wide_word > wide:
                break
            line.append(word)
            used += wide_word + w.regular.text_length(" ", fontsize=mk.SIZE)
        w.line(" ".join(line), x=mk.LEFT)
        w.line("Короткая строка в конце страницы.", x=mk.LEFT)
        sheets = self.passports(w)
        self.assertEqual(sheets.build(1)["ref"], [3.0, 19.5])    # the edges of the portrait pages
        sheet = sheets.build(2)
        self.assertEqual(sheet["size"], [29.7, 21.0])
        self.assertEqual(sheet["ref"][0], 3.0)               # the edges this wide page shows itself
        self.assertGreater(sheet["ref"][1], 25.0)
        self.assertEqual(sheet["edges"]["left"], 3.0)

    def test_a_paragraph_over_two_pages(self):
        w = mk.Writer()
        w.new_page()
        lines = w.wrap(LONG)
        kept = len(lines) - 3               # the lines of the paragraph that go over to page 2
        w.write(lines[:3])
        w.new_page()
        w.write(lines[3:], indent=0.0)
        w.paragraph(SECOND + " и её проверка на тестовых сценариях.")
        w.paragraph("Третий абзац второй страницы.")
        doc = file(para(0, LONG), para(1, SECOND + " и её проверка на тестовых сценариях."),
                   para(2, "Третий абзац второй страницы."))
        sheets = self.passports(w, doc)
        first, second = sheets.build(1), sheets.build(2)
        self.assertEqual([p["rows"] for p in first["paras"]], [[1, 2, 3]])
        self.assertEqual(second["paras"][0]["rows"], list(range(1, kept + 1)))
        self.assertIn("начало абзаца на с. 1", second["paras"][0]["notes"])
        self.assertEqual([p["rows"] for p in second["paras"][1:]], [[kept + 1, kept + 2], [kept + 3]])
        self.assertIn("¶1 (без стиля); на листе: по ширине, шаг 24,2 пт; начало абзаца на с. 1",
                      markdown(second))
        self.assertNotIn("не найден", markdown(second))


@unittest.skipUnless(HAVE_PDF, NEED)
class Coupled(unittest.TestCase):
    """Paragraphs of the file and rows of the page: every paragraph takes its own rows."""

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.dir = Path(self.tmp.name)

    def tearDown(self):
        self.tmp.cleanup()

    def sheet(self, doc: Document, write) -> dict:
        w = mk.Writer()
        w.new_page()
        write(w)
        reader = PdfReader(w.save(self.dir / "work.pdf"))
        layout = reader.read()
        stitch.attach(doc, layout)
        return Passports(reader, layout, doc).build(1)

    def test_paragraphs_take_their_rows_and_the_heading_its_own(self):
        doc = file(para(0, "ВВЕДЕНИЕ"), para(1, FIRST + " и проверке её на данных."), para(2, LONG))
        sheet = self.sheet(doc, lambda w: (w.centred("ВВЕДЕНИЕ", bold=True),
                                           w.paragraph(FIRST + " и проверке её на данных."), w.paragraph(LONG)))
        rows = [p["rows"] for p in sheet["paras"]]
        self.assertEqual(rows[0], [1])
        self.assertEqual(rows[1], [2, 3])
        self.assertEqual(rows[2][0], 4)
        self.assertEqual(sorted(n for own in rows for n in own),
                         [i["n"] for i in sheet["items"] if i["kind"] == "row" and i["tag"] is None])
        text = markdown(sheet)
        self.assertIn("¶1 (без стиля); на листе: одна строка, по центру", text)
        self.assertIn("¶2 (без стиля); на листе: по ширине, отступ 1-й строки 1,25 см", text)

    def test_a_hidden_text_has_no_rows_and_is_said_so(self):
        doc = file(para(0, "ВВЕДЕНИЕ"), para(1, "Этот текст скрыт в документе и не печатается"),
                   para(2, FIRST + " и проверке её на данных."))
        sheet = self.sheet(doc, lambda w: (w.centred("ВВЕДЕНИЕ", bold=True),
                                           w.paragraph(FIRST + " и проверке её на данных.")))
        hidden = sheet["paras"][1]
        self.assertEqual((hidden["docx"], hidden["rows"]), (1, []))
        self.assertIn("— «Этот текст скрыт в документе и не печатается»", markdown(sheet))

    def test_text_on_the_page_that_the_file_does_not_have(self):
        doc = file(para(0, "ВВЕДЕНИЕ"), para(1, FIRST + " и проверке её на данных."))
        sheet = self.sheet(doc, lambda w: (w.centred("ВВЕДЕНИЕ", bold=True),
                                           w.centred("Надпись вне основного потока"),
                                           w.paragraph(FIRST + " и проверке её на данных.")))
        stray = sheet["paras"][1]
        self.assertIsNone(stray["docx"])
        self.assertEqual(stray["rows"], [2])
        self.assertIn("в основном тексте файла не найден", " ".join(stray["notes"]))
        self.assertIn("| 2 | ", [line for line in markdown(sheet).split("\n") if line.startswith("| 2 | ")][0])

    def test_the_lines_of_a_listing_are_one_paragraph_each(self):
        import pymupdf
        face = pymupdf.Font("cour")

        def code(w):
            w.centred("ПРИЛОЖЕНИЕ А. ЛИСТИНГ", bold=True)
            for n, text in enumerate(("const block = {", "id,", "type,", "}", "},", "});")):
                w.text.append((mk.LEFT, w.y + n * 12.0), text, font=face, fontsize=10.0)
            w.y += 6 * 12.0

        doc = file(para(0, "ПРИЛОЖЕНИЕ А. ЛИСТИНГ"),
                   *[para(n + 1, text, font="Courier New") for n, text in
                     enumerate(("const block = {", "id,", "type,", "}", "},", "});"))])
        sheet = self.sheet(doc, code)
        self.assertEqual([p["rows"] for p in sheet["paras"]],
                         [[1], [2], [3], [4], [5], [6], [7]])
        text = markdown(sheet)
        self.assertNotIn("не найден", text)
        self.assertNotIn("начинается с пробелов", text)
        self.assertIn("Mono 10,0", text)          # the face of the listing is named with its size


@unittest.skipUnless(HAVE_PDF, NEED)
class WithoutRendering(unittest.TestCase):
    def test_the_passport_of_a_file_alone(self):
        from gostreview.docx_model import DocxReader
        path = self.dir / "work.docx"
        path.write_bytes(h.course_work_bytes())
        doc = DocxReader(str(path)).read()
        pages = from_docx(doc)
        self.assertEqual(sorted(pages), list(range(1, max(pages) + 1)))
        self.assertFalse(pages[1]["rendered"])
        self.assertTrue(all(p["rows"] == [] for p in pages[1]["paras"]))
        text = markdown(pages[1])
        self.assertIn("Страницы не отрендерены", text)
        self.assertIn("Абзацы файла (стиль; как задано в файле; особые признаки; текст):", text)
        sheet = next(s for s in pages.values() if any(p["style"] == "heading 1" for p in s["paras"]))
        self.assertIn("— «heading 1»", markdown(sheet))
        contents = markdown(pages[2])
        self.assertIn("— «ВВЕДЕНИЕ⇥3»", contents)        # a tabulation is made visible
        self.assertIn("запись содержания (поле TOC)", contents)

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.dir = Path(self.tmp.name)

    def tearDown(self):
        self.tmp.cleanup()


if __name__ == "__main__":
    unittest.main()
