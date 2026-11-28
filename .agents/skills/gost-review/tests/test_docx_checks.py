"""The checks on synthetic Word documents: a work done properly is clean, and each common defect
is reported by its own rule with its own weight («M» — грубое нарушение, «m» — мелкое замечание)."""
import unittest

import tests  # noqa: F401  (puts scripts/ on sys.path)
from tests import helpers as h
from gostreview.word_usage import word_usage

BODY = "Цель работы раскрыта в источнике [1]. Методика взята из источника [2]."
# anchors of the paragraphs a variant changes
AIM, FIG, TAB = h.ends(BODY), h.ends("Рисунок 1 — Схема объекта"), h.ends("Таблица 1 — Данные объекта")
H1, H2, INTRO, CONCLUSION, SOURCES = (h.ends("1 Название раздела"), h.ends("1.1 Название подраздела"),
                                      h.ends("ВВЕДЕНИЕ"), h.ends("ЗАКЛЮЧЕНИЕ"),
                                      h.ends("СПИСОК ИСПОЛЬЗОВАННЫХ ИСТОЧНИКОВ"))
CODE = ("def push(self, value):", "    self._data[self._size] = value", "    self._size += 1",
        "if self._size == 0:", "    raise IndexError('stack is empty')", "return self._data[self._size - 1]")
CLEAN = h.course_work()
TITLE_LEN = len(h.title_page())
INTRO_TEXT = 21                      # where the three paragraphs of the introduction stand


def body(text, **formatting):
    return h.para(h.run(text, **formatting))


def swap(parts: list[str], old: str, new: str) -> list[str]:
    """``h.swapped`` that fails when no paragraph contains the anchor (a mistyped anchor
    would otherwise leave the work unchanged and the defect untested)."""
    out = h.swapped(parts, old, new)
    assert any(part is new for part in out), f"no paragraph contains {old[:50]!r}"
    return out


def changed(old: str, new: str, parts=CLEAN) -> bytes:
    """The .docx of ``parts`` with the paragraph that contains ``old`` replaced by ``new``."""
    return h.package(swap(parts, old, new))


def sentence(n: int) -> str:
    """The text of the ``n``-th paragraph of running text."""
    return "".join(h.SENTENCES[(n + j) % len(h.SENTENCES)] for j in range(4))


def introduction(**formatting) -> bytes:
    """The work with the three paragraphs of its introduction set in another way."""
    paras = [h.para(h.run(sentence(n), **formatting)) for n in range(3)]
    return h.package(CLEAN[:INTRO_TEXT] + paras + CLEAN[INTRO_TEXT + 3:])


def kinds_of(blocks):
    out = {}
    for block in blocks:
        out.setdefault(block.kind, []).append(block)
    return out


class CleanWork(unittest.TestCase):
    def setUp(self):
        self.doc, self.ctx = h.reviewed(h.course_work_bytes())

    def test_no_findings(self):
        self.assertEqual(h.found(self.ctx), set())

    def test_kind_is_read_from_the_title_sheet(self):
        self.assertEqual((self.doc.kind, self.doc.kind_source, self.doc.title_guap), ("course", "title", True))

    def test_the_parts_are_recognised(self):
        kinds = kinds_of(self.doc.blocks)
        self.assertEqual(len(kinds["title"]), TITLE_LEN)
        self.assertEqual([s.struct for s in kinds["struct"]],
                         ["СОДЕРЖАНИЕ", "ВВЕДЕНИЕ", "ЗАКЛЮЧЕНИЕ", "СПИСОК ИСПОЛЬЗОВАННЫХ ИСТОЧНИКОВ"])
        self.assertEqual(len(kinds["toc"]), 5)
        self.assertEqual([(x.level, x.number, x.title) for x in kinds["heading"]],
                         [(1, "1", "Название раздела"), (2, "1.1", "Название подраздела")])
        self.assertEqual([(c.caption, c.number, c.title, c.sep) for c in kinds["caption"]],
                         [("fig", "1", "Схема объекта", "—"), ("tab", "1", "Данные объекта", "—")])
        self.assertEqual(len(kinds["cell"]), 6)
        self.assertEqual([s.number for s in kinds["source"]], ["1", "2"])

    def test_the_internals_the_checks_rely_on(self):
        info = self.doc.docx
        self.assertTrue(info.toc_field)
        self.assertEqual(info.heading_styles, {"heading 1": 1, "heading 2": 2})
        section = info.sections[0]
        self.assertTrue(section.footer_page_field)
        self.assertTrue(section.title_page_special)
        self.assertFalse(section.first_footer_page_field)
        picture = next(im for b in self.doc.blocks for im in b.images)
        self.assertEqual((picture.px, round(picture.dpi)), ((1200, 720), 305))

    def test_made_with_the_styles_of_the_guap_template(self):
        doc, ctx = h.reviewed(h.course_work_bytes(template=True))
        self.assertEqual(h.found(ctx), set())
        self.assertEqual(doc.docx.role_styles["Структурный элемент (без содержания)"], "struct")
        verdicts = {row["id"]: row["verdict"] for row in word_usage(ctx)}
        self.assertEqual(verdicts["W-01"], "да")
        self.assertEqual(verdicts["W-11"], "да")


class Kinds(unittest.TestCase):
    def test_every_kind_is_known_by_its_title_sheet_and_clean(self):
        for kind in ("course", "lab", "practice", "thesis"):
            with self.subTest(kind=kind):
                doc, ctx = h.reviewed(h.work_bytes(kind))
                self.assertEqual((doc.kind, doc.kind_source), (kind, "title"))
                self.assertEqual(h.found(ctx), set())

    def test_thesis_carries_its_assignment_sheet(self):
        doc, _ctx = h.reviewed(h.work_bytes("thesis"))
        self.assertTrue(doc.assignment)
        self.assertEqual(len(doc.title_blocks), len(h.title_page("thesis")))

    def test_thesis_without_the_assignment_sheet(self):
        parts = h.title_page("thesis") + h.work("thesis")[len(h.title_page("thesis")) + len(h.ASSIGNMENT_LINES):]
        _doc, ctx = h.reviewed(h.package(parts))
        self.assertEqual(h.found(ctx), {"M ST-01"})

    def test_assignment_sheet_of_the_older_blanks(self):
        """«Задание на дипломную работу» is the assignment sheet too, on three pages: it is not a
        second title sheet, the page of its middle sections is still the sheet, and the table for
        the signatures is the blank, not a table without a name."""
        title = h.title_page("thesis")
        parts = title + h.old_assignment_sheet() + h.work("thesis")[len(title) + len(h.ASSIGNMENT_LINES):]
        doc, ctx = h.reviewed(h.package(parts))
        self.assertEqual((doc.title_pages, doc.assignment), (1, True))
        sheet = doc.blocks[len(title):ctx.structs[0].idx]           # everything up to «СОДЕРЖАНИЕ»
        self.assertGreater(len(sheet), 20)
        self.assertTrue(all(b.idx in doc.assignment_blocks and b.kind == "title" for b in sheet))
        self.assertEqual(h.found(ctx), set())

    def test_assignment_sheet_of_the_students_own(self):
        """A sheet without the lines of either blank; one missing line of the blank is named."""
        title = h.title_page("thesis")
        rest = h.work("thesis")[len(title) + len(h.ASSIGNMENT_LINES):]
        sheet = lambda lines: [h.centered(line, new_page=n == 0) for n, line in enumerate(lines)]
        own = sheet(line for line in h.ASSIGNMENT_LINES if not line.startswith(("ЦЕЛЬ", "ЗАДАЧИ", "СОДЕРЖАНИЕ", "СРОК")))
        _doc, ctx = h.reviewed(h.package(title + own + rest))
        self.assertIn("M TTL-02", h.found(ctx))
        self.assertIn("В задании нет строк бланка: СРОК СДАЧИ; ИСХОДНЫЕ ДАННЫЕ; ПЕРЕЧЕНЬ.",
                      [item.message for item in ctx.find.unique()])
        short = sheet(line for line in h.ASSIGNMENT_LINES if not line.startswith("ЗАДАЧИ"))
        _doc, ctx = h.reviewed(h.package(title + short + rest))
        self.assertIn("В задании нет строк бланка: ЗАДАЧИ.", [item.message for item in ctx.find.unique()])

    def test_title_sheets_of_the_other_official_blanks(self):
        """The blank for distance learning has not got «Допустить к защите», «Заведующий кафедрой» and
        «Руководитель»; the Ивангородский филиал has the second line of the header in the genitive,
        under the name of the institute; the blank of the СПО names the deputy dean in place of the
        head of the chair. Each is a correct title sheet."""
        rest = h.work("thesis")[len(h.title_page("thesis")) + len(h.ASSIGNMENT_LINES):]
        admitted = ("ДОПУСТИТЬ К ЗАЩИТЕ", "Заведующий кафедрой")
        without = lambda words: [p for p in h.title_page("thesis") if not any(w in p for w in words)]
        branch = without(())
        branch[1:2] = [h.centered("Ивангородский гуманитарно-технический институт (филиал)"),
                       h.centered("федерального государственного автономного образовательного учреждения "
                                  "высшего образования")]
        spo = h.swapped(h.title_page("thesis"), "Заведующий кафедрой", h.centered("Зам. декана по УМР ФСПО"))
        for name, title in {"distance": without(admitted + ("Руководитель",)), "branch": branch, "spo": spo}.items():
            with self.subTest(blank=name):
                doc, ctx = h.reviewed(h.package(title + h.assignment_sheet() + rest))
                self.assertEqual((doc.kind, doc.title_pages, doc.assignment), ("thesis", 1, True))
                self.assertEqual(h.found(ctx), set())
        # as soon as one of these lines is on the sheet it is the full blank: the rest are demanded
        _doc, ctx = h.reviewed(h.package(without(admitted) + h.assignment_sheet() + rest))
        self.assertIn("M TTL-02", h.found(ctx))
        self.assertIn("На титульном листе нет строк бланка: ДОПУСТИТЬ К ЗАЩИТЕ; ЗАВЕДУЮЩИЙ КАФЕДРОЙ.",
                      [item.message for item in ctx.find.unique()])

    def test_title_sheet_of_a_referat(self):
        """On the blank of a реферат «РЕФЕРАТ» stands on the title sheet itself: it is not a part
        that had to begin a page of its own, and the table of the blank is not a table of the work."""
        parts = h.referat_title() + h.work("course")[TITLE_LEN:]
        doc, ctx = h.reviewed(h.package(parts))
        self.assertEqual((doc.title_pages, doc.kind), (1, None))
        self.assertFalse(any(b.struct == "РЕФЕРАТ" for b in doc.blocks))
        self.assertEqual(h.found(ctx), set())

    def test_referat_left_on_the_title_sheet_of_a_thesis(self):
        """Without the lines of that blank «РЕФЕРАТ» is a part of the work, not a line of the title sheet."""
        parts = h.title_page("thesis") + [h.centered("РЕФЕРАТ", bold=True)] + h.work("thesis")[len(h.title_page("thesis")):]
        doc, ctx = h.reviewed(h.package(parts))
        self.assertEqual((doc.title_pages, [s.struct for s in ctx.structs][0]), (1, "РЕФЕРАТ"))
        self.assertNotIn("РЕФЕРАТ", [b.visible for b in doc.blocks if b.kind == "title"])

    def test_a_short_lab_report_needs_neither_contents_nor_sources(self):
        parts = h.without(h.work("lab"), h.ends("СОДЕРЖАНИЕ"), 'w:leader="dot"', SOURCES,
                          "Иванов, И. И. Моделирование", "Петров, П. П. Проверка")
        # the heading «СОДЕРЖАНИЕ», its entries, the heading of the list and both descriptions
        assert len(parts) == len(h.work("lab")) - 2 - len(h.TOC_ENTRIES) - len(h.SOURCES), \
            "the removed parts were not all found"
        parts = swap(parts, AIM, body("Цель работы состоит в построении модели объекта."))
        doc, ctx = h.reviewed(h.package(parts))
        self.assertEqual((doc.kind, h.found(ctx)), ("lab", set()))

    def test_title_of_another_kind(self):
        doc, ctx = h.reviewed(h.work_bytes("lab"), kind="course")
        self.assertEqual((doc.kind, doc.kind_source, doc.kind_detected), ("course", "argument", "lab"))
        self.assertEqual(h.found(ctx), {"M TTL-02"})

    def test_kind_from_the_text_when_the_title_sheet_is_missing(self):
        # «Цель работы …» opens the introduction of any work: alone it does not make the work a lab report
        _doc, ctx = h.reviewed(h.package(h.work("course")[TITLE_LEN:]))
        self.assertEqual(h.found(ctx), {"M TTL-01"})
        self.assertEqual(ctx.doc.kind, None)
        parts = [body("Цель работы: изучить списки."), body("Ход работы")] + h.work("course")[TITLE_LEN:]
        doc, _ctx = h.reviewed(h.package(parts))
        self.assertEqual((doc.kind, doc.kind_source), ("lab", "text"))


class Defects(unittest.TestCase):
    """One defect at a time in an otherwise correct course work."""

    def check(self, data, expected, **options):
        _doc, ctx = h.reviewed(data, **options)
        self.assertEqual(h.found(ctx), set(expected))

    # ---- text --------------------------------------------------------------------------------------
    def test_other_font(self):
        self.check(h.package(CLEAN, styles_xml=h.styles(defaults=h.DOC_DEFAULTS.replace("Times New Roman", "Arial"))),
                   {"M FT-01"})

    def test_single_spacing(self):
        self.check(h.package(CLEAN, styles_xml=h.styles(defaults=h.DOC_DEFAULTS.replace('w:line="360"', 'w:line="240"'))),
                   {"M FT-05"})

    def test_no_paragraph_indent(self):
        self.check(h.package(CLEAN, styles_xml=h.styles(defaults=h.DOC_DEFAULTS.replace('<w:ind w:firstLine="709"/>', ""))),
                   {"M FT-07", "m HD-07", "m SRC-02"})

    def test_left_aligned_text(self):
        self.check(h.package(CLEAN, styles_xml=h.styles(defaults=h.DOC_DEFAULTS.replace('<w:jc w:val="both"/>', ""))),
                   {"M FT-09"})

    def test_mixed_sizes(self):
        self.check(introduction(size=12), {"m FT-04"})

    def test_bold_in_running_text(self):
        self.check(introduction(bold=True), {"m FT-10"})

    def test_indent_made_with_spaces(self):
        parts = CLEAN[:INTRO_TEXT] + [body("    " + sentence(n)) for n in range(3)] + CLEAN[INTRO_TEXT + 3:]
        self.check(h.package(parts), {"M FT-13"})

    def test_underlined_text(self):
        self.check(changed(AIM, h.para([h.run("Цель работы раскрыта в источнике [1].", underline=True),
                                        h.run(" Методика взята из источника [2].")])), {"m FT-11"})

    def test_page_numbers(self):
        self.check(h.course_work_bytes(page_numbers=False), {"M NUM-01"})
        self.check(h.course_work_bytes(footer_xml=h.footer("right")), {"M NUM-02"})
        self.check(h.course_work_bytes(number_on_title=True), {"M NUM-03"})

    # ---- headings ----------------------------------------------------------------------------------
    def test_dot_after_the_number_of_a_heading(self):
        self.check(changed(H1, h.para(h.run("1. Название раздела"), style=h.HEAD1)), {"M HD-08"})

    def test_heading_with_a_dot_at_the_end(self):
        self.check(changed(H1, h.para(h.run("1 Название раздела."), style=h.HEAD1)),
                   {"M TOC-02", "m HD-05", "m HD-12", "m TOC-05"})

    def test_heading_without_a_number(self):
        self.check(changed(H1, h.para(h.run("Название раздела"), style=h.HEAD1)),
                   {"M TOC-02", "m HD-12", "m TOC-05"})

    def test_nonbreaking_space_only_in_the_strict_mode(self):
        self.check(h.course_work_bytes(), set())
        self.check(h.course_work_bytes(), {"m HD-16"}, strict=True)

    # ---- parts of the work -------------------------------------------------------------------------
    def test_missing_parts(self):
        self.check(h.package(h.without(CLEAN, h.ends("СОДЕРЖАНИЕ"), 'w:leader="dot"')), {"M ST-03"})
        self.check(h.package(h.without(CLEAN, SOURCES, "Иванов, И. И. Моделирование", "Петров, П. П. Проверка")),
                   {"M ST-02", "m TOC-05"})
        self.check(h.package(h.without(CLEAN, CONCLUSION)), {"M ST-01", "m TOC-05"})
        self.check(h.package(h.without(CLEAN, INTRO)), {"M ST-01", "m TOC-05"})
        self.check(h.package(h.without(CLEAN, H1, H2)), {"M ST-05", "m TOC-05"})

    def test_a_part_twice_and_parts_out_of_order(self):
        twice = CLEAN[:h.at(CLEAN, CONCLUSION)] + [h.part("ВВЕДЕНИЕ")] + CLEAN[h.at(CLEAN, CONCLUSION):]
        self.check(h.package(twice), {"M ST-06", "M TOC-02", "m ST-07"})
        intro, end = h.at(CLEAN, INTRO), h.at(CLEAN, CONCLUSION)
        self.check(h.package(CLEAN[:intro] + CLEAN[end:end + 3] + CLEAN[intro:end] + CLEAN[end + 3:]),
                   {"M ST-04", "m FIG-04", "m TAB-04"})

    def test_title_sheet(self):
        self.check(h.package(CLEAN[:TITLE_LEN] + h.title_page(new_page=True) + CLEAN[TITLE_LEN:]), {"M TTL-04"})
        self.check(changed("ПО ДИСЦИПЛИНЕ «Моделирование»", h.centered("ПО ДИСЦИПЛИНЕ «НАЗВАНИЕ ДИСЦИПЛИНЫ»")),
                   {"M TTL-03"})

    # ---- contents ----------------------------------------------------------------------------------
    def test_contents_typed_by_hand(self):
        self.check(h.package(h.with_contents(CLEAN, field=False)), {"m TOC-01"})

    def test_subsections_not_indented_in_the_contents(self):
        self.check(h.package(h.with_contents(CLEAN, [(title, page, 0) for title, page, _level in h.TOC_ENTRIES])),
                   {"m TOC-08"})

    def test_contents_out_of_date(self):
        self.check(h.package(h.with_contents(CLEAN, h.TOC_ENTRIES[:4])), {"M TOC-02"})

    # ---- figures and tables ------------------------------------------------------------------------
    def test_caption_of_a_figure_with_a_dot_and_in_capitals(self):
        self.check(changed(FIG, h.centered("Рисунок 1. Схема объекта")), {"m FIG-02"})
        self.check(changed(FIG, h.centered("РИСУНОК 1 — СХЕМА ОБЪЕКТА")), {"m FIG-02"})
        self.check(changed(FIG, h.centered("Рисунок 1 - Схема объекта")), {"m FIG-02"})

    def test_caption_of_a_figure_not_centred_and_above_the_picture(self):
        self.check(changed(FIG, h.para(h.run("Рисунок 1 — Схема объекта"), indent=0, align="left")), {"m FIG-07"})
        self.check(h.package(h.moved(CLEAN, FIG, -1)), {"m FIG-07"})

    def test_figure_without_a_caption(self):
        self.check(changed(FIG, "<w:p/>"), {"M FIG-01", "m FIG-05"})

    def test_low_resolution_picture(self):
        _doc, ctx = h.reviewed(h.course_work_bytes(image=h.png(200, 120)))
        self.assertIn("m FIG-08", h.found(ctx))
        self.assertTrue(any("dpi" in item.message for item in ctx.find.items))

    def test_two_blurry_pictures_of_one_page(self):
        """Each picture is named by its size: two of them on one page are two remarks, not one."""
        parts = swap(CLEAN, h.picture(), h.picture(width_cm=10, height_cm=6) + h.picture(width_cm=5, height_cm=3))
        _doc, ctx = h.reviewed(h.package(parts, image=h.png(200, 120)))
        items = [item for item in ctx.find.unique() if item.rule == "FIG-08"]
        self.assertEqual([item.quote for item in items], ["изображение 10 × 6 см", "изображение 5 × 3 см"])

    def test_name_of_a_table(self):
        self.check(changed(TAB, h.para(h.run("Таблица 1. Данные объекта"), indent=0, align="left", keep_next=True)),
                   {"m TAB-02"})
        self.check(changed(TAB, h.centered("Таблица 1 — Данные объекта")), {"m TAB-02"})
        self.check(changed(TAB, h.para(h.run("Таблица 1 — Данные объекта"), align="left", keep_next=True)),
                   {"m TAB-02"})

    def test_table_without_a_name_and_name_without_a_table(self):
        self.check(changed(TAB, "<w:p/>"), {"M TAB-01", "m TAB-05"})
        self.check(h.package(h.moved(CLEAN, TAB, 1)), {"M TAB-01", "m TAB-02"})
        self.check(h.package(CLEAN + [h.table([["Параметр", "Значение"], ["Скорость", "10"]])]), {"M TAB-01"})

    def test_box_around_a_listing_is_not_a_table(self):
        listing = h.table([[line] for line in CODE], header=False, font="Consolas")
        self.check(h.package(CLEAN + [listing]), set())
        words = h.table([[word] for word in ("Первый", "Второй", "Третий", "Четвёртый", "Пятый")], header=False)
        self.check(h.package(CLEAN + [words]), {"M TAB-01"})

    def test_no_reference_to_a_figure_or_a_table(self):
        text = "Схема объекта показана на рисунке 1. Данные сведены в таблицу 1."
        self.check(changed(text, body("Схема объекта показана ниже. Данные сведены в таблицу 1.")), {"m FIG-04"})
        self.check(changed(text, body("Схема объекта показана на рисунке 1. Данные сведены ниже.")), {"m TAB-04"})
        self.check(changed(text, body("Схема объекта показана на рис. 1. Данные сведены в таблицу 1.")), {"m FIG-06"})

    # ---- sources -----------------------------------------------------------------------------------
    def test_sources_numbered_with_a_bracket(self):
        source = body("1) Иванов, И. И. Моделирование состояний : учебное пособие / И. И. Иванов. – "
                      "Санкт-Петербург : Издательство, 2020. – 100 с.")
        self.check(changed("Иванов, И. И. Моделирование", source), {"m SRC-01"})

    # ---- appendix ----------------------------------------------------------------------------------
    def test_appendix(self):
        appendix = [h.centered("ПРИЛОЖЕНИЕ А", bold=True, new_page=True), h.centered("Название приложения", bold=True)] \
            + h.prose(1)
        entries = h.TOC_ENTRIES + (("ПРИЛОЖЕНИЕ А. Название приложения", 8, 0),)
        parts = swap(h.with_contents(CLEAN, entries), AIM, body("Данные приведены в приложении А. " + BODY))
        self.check(h.package(parts + appendix), set())
        self.check(h.package(CLEAN + appendix), {"M TOC-02", "m APP-05"})

    # ---- lists and typography ----------------------------------------------------------------------
    def test_list_typed_with_bullet_characters(self):
        items = [body("• первый элемент перечисления;"), body("• второй элемент перечисления;"),
                 body("• третий элемент перечисления.")]
        self.check(h.package(CLEAN[:INTRO_TEXT + 3] + items + CLEAN[INTRO_TEXT + 3:]), {"m LST-01"})

    def test_typography(self):
        self.check(changed(AIM, body("Цель  работы раскрыта в источнике [1]. Методика взята из источника [2].")), {"m TYP-01"})
        self.check(changed(AIM, body("Цель работы раскрыта в источнике [1] , а методика взята из источника [2].")),
                   {"m TYP-02"})
        self.check(changed(AIM, body("Цель рaботы раскрыта в источнике [1]. Методика взята из источника [2].")), {"m TYP-03"})
        self.check(changed(AIM, body("Модель - это описание объекта. " + BODY)), {"m TYP-04"})
        self.check(changed(AIM, body("В формуле используется знак = для присваивания. " + BODY)), {"m TYP-06"})
        self.check(changed(AIM, body("Порог задан как x = -5 единиц. " + BODY)), {"m TYP-07"})

    def test_typography_can_be_switched_off(self):
        data = changed(AIM, body("Цель  работы раскрыта - в источнике [1]. Методика взята из источника [2]."))
        self.check(data, {"m TYP-01", "m TYP-04"})
        self.check(data, set(), typography=False)


if __name__ == "__main__":
    unittest.main()
