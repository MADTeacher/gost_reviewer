"""The report the teacher reads: sections, places of findings, what was not checked."""
import unittest

import tests  # noqa: F401  (puts scripts/ on sys.path)
from tests import helpers as h
from gostreview.model import Document, PdfInfo
from gostreview.findings import Ctx
from gostreview.report import build_report, look_pages
from gostreview.rules_meta import RULES
from gostreview.spec import load

META = {"name": "курсовая.docx", "kind": "course",
        "kind_label": "пояснительная записка к курсовой работе (проекту)", "kind_source": "title",
        "fmt": "DOCX — внутреннее состояние файла", "pages": "6 страниц — оценка по разрывам файла",
        "strict": False, "typography": True, "images": None, "images_temp": False, "notes": []}


def clean():
    doc, ctx = h.reviewed(h.course_work_bytes())
    return doc, ctx, build_report(ctx, META)


def lines_with(text, start):
    return [line for line in text.splitlines() if line.startswith(start)]


class CleanWork(unittest.TestCase):
    def test_summary(self):
        _doc, _ctx, text = clean()
        self.assertIn("# Проверка оформления: курсовая.docx", text)
        self.assertIn("- **Вид работы:** пояснительная записка к курсовой работе (проекту) (по титульному листу)", text)
        self.assertIn("- **Итог:** грубых нарушений — 0, мелких замечаний — 0", text)
        self.assertIn("## Грубые нарушения (0)", text)
        self.assertIn("## Мелкие замечания (0)", text)
        self.assertEqual(text.count("Не найдены."), 2)
        self.assertEqual(lines_with(text, "### "), [])

    def test_word_section(self):
        _doc, _ctx, text = clean()
        self.assertIn("## Использование средств Word", text)
        self.assertTrue(lines_with(text, "| W-04 | Номера страниц — полем в колонтитуле | да |"))
        self.assertTrue(lines_with(text, "| W-03 | Содержание — автособираемое оглавление | да |"))

    def test_what_was_not_checked(self):
        _doc, ctx, text = clean()
        self.assertIn("## Что не проверено", text)
        for rule in ctx.find.unchecked:
            self.assertIn(rule, text)
        # the rules that need real pages are named as not checked
        self.assertIn("PG-05", text)
        self.assertIn("HD-16", text)


class WithFindings(unittest.TestCase):
    def setUp(self):
        self.doc, self.ctx = h.reviewed(h.course_work_bytes())
        prose = [b for b in self.doc.blocks if b.kind == "body" and b.chars() > 100][:4]
        for n, block in enumerate(prose):
            block.page, block.page_exact = 3, n == 0      # only the first was read off the pages
            self.ctx.find.add("TYP-01", "Двойные пробелы в 1 абзаце.", block=block)
        self.ctx.find.add("FT-01", "Основной текст набран шрифтом Arial (100 % текста) вместо Times New Roman.",
                          block=prose[0])
        self.ctx.find.add("ST-05", "Основная часть не разделена на разделы: заголовков разделов с номерами не найдено.")
        self.text = build_report(self.ctx, META)

    def test_every_rule_says_what_is_required_and_how_to_fix(self):
        for rule in ("TYP-01", "FT-01", "ST-05"):
            self.assertIn(f"### {rule}. {RULES[rule]['title']} — ", self.text)
        self.assertIn(f"- **Надо:** {RULES['FT-01']['req']}", self.text)
        self.assertIn(f"- **Как исправить:** {RULES['FT-01']['fix']}", self.text)

    def test_many_findings_of_one_rule_are_counted(self):
        self.assertIn(f"### TYP-01. {RULES['TYP-01']['title']} — 4", self.text)
        self.assertEqual(len(lines_with(self.text, "- **с. ")), 4)       # three shown, one of them FT-01
        self.assertTrue(any(line.startswith("- и ещё 1: с. ") for line in self.text.splitlines()))

    def test_breaches_and_remarks_are_kept_apart(self):
        major = self.text.split("## Мелкие замечания")[0]
        self.assertIn("### FT-01.", major)
        self.assertIn("### ST-05.", major)
        self.assertNotIn("### TYP-01.", major)
        self.assertIn("## Мелкие замечания (4)", self.text)

    def test_place_of_a_finding(self):
        # a page read off the rendering is printed as is, an estimated one with «~»
        self.assertTrue(lines_with(self.text, "- **с. 3, введение** — Основной текст набран шрифтом Arial"))
        self.assertTrue(lines_with(self.text, "- **с. ~3, введение** — Двойные пробелы"))
        self.assertTrue(lines_with(self.text, "- Основная часть не разделена на разделы"))
        self.assertEqual(lines_with(self.text, "- ****"), [])


class Header(unittest.TestCase):
    def report(self, **meta):
        return build_report(self.ctx, {**META, **meta})

    def setUp(self):
        _doc, self.ctx = h.reviewed(h.course_work_bytes())

    def test_kind_and_where_it_is_known_from(self):
        self.assertIn("(по титульному листу)", self.report())
        self.assertIn("(задан параметром --kind)", self.report(kind_source="argument"))
        self.assertIn("(по тексту — титульного листа нет)", self.report(kind_source="text"))
        unknown = self.report(kind=None, kind_source="", kind_label="вид работы не определён — проверка по общим правилам")
        self.assertIn("- **Вид работы:** вид работы не определён — проверка по общим правилам", unknown)
        self.assertNotIn("(", lines_with(unknown, "- **Вид работы:**")[0])

    def test_mode(self):
        self.assertIn("- **Режим:** обычный", self.report())
        self.assertIn("- **Режим:** строгий", self.report(strict=True))
        self.assertIn("- **Режим:** обычный, без проверки шрифтовых мелочей (тире, пробелы, знаки)",
                      self.report(typography=False))

    def test_notes(self):
        text = self.report(notes=["Страницы не отрендерены: нужен пакет PyMuPDF."])
        self.assertIn("## Примечания", text)
        self.assertIn("- Страницы не отрендерены: нужен пакет PyMuPDF.", text)

    def test_images_of_the_pages(self):
        text = self.report(images="gost-review/pages")
        self.assertIn("## Визуальная проверка", text)
        self.assertIn("Изображения страниц: `gost-review/pages` (page-NN.png).", text)
        self.assertNotIn("временный каталог", text)
        self.assertNotIn("изображения страниц не строились", text)
        self.assertIn("Это временный каталог — удалите его, когда проверка закончена.",
                      self.report(images="/tmp/gost-review-1/pages", images_temp=True))


class Pages(unittest.TestCase):
    def test_pages_worth_looking_at(self):
        doc, ctx = h.reviewed(h.course_work_bytes())
        self.assertEqual(look_pages(ctx), [])                    # a DOCX alone knows no pages
        doc.pages = 8
        for block in doc.blocks:
            block.page = min(8, (block.idx // 6) + 1)
        pages = look_pages(ctx)
        self.assertEqual((pages[0], pages[-1]), (1, 8))

    def test_long_work_is_thinned_out(self):
        doc, ctx = h.reviewed(h.course_work_bytes())
        doc.pages = 60
        for n, block in enumerate(doc.blocks):
            block.page = n + 1
        pages = look_pages(ctx)
        self.assertEqual(len(pages), 12)
        self.assertEqual(pages[-1], 60)
        self.assertEqual(len(set(pages)), len(pages))


class NotAWordFile(unittest.TestCase):
    def test_word_section_says_so(self):
        doc = Document("отчёт.pdf", [], pdf=PdfInfo(pages=3))
        text = build_report(Ctx(doc, load()), {**META, "name": "отчёт.pdf", "kind": None, "kind_source": ""})
        self.assertIn("## Использование средств Word", text)
        self.assertIn("Файл — не документ Word", text)
        self.assertNotIn("| W-04 |", text)


if __name__ == "__main__":
    unittest.main()
