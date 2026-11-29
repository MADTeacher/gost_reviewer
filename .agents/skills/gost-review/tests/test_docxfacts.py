"""What the Word file says of itself — sections, headers and footers, fields, styles, counts,
what is declared for the running text, text with signs of its own — read as facts with places
and put into words for ``document.md``. The files are built in memory (``tests/helpers.py``)."""
import json
import tempfile
import unittest
from pathlib import Path

import tests  # noqa: F401  (puts scripts/ on sys.path)
from tests import helpers as h
from gostreview import docxfacts
from gostreview.docx_model import DocxReader
from gostreview.model import Document
from gostreview.ooxml import Numbering


def read(data: bytes, sheets=None) -> tuple[dict, object]:
    """(the facts of a Word file built in memory, the model of the file); the file is gone after."""
    with tempfile.TemporaryDirectory() as tmp:
        path = Path(tmp) / "work.docx"
        path.write_bytes(data)
        reader = DocxReader(str(path))
        try:
            doc = reader.read()
            return docxfacts.build(doc, sheets, reader.styles), doc
        finally:
            reader.close()


def facts_of(data: bytes, sheets=None) -> dict:
    return read(data, sheets)[0]


def field(instr: str, result: str) -> str:
    """A complex field as Word keeps it: the instruction, then what it built last."""
    return ('<w:r><w:fldChar w:fldCharType="begin"/></w:r>'
            f'<w:r><w:instrText xml:space="preserve"> {instr} </w:instrText></w:r>'
            '<w:r><w:fldChar w:fldCharType="separate"/></w:r>'
            f'<w:r><w:t>{result}</w:t></w:r>'
            '<w:r><w:fldChar w:fldCharType="end"/></w:r>')


def part(tag: str, body: str) -> str:
    """A header, a footer, the comments or the settings of the package."""
    return h.XML_HEAD + f'<w:{tag} xmlns:w="{h.W_NS}">{body}</w:{tag}>'


SETTINGS = lambda flags: part("settings", flags)      # noqa: E731


class CorrectWork(unittest.TestCase):
    def test_the_course_work_done_properly(self):
        facts = facts_of(h.course_work_bytes())
        text = docxfacts.markdown(facts)
        sec = facts["sections"][0]
        self.assertEqual(len(facts["sections"]), 1)
        self.assertEqual([round(sec["margins"][s], 1) for s in ("left", "right", "top", "bottom")],
                         [3.0, 1.5, 2.0, 2.0])
        self.assertEqual((round(sec["size"][0], 1), round(sec["size"][1], 1), sec["landscape"]),
                         (21.0, 29.7, False))
        self.assertTrue(sec["title_page"])
        self.assertEqual((sec["footer"]["own"], sec["footer"]["page_field"], sec["footer"]["align"]),
                         (True, True, "center"))
        self.assertEqual(facts["fields"], {"TOC": 1})
        self.assertTrue(facts["toc_field"])
        self.assertEqual([(s["level"], s["n"]) for s in facts["styles"].values()], [(1, 1), (2, 1)])
        self.assertEqual((facts["counts"]["empty_paragraphs"], facts["counts"]["empty_pages"]), (3, [1]))
        self.assertEqual(facts["counts"]["tables"], 1)
        self.assertEqual(facts["declared"]["paragraphs"], 15)
        self.assertEqual(facts["declared"]["line"], {1.5: [15, [1, 3, 4, 5, 6]]})
        self.assertEqual(facts["declared"]["first_cm"], {0.0: [3, [1]], 1.25: [12, [3, 4, 5, 6]]})
        self.assertEqual(facts["errors"], [])
        self.assertEqual(json.loads(json.dumps(facts, default=str))["pages"], None)    # keeps to JSON
        for line in ("## Файл Word",
                     "- Программа, создавшая файл, не записана.",
                     "- Автоматический перенос слов: выключен.",
                     "| № | Страницы | Лист, см | Поля: лев. / прав. / верх. / низ. | Первая страница особая | "
                     "Нумерация | Нижний колонтитул | Верхний колонтитул |",
                     "| 1 | с. 1–6 | 21,0 × 29,7 | 3,0 / 1,5 / 2,0 / 2,0 | да | — | "
                     "свой: «2», поле PAGE, по центру | — |",
                     "- нижний, основной (секция 1): «2», поле PAGE, по центру.",
                     "- нижний, для первой страницы (секция 1): пустой.",
                     "- По типам: TOC — 1.",
                     "- Содержание сделано: поле TOC.",
                     "| «heading 1» | 1 | уровень 1 | Times New Roman 14,0 пт, полужирный, интервал 1,50, "
                     "отступ 1-й строки 1,25 см, по ширине, уровень 1 | с. 4 |",
                     "| (основной стиль файла) | — | — | Times New Roman 14,0 пт, интервал 1,50, "
                     "отступ 1-й строки 1,25 см, по ширине | — |",
                     "- Пустых абзацев — 3 абзаца (с. 1).",
                     "- Таблиц в файле — 1.",
                     "### Что задано в файле для основного текста (15 абзацев от 60 знаков, вне таблиц и содержания)",
                     "- Шрифты: Times New Roman 14,0 — 100 % знаков.",
                     "- Интервал (в долях одинарного; 1,50 — полуторный): 1,50 — 15.",
                     "- Отступ первой строки, см: 1,25 — 12 (с. 3–6); 0,00 — 3 (с. 1).",
                     "- Интервал до / после абзаца, пт: не задан — 15.",
                     "- Выравнивание: по ширине — 12 (с. 3–6); по центру — 3 (с. 1).",
                     "- Ничего особого."):
            self.assertIn(line, text)
        self.assertNotIn("Запись исправлений", text)
        self.assertNotIn("Цвет шрифта", text)
        self.assertEqual([line for line in text.split("\n") if line.startswith("### ")],
                         ["### Секции файла", "### Колонтитулы файла", "### Поля", "### Стили, которыми набран текст",
                          "### Что ещё есть в файле", "### Что задано в файле для основного текста (15 абзацев "
                          "от 60 знаков, вне таблиц и содержания)", "### Текст с особыми признаками"])

    def test_nothing_but_text(self):
        facts = facts_of(h.package([h.centered("МИНИСТЕРСТВО НАУКИ"), h.para(h.run(h.SENTENCES[0]))],
                                   page_numbers=False))
        text = docxfacts.markdown(facts)
        self.assertEqual(facts["parts"], [])
        self.assertEqual(facts["fields"], {})
        self.assertEqual(facts["styles"], {})
        self.assertIn("| 1 | с. 1 | 21,0 × 29,7 | 3,0 / 1,5 / 2,0 / 2,0 | нет | — | "
                      "своего нет, берётся из предыдущей секции: пустой | — |", text)
        self.assertIn("Полей в файле нет.", text)
        self.assertNotIn("### Стили", text)
        self.assertIn("### Что задано в файле для основного текста (1 абзац от 60 знаков", text)

    def test_a_work_without_a_word_file(self):
        """The facts are asked of a work that has no Word file: nothing is asked of the file."""
        facts = docxfacts.build(Document("x"))
        self.assertEqual((facts["sections"], facts["counts"]["tables"], facts["declared"]["paragraphs"]),
                         ([], 0, 0))
        self.assertNotIn("### Секции", docxfacts.markdown(facts))


class Sections(unittest.TestCase):
    """Sections with headers and footers of their own, the numbering begun anew."""

    @staticmethod
    def build(settings: str) -> dict:
        even = part("ftr", "<w:p><w:r><w:t>чётная</w:t></w:r></w:p>")
        header = part("hdr", '<w:p><w:pPr><w:jc w:val="right"/></w:pPr><w:r><w:t>Иванов И. И.</w:t></w:r></w:p>')
        first = ('<w:p><w:pPr><w:sectPr><w:footerReference w:type="default" r:id="rId2"/>'
                 '<w:footerReference w:type="first" r:id="rId3"/>'
                 '<w:footerReference w:type="even" r:id="rId4"/>' + h.PAGE_SETUP + '<w:titlePg/></w:sectPr></w:pPr></w:p>')
        last = ('<w:p><w:pPr><w:sectPr><w:headerReference w:type="default" r:id="rId5"/>'
                '<w:pgNumType w:start="2" w:fmt="lowerRoman"/>'
                '<w:pgSz w:w="16838" w:h="11906" w:orient="landscape"/>'
                '<w:pgMar w:top="1418" w:right="1134" w:bottom="1418" w:left="2268" w:header="708" '
                'w:footer="708" w:gutter="0"/></w:sectPr></w:pPr></w:p>')
        parts = h.title_page("course") + [first] + h.prose(2) + [last]
        links = (("rId2", "footer", "footer1.xml"), ("rId3", "footer", "footer2.xml"),
                 ("rId4", "footer", "footer3.xml"), ("rId5", "header", "header1.xml"))
        extra = {"word/footer1.xml": h.FOOTER, "word/footer2.xml": h.FOOTER_EMPTY,
                 "word/footer3.xml": even, "word/header1.xml": header, "word/settings.xml": settings}
        return facts_of(h.package(parts, page_numbers=False, links_extra=links, extra=extra))

    def test_what_every_section_declares(self):
        facts = self.build(SETTINGS("<w:evenAndOddHeaders/>"))
        self.assertEqual(len(facts["sections"]), 3)          # the third is the empty end of the body
        one, two = facts["sections"][:2]
        self.assertEqual((one["pages"], one["title_page"], one["footer"]["own"]), ([1], True, True))
        self.assertEqual((round(two["size"][0], 1), round(two["size"][1], 1), two["landscape"]),
                         (29.7, 21.0, True))
        self.assertEqual([round(two["margins"][s], 1) for s in ("left", "right", "top", "bottom")],
                         [4.0, 2.0, 2.5, 2.5])
        self.assertEqual((two["start"], two["format"]), (2, "lowerRoman"))
        self.assertEqual((two["footer"]["own"], two["footer"]["text"]), (False, "2"))    # taken from section 1
        self.assertEqual(two["header"]["text"], "Иванов И. И.")
        self.assertEqual([(p["kind"], p["type"], p["text"]) for p in facts["parts"]],
                         [("footer", "default", "2"), ("footer", "first", ""), ("footer", "even", "чётная"),
                          ("header", "default", "Иванов И. И.")])
        self.assertTrue(all(p["printed"] for p in facts["parts"]))

    def test_the_sections_in_words(self):
        text = docxfacts.markdown(self.build(SETTINGS("<w:evenAndOddHeaders/>")))
        self.assertIn("| 1 | с. 1 | 21,0 × 29,7 | 3,0 / 1,5 / 2,0 / 2,0 | да | — | свой: «2», поле PAGE, по центру | — |",
                      text)
        self.assertIn("| 2 | с. 1, 2 | 29,7 × 21,0 (альбомная) | 4,0 / 2,0 / 2,5 / 2,5 | нет | "
                      "начинается с 2, римские строчные | своего нет, берётся из предыдущей секции: «2», "
                      "поле PAGE, по центру | «Иванов И. И.» |", text)
        self.assertIn("- нижний, для чётных страниц (секция 1): «чётная».\n"
                      "- верхний, основной (секция 2): «Иванов И. И.».", text)
        self.assertIn("- Колонтитулы чётных и нечётных страниц заданы разные.", text)
        self.assertIn("- Разрывов страниц, вставленных вручную — 2 разрыва", text)

    def test_an_even_footer_that_is_never_printed_and_a_switched_on_recording(self):
        text = docxfacts.markdown(self.build(SETTINGS("<w:trackRevisions/>")))
        self.assertIn("- нижний, для чётных страниц (секция 1): «чётная». "
                      "Не печатается: колонтитулы чётных и нечётных страниц в файле не различаются.", text)
        self.assertNotIn("Колонтитулы чётных и нечётных страниц заданы разные.", text)
        self.assertIn("- Запись исправлений: режим включён; непринятых исправлений нет.", text)


def spoiled() -> bytes:
    """A work with fields in its text (one of them broken), a comment, an inserted revision,
    hidden text, a paragraph set by hand in every way, two empty paragraphs and a table."""
    caption = h.para(h.run("Рисунок ") + field('SEQ Рисунок \\* ARABIC', "3") + h.run(" — Схема объекта"),
                     indent=0, align="center")
    reference = h.para(h.run("См. рисунок ") + field('REF _Ref2 \\h', "3") + h.run(" и формулу."), indent=1.25)
    broken = h.para(h.run("Как сказано в ") + field('REF _Ref9 \\h', "Ошибка! Источник ссылки не найден.")
                    + h.run("."), indent=1.25)
    commented = h.para(h.run("Проверить") + '<w:commentRangeStart w:id="1"/>' + h.run("это место")
                       + '<w:commentRangeEnd w:id="1"/><w:r><w:commentReference w:id="1"/></w:r>'
                       + '<w:ins w:id="30" w:author="Руководитель" w:date="2026-01-10T10:00:00Z">'
                       + h.run(" Вставлено руководителем.") + "</w:ins>" + h.run(" Дальше текст."), indent=1.25)
    hidden = h.para(h.run("Видимый текст. ")
                    + '<w:r><w:rPr><w:vanish/></w:rPr><w:t>Скрытый текст.</w:t></w:r>', indent=1.25)
    signs = h.para(h.run("\tС строки с табуляцией.")
                   + '<w:r><w:rPr><w:u w:val="single"/><w:sz w:val="14"/></w:rPr><w:t> подчёркнуто мелко</w:t></w:r>'
                   + '<w:r><w:rPr><w:caps/></w:rPr><w:t> прописными</w:t></w:r>'
                   + '<w:r><w:rPr><w:highlight w:val="yellow"/></w:rPr><w:t> жёлтым</w:t></w:r>'
                   + '<w:hyperlink r:id="rId9"><w:r><w:t> ссылка</w:t></w:r></w:hyperlink>', indent=0)
    other = ('<w:r><w:rPr><w:rFonts w:ascii="Arial" w:hAnsi="Arial"/><w:sz w:val="24"/><w:szCs w:val="24"/>'
             '<w:color w:val="FF0000"/></w:rPr><w:t>Ариал двенадцать красным.</w:t></w:r>'
             + h.run(" " + h.SENTENCES[1]))
    parts = h.title_page("course") + [h.para(h.run(h.SENTENCES[0]), new_page=True), caption, reference,
                                      broken, commented, hidden, signs,
                                      h.para(other, align="left", indent=0, line=1.0),
                                      h.para(h.run(h.SENTENCES[2] * 2), align="right", line=2.0),
                                      "<w:p/>", "<w:p/>",
                                      h.table([["Заголовок", "Графа"], ["1", "2"], ["3", "4"]])]
    app = h.XML_HEAD + ('<Properties xmlns="http://schemas.openxmlformats.org/officeDocument/2006/'
                        'extended-properties"><Application>LibreOffice/7.4</Application><Pages>5</Pages></Properties>')
    comments = part("comments", '<w:comment w:id="1" w:author="Иванов И. И."><w:p><w:r><w:t>Уточнить</w:t></w:r>'
                                "</w:p></w:comment>")
    return h.package(parts, extra={"docProps/app.xml": app, "word/comments.xml": comments})


class Spoiled(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.data = spoiled()
        cls.facts, cls.doc = read(cls.data)

    def test_fields_and_the_words_of_a_broken_one(self):
        facts = self.facts
        self.assertEqual(facts["fields"], {"SEQ": 1, "REF": 2})
        self.assertEqual([(s["keyword"], s["family"], s["where"]) for s in facts["sites"]],
                         [("SEQ", "Рисунок", "с. 2"), ("REF", "", "с. 2"), ("REF", "", "с. 2")])
        self.assertEqual(facts["errors"], [{"where": "с. 2", "text": "Ошибка! Источник ссылки не найден."}])
        text = docxfacts.markdown(facts)
        self.assertIn("- По типам: REF — 2; SEQ — 1.", text)
        self.assertIn("- Содержание сделано: не найдено.", text)
        self.assertIn("- REF — 2 (с. 2): с. 2 «REF _Ref2 \\h»; с. 2 «REF _Ref9 \\h».", text)
        self.assertIn("- SEQ Рисунок — 1 (с. 2): с. 2 «SEQ Рисунок \\* ARABIC».", text)
        self.assertIn("- Надписи полей об ошибке: с. 2 «Ошибка! Источник ссылки не найден.».", text)

    def test_the_program_the_pages_it_wrote_down_and_what_was_not_accepted(self):
        facts = self.facts
        self.assertEqual((facts["application"], facts["cached_pages"]), ("LibreOffice/7.4", 5))
        self.assertEqual(facts["revisions"], [{"kind": "ins", "n": 1, "pages": [2]}])
        self.assertEqual(facts["comments"], [{"where": "с. 2", "author": "Иванов И. И.", "text": "Уточнить"}])
        self.assertEqual(facts["counts"]["empty_paragraphs"], 5)
        self.assertEqual(facts["counts"]["tables"], 1)
        text = docxfacts.markdown(facts, rendered=4)
        self.assertIn("- Создан в: LibreOffice/7.4.", text)
        self.assertIn("- В файле записано страниц: 5; отрендерено 4.", text)
        self.assertIn("- Запись исправлений: режим выключен; непринятые исправления: ins — 1 (с. 2).", text)
        self.assertIn("- Примечания (комментарии) в файле — 1: с. 2 «Уточнить» (Иванов И. И.).", text)
        self.assertEqual(docxfacts.markdown(facts).count("отрендерено"), 0)
        self.assertEqual(docxfacts.markdown(facts, rendered=5).count("отрендерено"), 0)

    def test_a_paragraph_is_placed_as_the_passport_of_its_page_numbers_it(self):
        commented = next(i for i, b in enumerate(self.doc.blocks) if "Проверить" in b.text)
        broken = next(i for i, b in enumerate(self.doc.blocks) if "Как сказано" in b.text)
        sheets = {2: {"page": 2, "paras": [{"docx": commented, "id": 7}, {"docx": broken, "id": 4}]}}
        facts = facts_of(self.data, sheets)
        self.assertEqual(facts["comments"], [{"where": "с. 2 ¶7", "author": "Иванов И. И.", "text": "Уточнить"}])
        self.assertEqual(facts["errors"], [{"where": "с. 2 ¶4", "text": "Ошибка! Источник ссылки не найден."}])
        self.assertIn("- Примечания (комментарии) в файле — 1: с. 2 ¶7 «Уточнить» (Иванов И. И.).",
                      docxfacts.markdown(facts))

    def test_what_is_set_by_hand_in_the_running_text(self):
        declared = self.facts["declared"]
        self.assertEqual(sorted(declared["fonts"]), ["Arial 12,0", "Times New Roman 14,0", "Times New Roman 7,0"])
        self.assertEqual(declared["fonts"]["Times New Roman 7,0"], [17, [2]])
        self.assertEqual(declared["colours"], {"FF0000": [25, [2]]})
        self.assertEqual({k: v[0] for k, v in declared["line"].items()}, {1.5: 5, 1.0: 1, 2.0: 1})
        self.assertEqual(declared["align"], {"center": [3, [1]], "both": [2, [2]], "left": [1, [2]],
                                             "right": [1, [2]]})
        text = docxfacts.markdown(self.facts)
        self.assertIn("- Шрифты: Times New Roman 14,0 — 93,8 % знаков; Arial 12,0 — 3,7 % знаков (с. 2); "
                      "Times New Roman 7,0 — 2,5 % знаков (с. 2).", text)
        self.assertIn("- Цвет шрифта, кроме чёрного: #FF0000 (красный) — 25 знаков (с. 2).", text)
        self.assertIn("- Интервал (в долях одинарного; 1,50 — полуторный): 1,50 — 5; 1,00 — 1 (с. 2); 2,00 — 1 (с. 2).",
                      text)
        self.assertIn("- Отступ первой строки, см: 0,00 — 5; 1,25 — 2 (с. 2).", text)
        self.assertIn("- Выравнивание: по центру — 3 (с. 1); по ширине — 2 (с. 2); по левому краю — 1 (с. 2); "
                      "по правому краю — 1 (с. 2).", text)

    def test_text_with_signs_of_its_own(self):
        text = docxfacts.markdown(self.facts)
        for line in ("- Набрано с переключателем «прописные»: 10 знаков (с. 2).",
                     "- Подчёркнуто (не гиперссылки): 17 знаков (с. 2).",
                     "- Кегль меньше 8 пт: 17 знаков (с. 2).",
                     "- Гиперссылки: 6 знаков (с. 2).",
                     "- Заливка текста: жёлтая — 6 знаков (с. 2).",
                     "- Скрытый текст (не печатается): 1 фрагмент — с. 2 «Скрытый текст.».",
                     "- Абзацы, начинающиеся с пробелов или табуляции: 1 — с. 2 (табуляция)."):
            self.assertIn(line, text)
        self.assertNotIn("математического", text)


class Words(unittest.TestCase):
    def test_a_named_colour_and_a_hexadecimal_one(self):
        from gostreview.pagesheet import colour
        self.assertEqual(colour("yellow"), "жёлтая")
        self.assertEqual(colour("DARKGRAY"), "тёмно-серая")
        self.assertEqual(colour("0563C1"), "#0563C1 (синий)")
        self.assertEqual(colour("000000"), None)
        self.assertEqual(colour(None), None)

    def test_shares(self):
        self.assertEqual([docxfacts._share(n, 200) for n in (200, 199, 1, 25)], ["100", "99,5", "0,5", "12,5"])
        self.assertEqual(docxfacts._range([3, 1, 2, None]), "с. 1–3")
        self.assertEqual(docxfacts._range([]), "—")


class Markers(unittest.TestCase):
    """A bullet is what its font prints: the same code is a dash in Symbol and an arrow in Wingdings."""

    def numbering(self) -> Numbering:
        def level(text: str, font: str | None) -> dict:
            return {"fmt": "bullet", "text": text, "start": 1, "suff": "tab",
                    "rpr": {"font_ascii": font, "font": font} if font else {}}
        numbering = Numbering.__new__(Numbering)
        numbering.abstract = {"1": {0: level("\uf02d", "Symbol"), 1: level("o", "Courier New"),
                                    2: level("\uf02d", None), 3: level("\uf0a7", "Wingdings"),
                                    4: level("\uf0b7", "Symbol")}}
        numbering.nums = {"7": ("1", {})}
        numbering.counters, numbering.restarted = {}, set()
        return numbering

    def test_the_font_of_the_level_decides(self):
        numbering = self.numbering()
        # counters of the same list reset those above them: take each marker first
        self.assertEqual(numbering.next_marker("7", 4), ("•", "bullet"))       # Symbol
        self.assertEqual(numbering.next_marker("7", 3), ("▪", "bullet"))       # Wingdings
        self.assertEqual(numbering.next_marker("7", 2), ("➢", "bullet"))       # the font is not named — as before
        self.assertEqual(numbering.next_marker("7", 1), ("●", "bullet"))       # «o» in Courier New is a dot
        self.assertEqual(numbering.next_marker("7", 0), ("−", "bullet"))       # a dash in Symbol, not an arrow


if __name__ == "__main__":
    unittest.main()
