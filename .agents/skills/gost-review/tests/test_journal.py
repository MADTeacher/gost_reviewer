"""The journal of the one who checked: how it begins, how it is read, and what it demands of itself.

The work directories here are made by hand (``tests/workkit.py``): ``work.json`` with the profiles
of six pages — no file of a work, no rendering."""
import json
import tempfile
import unittest
from pathlib import Path

import tests  # noqa: F401  (puts scripts/ on sys.path)
from tests import workkit as kit
from gostreview import journal
from gostreview.extract import WorkError
from gostreview.journal import (DOUBT, FINDING, NA, OK, UNVERIFIED, WHOLE, WORK, because, load, parse,
                                rules_in, said_pages, sections, short, skeleton, write_skeleton)
from gostreview.rules_meta import RULES, WORK as WORK_RULES, looked_here, without

PAGES = "pages-01-06.md"
PROFILES = {one["page"]: one for one in kit.small_work()}
EYE = [rule for rule, info in RULES.items() if info["layers"] == "eye"]
DOCX_WORK = [rule for rule in WORK_RULES if RULES[rule]["layers"] == "docx"]     # of the file only


def can_be_looked_at(rule: str) -> bool:
    """In the kit work: a PDF, its pages rendered, with pictures."""
    return without(rule, False, True) is None


class Words(unittest.TestCase):
    def test_ranges_of_one_group(self):
        self.assertEqual(short(["PG-01", "PG-02", "PG-04", "PG-05", "PG-06", "PG-07", "PG-08", "FT-01", "FT-02"]),
                         "PG-01, PG-02, PG-04–PG-08, FT-01, FT-02")
        self.assertEqual(short(["FT-03", "FT-01", "FT-03"]), "FT-01, FT-03")          # two are named, not a range

    def test_sections_of_a_page(self):
        self.assertEqual(sections(PROFILES[4]), ["Каждый лист", "Текст листа", "Заголовки и части работы"])
        self.assertEqual(sections(PROFILES[1]), ["Титульный лист (с. 1)"])
        self.assertEqual(sections(PROFILES[2]), ["Другие листы до первой части работы", "Каждый лист"])
        traced = kit.profile(7, traces={"двойной пробел": 2, "заглушка шаблона: год": 1})
        self.assertEqual(sections(traced), ["Каждый лист", "Текст листа",
                                            "Признаки набора — найдены поиском, решить на листе"])

    def test_pages_named_in_a_place(self):
        self.assertEqual(said_pages("стр. 3"), [3])
        self.assertEqual(said_pages("с. 9–12"), [9, 10, 11, 12])
        self.assertEqual(said_pages("листы 9, 12–14"), [9, 12, 13, 14])
        self.assertEqual(said_pages("страница 7 и с. 9"), [7, 9])
        self.assertIsNone(said_pages("вся работа"))
        self.assertIsNone(said_pages("рис. 5"))                  # a picture is not a page
        self.assertIsNone(said_pages("поле слева 2 см"))

    def test_reason_after_the_dash(self):
        self.assertEqual(because("FT-05 — потому что строки слиплись"), ("FT-05", "потому что строки слиплись"))
        self.assertEqual(because("FT-05, FT-06 - то же"), ("FT-05, FT-06", "то же"))
        self.assertEqual(because("FT-05"), ("FT-05", ""))
        # a range written with spaces is not the dash before the reason
        self.assertEqual(because("PG-04 – PG-08 — лист в рамке"), ("PG-04 – PG-08", "лист в рамке"))
        self.assertEqual(because("PG-04 – 08, PG-10 - лист в рамке"), ("PG-04 – 08, PG-10", "лист в рамке"))
        self.assertEqual(because("PG-04..08: всё верно"), ("PG-04..08: всё верно", ""))     # nothing to cut
        self.assertEqual(because("не смотрел — 2 страницы не открылись"), ("не смотрел", "2 страницы не открылись"))
        self.assertEqual(because("FT-06 — все 26 шагов 1,50"), ("FT-06", "все 26 шагов 1,50"))
        self.assertEqual(because("PG-01, PG-02: чем подтверждено"), ("PG-01, PG-02: чем подтверждено", ""))
        self.assertEqual(because("PG-01, PG-02: чем подтверждено", colon=True), ("PG-01, PG-02", "чем подтверждено"))

    def test_under_question_in_any_spelling(self):
        text = "## с. 3\nПод вопросом: FT-01 — курсив\n- не уверен: FT-02 — мельче\n* Сомнение: FT-03\n"
        text += "Под вопрос: FT-04 — как его пишет локальная модель, потеряв окончание\n"
        got, wrong = parse(text, "a.md")
        self.assertEqual(wrong, [])
        self.assertEqual([(block, key, value) for _at, block, key, value in got],
                         [(3, "block", ""), (3, "doubt", "FT-01 — курсив"), (3, "doubt", "FT-02 — мельче"),
                          (3, "doubt", "FT-03"),
                          (3, "doubt", "FT-04 — как его пишет локальная модель, потеряв окончание")])


class Parse(unittest.TestCase):
    def test_blocks_and_keys_in_any_spelling(self):
        text = ("# Журнал: с. 1–6\n\n## с. 1\nкартинка: смотрел\nВ ПОРЯДКЕ: PG-01\n"
                "- Замечания: FT-05 | стр. 3 | шаг 1,15 | «1,15»\n* неприменимо: PG-08 — лист полон\n"
                "## Страница 2\nНе Проверено: HD-14 — не разобрать\n## вся работа\nвид работы: ВКР\n"
                "## работа\nзаметка: смотрю дальше\n")
        got, wrong = parse(text, "a.md")
        self.assertEqual(wrong, [])
        self.assertEqual([(block, key, value) for _at, block, key, value in got], [
            (1, "block", ""), (1, "picture", "смотрел"), (1, "ok", "PG-01"),
            (1, "finding", "FT-05 | стр. 3 | шаг 1,15 | «1,15»"), (1, "na", "PG-08 — лист полон"),
            (2, "block", ""), (2, "unverified", "HD-14 — не разобрать"),
            (WHOLE, "block", ""), (WHOLE, "kind", "ВКР"), (WHOLE, "block", ""), (WHOLE, "note", "смотрю дальше")])
        self.assertEqual(got[0][0], "journal/a.md:3")
        self.assertEqual(got[-1][0], "journal/a.md:13")

    def test_what_is_ignored_and_what_is_not_understood(self):
        text = "# Журнал\n> черновик\nПаспорт: passport/page-01.md.\nЧто на листе: текст — 3 строк.\nПравила: PG-01\n"
        text += "Смотреть: Каждый лист.\nФормат: под заголовком листа\nзамечание: FT-05 | стр. 3 | шаг 1,15\n"
        text += "## с. 3\nFT-05: шаг 1,15\n"
        got, wrong = parse(text, "a.md")
        self.assertEqual([(block, key) for _at, block, key, _value in got], [(3, "block")])
        self.assertEqual(wrong[0], "journal/a.md:8: строка вне блока — сначала «## с. N» или «## вся работа»")
        self.assertTrue(wrong[1].startswith("journal/a.md:10: строка не понята — нет ключа"))
        self.assertIn("«FT-05: шаг 1,15»", wrong[1])
        self.assertEqual(len(wrong), 2)

    def test_rule_numbers_in_any_spelling(self):
        wrong = []
        self.assertEqual(rules_in("PG-02", "at", wrong), ["PG-02"])
        self.assertEqual(rules_in("pg 2; FT-01..FT-03, HD-04–HD-06", "at", wrong),
                         ["PG-02", "FT-01", "FT-02", "FT-03", "HD-04", "HD-05", "HD-06"])
        self.assertEqual(rules_in("РG-01", "at", wrong), ["PG-01"])            # a Cyrillic «Р» for the Latin one
        self.assertEqual(rules_in("toc-07", "at", wrong), ["TOC-07"])
        self.assertEqual(rules_in("TTL-1,2", "at", wrong), ["TTL-01", "TTL-02"])   # the group named once
        self.assertEqual(rules_in("PG-04..08, FT-1..2", "at", wrong),
                         ["PG-04", "PG-05", "PG-06", "PG-07", "PG-08", "FT-01", "FT-02"])
        self.assertEqual(wrong, [])
        self.assertEqual(rules_in("XX-01", "at", wrong), [])
        self.assertEqual(rules_in("PG-99", "at", wrong), [])
        self.assertEqual(rules_in("PG-01–FT-03", "at", wrong), [])
        self.assertEqual(rules_in("стр. 3", "at", wrong), [])
        self.assertEqual([one[len("at: "):] for one in wrong], [
            "правила XX-01 нет в базе (группа XX: нет)",
            "правила PG-99 нет в базе (группа PG: PG-01–PG-08)",
            "«PG-01–FT-03» — диапазон внутри одной группы: PG-04–PG-08",
            "«стр. 3» — не номер правила (так: PG-02 или PG-04–PG-08)"])     # as it was written

    def test_rules_named_first_and_several_decisions_in_a_line(self):
        """A model weaker at following the format names the rules first («PG-01, PG-02 — в порядке —
        формат A4»), writes several decisions into one line and two findings into one — the lines are
        read all the same. A line without a status word is not understood, as before."""
        text = ("## с. 5\nPG-01, PG-02 — в порядке — формат A4; поля в норме\n"
                "FT-01–FT-04 — в порядке\nHD-16 — под вопросом — после номера пробел\n"
                "TAB-09 — не проверено — шапки на другом листе\n"
                "в порядке: TTL-01 — бланк ГУАП; TTL-02 — строки на месте; TTL-03 — поля заполнены\n"
                "замечание: TYP-01 | ¶48 | двойной пробел | «а  б»; замечание: CLN-04 | ¶25 | заглушка | «фамилия»\n"
                "под вопросом: FT-03 | паспорт: Times New Roman 9,0 — подсказки бланка\n"
                "TAB-06 | стр. 92 | строки «Продолжение таблицы» нет | «Таблица 1»\n"
                "PG-01: формат A4\n")
        got, wrong = parse(text, "a.md")
        self.assertEqual(wrong, ["journal/a.md:10: строка не понята — нет ключа (картинка, в порядке, замечание, "
                                 "под вопросом, неприменимо, не проверено, заметка, вид работы): «PG-01: формат A4»"])
        self.assertEqual([(key, value) for _at, _block, key, value in got], [
            ("block", ""),
            ("ok", "PG-01, PG-02 — формат A4; поля в норме"),
            ("ok", "FT-01–FT-04"),
            ("doubt", "HD-16 — после номера пробел"),
            ("unverified", "TAB-09 — шапки на другом листе"),
            ("ok", "TTL-01 — бланк ГУАП"), ("ok", "TTL-02 — строки на месте"), ("ok", "TTL-03 — поля заполнены"),
            ("finding", "TYP-01 | ¶48 | двойной пробел | «а  б»"), ("finding", "CLN-04 | ¶25 | заглушка | «фамилия»"),
            ("doubt", "FT-03 | паспорт: Times New Roman 9,0 — подсказки бланка"),
            ("finding", "TAB-06 | стр. 92 | строки «Продолжение таблицы» нет | «Таблица 1»")])
        self.assertEqual(because("FT-03 | паспорт: Times New Roman 9,0 — подсказки бланка"),
                         ("FT-03", "паспорт: Times New Roman 9,0 — подсказки бланка"))
        self.assertEqual(because("FT-04 — нет абзацев (запись «а | б» — таблица)"),
                         ("FT-04", "нет абзацев (запись «а | б» — таблица)"))       # a bar after the dash


class Temp(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.folder = Path(self.tmp.name)
        self.work = kit.make_work(self.folder)

    def read(self, **changes) -> journal.Journal:
        """The journal with some lines changed (see ``workkit.answered``), as ``load`` reads it."""
        kit.write_journal(self.work, kit.answered(self.work, **changes))
        return load(self.work)

    def said(self, got, *pieces):
        """Every ``pieces`` is said by some problem of the journal."""
        for piece in pieces:
            with self.subTest(problem=piece):
                self.assertTrue(any(piece in problem for problem in got.problems),
                                "\n".join(got.problems))


class Skeleton(Temp):
    def block(self, page: int, text: str | None = None) -> list[str]:
        text = text or skeleton(self.work)[PAGES]
        head = f"## с. {page}\n"
        return text.split(head, 1)[1].split("\n## ", 1)[0].strip("\n").split("\n")

    def test_a_file_per_batch_and_one_for_the_work(self):
        self.assertEqual(list(skeleton(self.work)), [PAGES, WORK])
        self.assertEqual(list(skeleton(self.work, batch=4)), ["pages-01-04.md", "pages-05-06.md", WORK])
        self.assertEqual(list(skeleton(self.work, batch=1)),
                         [f"pages-{n:02d}-{n:02d}.md" for n in range(1, 7)] + [WORK])
        self.assertEqual(list(skeleton(self.work, batch=10)), [PAGES, WORK])       # more than the work has

    def test_a_block_tells_of_its_page(self):
        self.assertEqual(self.block(5), [
            "Паспорт: passport/page-05.md. Картинка: pages/page-05.png.",
            "Что на листе: текст — 20 строк; рисунок (стр. 1); подпись рисунка — 1; таблица — 1; "
            "строк в таблицах — 3; подпись таблицы — 1; номер страницы.",
            "Правила: PG-01, PG-02, PG-04, PG-06–PG-08, FT-01–FT-12, FT-14, NUM-02, NUM-06, FIG-01, FIG-02, "
            "FIG-07–FIG-09, FIG-12–FIG-18, TAB-01, TAB-02, TAB-06, TAB-07, TAB-09–TAB-13, CLN-08, CLN-09 "
            "— из них на картинке: FIG-13–FIG-17, TAB-11–TAB-13",
            "Смотреть: Каждый лист; Текст листа; Рисунки; Таблицы.", "картинка:"])
        text = skeleton(self.work)[PAGES]
        self.assertTrue(text.startswith("# Журнал: с. 1–6\n\nФормат: "))
        self.assertIn("«замечание: ID | где (стр. N, ¶N) | что не так | «цитата»»", text)
        self.assertEqual([line for line in text.splitlines() if line.startswith("## ")],
                         [f"## с. {page}" for page in range(1, 7)])

    def test_the_title_sheet_the_assignment_sheet_and_an_empty_page(self):
        self.assertEqual(self.block(1)[1:], [
            "Что на листе: лист начала работы (титул, задание, реферат).",
            "Правила: TTL-01–TTL-03, TTL-05, TTL-06, PG-01, NUM-03 — из них на картинке: TTL-06",
            "Смотреть: Титульный лист (с. 1).", "картинка:"])
        self.assertEqual(self.block(2)[1:], [
            "Что на листе: лист начала работы (титул, задание, реферат); номер страницы.",
            "Правила: PG-01, PG-07, FT-01, FT-03, FT-05, NUM-02, NUM-06, CLN-08, CLN-09",
            "Смотреть: Другие листы до первой части работы; Каждый лист.", "картинка:"])
        self.assertEqual(self.block(6)[1:], [
            "Что на листе: пустой лист.",
            "Правила: PG-01, PG-04, PG-05, CLN-08, CLN-09",
            "Смотреть: Каждый лист.", "картинка:"])

    def test_the_work_file(self):
        lines = skeleton(self.work)[WORK].splitlines()
        self.assertEqual(lines[:2], ["# Журнал: вся работа", ""])
        self.assertEqual(lines[4:], [
            f"## {WHOLE}", "вид работы:",
            "Правила: TTL-04, ST-01–ST-07, ST-10, PG-03, HD-12, HD-17, TOC-02–TOC-06, NUM-04, NUM-05, "
            "FIG-03–FIG-06, FIG-10, FIG-19, TAB-03–TAB-05, TAB-08, TAB-14, APP-05, APP-06, SRC-03–SRC-05"])
        self.assertIn("«вид работы: ВКР / курсовая / практическая / лабораторная / неизвестен»", lines[2])
        self.assertIn("Правила листов сюда не пишут", lines[2])

    def test_what_cannot_be_looked_at_is_not_asked_for(self):
        text = skeleton(self.work)[PAGES]
        for not_asked in ("FT-13", "HD-16", "HD-18"):            # the insides of a Word file
            self.assertNotIn(not_asked, text)
        self.assertIn("HD-19", self.block(4, text)[2])           # a heading at the foot of a page is seen
        for not_asked in ("TOC-01", "NUM-07", "CLN-01", "HD-15"):
            self.assertNotIn(not_asked, skeleton(self.work)[WORK])
        still = kit.make_work(self.folder / "flat", rendered=False)
        rules = self.block(4, skeleton(still)[PAGES])[2]
        for not_seen in ("PG-08", "HD-13", "HD-19"):             # the pages were not rendered
            self.assertNotIn(not_seen, rules)
        self.assertIn("PG-06, PG-07", rules)

    def test_without_pictures_nothing_is_asked_of_the_picture(self):
        work = kit.make_work(self.folder / "no-png", images=0)
        text = skeleton(work)[PAGES]
        self.assertIn("Паспорт: passport/page-05.md. Картинки листа нет.", text)
        self.assertNotIn("\nкартинка:", text)
        self.assertNotIn("«картинка:", text)
        self.assertNotIn("на картинке", text)
        for of_the_picture in EYE:
            self.assertNotIn(of_the_picture, text)
        self.assertIn("Картинка: pages/page-05.png.", skeleton(self.work)[PAGES])

    def test_written_once_and_kept(self):
        done = write_skeleton(self.work)
        self.assertEqual([(path.name, anew) for path, anew in done], [(PAGES, True), (WORK, True)])
        self.assertEqual(done[0][0].read_text(encoding="utf-8"), skeleton(self.work)[PAGES])
        done[0][0].write_text("## с. 1\nкартинка: смотрел\n", encoding="utf-8")
        self.assertTrue(all(not anew for _path, anew in write_skeleton(self.work)))
        self.assertEqual(done[0][0].read_text(encoding="utf-8"), "## с. 1\nкартинка: смотрел\n")
        self.assertTrue(all(anew for _path, anew in write_skeleton(self.work, batch=2, force=True)))
        self.assertEqual(sorted(path.name for path in done[0][0].parent.iterdir()),
                         ["pages-01-02.md", "pages-03-04.md", "pages-05-06.md", WORK])

    def test_the_files_of_another_batch_are_gone(self):
        write_skeleton(self.work, batch=2)
        write_skeleton(self.work)                                # another batch, no force
        self.assertEqual(sorted(path.name for path in (self.work / "journal").iterdir()), [PAGES, WORK])

    def test_no_work_here(self):
        with self.assertRaisesRegex(WorkError, "не каталог работы"):
            write_skeleton(self.folder / "empty")
        data = json.loads((self.work / "work.json").read_text(encoding="utf-8"))
        data.pop("profile")
        (self.work / "work.json").write_text(json.dumps(data), encoding="utf-8")
        with self.assertRaisesRegex(WorkError, "нет листов — извлеките работу заново"):
            skeleton(self.work)


class Complete(Temp):
    def test_a_journal_that_answers_every_line_has_nothing_wrong(self):
        kit.write_journal(self.work, kit.filled(self.work))
        got = load(self.work)
        self.assertEqual(got.problems, [])
        self.assertEqual((got.pages, got.rendered), ([1, 2, 3, 4, 5, 6], True))
        self.assertEqual((got.kind, got.kind_source), ("course", "записан в журнале"))
        self.assertEqual(got.looked, {page: True for page in range(1, 7)})
        self.assertEqual((got.findings, got.notes, got.why_not), ([], [], {}))
        for page, profile in PROFILES.items():
            for rule in looked_here(profile):
                if can_be_looked_at(rule):
                    self.assertEqual(got.status(page, rule), OK, (page, rule))
        for rule in WORK_RULES:
            if can_be_looked_at(rule):
                self.assertEqual(got.status(None, rule), OK, rule)
        self.assertEqual(got.with_status(FINDING), {})
        self.assertEqual(got.with_status(UNVERIFIED), {
            **{rule: [None] for rule in DOCX_WORK},                   # the insides of a Word file
            "FT-13": [3, 4, 5], "HD-16": [4], "HD-18": [4], "FIG-11": [5]})

    def test_a_word_file_is_asked_for_what_only_the_file_can_tell(self):
        work = kit.make_work(self.folder / "docx", file="work.docx", kind="thesis")
        kit.write_journal(work, kit.filled(work))
        got = load(work)
        self.assertEqual(got.problems, [])
        for rule in ("FT-13", "HD-16", "HD-18", "TOC-01", "CLN-01", "NUM-07"):
            self.assertEqual(got.status(None if rule in WORK_RULES else 4, rule), OK, rule)
        self.assertEqual(got.with_status(UNVERIFIED), {})

    def test_what_a_pdf_cannot_tell_is_not_demanded(self):
        kit.write_journal(self.work, kit.filled(self.work))
        got = load(self.work)
        self.assertEqual(got.problems, [])
        for page, rule in ((4, "FT-13"), (4, "HD-16"), (None, "TOC-01")):
            self.assertIn("нужно прочитать файл .docx", got.reasons[(page, rule)], rule)
        self.assertEqual(got.with_status(UNVERIFIED)["FT-13"], [3, 4, 5])
        self.assertNotIn("TOC-02", got.with_status(UNVERIFIED))

    def test_the_kind_from_the_launch_when_the_journal_is_silent(self):
        work = kit.make_work(self.folder / "kinded", file="work.docx", kind="lab")
        texts = kit.filled(work)
        texts[WORK] = texts[WORK].replace("вид работы: курсовая\n", "")
        kit.write_journal(work, texts)
        got = load(work)
        self.assertEqual((got.problems, got.kind, got.kind_source), ([], "lab", "задан при запуске (--kind)"))

    def test_a_page_whose_picture_was_not_looked_at(self):
        line = kit.in_order(self.work, 5)
        kept = [rule for rule in kit.its_rules(line) if rule not in EYE]
        got = self.read(**{PAGES: [(line + "\nкартинка: смотрел\n",
                                    "в порядке: " + short(kept) + "\nкартинка: не смотрел — картинка не открылась\n")]})
        self.assertEqual(got.problems, [])
        self.assertEqual((got.looked[5], got.why_not[5]), (False, "картинка не открылась"))
        self.assertEqual(got.status(5, "FIG-13"), UNVERIFIED)
        self.assertEqual(got.reasons[(5, "FIG-13")], "картинка листа не смотрелась — картинка не открылась")
        self.assertEqual(got.status(5, "PG-02"), OK)             # what the passport tells was looked at
        self.assertEqual([page for page in got.pages if got.looked[page]], [1, 2, 3, 4, 6])

    def test_what_confirms_a_rule_in_order(self):
        """«в порядке: PG-01, PG-02 — лист 21 × 29,7 см»: the numbers of the passport after the dash are
        what confirms the decision, not numbers of rules — they are kept with the marks."""
        line = kit.in_order(self.work, 5)
        rules = kit.its_rules(line)
        measured = [rule for rule in rules if rule not in EYE]
        proof = "лист 21,0 × 29,7 см, книжный; поля 3,0 / 1,5 / 2,0; номер внизу по центру (слева 8,04, справа 8,03)"
        seen = [rule for rule in rules if rule in EYE]
        got = self.read(**{PAGES: [(line, "в порядке: " + short(measured) + " — " + proof + "\n"
                                            + "в порядке: " + short(seen) + ": рамки не срезаны, ничего не наезжает\n")]})
        self.assertEqual(got.problems, [])
        for rule in rules:
            self.assertEqual(got.status(5, rule), OK, rule)
            self.assertEqual(got.reasons[(5, rule)], proof if rule in measured else "рамки не срезаны, ничего не наезжает",
                             rule)

    def test_a_range_with_spaces_is_not_the_dash_before_the_reason(self):
        line = kit.in_order(self.work, 5)
        kept = [rule for rule in kit.its_rules(line) if rule not in ("PG-06", "PG-07", "PG-08")]
        got = self.read(**{PAGES: [(line, "в порядке: " + short(kept) + "\nнеприменимо: PG-06 – PG-08 — лист полон\n")]})
        self.assertEqual(got.problems, [])
        self.assertEqual([got.status(5, rule) for rule in ("PG-06", "PG-07", "PG-08")], [NA, NA, NA])
        self.assertEqual(got.reasons[(5, "PG-08")], "лист полон")

    def test_no_pictures_built(self):
        work = kit.make_work(self.folder / "no-png", images=0)
        kit.write_journal(work, kit.filled(work))
        got = load(work)
        self.assertEqual(got.problems, [])
        self.assertEqual(got.looked, {})                          # nothing to say of a picture that is not
        self.assertEqual(got.reasons[(5, "FIG-13")], "картинки листов не построены")
        # CLN-08 lives on the text search, not on the picture: the filled journal speaks of it
        # even without pictures; TTL-06 and FIG-13 need the eye and stay unverified
        self.assertEqual({rule: got.with_status(UNVERIFIED).get(rule) for rule in ("TTL-06", "CLN-08", "FIG-13", "EQ-03")},
                         {"TTL-06": [1], "CLN-08": None, "FIG-13": [5], "EQ-03": None})
        texts = kit.filled(work)
        texts[PAGES] = texts[PAGES].replace("## с. 5\n", "## с. 5\nкартинка: смотрел\n")
        kit.write_journal(work, texts)
        got = load(work)
        self.assertEqual(len(got.problems), 1)
        self.assertIn("картинки листов не построены — смотреть было нечего; уберите строку", got.problems[0])


class Wrong(Temp):
    def test_no_journal_at_all(self):
        with self.assertRaisesRegex(WorkError, "нет журнала"):
            load(self.work)
        (self.work / "journal").mkdir()
        with self.assertRaisesRegex(WorkError, "Его начинает команда journal"):
            load(self.work)

    def test_the_skeleton_left_unanswered(self):
        write_skeleton(self.work)
        got = load(self.work)
        self.said(got, "journal/pages-01-06.md:5: нет строки «картинка: смотрел» или «картинка: не смотрел — причина»",
                  "journal/pages-01-06.md:5: на с. 1 не отмечено: TTL-01–TTL-03, TTL-05, PG-01, NUM-03",
                  "journal/work.md:5: для всей работы не отмечено:", "journal/work.md:5: не написан вид работы")
        self.assertEqual(len([p for p in got.problems if "нет строки «картинка" in p]), 6)
        self.assertEqual(len([p for p in got.problems if "на с." in p and "не отмечено" in p]), 6)
        self.assertFalse(any("строка не понята" in p for p in got.problems))     # the skeleton's own lines

    def test_a_page_without_a_block(self):
        got = self.read(**{PAGES: [("## с. 4\n", "## с. 44\n")]})
        self.said(got, "journal/pages-01-06.md:29: в работе 6 листов — листа 44 в ней нет",
                  "нет блока «## с. 4» — лист не описан")

    def test_a_page_described_twice(self):
        got = self.read(**{PAGES: [("## с. 3\n", "## с. 3\n## с. 3\n")]})
        self.said(got, "с. 3 описано дважды: journal/pages-01-06.md:21, journal/pages-01-06.md:22")

    def test_a_picture_line_that_says_nothing(self):
        got = self.read(**{PAGES: [("## с. 5\n", "## с. 5\nкартинка: может быть\n")]})
        self.said(got, "journal/pages-01-06.md:38: «картинка:» — напишите «смотрел» или «не смотрел — причина» "
                       "(а не «может быть»)")
        self.assertFalse(any("нет строки" in p for p in got.problems))       # the next line does say it

    def test_a_finding_without_its_parts(self):
        got = self.read(**{PAGES: [("## с. 3\n", "## с. 3\nзамечание: FT-05\n")]})
        self.said(got, "journal/pages-01-06.md:22: замечание пишут так: ID | где | что не так (| «цитата») — "
                       "а здесь 1 часть")

    def test_a_rule_that_is_not_in_the_base(self):
        got = self.read(**{PAGES: [("## с. 3\n", "## с. 3\nне проверено: QQ-01 — не знаю такого\n")]})
        self.said(got, "journal/pages-01-06.md:22: правила QQ-01 нет в базе (группа QQ: нет)")

    def test_why_is_needed(self):
        got = self.read(**{PAGES: [("## с. 3\n", "## с. 3\nнеприменимо: PG-08\n"),
                                   ("## с. 5\n", "## с. 5\nне проверено: HD-14\n"),
                                   ("## с. 6\n", "## с. 6\nпод вопросом: CLN-08\n")]})
        self.said(got, "journal/pages-01-06.md:22: нужна причина — «неприменимо: ID — потому что…»",
                  "journal/pages-01-06.md:39: нужна причина — «не проверено: ID — потому что…»",
                  "journal/pages-01-06.md:48: нужна причина — «под вопросом: ID — потому что…»")   # after two lines more

    def test_a_rule_of_the_pages_is_not_judged_for_the_whole_work(self):
        got = self.read(**{WORK: [("в порядке: TTL-04", "в порядке: PG-01, TTL-04")]})
        self.said(got, "journal/work.md:8: PG-01 смотрят на каждом листе — перенесите в блоки листов «## с. N»")
        got = self.read(**{WORK: [("в порядке: TTL-04", "под вопросом: PG-01 — неизвестно\nв порядке: TTL-04")]})
        self.said(got, "journal/work.md:8: PG-01 смотрят на каждом листе — перенесите в блоки листов «## с. N»")
        got = self.read(**{PAGES: [("## с. 3\n", "## с. 3\nв порядке: TOC-03\n")]})
        self.said(got, "journal/pages-01-06.md:22: TOC-03 смотрят по всей работе — перенесите в блок «## вся работа»")
        got = self.read(**{PAGES: [("## с. 3\n", "## с. 3\nпод вопросом: TOC-03 — не понять\n")]})
        self.said(got, "journal/pages-01-06.md:22: TOC-03 смотрят по всей работе — перенесите в блок «## вся работа»")

    def test_in_order_for_what_cannot_be_looked_at(self):
        line = kit.in_order(self.work, 5)
        got = self.read(**{PAGES: [(line + "\nкартинка: смотрел\n", line + "\nкартинка: не смотрел — не открылась\n")]})
        said = "а проверить его здесь нельзя: картинка листа не смотрелась — не открылась"
        self.assertEqual(len([p for p in got.problems if said in p]), len([r for r in kit.its_rules(line) if r in EYE]))
        self.assertIn("journal/pages-01-06.md:42: FIG-13 отмечено «в порядке», " + said, got.problems)
        self.assertEqual(len(got.problems), len([r for r in kit.its_rules(line) if r in EYE]))
        # a doubt of what only the picture tells is worth no more than «в порядке» without the picture
        got = self.read(**{PAGES: [(line + "\nкартинка: смотрел\n",
                                    "под вопросом: " + line[len("в порядке: "):] + " — не разобрать\n"
                                    "картинка: не смотрел — не открылась\n")]})
        for rule in (r for r in kit.its_rules(line) if r in EYE):
            self.assertTrue(any(f"{rule} отмечено «под вопросом», " + said in p for p in got.problems), rule)
        self.assertEqual(got.status(5, "PG-02"), DOUBT)             # what the passport tells was looked at
        self.assertFalse(any("не отмечено" in p for p in got.problems))

    def test_a_rule_left_without_a_word(self):
        line = kit.in_order(self.work, 4)
        self.assertIn("HD-11, HD-13, HD-14", line)
        got = self.read(**{PAGES: [(line + "\n", line.replace("HD-13, ", "") + "\n")]})
        self.assertEqual([p for p in got.problems if "не отмечено" in p],
                         ["journal/pages-01-06.md:29: на с. 4 не отмечено: HD-13"])     # said of the block
        work = short([rule for rule in WORK_RULES if can_be_looked_at(rule)])
        got = self.read(**{WORK: [("в порядке: " + work + "\n", "в порядке: " + work.replace("TTL-04, ", "") + "\n")]})
        self.assertEqual([p for p in got.problems if "не отмечено" in p],
                         ["journal/work.md:5: для всей работы не отмечено: TTL-04"])

    def test_the_kind_of_the_work(self):
        got = self.read(**{WORK: [("вид работы: курсовая", "вид работы: диплом по экономике")]})
        self.said(got, "journal/work.md:6: вид работы записан непонятно: «диплом по экономике»")
        self.assertIsNone(got.kind)
        got = self.read(**{PAGES: [("## с. 3\n", "## с. 3\nвид работы: ВКР\n")]})
        self.said(got, "journal/pages-01-06.md:22: вид работы пишут в блоке «## вся работа»")
        self.assertEqual(got.kind, "thesis")
        got = self.read(**{WORK: [("в порядке: ", "вид работы: ВКР\nв порядке: ")]})
        self.said(got, "вид работы написан дважды: journal/work.md:6, journal/work.md:8")


class Findings(Temp):
    def test_a_finding_on_a_page(self):
        got = self.read(**{PAGES: [("## с. 3\n", "## с. 3\nзамечание: FT-05, FT-06 | стр. 3–5 | шаг строк 1,15 "
                                                    "| «Шаг строк: 1,15»\n")]})
        self.assertEqual(got.problems, [])
        self.assertEqual([(f.rule, f.where, f.what, f.quote, f.page) for f in got.findings], [
            ("FT-05", "стр. 3–5", "шаг строк 1,15", "Шаг строк: 1,15", 3),
            ("FT-06", "стр. 3–5", "шаг строк 1,15", "Шаг строк: 1,15", 3)])
        self.assertEqual((got.status(3, "FT-05"), got.status(3, "PG-02")), (FINDING, OK))
        self.assertEqual(got.with_status(FINDING), {"FT-05": [3], "FT-06": [3]})

    def test_the_heavier_word_stays(self):
        line = kit.in_order(self.work, 3)
        got = self.read(**{PAGES: [("## с. 3\n", "## с. 3\nзамечание: PG-02 | стр. 3 | поле слева 2 см\n"
                                                    "неприменимо: PG-08 — лист полон\n"),
                                   (line + "\n", line + "\nнеприменимо: PG-08 — лист полон\n")]})
        self.assertEqual(got.problems, [])
        self.assertEqual((got.status(3, "PG-02"), got.status(3, "PG-08")), (FINDING, NA))
        self.assertEqual(got.reasons[(3, "PG-08")], "лист полон")

    def test_a_rule_of_the_pages_found_over_pages_named(self):
        got = self.read(**{WORK: [("в порядке: ", "замечание: HD-07 | стр. 4 | заголовки без отступа\nв порядке: ")]})
        self.assertEqual(got.problems, [])
        self.assertEqual([(f.rule, f.page, f.where) for f in got.findings], [("HD-07", None, "стр. 4")])
        self.assertEqual(got.with_status(FINDING), {"HD-07": [4]})

    def test_found_on_every_page_it_is_looked_at(self):
        got = self.read(**{WORK: [("в порядке: ", "замечание: FT-01 | вся работа | текст набран Calibri\n"
                                                    "в порядке: ")]})
        self.assertEqual(got.problems, [])
        pages = [page for page, profile in PROFILES.items() if "FT-01" in looked_here(profile)]
        self.assertEqual(pages, [2, 3, 4, 5])                   # the sheets before the first part too
        self.assertEqual(got.with_status(FINDING), {"FT-01": [2, 3, 4, 5]})
        self.assertEqual([(f.rule, f.page, f.where) for f in got.findings], [("FT-01", None, "вся работа")])

    def test_found_over_the_work_without_its_pages(self):
        got = self.read(**{WORK: [("в порядке: ", "замечание: HD-07 | заголовки без отступа | в разделах\n"
                                                    "в порядке: ")]})
        self.said(got, "HD-07 смотрят на листах — назовите листы в поле «где»")
        self.assertEqual((got.findings, got.with_status(FINDING)), ([], {}))

    def test_a_rule_of_the_work_found_on_a_page(self):
        got = self.read(**{PAGES: [("## с. 4\n", "## с. 4\nзамечание: TOC-03 | с. 4 | номера отстают на два\n")]})
        self.assertEqual(got.problems, [])
        self.assertEqual([(f.rule, f.page, f.what) for f in got.findings], [("TOC-03", None, "номера отстают на два")])
        self.assertEqual(got.with_status(FINDING), {"TOC-03": [None]})

    def test_a_rule_of_the_work_found_over_the_work(self):
        """Said in the block of the whole work — whatever its place names, the word is about the whole work."""
        for where in ("вся работа", "структура работы", "с. 4"):
            got = self.read(**{WORK: [("в порядке: ", f"замечание: ST-01 | {where} | нет заключения\nв порядке: ")]})
            self.assertEqual(got.problems, [], where)
            self.assertEqual([(f.rule, f.page, f.where) for f in got.findings], [("ST-01", None, where)])
            self.assertEqual(got.status(None, "ST-01"), FINDING)       # the heavier word stays over «в порядке»
            self.assertEqual(got.with_status(FINDING), {"ST-01": [None]})

    def test_a_page_that_is_not_in_the_work(self):
        got = self.read(**{WORK: [("в порядке: ", "замечание: HD-07 | стр. 4, 40 | без отступа\nв порядке: ")]})
        self.said(got, "journal/work.md:8: листа 40 в работе нет (в ней 6)")
        self.assertEqual(got.with_status(FINDING), {"HD-07": [4]})

    def test_notes(self):
        got = self.read(**{PAGES: [("## с. 6\n", "## с. 6\nзаметка: пустой лист перед разделом 2\n")],
                           WORK: [("в порядке: ", "заметка: титул похож на бланк прошлого года\nв порядке: ")]})
        self.assertEqual(got.problems, [])
        self.assertEqual([(page, text) for page, text, _at in got.notes],
                         [(6, "пустой лист перед разделом 2"), (None, "титул похож на бланк прошлого года")])


class UnderQuestion(Temp):
    """«Под вопросом»: looked, not sure — a word about the rule, lighter than a finding."""

    def test_it_is_a_word_about_the_rule(self):
        line = kit.in_order(self.work, 3)
        self.assertIn("FT-01", line)
        kept = [rule for rule in kit.its_rules(line) if rule != "FT-01"]
        work = short([rule for rule in WORK_RULES if can_be_looked_at(rule)])
        self.assertIn("ST-10, ", work)
        got = self.read(**{PAGES: [(line + "\n", "в порядке: " + ", ".join(kept)
                                    + "\nпод вопросом: FT-01 — отдельные слова набраны курсивом\n")],
                           WORK: [("в порядке: " + work + "\n", "в порядке: " + work.replace("ST-10, ", "")
                                   + "\nпод вопросом: ST-10 — после приложений лист отзыва\n")]})
        self.assertEqual(got.problems, [])
        self.assertEqual(got.with_status(DOUBT), {"FT-01": [3], "ST-10": [None]})
        self.assertEqual([(page, rule, what) for page, rule, what, _at in got.doubts],
                         [(3, "FT-01", "отдельные слова набраны курсивом"), (None, "ST-10", "после приложений лист отзыва")])
        # the same doubt twice in a block is one word
        got = self.read(**{PAGES: [("## с. 3\n", "## с. 3\nпод вопросом: FT-05 — шаг 1,48\nпод вопросом: FT-05 — шаг 1,48\n"
                                                "под вопросом: FT-06 — то же\n")]})
        self.assertEqual([(page, rule, what) for page, rule, what, _at in got.doubts],
                         [(3, "FT-05", "шаг 1,48"), (3, "FT-05", "шаг 1,48"), (3, "FT-06", "то же")])

    def test_the_heavier_word_stays(self):
        for heavier, status in (("в порядке: FT-01", DOUBT),                   # a doubt outweighs «в порядке»
                                ("замечание: FT-01 | стр. 4 | курсив", FINDING),
                                ("неприменимо: FT-01 — здесь не текст", NA),
                                ("не проверено: FT-01 — не разобрать", UNVERIFIED)):
            with self.subTest(line=heavier):
                got = self.read(**{PAGES: [("## с. 3\n", "## с. 3\nпод вопросом: FT-01 — курсив\n" + heavier + "\n")]})
                self.assertEqual(got.status(3, "FT-01"), status)


if __name__ == "__main__":
    unittest.main()
