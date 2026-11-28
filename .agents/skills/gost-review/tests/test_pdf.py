"""A work read from its pages: a correct PDF is clean, the rules of the page level fire on the pages
they are written for, and a Word file takes the pages of its own printing.

The PDFs are written with PyMuPDF (``tests/pdfmk.py``); everything here is skipped where it is
not installed or the machine has no serif face with Cyrillic.
"""
import tempfile
import unittest
from pathlib import Path

import tests  # noqa: F401  (puts scripts/ on sys.path)
from tests import helpers as h
from tests import pdfmk as mk
from gostreview import cli, stitch
from gostreview.pdf_model import PdfReader

try:
    import pymupdf
    HAVE_PDF = mk.available()
except ImportError:
    HAVE_PDF = False

NEED = "нужны PyMuPDF и шрифт с кириллицей"
PLAIN_FACE = "нет шрифта, который правила принимают вместо Times New Roman"


class Temp(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.dir = Path(self.tmp.name)

    def tearDown(self):
        self.tmp.cleanup()


def spoiled(step, name="objects", kind="course") -> mk.Work:
    """The correct work with one of its steps replaced by ``step(work)``."""
    work = mk.Work(kind)
    setattr(work, name, lambda: step(work))
    return work


@unittest.skipUnless(HAVE_PDF, NEED)
class CleanWork(Temp):
    @unittest.skipUnless(HAVE_PDF and mk.compatible(), PLAIN_FACE)
    def test_every_kind_is_clean(self):
        for kind in ("course", "lab", "practice", "thesis"):
            with self.subTest(kind=kind):
                result = cli.review(mk.work_pdf(self.dir / f"{kind}.pdf", kind))
                self.assertEqual((result.doc.kind, h.found(result.ctx)), (kind, set()))
                self.assertTrue(result.doc.pages_exact)

    @unittest.skipUnless(HAVE_PDF and mk.compatible(), PLAIN_FACE)
    def test_what_the_pages_tell(self):
        doc, _ctx = h.reviewed_file(mk.work_pdf(self.dir / "course.pdf"))
        kinds = {}
        for block in doc.blocks:
            kinds.setdefault(block.kind, []).append(block)
        self.assertEqual([s.struct for s in kinds["struct"]],
                         ["СОДЕРЖАНИЕ", "ВВЕДЕНИЕ", "ЗАКЛЮЧЕНИЕ", "СПИСОК ИСПОЛЬЗОВАННЫХ ИСТОЧНИКОВ"])
        self.assertEqual([(x.level, x.page, x.how) for x in kinds["heading"]],
                         [(1, 4, "bold"), (2, 4, "bold")])
        self.assertEqual([(c.caption, c.page, c.align) for c in kinds["caption"]],
                         [("fig", 5, "center"), ("tab", 5, "left")])
        self.assertEqual(len(kinds["cell"]), 6)
        self.assertEqual([s.number for s in kinds["source"]], ["1", "2"])
        self.assertEqual(len(kinds["toc"]), 5)
        self.assertTrue(kinds["struct"][0].starts_page)
        info = doc.pdf
        self.assertEqual((doc.pages, doc.pages_exact), (7, True))
        self.assertEqual((info.blank_pages, info.scanned), ([], False))
        self.assertAlmostEqual(info.margins["left"], 3.0, places=1)
        self.assertAlmostEqual(info.margins["right"], 1.5, places=1)
        self.assertAlmostEqual(info.margins["top"], 2.0, places=1)
        self.assertAlmostEqual(info.margins["bottom"], 2.45, places=1)    # 30 lines of 1,5 spacing
        self.assertEqual(list(info.sizes), [14.0])
        self.assertEqual(list(info.fonts), [mk.font_files()[0]])
        self.assertEqual(info.page_numbers, {1: None, 2: 2, 3: 3, 4: 4, 5: 5, 6: 6, 7: 7})
        self.assertEqual(info.number_at, ("низ", "center"))
        self.assertAlmostEqual(info.indent, 1.25, places=2)
        self.assertEqual(info.justified_share, 1.0)
        self.assertEqual(info.overflow, 0)
        for block in doc.blocks:
            if block.kind == "body" and block.lines >= 2:
                self.assertAlmostEqual(block.line_exact_pt, 24.15, delta=0.06, msg=block.visible[:40])
                self.assertEqual(block.align, "both", block.visible[:40])

    def test_images_of_the_pages(self):
        result = cli.review(mk.work_pdf(self.dir / "course.pdf"), png=True, work_dir=self.dir / "out")
        self.assertEqual([Path(p).name for p in result.images],
                         [f"page-{n:02d}.png" for n in range(1, 8)])
        self.assertTrue(all(Path(p).stat().st_size > 1000 for p in result.images))
        self.assertEqual([p.name for p in (self.dir / "out").iterdir()], ["pages"])


@unittest.skipUnless(HAVE_PDF, NEED)
class PageRules(Temp):
    """A page with nothing on it; a heading or a caption torn from what it belongs to."""

    def reviewed(self, work):
        doc, ctx = h.reviewed_file(work.build(self.dir / "work.pdf"))
        return ctx

    def test_blank_page(self):
        ctx = self.reviewed(spoiled(lambda work: work.w.new_page()))
        self.assertIn("m PG-05", h.found(ctx))
        self.assertEqual(ctx.find.by_rule()["PG-05"][0].page, 5)

    def test_heading_that_stayed_the_last_line_of_a_page(self):
        def section(work):
            work.w.heading("1 Название раздела")
            work.w.fill(mk.text_of(work.text, 3), leave=1)
            work.w.line("2 Второй раздел", x=mk.LEFT + mk.INDENT * mk.CM, bold=True)
        ctx = self.reviewed(spoiled(section, "section"))
        self.assertIn("m HD-19", h.found(ctx))
        self.assertEqual(ctx.find.by_rule()["HD-19"][0].page, 4)

    def test_picture_and_its_caption_on_different_pages(self):
        def objects(work):
            work.w.new_page()
            work.w.fill(mk.text_of(work.text, 1), leave=8)
            work.w.picture(work.h.png(), 10.0, 6.0)
            work.w.new_page()
            work.w.centred("Рисунок 1 — Схема объекта")
        ctx = self.reviewed(spoiled(objects))
        self.assertIn("m FIG-12", h.found(ctx))
        self.assertEqual(ctx.find.by_rule()["FIG-12"][0].page, 6)

    def test_two_pictures_beyond_the_margin_on_one_page(self):
        """Both 16,5 cm wide and set in by a paragraph indent: each is a remark of its own."""
        def objects(work):
            work.w.new_page()
            for n, height in enumerate((8.6, 8.9)):
                top = work.w.y - mk.SIZE * 0.75
                work.w.page.insert_image(work.w.pymupdf.Rect(4.25 * mk.CM, top, 20.75 * mk.CM, top + height * mk.CM),
                                         stream=work.h.png(), keep_proportion=False)
                work.w.y = top + height * mk.CM + mk.SIZE * 0.75
                work.w.centred(f"Рисунок {n + 1} — Схема объекта")
            work.w.line("Таблица 1 — Данные объекта", x=mk.LEFT)
            work.w.table([["Параметр", "Значение"], ["Скорость", "10"], ["Ускорение", "20"]])
            work.w.fill(mk.text_of(work.text, 1))
        ctx = self.reviewed(spoiled(objects))
        self.assertEqual([(item.page, item.quote) for item in ctx.find.by_rule()["FIG-09"]],
                         [(5, "изображение 16,5 × 8,6 см"), (5, "изображение 16,5 × 8,9 см")])

    def test_table_name_on_the_page_before_the_table(self):
        def objects(work):
            work.w.new_page()
            work.w.line("Таблица 1 — Данные объекта", x=mk.LEFT)
            work.w.new_page()
            work.w.table([["Параметр", "Значение"], ["Скорость", "10"], ["Ускорение", "20"]])
        ctx = self.reviewed(spoiled(objects))
        self.assertIn("m TAB-10", h.found(ctx))
        self.assertEqual(ctx.find.by_rule()["TAB-10"][0].page, 5)


@unittest.skipUnless(HAVE_PDF, NEED)
class ErrorsOfInput(Temp):
    def test_file_that_is_not_a_pdf(self):
        target = self.dir / "work.pdf"
        target.write_bytes(b"this is not a pdf, whatever the name says" * 5)
        with self.assertRaisesRegex(cli.InputError, "не читается как PDF"):
            cli.review(target, layout=False)

    def test_empty_file(self):
        target = self.dir / "work.pdf"
        target.write_bytes(b"")
        with self.assertRaisesRegex(cli.InputError, "не читается как PDF"):
            cli.review(target, layout=False)

    def test_pdf_protected_with_a_password(self):
        target = self.dir / "locked.pdf"
        document = pymupdf.open()
        document.new_page()
        document.save(str(target), encryption=pymupdf.PDF_ENCRYPT_AES_256, owner_pw="owner", user_pw="secret")
        document.close()
        with self.assertRaisesRegex(cli.InputError, "защищён паролем"):
            cli.review(target, layout=False)

    def test_scan_without_a_text_layer(self):
        target = self.dir / "scan.pdf"
        document = pymupdf.open()
        for _ in range(2):
            page = document.new_page(width=mk.WIDTH, height=mk.HEIGHT)
            page.insert_image(page.rect, stream=h.png(800, 1100))
        document.save(str(target))
        document.close()
        with self.assertRaisesRegex(cli.InputError, "только изображения"):
            cli.review(target, layout=False)


@unittest.skipUnless(HAVE_PDF, NEED)
class JoinedToPages(Temp):
    def test_a_word_file_takes_the_pages_of_its_printed_sheets(self):
        doc, _ctx = h.reviewed(h.course_work_bytes())
        self.assertIsNone(doc.pages)
        path = mk.work_pdf(self.dir / "course.pdf")
        found = stitch.attach(doc, PdfReader(str(path)).read())
        self.assertEqual((doc.pages, doc.pages_exact), (7, True))
        # title sheet; «СОДЕРЖАНИЕ» and its five entries; introduction with four paragraphs;
        # the section (seven blocks); the picture with its caption and the table; conclusion;
        # list of sources
        self.assertEqual([b.page for b in doc.blocks], [1] * 14 + [2] * 6 + [3] * 5 + [4] * 6 + [5] * 9
                         + [6] * 3 + [7] * 3)
        # not looked up: the three empty lines of the title sheet, the five entries of the contents,
        # the picture and the two one-digit cells — they take the page of their neighbour
        self.assertEqual(found, len(doc.blocks) - 3 - 5 - 1 - 2)
        # (an entry of the contents begins with the same words: it is left out)
        starting = lambda text: next(b for b in doc.blocks  # noqa: E731
                                     if b.kind != "toc" and b.visible.startswith(text))
        for opener in ("СОДЕРЖАНИЕ", "ВВЕДЕНИЕ", "1 Название раздела", "ЗАКЛЮЧЕНИЕ",
                       "СПИСОК ИСПОЛЬЗОВАННЫХ"):
            self.assertTrue(starting(opener).starts_page, opener)
        picture = next(b for b in doc.blocks if b.images)
        self.assertEqual((picture.page, picture.found, starting("Рисунок 1 — Схема объекта").page),
                         (5, False, 5))
