"""Joining a DOCX to the pages of its rendering."""
import tempfile
import unittest
from pathlib import Path

import tests  # noqa: F401  (puts scripts/ on sys.path)
from tests import helpers as h
from tests import pdfmk as mk
from gostreview import stitch
from gostreview.docx_model import DocxReader
from gostreview.model import IMG, Block, DocxInfo, Document, Image, PdfInfo, Section, Seg
from gostreview.pdf_model import PdfReader

try:
    import pymupdf
    HAVE_PDF = mk.available()
except ImportError:
    HAVE_PDF = False

NEED = "нужны PyMuPDF и шрифт с кириллицей"
TITLE = "Пояснительная записка к курсовой работе"
AIM = "Цель работы состоит в построении модели состояния объекта"
TEXT = "Рассматриваемая модель опирается на понятие состояния объекта"
SECTION = "1 Название раздела"


def made(idx, text, page=None, kind="body", **extra) -> Block:
    return Block(idx, text, [] if text == IMG else [Seg(text)], page=page, kind=kind, **extra)


def source(*blocks) -> Document:
    """The model of a Word file: no page numbers of its own."""
    return Document("work.docx", list(blocks), docx=DocxInfo())


def pages_of(count: int, *blocks) -> Document:
    """The model of the rendered pages."""
    doc = Document("work.pdf", list(blocks), pdf=PdfInfo(pages=count))
    doc.pages, doc.pages_exact = count, True
    return doc


class Attach(unittest.TestCase):
    def setUp(self):
        self.doc = source(
            made(0, TITLE, kind="title"),
            made(1, "СОДЕРЖАНИЕ", kind="struct"),
            made(2, "ВВЕДЕНИЕ\t3", kind="toc"),
            made(3, "ВВЕДЕНИЕ", kind="struct"),
            made(4, AIM),
            made(5, SECTION, kind="heading", level=1),
            made(6, TEXT))
        self.layout = pages_of(
            4,
            made(0, TITLE, page=1, kind="title"),
            made(1, "СОДЕРЖАНИЕ", page=2, kind="struct"),
            made(2, "ВВЕДЕНИЕ 3", page=2, kind="toc"),
            made(3, "ВВЕДЕНИЕ", page=3, kind="struct"),
            made(4, AIM, page=3),
            made(5, SECTION, page=4, kind="heading", level=1),
            made(6, TEXT, page=4))

    def test_every_block_gets_the_page_it_stands_on(self):
        found = stitch.attach(self.doc, self.layout)
        self.assertEqual([b.page for b in self.doc.blocks], [1, 2, 2, 3, 3, 4, 4])
        self.assertTrue(all(b.found for b in self.doc.blocks))
        self.assertEqual(found, 7)
        self.assertTrue(all(b.page_exact for b in self.doc.blocks))

    def test_what_opens_a_page(self):
        stitch.attach(self.doc, self.layout)
        # the first on its page: the title, «СОДЕРЖАНИЕ», «ВВЕДЕНИЕ» and the section heading
        self.assertEqual([b.starts_page for b in self.doc.blocks], [True, True, None, True, None, True, None])

    def test_the_document_takes_the_pages_of_the_rendering(self):
        stitch.attach(self.doc, self.layout)
        self.assertEqual((self.doc.pages, self.doc.pages_exact), (4, True))
        self.assertIs(self.doc.facts["layout"], self.layout)
        self.assertIs(self.doc.pdf, self.layout.pdf)

    def test_the_heading_is_not_its_line_of_the_contents(self):
        """The contents repeats every heading: the heading is looked for where its text stands alone."""
        doc = source(made(0, TITLE, kind="title"), made(1, "СОДЕРЖАНИЕ", kind="struct"),
                     made(2, "ВВЕДЕНИЕ\t3", kind="toc"), made(3, SECTION + "\t4", kind="toc"),
                     made(4, "ВВЕДЕНИЕ", kind="struct"), made(5, AIM),
                     made(6, SECTION, kind="heading", level=1), made(7, TEXT))
        layout = pages_of(4, made(0, TITLE, page=1), made(1, "СОДЕРЖАНИЕ", page=2),
                          made(2, "ВВЕДЕНИЕ……3", page=2), made(3, SECTION + "……4", page=2),
                          made(4, "ВВЕДЕНИЕ", page=3), made(5, AIM, page=3),
                          made(6, SECTION, page=4), made(7, TEXT, page=4))
        stitch.attach(doc, layout)
        self.assertEqual([b.page for b in doc.blocks], [1, 2, 2, 2, 3, 3, 4, 4])
        self.assertTrue(all(b.found for b in doc.blocks))
        self.assertEqual(stitch._contents(layout.blocks), {2, 3})

    def test_the_entries_of_a_contents_of_two_pages_stand_on_their_own_pages(self):
        """The field of the contents is flagged by the reader; its entries are looked for among
        the lines of the contents only — on the page where each of them is."""
        first, second, third = "ВВЕДЕНИЕ……3", "1 Название раздела……4", "1.1 Название подраздела……4"
        doc = source(made(0, TITLE, kind="title"), made(1, "СОДЕРЖАНИЕ", kind="struct"),
                     made(2, first, in_toc=True), made(3, second, in_toc=True), made(4, third, in_toc=True),
                     made(5, "ВВЕДЕНИЕ", kind="struct"), made(6, AIM))
        layout = pages_of(3, made(0, TITLE, page=1), made(1, "СОДЕРЖАНИЕ", page=2),
                          made(2, first, page=2), made(3, second, page=2), made(4, third, page=3),
                          made(5, "ВВЕДЕНИЕ", page=3), made(6, AIM, page=3))
        stitch.attach(doc, layout)
        self.assertEqual([b.page for b in doc.blocks], [1, 2, 2, 2, 3, 3, 3])
        self.assertTrue(all(b.found for b in doc.blocks))

    def test_a_page_number_or_a_running_head_between_the_entries_does_not_end_the_contents(self):
        entries = ("ВВЕДЕНИЕ……3", "1 Название раздела……4", "1.1 Название подраздела……4")
        doc = source(made(0, TITLE, kind="title"), made(1, "СОДЕРЖАНИЕ", kind="struct"),
                     made(2, entries[0], in_toc=True), made(3, entries[1], in_toc=True),
                     made(4, entries[2], in_toc=True), made(5, "ВВЕДЕНИЕ", kind="struct"), made(6, AIM))
        head = "Название работы, вынесенное в колонтитул"
        doc.docx.sections.append(Section(header_text=head))
        layout = pages_of(3, made(0, TITLE, page=1), made(1, "СОДЕРЖАНИЕ", page=2),
                          made(2, entries[0], page=2), made(3, entries[1], page=2), made(4, "3", page=3),
                          made(5, head, page=3), made(6, entries[2], page=3),
                          made(7, "ВВЕДЕНИЕ", page=3), made(8, AIM, page=3))
        stitch.attach(doc, layout)
        self.assertEqual(stitch._contents(layout.blocks, {stitch._key(head)}), {2, 3, 6})
        self.assertEqual([b.page for b in doc.blocks], [1, 2, 2, 2, 3, 3, 3])
        self.assertTrue(all(b.found for b in doc.blocks))

    def test_text_that_is_not_on_the_pages_stays_with_its_neighbour(self):
        doc = source(made(0, TITLE, kind="title"), made(1, "Этот текст скрыт в документе и не печатается"),
                     made(2, AIM), made(3, TEXT))
        layout = pages_of(2, made(0, TITLE, page=1), made(1, AIM, page=1), made(2, TEXT, page=2))
        self.assertEqual(stitch.attach(doc, layout), 3)
        self.assertEqual([b.page for b in doc.blocks], [1, 1, 1, 2])
        self.assertEqual([b.found for b in doc.blocks], [True, False, True, True])

    def test_a_short_text_takes_the_page_of_the_block_before(self):
        doc = source(made(0, TITLE, kind="title"), made(1, TEXT), made(2, "Да"), made(3, AIM))
        layout = pages_of(2, made(0, TITLE, page=1), made(1, TEXT, page=1), made(2, "Да", page=2),
                          made(3, AIM, page=2))
        stitch.attach(doc, layout)
        self.assertEqual([b.page for b in doc.blocks], [1, 1, 1, 2])
        self.assertFalse(doc.blocks[2].found)

    def test_a_heading_is_not_a_line_that_begins_with_the_same_words(self):
        """The sheet of the assignment says «Содержание работы — …»; the heading is on the next page."""
        line = "СОДЕРЖАНИЕ РАБОТЫ — обзор, модель, проверка"
        doc = source(made(0, TITLE, kind="title"), made(1, line),
                     made(2, "СОДЕРЖАНИЕ", kind="struct"), made(3, AIM))
        layout = pages_of(3, made(0, TITLE, page=1, kind="title"), made(1, line, page=2),
                          made(2, "СОДЕРЖАНИЕ", page=3, kind="struct"), made(3, AIM, page=3))
        stitch.attach(doc, layout)
        self.assertEqual([b.page for b in doc.blocks], [1, 2, 3, 3])
        self.assertTrue(doc.blocks[2].starts_page)

    def test_a_short_text_still_found_when_no_paragraph_ends_where_it_does(self):
        """A paragraph split in the file and glued on the page is located all the same."""
        doc = source(made(0, TITLE, kind="title"), made(1, "Программный комплекс"), made(2, AIM))
        layout = pages_of(1, made(0, TITLE, page=1, kind="title"),
                          made(1, "Программный комплекс моделирования", page=1), made(2, AIM, page=1))
        stitch.attach(doc, layout)
        self.assertEqual([b.page for b in doc.blocks], [1, 1, 1])
        self.assertTrue(doc.blocks[1].found)

    def test_a_running_head_does_not_hold_the_heading(self):
        """The title of the section stands in the header of its pages; the heading is below it."""
        doc = source(made(0, SECTION, kind="heading", level=1), made(1, AIM))
        doc.docx.sections.append(Section(header_text=SECTION))
        layout = pages_of(1, made(0, SECTION, page=1), made(1, SECTION, page=1), made(2, AIM, page=1))
        stitch.attach(doc, layout)
        self.assertEqual([b.page for b in doc.blocks], [1, 1])
        self.assertTrue(doc.blocks[0].starts_page)

    def test_the_lines_after_a_hard_break_are_not_those_of_the_page_before(self):
        """The assignment sheet opens with the same three lines as the title sheet; the file counts
        a page for the break between them."""
        head = "МИНИСТЕРСТВО НАУКИ И ВЫСШЕГО ОБРАЗОВАНИЯ РОССИЙСКОЙ ФЕДЕРАЦИИ"
        doc = source(made(0, head, page=1, kind="title"), made(1, TITLE, page=1, kind="title"),
                     made(2, head, page=2), made(3, "УТВЕРЖДАЮ", page=2), made(4, AIM, page=2))
        layout = pages_of(2, made(0, head, page=1), made(1, TITLE, page=1), made(2, head, page=2),
                          made(3, "УТВЕРЖДАЮ", page=2), made(4, AIM, page=2))
        stitch.attach(doc, layout)
        self.assertEqual([b.page for b in doc.blocks], [1, 1, 2, 2, 2])
        self.assertEqual([b.starts_page for b in doc.blocks], [True, None, True, None, None])

    def test_a_short_text_stays_on_the_page_where_it_is_met(self):
        """The cell «Паспорт» of a table on page 2: the same word ends a caption on page 4.
        It is on page 2, and the text after it is still looked for there."""
        row, caption = "Код паспорта Паспорт Один-к-одному Числовой", "Таблица 5 — Структура отношения «Паспорт»"
        doc = source(made(0, TITLE, kind="title"), made(1, "Паспорт"), made(2, TEXT),
                     made(3, caption, kind="caption"), made(4, AIM))
        layout = pages_of(4, made(0, TITLE, page=1), made(1, row, page=2), made(2, TEXT, page=2),
                          made(3, "Таблица 4 — Структура отношения «Полис»", page=3), made(4, caption, page=4),
                          made(5, AIM, page=4))
        stitch.attach(doc, layout)
        self.assertEqual([b.page for b in doc.blocks], [1, 2, 2, 4, 4])

    def test_a_short_text_is_looked_for_on_the_next_page_at_most(self):
        """The same cell, wrapped on its page so that only page 4 matches: it is not carried there —
        it stays with the block before it, and the text of page 2 is found on page 2 all the same."""
        caption = "Таблица 5 — Структура отношения «Паспорт»"
        doc = source(made(0, TITLE, kind="title"), made(1, "Паспорт"), made(2, TEXT),
                     made(3, caption, kind="caption"), made(4, AIM))
        layout = pages_of(4, made(0, TITLE, page=1), made(2, TEXT, page=2), made(1, "Паспорт", page=4),
                          made(3, caption, page=4), made(4, AIM, page=4))
        stitch.attach(doc, layout)
        self.assertEqual([b.page for b in doc.blocks], [1, 1, 2, 4, 4])
        self.assertEqual([b.found for b in doc.blocks], [True, False, True, True, True])

    def test_the_same_short_line_of_a_listing_does_not_carry_the_blocks_after_it(self):
        """A listing between two appendices: its lines are met on the pages of both, and the
        heading of the second appendix is looked for after them all the same."""
        first, second = "ПРИЛОЖЕНИЕ А. ЛИСТИНГ МОДЕЛИ ДАННЫХ", "ПРИЛОЖЕНИЕ Б. ЛИСТИНГ КОНТРОЛЛЕРА"
        line = "return result"
        doc = source(made(0, first, kind="heading", level=1), made(1, line), made(2, "def process(self):"),
                     made(3, second, kind="heading", level=1), made(4, line))
        layout = pages_of(4, made(0, first, page=2), made(1, line, page=2), made(2, "def process(self):", page=3),
                          made(3, second, page=4), made(4, line, page=4))
        stitch.attach(doc, layout)
        self.assertEqual([b.page for b in doc.blocks], [2, 2, 3, 4, 4])
        self.assertEqual([b.found for b in doc.blocks], [True] * 5)
        self.assertTrue(doc.blocks[3].starts_page)

    def test_no_page_beyond_the_last_one_of_the_rendering(self):
        """The file counts a hard page for every break; when its count runs ahead of the pages,
        no block is sent past the last page."""
        doc = source(made(0, TITLE, kind="title"), made(1, AIM), made(2, "Этот текст скрыт и не печатается", page=9))
        layout = pages_of(3, made(0, TITLE, page=1), made(1, AIM, page=2))
        stitch.attach(doc, layout)
        self.assertEqual([b.page for b in doc.blocks], [1, 2, 3])
        self.assertEqual([b.found for b in doc.blocks], [True, True, False])

    def test_an_anchor_out_of_order_with_the_others_is_no_anchor(self):
        """Three texts that stand on the pages once: the first on page 2, the others on pages 1 and 3.
        The pages of the anchors must grow along the document, so the first gives way to the two
        after it; it is left where the search from page 1 reaches — not a page further than they are."""
        cell = "Строка напечатана на второй странице и встречается один раз"
        doc = source(made(0, cell, kind="cell"), made(1, "Первый абзац основного текста работы, он длинный"),
                     made(2, "Второй абзац основного текста работы, он тоже длинный"))
        layout = pages_of(3, made(0, cell, page=2), made(1, "Первый абзац основного текста работы, он длинный", page=1),
                          made(2, "Второй абзац основного текста работы, он тоже длинный", page=3))
        stitch.attach(doc, layout)
        self.assertEqual([b.page for b in doc.blocks], [1, 1, 3])
        self.assertEqual([b.found for b in doc.blocks], [False, True, True])
        self.assertEqual(stitch._in_order({0: [2, 0], 1: [1, 0], 2: [3, 0]}), {0})
        self.assertEqual(stitch._in_order({0: [1, 0], 1: [1, 5], 2: [4, 0]}), set())

    def test_a_picture_takes_the_page_of_its_caption(self):
        """A picture alone on its line has no text; the caption under it is what is looked for."""
        doc = source(made(0, TITLE, kind="title"), made(1, AIM), made(2, IMG, images=[_image()]),
                     made(3, "Рисунок 1 — Схема объекта"), made(4, TEXT))
        layout = pages_of(2, made(0, TITLE, page=1), made(1, AIM, page=1), made(2, IMG, page=2, images=[_image()]),
                          made(3, "Рисунок 1 — Схема объекта", page=2), made(4, TEXT, page=2))
        stitch.attach(doc, layout)
        self.assertEqual([b.page for b in doc.blocks], [1, 1, 2, 2, 2])
        self.assertFalse(doc.blocks[2].found)

    def test_a_picture_does_not_follow_a_line_that_only_begins_like_a_caption(self):
        """«Рисунку 1 соответствует график…» is a line of the text, not the caption of the picture."""
        line = "Рисунку 1 соответствует график зависимости, построенный по данным таблицы"
        doc = source(made(0, TITLE, kind="title"), made(1, AIM, page=1), made(2, IMG, images=[_image()]),
                     made(3, line))
        layout = pages_of(2, made(0, TITLE, page=1), made(1, AIM, page=1), made(2, IMG, page=2, images=[_image()]),
                          made(3, line, page=2))
        stitch.attach(doc, layout)
        self.assertEqual(doc.blocks[2].page, 1)


def _image():
    return Image()


@unittest.skipUnless(HAVE_PDF, NEED)
class WordFileToPages(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.dir = Path(self.tmp.name)

    def tearDown(self):
        self.tmp.cleanup()

    def test_a_word_file_takes_the_pages_of_its_printed_sheets(self):
        path = self.dir / "course.docx"
        path.write_bytes(h.course_work_bytes())
        doc = DocxReader(str(path)).read()
        self.assertIsNone(doc.pages)
        pdf = mk.work_pdf(self.dir / "course.pdf")
        found = stitch.attach(doc, PdfReader(str(pdf)).read())
        self.assertEqual((doc.pages, doc.pages_exact), (7, True))
        # title sheet; «СОДЕРЖАНИЕ» and its five entries; introduction with four paragraphs;
        # the section (seven blocks); the picture with its caption and the table; conclusion;
        # list of sources
        self.assertEqual([b.page for b in doc.blocks], [1] * 14 + [2] * 6 + [3] * 5 + [4] * 6 + [5] * 9
                         + [6] * 3 + [7] * 3)
        # not looked up: the three empty lines of the title sheet, the picture and the two
        # one-digit cells — they take the page of their neighbour
        self.assertEqual(found, len(doc.blocks) - 3 - 1 - 2)
        starting = lambda text: next(b for b in doc.blocks  # noqa: E731
                                     if not b.in_toc and b.visible.startswith(text))   # not an entry of the contents
        for opener in ("СОДЕРЖАНИЕ", "ВВЕДЕНИЕ", "1 Название раздела", "ЗАКЛЮЧЕНИЕ",
                       "СПИСОК ИСПОЛЬЗОВАННЫХ"):
            self.assertTrue(starting(opener).starts_page, opener)
        picture = next(b for b in doc.blocks if b.images)
        self.assertEqual((picture.page, picture.found, starting("Рисунок 1 — Схема объекта").page),
                         (5, False, 5))


if __name__ == "__main__":
    unittest.main()
