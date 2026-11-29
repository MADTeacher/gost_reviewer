"""The indexes of the whole work: its parts, the contents against the pages, captions and
references, page numbers, the signs typed in the text — and what every page is told of itself.
The pages are written with PyMuPDF (``tests/pdfmk.py``); the tests are skipped where it is
not installed or the machine has no serif face with Cyrillic."""
import json
import tempfile
import unittest
from pathlib import Path
from unittest import mock

import tests  # noqa: F401  (puts scripts/ on sys.path)
from tests import helpers as h
from tests import pdfmk as mk
from gostreview import stitch
from gostreview.docx_model import DocxReader
from gostreview.indexes import Index, appendix, key, number_in, numbers_after, struct_name
from gostreview.pagesheet import Passports, markdown
from gostreview.pdf_model import PdfReader
from gostreview.textutil import pages_word, span

try:
    HAVE_PDF = mk.available()
except ImportError:
    HAVE_PDF = False
NEED = "нужны PyMuPDF и шрифт с кириллицой"

HEADINGS = ["ВВЕДЕНИЕ", "1 Название раздела", "1.1 Название подраздела", "ЗАКЛЮЧЕНИЕ",
            "СПИСОК ИСПОЛЬЗОВАННЫХ ИСТОЧНИКОВ"]


def index_of(path, doc=None) -> tuple[Index, dict, object]:
    """The indexes of a PDF on the disk, joined to the model of its Word file when there is one."""
    reader = PdfReader(str(path))
    layout = reader.read()
    if doc is not None:
        stitch.attach(doc, layout)
    sheets = Passports(reader, layout, doc).all()
    return Index(sheets, doc).build(), sheets, reader


def words_of(index: Index, mark: str) -> list[str]:
    """Everything the index says of the paragraphs that carry ``mark``."""
    return [word for u in index.units if mark in u.marks for word in u.words]


def all_words(index: Index) -> list[str]:
    """Everything the index says of every paragraph."""
    return [word for u in index.units for word in u.words]


class Names(unittest.TestCase):
    def test_key_spans_and_page_words(self):
        self.assertEqual(key("1.1  История — развития"), "11ИСТОРИЯРАЗВИТИЯ")
        self.assertEqual(span([1, 2, 3, 5, 9, None]), "1–3, 5, 9")
        self.assertEqual(span([7, 8]), "7, 8")                 # two pages are named, not a range
        self.assertEqual(span([]), "")
        self.assertEqual(pages_word([7, 8]), "с. 7, 8")
        self.assertEqual(pages_word([], "л."), "")
        self.assertEqual(pages_word([4], "л."), "л. 4")

    def test_how_a_part_of_the_work_is_typed(self):
        self.assertEqual(struct_name("СОДЕРЖАНИЕ"), ("СОДЕРЖАНИЕ", None, None))
        self.assertEqual(struct_name("ОГЛАВЛЕНИЕ"), ("СОДЕРЖАНИЕ", "ОГЛАВЛЕНИЕ", None))
        self.assertEqual(struct_name("СПИСОК УСЛОВНЫХ ОБОЗНАЧЕНИЙ И СОКРАЩЕНИЙ"),
                         ("ПЕРЕЧЕНЬ СОКРАЩЕНИЙ И ОБОЗНАЧЕНИЙ", "СПИСОК УСЛОВНЫХ ОБОЗНАЧЕНИЙ И СОКРАЩЕНИЙ", None))
        self.assertEqual(struct_name("БИБЛИОГРАФИЧЕСКИЙ СПИСОК"),
                         ("СПИСОК ИСПОЛЬЗОВАННЫХ ИСТОЧНИКОВ", "БИБЛИОГРАФИЧЕСКИЙ СПИСОК", None))
        self.assertIsNone(struct_name("1.2 Методы исследования"))

    def test_how_an_appendix_is_typed(self):
        self.assertEqual(appendix("ПРИЛОЖЕНИЕ А. СТРУКТУРА ПРОЕКТА"),
                         {"letter": "А", "status": None, "title": "СТРУКТУРА ПРОЕКТА"})
        self.assertEqual(appendix("Приложение 2"), {"letter": "2", "status": None, "title": None})
        self.assertEqual(appendix("Приложение 1 Текст")["title"], "Текст")
        self.assertIsNone(appendix("ПРИЛОЖЕНИЯ"))
        self.assertIsNone(appendix("приложение к договору"))

    def test_a_number_before_the_name(self):
        self.assertEqual(number_in("2.1 Название"), ("2.1", "Название", False))
        self.assertEqual(number_in("2.1. Название"), ("2.1", "Название", True))
        self.assertEqual(number_in("А.2 Название"), ("А.2", "Название", False))
        self.assertEqual(number_in("1 Название раздела"), ("1", "Название раздела", False))
        self.assertIsNone(number_in("Название раздела"))

    def test_one_word_naming_several(self):
        """«рисунках 10-13», «рис. 11, 12»: the word names every number that follows it."""
        self.assertEqual([n for n, _taken in numbers_after("-13 представлены", "10")], ["11", "12", "13"])
        self.assertEqual([n for n, _taken in numbers_after(", 12.", "11")], ["12"])
        self.assertEqual([n for n, _taken in numbers_after(", 6 и 7", "5")], ["6", "7"])
        self.assertEqual([n for n, _taken in numbers_after(", 12, 14;", "11")], ["12", "14"])
        self.assertEqual(numbers_after(" - сравнение", "5"), [])             # a dash is not always a range
        self.assertEqual(numbers_after(" и 3", "2"), [])                     # «и» without a comma is not a list
        self.assertEqual(numbers_after(" представлены", "10"), [])
        self.assertEqual(numbers_after("-5.3", "5.1"), [])                   # not whole numbers: no range
        self.assertEqual(numbers_after("-13", "10"), [("11", 3), ("12", 3), ("13", 3)])


@unittest.skipUnless(HAVE_PDF, NEED)
class CorrectWork(unittest.TestCase):
    """A course work done properly, as a PDF made by a text editor (no Word file behind it)."""

    @classmethod
    def setUpClass(cls):
        cls.tmp = tempfile.TemporaryDirectory()
        cls.dir = Path(cls.tmp.name)
        cls.index, cls.sheets, _reader = index_of(mk.work_pdf(cls.dir / "course.pdf"))
        cls.text = cls.index.markdown()

    @classmethod
    def tearDownClass(cls):
        cls.tmp.cleanup()

    def structs(self) -> list[tuple[int, str]]:
        return [(u.page, u.marks["struct"]) for u in self.index.headings if "struct" in u.marks]

    def test_the_parts_of_the_work_where_they_stand(self):
        self.assertEqual(self.index.pages, [1, 2, 3, 4, 5, 6, 7])
        self.assertEqual(self.structs(), [(2, "СОДЕРЖАНИЕ"), (3, "ВВЕДЕНИЕ"), (6, "ЗАКЛЮЧЕНИЕ"),
                                          (7, "СПИСОК ИСПОЛЬЗОВАННЫХ ИСТОЧНИКОВ")])
        self.assertEqual([(u.page, u.marks["heading"], u.marks["number"]) for u in self.index.headings
                          if u.marks.get("heading") is not None], [(4, 1, "1"), (4, 2, "1.1")])
        self.assertEqual(self.index.where, {
            1: "начало работы", 2: "содержание", 3: "введение",
            4: "основная часть, раздел 1 «1 Название раздела»",
            5: "основная часть, раздел 1.1 «1.1 Название подраздела»",
            6: "заключение", 7: "список использованных источников"})

    def test_the_contents_names_the_pages_its_parts_stand_on(self):
        entries = [toc for _u, toc in self.index.toc_entries()]
        self.assertEqual([(e["text"], e["page"], e["where"]) for e in entries],
                         [(title, page, [page]) for title, page, _level in h.TOC_ENTRIES])
        self.assertEqual([e["leader_kind"] for e in entries], ["отточие"] * len(entries))
        self.assertEqual(set(self.index.in_contents), {id(u) for u in self.index.headings
                                  if "toc" not in u.marks and u.marks.get("struct") != "СОДЕРЖАНИЕ"})
        self.assertNotIn("в содержании не найдено", self.text)
        self.assertIn("| 2 | 1 Название раздела | 4 | с. 4 | отточие, отступ 0,00 см, номер у правого края |",
                      self.text)
        self.assertIn("| 3 | 1.1 Название подраздела | 4 | с. 4 | отточие, отступ 0,70 см, номер у правого края |",
                      self.text)

    def test_captions_pictures_and_what_refers_to_them(self):
        self.assertEqual([(u.page, u.marks["number"], u.marks["sep"]) for u in self.index.figures],
                         [(5, "1", "—")])
        self.assertEqual([(u.page, u.marks["number"]) for u in self.index.tables_named], [(5, "1")])
        self.assertEqual(len(self.index.pictures), 1)
        self.assertEqual(self.index.pictures[0]["caption"], (5, 2, "Рисунок 1 — Схема объекта"))
        self.assertEqual(self.index.pictures[0]["cm"], [10.0, 6.0])
        self.assertEqual(self.index.page_tables[0]["name"], (5, 3, "Таблица 1 — Данные объекта"))
        self.assertEqual([(r["kind"], r["number"], r["page"], r["said"], r["where"]) for r in self.index.refs],
                         [("источник", "1", 3, "[1]", [7]), ("источник", "2", 3, "[2]", [7]),
                          ("рисунок", "1", 4, "рисунке 1", [5]), ("таблица", "1", 4, "таблицу 1", [5])])
        self.assertIn("упоминается в тексте: с. 4", words_of(self.index, "caption"))
        self.assertNotIn("в тексте не упоминается", " ".join(words_of(self.index, "caption")))
        self.assertNotIn("подписи не найдено", self.text)

    def test_sources(self):
        self.assertEqual([(u.page, u.marks["source"]) for u in self.index.sources], [(7, 1), (7, 2)])
        self.assertIn("| 1 | с. 7 ¶2 | с. 3 |", self.text)
        self.assertIn("| 2 | с. 7 ¶3 | с. 3 |", self.text)

    def test_page_numbers(self):
        self.assertEqual(self.index.numbers["decorated"], [])
        runs = self.index.numbers["runs"]
        self.assertEqual([(r["from"], r["to"], r["state"]) for r in runs],
                         [(1, 1, (None, False)), (2, 7, (0, False))])
        self.assertIn("- с. 1 — номера нет; с. 2–7 — «2» … «7» (равен номеру листа).", self.text)
        self.assertIn("- Где стоит: внизу по центру — 6; нет — 1.", self.text)

    def test_how_the_first_pages_call_the_work(self):
        self.assertEqual(self.index.start["front"], [1])
        self.assertEqual([hint[:2] for hint in self.index.start["hints"]],
                         [("course", "ПОЯСНИТЕЛЬНАЯ ЗАПИСКА"), ("course", "КУРСОВАЯ РАБОТА")])
        self.assertEqual(self.index.start["sheets"]["course"]["missing"], [])
        self.assertIn("— похоже на: пояснительная записка к курсовой работе (проекту).", self.text)

    def test_the_whole_work_as_it_is_read(self):
        for line in ("## Начало работы", "## Листы, поля, шрифты, интервалы — по всей работе",
                     "## Номера страниц", "## Работа по страницам (одна строка — один лист)",
                     "## Заголовки и части работы (в порядке работы)", "## Содержание и страницы",
                     "## Рисунки, таблицы, формулы, приложения — и ссылки на них",
                     "## Список использованных источников и ссылки на источники",
                     "## Найденные признаки набора (места найдены поиском — проверить на странице)",
                     "- **с. 5** (номер «5») — **основная часть, раздел 1.1 «1.1 Название подраздела»**",
                     "- Номера по порядку: 1, 1.1.",
                     "- Номера записей по порядку: 1, 2.",
                     "- Всего: 52 абзацев"):
            self.assertIn(line, self.text)
        self.assertEqual(self.index.overview["indents"], {1.25: [3, 3, 3, 3, 3, 3, 4, 4, 4, 4, 4, 5, 5, 5, 6, 6]})
        self.assertEqual(self.index.found, {})
        data = json.loads(json.dumps(self.index.as_dict(), ensure_ascii=False, default=str))
        self.assertEqual(data["pages"], [1, 2, 3, 4, 5, 6, 7])
        self.assertEqual(len(data["units"]), 52)
        self.assertTrue(all("unit" not in r for r in data["refs"]))

    def test_what_a_page_is_told_of_itself(self):
        fourth = self.index.for_page(4)
        self.assertEqual(fourth["tail"], ["Часть работы: основная часть, раздел 1 «1 Название раздела»."])
        self.assertEqual(fourth["tags"][1], ["похоже на заголовок (уровень 1): 1 (полужирный, первая строка листа)",
                                             "в содержании: с. 4"])
        self.assertEqual(fourth["tags"][4][1:], ["не первая строка листа (строка 14; выше ещё 13)", "в содержании: с. 4"])
        self.assertEqual(fourth["tags"][6], ["ссылается: рисунке 1 → с. 5; таблицу 1 → с. 5"])
        fifth = self.index.for_page(5)
        self.assertEqual(fifth["tags"][1], ["похоже на подпись рисунка 1", "упоминается в тексте: с. 4",
                                            "рисунок над подписью: стр. 1"])
        self.assertEqual(fifth["tail"], ["Часть работы: основная часть, раздел 1.1 «1.1 Название подраздела».",
                                         "Из других мест работы есть ссылки: на рисунок 1 — с. 4; на таблицу 1 — с. 4"])
        first = self.index.for_page(1)
        self.assertEqual((first["tags"], first["tail"]), ({}, ["Часть работы: начало работы."]))
        page = markdown(self.sheets[4], fourth)
        self.assertIn("- ¶1; похоже на заголовок (уровень 1): 1 (полужирный, первая строка листа); "
                      "в содержании: с. 4; на листе: одна строка", page)
        self.assertIn("## Место страницы в работе\nЧасть работы: основная часть, раздел 1 «1 Название раздела».", page)
        self.assertIn("Что есть на листе: текст — 30 строк; заголовок 1 (стр. 1); заголовок 1.1 (стр. 14); "
                      "номер страницы.", page)

    def test_what_every_page_has(self):
        first, second, fourth, fifth, sixth, seventh = (self.index.profile(p) for p in (1, 2, 4, 5, 6, 7))
        self.assertEqual({k: v for k, v in first.items() if v and k != "plain"},
                         {"page": 1, "rendered": True, "label": "начало работы", "front": True, "text": 14})
        self.assertEqual({k: v for k, v in second.items() if v and k != "plain"},
                         {"page": 2, "rendered": True, "label": "содержание", "number": True, "text": 6, "toc": 5,
                          "struct": [["СОДЕРЖАНИЕ", 1]], "part": True})
        self.assertEqual({k: v for k, v in fourth.items() if v and k != "plain"},
                         {"page": 4, "rendered": True, "label": "основная часть, раздел 1 «1 Название раздела»",
                          "number": True, "text": 30, "headings": [["1", 1, 1], ["1.1", 2, 14]], "part": True})
        self.assertEqual({k: v for k, v in fifth.items() if v and k != "plain"},
                         {"page": 5, "rendered": True, "label": "основная часть, раздел 1.1 «1.1 Название подраздела»",
                          "number": True, "text": 20, "pictures": [1], "fig_captions": 1, "tables": 1, "cells": 3,
                          "tab_captions": 1})
        self.assertEqual({k: v for k, v in sixth.items() if v and k != "plain"},
                         {"page": 6, "rendered": True, "label": "заключение", "number": True, "text": 13, "struct": [["ЗАКЛЮЧЕНИЕ", 1]],
                          "part": True})
        self.assertEqual({k: v for k, v in seventh.items() if v and k != "plain"},
                         {"page": 7, "rendered": True, "label": "список использованных источников", "number": True, "text": 5,
                          "struct": [["СПИСОК ИСПОЛЬЗОВАННЫХ ИСТОЧНИКОВ", 1]], "part": True, "sources": 2})
        for profile in (first, second, fourth, fifth, sixth, seventh):
            self.assertEqual(set(profile), {"page", "label", "front", "terms", "rendered", "blank", "number", "text",
                                            "plain", "cells", "listing", "struct", "appendix", "headings", "part",
                                            "pictures", "fig_captions", "tables", "tab_captions", "cont", "toc",
                                            "sources", "formulas", "lists", "notes", "traces"})
        # the heading of a part and its caption are not ordinary text
        self.assertEqual((second["text"], second["plain"], fourth["text"], fourth["plain"]), (6, 5, 30, 28))
        describe = Index.describe
        self.assertEqual(describe(first), ["лист начала работы (титул, задание, реферат)", "текст — 14 строк"])
        self.assertEqual(describe(second), ["текст — 6 строк", "часть работы «СОДЕРЖАНИЕ» (стр. 1)",
                                            "содержание — 5 записей", "номер страницы"])
        self.assertEqual(describe(fifth), ["текст — 20 строк", "рисунок (стр. 1)", "подпись рисунка — 1",
                                           "таблица — 1", "строк в таблицах — 3", "подпись таблицы — 1",
                                           "номер страницы"])
        self.assertEqual(describe(seventh), ["текст — 5 строк", "часть работы «СПИСОК ИСПОЛЬЗОВАННЫХ "
                                                              "ИСТОЧНИКОВ» (стр. 1)", "записи источников — 2",
                                              "номер страницы"])
        self.assertEqual(describe({"page": 3, "traces": {"дефис между словами": 2, "латинская буква": 1},
                                   "blank": True, "cont": 1, "formulas": 2, "lists": 1, "notes": 1, "listing": 4,
                                   "appendix": [["А", 3]], "headings": [[None, 1, 5]]}),
                         ["пустой лист", "приложение А (стр. 3)", "заголовок ? (стр. 5)", "продолжение таблицы",
                          "формула — 2", "перечисление — 1", "примечание", "листинг — 4 строк",
                          "поиск: дефис между словами — 2; латинская буква"])
        self.assertEqual(describe({"page": 5, "label": "приложение В", "appendix": [["В", 1]], "listing": 4}),
                         ["приложение В (стр. 1)",
                          "листинг — 4 строк (в приложении: шрифт и кегль кода не проверяют)"])


@unittest.skipUnless(HAVE_PDF, NEED)
class Spoiled(unittest.TestCase):
    """One thing spoiled in the work, one thing the indexes say — and nothing they decide."""

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.dir = Path(self.tmp.name)

    def tearDown(self):
        self.tmp.cleanup()

    def build(self, work: mk.Work):
        return index_of(work.build(self.dir / "work.pdf"))

    def test_the_contents_names_other_pages_than_its_parts_stand_on(self):
        class OtherPages(mk.Work):
            def contents(self):
                # typed by hand: short leaders, the lines do not end at one edge — the page layer
                # glues them into paragraphs of two and three lines
                self.w.new_page()
                self.w.centred("СОДЕРЖАНИЕ", bold=True)
                for title, page, level in self.h.TOC_ENTRIES:
                    self.w.line(f"{title}{'.' * 20}{page + 2}", x=mk.LEFT + level * 0.7 * mk.CM)

        index, _sheets, _reader = self.build(OtherPages())
        items = index.toc_entries()
        self.assertEqual(len(index.entries), 2)                       # two paragraphs of the page layer…
        self.assertEqual([(e["text"], e["page"], e["where"]) for _u, e in items],
                         [("ВВЕДЕНИЕ", 5, [3]), ("1 Название раздела", 6, [4]), ("1.1 Название подраздела", 6, [4]),
                          ("ЗАКЛЮЧЕНИЕ", 8, [6]), ("СПИСОК ИСПОЛЬЗОВАННЫХ ИСТОЧНИКОВ", 9, [7])])
        self.assertEqual([(toc["rows"]) for _u, toc in items], [[2], [3], [4], [5], [6]])
        text = index.markdown()
        self.assertIn("| 1 | ВВЕДЕНИЕ | 5 | с. 3 | отточие,", text)
        self.assertIn("| 5 | СПИСОК ИСПОЛЬЗОВАННЫХ ИСТОЧНИКОВ | 9 | с. 7 |", text)
        self.assertNotIn("не найдено", text.split("## Содержание и страницы")[1].split("## Рисунки")[0])
        tags = index.for_page(2)["tags"]
        self.assertEqual(tags[2], ["строки содержания, набранные в одном абзаце: стр. 2 → с. 5; стр. 3 → с. 6"])
        self.assertEqual(tags[3][:1], ["строки содержания, набранные в одном абзаце: стр. 4 → с. 6; "
                                       "стр. 5 → с. 8; стр. 6 → с. 9"])
        self.assertIn("в содержании: с. 5", words_of(index, "struct"))     # what the contents says, as it says it

    def test_a_part_missing_from_the_contents(self):
        class NoIntroduction(mk.Work):
            def contents(self):
                self.w.new_page()
                self.w.centred("СОДЕРЖАНИЕ", bold=True)
                for title, page, level in [e for e in self.h.TOC_ENTRIES if e[0] != "ВВЕДЕНИЕ"]:
                    self.w.line(f"{title}{'.' * 20}{page}", x=mk.LEFT + level * 0.7 * mk.CM)

        index, _sheets, _reader = self.build(NoIntroduction())
        introduction = next(u for u in index.headings if u.marks.get("struct") == "ВВЕДЕНИЕ")
        self.assertIn("в содержании не найдено", introduction.words)
        lost = index.markdown().split("Похоже на заголовки и части работы, но в содержании не найдено:\n")[1]
        self.assertEqual(lost.split("\n")[0], "с. 3 ¶1 «ВВЕДЕНИЕ»")      # and nothing else: the contents
        self.assertEqual(len(lost.split("\n")[0].split(";")), 1)         # does not name itself
        self.assertIn("в содержании не найдено", index.for_page(3)["tags"][1])
        contents = next(u for u in index.units if u.marks.get("struct") == "СОДЕРЖАНИЕ")
        self.assertNotIn("в содержании не найдено", contents.words)

    def test_the_abstract_is_not_a_part_the_contents_names(self):
        """«РЕФЕРАТ» stands on a sheet of its own before the first part of the work and does not go
        into the contents: the indexes do not say that the contents has lost it."""
        class WithAbstract(mk.Work):
            def steps(self):
                return ("title", "abstract") + tuple(s for s in super().steps() if s != "title")

            def abstract(self):
                self.w.new_page()
                self.w.centred("РЕФЕРАТ", bold=True)
                self.w.paragraph(self.text[0])

        index, _sheets, _reader = self.build(WithAbstract())
        abstract = next(u for u in index.headings if u.marks.get("struct") == "РЕФЕРАТ")
        self.assertNotIn("в содержании не найдено", abstract.words)        # ВВЕДЕНИЕ would have it
        self.assertEqual(index.for_page(2)["tail"][0], "Часть работы: реферат.")
        about_contents = index.markdown().split("## Содержание и страницы")[1].split("## Рисунки")[0]
        self.assertNotIn("РЕФЕРАТ", about_contents)

    def test_a_picture_without_a_caption_and_a_reference_to_what_is_not(self):
        class NoCaption(mk.Work):
            def objects(self):
                self.w.new_page()
                self.w.picture(self.h.png(), 10.0, 6.0)
                self.w.line("Таблица 1 — Данные объекта", x=mk.LEFT)
                self.w.table([["Параметр", "Значение"], ["Скорость", "10"], ["Ускорение", "20"]])
                self.w.fill(mk.text_of(self.text, 1))

        index, sheets, _reader = self.build(NoCaption())
        self.assertEqual(index.figures, [])
        self.assertEqual(index.pictures[0]["caption"], None)
        lost = [r for r in index.refs if r["kind"] == "рисунок"]
        self.assertEqual([(r["page"], r["where"]) for r in lost], [(4, [])])
        text = index.markdown()
        self.assertIn("- Рисунки, после которых подписи не найдено: с. 5 стр. 1.", text)
        self.assertIn("ссылается: рисунке 1 → в работе не найдено; таблицу 1 → с. 5", all_words(index))
        self.assertIn("Рисунок (стр. 1): подписи после него не найдено.", index.for_page(5)["tail"])
        self.assertIn("Рисунок (стр. 1): подписи после него не найдено.",
                      markdown(sheets[5], index.for_page(5)))

    def test_appendices_and_the_references_to_them(self):
        w = mk.Writer()
        w.new_page()
        w.paragraph("Данные приведены в приложении А. См. также приложение Б.")
        w.fill(mk.text_of(h.SENTENCES, 0))
        w.new_page()
        w.centred("ПРИЛОЖЕНИЕ А. Данные", bold=True)
        w.fill(mk.text_of(h.SENTENCES, 1))
        index, _sheets, _reader = index_of(w.save(self.dir / "appendix.pdf"))
        self.assertEqual([(u.page, u.marks["appendix"]["letter"], u.marks["appendix"]["title"])
                          for u in index.appendices], [(2, "А", "Данные")])
        said = [(r["said"], r["page"], r["where"]) for r in index.refs if r["kind"] == "приложение"]
        self.assertEqual(said, [("приложении А", 1, [2]), ("приложение Б", 1, [])])
        self.assertEqual(index.first_said, {"А": 1})
        text = index.markdown()
        self.assertIn("- с. 2 ¶1 — похоже на заголовок приложения А «Данные»; упоминается в тексте: с. 1; "
                      "впервые упоминается на с. 1", text)
        self.assertIn("ссылается: приложении А → с. 2; приложение Б → в работе не найдено", all_words(index))
        self.assertIn("- Ссылки на то, чего в работе не найдено: приложение Б (с. 1).", text)
        self.assertIn("на приложение А — с. 1", " ".join(index.for_page(2)["tail"]))

    def test_a_table_that_runs_over_to_the_next_page(self):
        w = mk.Writer()
        w.new_page()
        w.paragraph("Данные сведены в таблицу 1.")
        w.line("Таблица 1 — Данные объекта", x=mk.LEFT)
        w.table([["Параметр", "Значение"], ["Скорость", "10"], ["Ускорение", "20"]])
        w.new_page()
        w.table([["Путь", "30"], ["Время", "40"], ["Масса", "50"]])
        w.paragraph("После таблицы текст продолжается.")
        index, _sheets, _reader = index_of(w.save(self.dir / "table.pdf"))
        self.assertEqual(len(index.page_tables), 1)
        group = index.page_tables[0]
        self.assertEqual((group["number"], [p["page"] for p in group["parts"]]), ("1", [1, 2]))
        self.assertEqual(group["name"], (1, 2, "Таблица 1 — Данные объекта"))
        text = index.markdown()
        self.assertIn("- Таблица «1»: с. 1 — 3 × 2, с линиями; с. 2 — 3 × 2, с линиями", text)
        self.assertIn("- с. 2: таблица открывает лист, строки «Продолжение таблицы …» над ней нет", text)
        self.assertIn("Таблица на листе — продолжение таблицы «1» с предыдущего листа; "
                      "строки «Продолжение таблицы …» над ней не найдено.", index.for_page(2)["tail"])
        self.assertIn("Таблица «1» переходит на следующий лист (с. 2).", index.for_page(1)["tail"])
        self.assertIn("ссылается: таблицу 1 → с. 1", all_words(index))

    def test_a_table_that_opens_a_page_after_a_finished_table_is_its_own(self):
        w = mk.Writer()
        w.new_page()
        w.line("Таблица 1 — Данные объекта", x=mk.LEFT)
        w.table([["Параметр", "Значение"], ["Скорость", "10"]])
        w.paragraph("Текст после первой таблицы.")
        w.new_page()
        w.table([["Путь", "30"], ["Время", "40"]])
        w.paragraph("После таблицы текст продолжается.")
        index, _sheets, _reader = index_of(w.save(self.dir / "tables.pdf"))
        self.assertEqual([(g["number"], [p["page"] for p in g["parts"]]) for g in index.page_tables],
                         [("1", [1]), (None, [2])])              # not a continuation: text closed the page
        self.assertIn("- Таблица без распознанной подписи: с. 2", index.markdown())
        self.assertIn("строкой выше — с. 1 стр. 4 «Текст после первой таблицы.»", index.markdown())

    def test_signs_typed_in_the_text_are_found_with_their_places(self):
        w = mk.Writer()
        w.new_page()
        w.paragraph("Схема соединяет Москву , а также Минск.")     # a space before the comma
        w.fill(mk.text_of(h.SENTENCES, 0))
        index, _sheets, _reader = index_of(w.save(self.dir / "signs.pdf"))
        self.assertEqual({k: (v["count"], v["pages"]) for k, v in index.found.items()},
                         {"пробел перед знаком": (1, [1])})
        text = index.markdown()
        self.assertIn("- пробел перед знаком — 1 (с. 1).", text)
        self.assertNotIn("(работа в PDF)", text.split("## Найденные признаки набора")[1])
        self.assertIn("поиск: пробел перед знаком: «…няет Москву , а также М…»", index.for_page(1)["tags"][1])

    def test_a_unit_torn_from_its_number_by_the_end_of_a_line(self):
        w = mk.Writer()
        w.new_page()
        w.line("Длина детали составляет 50", x=mk.LEFT)
        w.line("мм, а ширина 20", x=mk.LEFT)
        w.paragraph("Текст продолжается.")
        index, _sheets, _reader = index_of(w.save(self.dir / "torn.pdf"))
        self.assertIn("единица оторвана от числа: стр. 1–2 «составляет 50 | мм, а ширина»",
                      index.for_page(1)["tags"][1])
        self.assertIn("- Единица измерения оторвана от числа концом строки — с. 1 стр. 1.", index.markdown())

    def test_the_head_of_the_blank_inside_the_work(self):
        w = mk.Writer()
        w.new_page()
        w.centred("ПРИЛОЖЕНИЕ А. Данные", bold=True)
        w.fill(mk.text_of(h.SENTENCES, 0))
        w.new_page()
        w.line("МИНИСТЕРСТВО ОБРАЗОВАНИЯ И НАУКИ РОССИЙСКОЙ ФЕДЕРАЦИИ", x=mk.LEFT)
        w.fill(mk.text_of(h.SENTENCES, 1), leave=6)
        w.new_page()
        w.fill(mk.text_of(h.SENTENCES, 2), leave=20)
        index, _sheets, _reader = index_of(w.save(self.dir / "form.pdf"))
        self.assertEqual([index.where[p] for p in (1, 2, 3)],
                         ["приложение А", "лист с шапкой бланка", "лист с шапкой бланка"])
        self.assertIn("шапка бланка («МИНИСТЕРСТВО…») внутри работы — похоже на отзыв, рецензию или иной лист бланка",
                      words_of(index, "form"))
        self.assertIn("- **с. 2** (номер «2») — **лист с шапкой бланка**", index.markdown())
        self.assertNotIn("шапка бланка", " ".join(words_of(index, "appendix")))

    def test_a_listing(self):
        import pymupdf
        face = pymupdf.Font("cour")
        w = mk.Writer()
        w.new_page()
        w.centred("ПРИЛОЖЕНИЕ А. ЛИСТИНГ", bold=True)
        for n, text in enumerate(("const block = {", "id,", "type,", "}", "},", "});")):
            w.text.append((mk.LEFT, w.y + n * 12.0), text, font=face, fontsize=10.0)
        w.y += 6 * 12.0
        index, _sheets, _reader = index_of(w.save(self.dir / "listing.pdf"))
        self.assertEqual(len(index.listings), 1)
        self.assertEqual(sum(len(u.rows) for u in index.listings[0]), 6)      # six lines, four paragraphs
        self.assertEqual({u.marks["listing_lines"] for u in index.listings[0]}, {6})
        words = words_of(index, "listing")
        self.assertIn("листинг (6 строк, Nimbus Mono 10,0)", words)
        self.assertEqual(words.count("продолжение листинга (1 строка, Nimbus Mono 10,0)"), 3)
        self.assertIn("строк листингов — 6", index.markdown())
        self.assertNotIn("табуляция", index.markdown().split("## Найденные признаки набора")[-1])
        profile = index.profile(1)                  # the page of the appendix: the heading and the code, no text
        self.assertEqual((profile["label"], profile["text"], profile["plain"], profile["listing"]),
                         ("приложение А", 1, 0, 6))
        self.assertIn("листинг — 6 строк (в приложении: шрифт и кегль кода не проверяют)",
                      Index.describe(profile))


@unittest.skipUnless(HAVE_PDF, NEED)
class FileAndPages(unittest.TestCase):
    """The same course work as a Word file and as its printed pages: what the file adds."""

    def test_the_file_tells_a_heading_by_its_style_and_the_contents_by_its_tabulation(self):
        tmp = tempfile.TemporaryDirectory()
        try:
            path = Path(tmp.name) / "course.docx"
            path.write_bytes(h.course_work_bytes())
            doc = DocxReader(str(path)).read()            # the reader is gone: the file is let go
            index, sheets, _reader = index_of(mk.work_pdf(Path(tmp.name) / "course.pdf"), doc)
        finally:
            tmp.cleanup()
        styled = [(u.page, u.marks["number"], u.marks["styled"]) for u in index.headings if u.marks.get("styled")]
        self.assertEqual(styled, [(4, "1", True), (4, "1.1", True)])
        self.assertIn("заголовок по стилю (уровень 1): 1 (полужирный, первая строка листа, с новой страницы)",
                      words_of(index, "styled"))
        self.assertIn("после номера — пробел", words_of(index, "styled"))
        self.assertEqual({u.marks["toc"]["leader_kind"] for u in index.entries}, {"табуляция"})
        self.assertEqual([round(u.marks["toc"]["indent"], 2) for u in index.entries], [0.0, 0.0, 0.7, 0.0, 0.0])
        self.assertEqual(index.found, {})           # the punctuation of the sources is how GOST writes it
        page = markdown(sheets[4], index.for_page(4))
        self.assertIn("¶1 — «heading 1»; заголовок по стилю (уровень 1): 1 (полужирный, первая строка листа, "
                      "с новой страницы); после номера — пробел; в содержании: с. 4", page)

    def test_signs_of_the_file_are_found_where_they_are_typed(self):
        """The text of the file is searched as typed: a placeholder of the template and a Latin
        letter in a Russian word are found and given the page they stand on."""
        text = list(h.SENTENCES)
        text[0] = h.SENTENCES[0].rstrip() + " Расчёт выполнен в 20__ году. Проверено Cлово метода."
        with mock.patch.object(h, "SENTENCES", tuple(text)):
            data = h.course_work_bytes()
        work = mk.Work()
        work.text = text
        tmp = tempfile.TemporaryDirectory()
        try:
            (Path(tmp.name) / "course.docx").write_bytes(data)
            doc = DocxReader(str(Path(tmp.name) / "course.docx")).read()
            index, _sheets, _reader = index_of(work.build(Path(tmp.name) / "course.pdf"), doc)
        finally:
            tmp.cleanup()
        self.assertEqual({k: (v["count"], v["pages"]) for k, v in index.found.items()},
                         {"заглушка шаблона: год": (8, [3, 3, 4, 4, 4, 4, 4, 6]),
                         "латинская буква в русском слове": (8, [3, 3, 4, 4, 4, 4, 4, 6])})
        said = [w for w in all_words(index) if w.startswith("поиск:")]
        self.assertEqual(len(said), 8)          # every paragraph of the page where the sentence stands
        self.assertIn("латинская буква в русском слове: «Cлово»", said[0])
        self.assertIn("заглушка шаблона: год", said[0])
        self.assertIn("## Найденные признаки набора", index.markdown())


if __name__ == "__main__":
    unittest.main()
