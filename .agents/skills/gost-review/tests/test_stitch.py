"""Joining a DOCX to the pages of its rendering, and the rules that need real pages."""
import unittest

import tests  # noqa: F401  (puts scripts/ on sys.path)
from gostreview import stitch
from gostreview.checks_pdf import check_empty_pages, check_orphans
from gostreview.findings import Ctx
from gostreview.model import IMG, Block, DocxInfo, Document, Image, PdfInfo, Section, Seg
from gostreview.spec import load

SPEC = load()
TITLE = "Пояснительная записка к курсовой работе"
AIM = "Цель работы состоит в построении модели состояния объекта"
TEXT = "Рассматриваемая модель опирается на понятие состояния объекта"
SECTION = "1 Название раздела"
CAPTION = "Рисунок 1 — Схема объекта"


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


def context(doc: Document) -> Ctx:
    return Ctx(doc, SPEC)


class Attach(unittest.TestCase):
    def setUp(self):
        self.doc = source(
            made(0, TITLE, kind="title"),
            made(1, "СОДЕРЖАНИЕ", kind="struct", struct="СОДЕРЖАНИЕ"),
            made(2, "ВВЕДЕНИЕ\t3", kind="toc"),
            made(3, "ВВЕДЕНИЕ", kind="struct", struct="ВВЕДЕНИЕ"),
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
        self.assertEqual([b.found for b in self.doc.blocks], [True, True, False, True, True, True, True])
        self.assertEqual(found, 6)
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
                     made(2, "СОДЕРЖАНИЕ", kind="struct", struct="СОДЕРЖАНИЕ"), made(3, AIM))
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
                     made(3, caption, kind="caption", caption="tab"), made(4, AIM))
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
                     made(3, caption, kind="caption", caption="tab"), made(4, AIM))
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


class PageRules(unittest.TestCase):
    """The rules compare only blocks whose page was read in the rendering (``found``)."""

    def stitched(self, *blocks) -> Ctx:
        doc = Document("work.docx", list(blocks), docx=DocxInfo(), pdf=PdfInfo(pages=6))
        return context(doc)

    def test_heading_that_stayed_the_last_line_of_a_page(self):
        ctx = self.stitched(made(0, TEXT, page=4, found=True),
                            made(1, "2 Второй раздел", page=4, kind="heading", level=1, found=True),
                            made(2, AIM, page=5, found=True))
        check_orphans(ctx, ctx)
        self.assertEqual([i.rule for i in ctx.find.items], ["HD-19"])
        self.assertEqual(ctx.find.items[0].page, 4)

    def test_heading_followed_by_its_text_on_the_same_page(self):
        ctx = self.stitched(made(0, "2 Второй раздел", page=4, kind="heading", level=1, found=True),
                            made(1, AIM, page=4, found=True))
        check_orphans(ctx, ctx)
        self.assertEqual(ctx.find.items, [])

    def test_heading_whose_page_is_only_inherited_is_not_judged(self):
        ctx = self.stitched(made(0, "2 Второй раздел", page=4, kind="heading", level=1),
                            made(1, AIM, page=5, found=True))
        check_orphans(ctx, ctx)
        self.assertEqual(ctx.find.items, [])

    def test_name_of_a_table_on_another_page_than_the_table(self):
        ctx = self.stitched(made(0, "Таблица 1 — Данные объекта", page=4, kind="caption", caption="tab",
                                 found=True),
                            made(1, "Параметр", page=5, in_table=True, kind="cell", found=True))
        check_orphans(ctx, ctx)
        self.assertEqual([i.rule for i in ctx.find.items], ["TAB-10"])

    def test_caption_of_a_picture_on_another_page(self):
        ctx = self.stitched(made(0, TEXT, page=4, found=True))
        layout = pages_of(
            5,
            made(0, IMG, page=4, images=[Image()]),
            made(1, CAPTION, page=5, kind="caption", caption="fig"),
            made(2, TEXT, page=5))
        check_orphans(ctx, context(layout))
        self.assertEqual([(i.rule, i.page) for i in ctx.find.items], [("FIG-12", 5)])

    def test_caption_next_to_its_picture(self):
        # the caption under the picture, or typed above it: both are one figure on one page
        for pair in ((made(0, IMG, page=4, images=[Image()]), made(1, CAPTION, page=4, kind="caption", caption="fig")),
                     (made(0, CAPTION, page=4, kind="caption", caption="fig"), made(1, IMG, page=4, images=[Image()]))):
            ctx = self.stitched(made(0, TEXT, page=4, found=True))
            check_orphans(ctx, context(pages_of(4, *pair)))
            self.assertEqual(ctx.find.items, [])

    def test_blank_page(self):
        ctx = self.stitched(made(0, TEXT, page=3, found=True))
        ctx.doc.pdf.blank_pages = [2]
        check_empty_pages(ctx)
        self.assertEqual([(i.rule, i.page) for i in ctx.find.items], [("PG-05", 2)])
        self.assertIn("2", ctx.find.items[0].message)

    def test_no_blank_pages_and_a_scan(self):
        ctx = self.stitched(made(0, TEXT, page=3, found=True))
        check_empty_pages(ctx)
        self.assertEqual(ctx.find.items, [])
        ctx.doc.pdf.blank_pages, ctx.doc.pdf.scanned = [2], True
        check_empty_pages(ctx)
        self.assertEqual(ctx.find.items, [])


if __name__ == "__main__":
    unittest.main()
