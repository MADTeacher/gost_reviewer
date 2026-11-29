"""The report of the work from its journal, and the commands that begin the journal, collect the
report and print the rules. The work directories are made by hand (``tests/workkit.py``), as in
``test_journal.py``."""
import contextlib
import io
import json
import tempfile
import unittest
from pathlib import Path

import tests  # noqa: F401  (puts scripts/ on sys.path)
from tests import helpers as h
from tests import workkit as kit
from gostreview import build_report, cli
from gostreview import journal as journals
from gostreview.build_report import REPORT, _word, build
from gostreview.journal import UNVERIFIED, WORK, load, short
from gostreview.rules_meta import (RULES, WORK as WORK_RULES, checklist_markdown, looked_here, rules_markdown,
                                   severity, without)

PAGES = "pages-01-06.md"
PROFILES = {one["page"]: one for one in kit.small_work()}
OF_THE_FILE = "нужно прочитать файл .docx: внутреннего состояния файла здесь нет"
LOST = ({rule for profile in PROFILES.values() for rule in looked_here(profile) if without(rule, False, True)}
        | {rule for rule in WORK_RULES if without(rule, False, True)})      # what a PDF cannot tell
FILE_FACTS = "## Файл Word\n### Стили заголовков\nЗаголовок 1 — полужирный, 14 пт.\n\n### Поля\nлевое 3 см.\n"


def command(*argv: str) -> tuple[int, str, str]:
    """(exit code, what was printed, what was printed to stderr) of one command."""
    out, err = io.StringIO(), io.StringIO()
    with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
        try:
            code = cli.main(list(argv))
        except SystemExit as stop:
            code = stop.code
    return code, out.getvalue(), err.getvalue()


def section(text: str, heading: str) -> str:
    """What stands under the line ``heading`` up to the next heading of its level or higher."""
    body = text.split("\n" + heading + "\n", 1)[1]
    level = len(heading) - len(heading.lstrip("#"))
    for deeper in range(1, level + 1):
        body = body.split("\n" + "#" * deeper + " ", 1)[0]
    return body


def lines(text: str, heading: str) -> list[str]:
    """The lines under ``heading``, up to the next one."""
    return section(text, heading).splitlines()[1:]


def gravity(text: str, rule: str) -> str:
    """The part of the report a rule is told in: «Грубые нарушения» or «Мелкие замечания»."""
    head = text.split("\n## Мелкие замечания\n", 1)[0]
    return "Грубые нарушения" if f"\n### {rule}. " in head else "Мелкие замечания"


class Temp(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.folder = Path(self.tmp.name)
        self.work = kit.make_work(self.folder, document="# Работа\n\n" + FILE_FACTS + "\n## Другое\nне входит\n")

    def report(self, **changes) -> tuple[str, dict]:
        """The report of the kit work with some lines of its journal changed."""
        kit.write_journal(self.work, kit.answered(self.work, **changes))
        return build(self.work, load(self.work))


class Words(unittest.TestCase):
    def test_pages_in_words(self):
        every = set(range(1, 21))
        self.assertEqual(_word(every, every), "все (20)")
        self.assertEqual(_word({1, 3}, every), "с. 1, 3")
        self.assertEqual(_word(set(range(1, 6)), every), "с. 1–5")
        self.assertEqual(_word(every - {5}, every), "все, кроме с. 5")
        self.assertEqual(_word(every - {2, 4, 6}, every), "все, кроме с. 2, 4, 6")
        self.assertEqual(_word(set(range(1, 14)), every), "13 из 20 листов")     # 13 on, 7 off: too many both ways
        self.assertEqual(_word(set(), every), "—")
        self.assertEqual(_word({None, 4}, {None, 4}), "с. 4")                     # the whole work is not a page


class NothingFound(Temp):
    def test_the_head(self):
        text, data = self.report()
        self.assertEqual(text.split("\n")[:6], [
            "# Отчёт: work.pdf", "",
            "- **Работа:** work.pdf — 6 страниц, PDF прочитан как есть.",
            "- **Вид работы:** пояснительная записка к курсовой работе (проекту) (записан в журнале).",
            "- **Проверено:** листов описано — 6; картинки листов смотрелись — 6 из 6.",
            "- **Замечания:** грубых — 0, мелких — 0; под вопросом — правил 0; заметок вне правил — 0; "
            f"правил не проверено — {len(LOST)}."])
        self.assertEqual(section(text, "## Грубые нарушения"), "\nНичего не найдено.\n")
        self.assertEqual(section(text, "## Мелкие замечания"), "\nНичего не найдено.\n")
        self.assertEqual(section(text, "## Под вопросом"), "\nНичего.\n")
        self.assertEqual(section(text, "## Заметки вне правил"), "\nНичего.\n")

    def test_what_could_not_be_checked(self):
        text, data = self.report()
        self.assertEqual(lines(text, "## Что не проверено"), [
            "- **HD-15, TOC-01, NUM-07, CLN-01–CLN-03, CLN-05–CLN-07** — " + OF_THE_FILE,
            "- **FT-13** (с. 3–5) — " + OF_THE_FILE,
            "- **HD-16, HD-18** (с. 4) — " + OF_THE_FILE,
            "- **FIG-11** (с. 5) — " + OF_THE_FILE])
        self.assertEqual(len(data["unverified"]), 15)
        self.assertEqual({one["rule"] for one in data["unverified"]}, set(LOST))
        self.assertTrue(all(one["why"] == OF_THE_FILE for one in data["unverified"]))

    def test_checked_everything(self):
        work = kit.make_work(self.folder / "docx", file="work.docx")
        kit.write_journal(work, kit.filled(work))
        text, _data = build(work, load(work))
        self.assertEqual(lines(text, "## Что не проверено"), ["Проверено всё, что в этой работе можно проверить."])
        self.assertIn("- **Работа:** work.docx — 6 страниц, листы отрендерены через Word.", text)

    def test_the_coverage_table(self):
        text, data = self.report()
        table = lines(text, "## Приложение. Что и где проверено")
        self.assertEqual(table[:2], ["| Правило | Где смотрится | В порядке | Замечания | Под вопросом | Неприменимо | "
                                     "Не проверено |", "|---|---|---|---|---|---|---|"])
        rows = [line for line in table[2:] if line.startswith("| ")]
        self.assertEqual(len(rows), len(RULES))
        self.assertEqual([line.split(" | ")[0][2:] for line in rows], list(RULES))
        for line in ("| PG-01 | все (6) | все (6) | — | — | — | — |", "| FT-13 | все (3) | — | — | — | — | все (3) |",
                     "| TTL-04 | вся работа | вся работа | — | — | — | — |",
                     "| HD-15 | вся работа | — | — | — | — | вся работа |",
                     "| EQ-03 | — | — | — | — | — | — |", "| NUM-03 | с. 1 | с. 1 | — | — | — | — |",
                     "| TAB-11 | с. 5 | с. 5 | — | — | — | — |"):
            self.assertIn(line, rows)
        self.assertEqual(len(data["coverage"]), len(RULES))
        self.assertEqual(data["coverage"][0], {"rule": "TTL-01", "where": "с. 1", "ok": "с. 1", "findings": "—",
                                               "doubt": "—", "na": "—", "unverified": "—"})
        self.assertEqual([data[one] for one in ("file", "kind", "kind_source", "pages", "rendered", "pages_described",
                                                "pictures_looked", "major", "minor", "notes", "problems")],
                         ["work.pdf", "course", "записан в журнале", 6, True, 6, 6, [], [], [], []])

    def test_what_the_file_declares(self):
        text, _data = self.report()
        self.assertEqual(section(text, "## Что задано в файле (справочно)").split("## Приложение")[0].rstrip("\n"),
                         "\n#### Стили заголовков\nЗаголовок 1 — полужирный, 14 пт.\n\n#### Поля\nлевое 3 см.")
        self.assertNotIn("не входит", text)
        work = kit.make_work(self.folder / "bare")
        kit.write_journal(work, kit.filled(work))
        text, _data = build(work, load(work))
        self.assertNotIn("Что задано в файле", text)

    def test_without_pictures_and_without_rendering(self):
        work = kit.make_work(self.folder / "no-png", images=0)
        kit.write_journal(work, kit.filled(work))
        text, data = build(work, load(work))
        self.assertIn("- **Проверено:** листов описано — 6; картинки листов смотрелись — 0 из 0 (картинок нет).", text)
        self.assertIn("— картинки листов не построены", text)
        self.assertEqual(data["pictures_looked"], 0)
        work = kit.make_work(self.folder / "flat", rendered=False, file="work.docx")
        kit.write_journal(work, kit.filled(work))
        text, _data = build(work, load(work))
        self.assertIn("- **Работа:** work.docx — 6 страниц — приблизительно, по разрывам файла: листы не отрендерены.",
                      text)


class Findings(Temp):
    def test_by_rule_with_their_places(self):
        text, data = self.report(**{
            PAGES: [("## с. 2\n", "## с. 2\nзамечание: TOC-03 | с. 2 | номера отстают\n"),
                    ("## с. 3\n", "## с. 3\nзамечание: FT-05 | стр. 5 | шаг строк 1,15 | «Шаг: 1,15»\n"),
                    ("## с. 4\n", "## с. 4\nзамечание: FT-05 | ¶3 | шаг 1,15\n"),
                    ("## с. 5\n", "## с. 5\nзамечание: FT-05 | с. 5 | то же\n")],
            WORK: [("в порядке: ", "замечание: HD-07 | стр. 4 | заголовки без отступа\n"
                                   "замечание: FT-05 | вся работа | везде шаг 1,15\nв порядке: ")]})
        info = RULES["FT-05"]
        self.assertEqual(section(text, f"### FT-05. {info['title']}"), "\n**Надо:** " + info["req"] + " ("
                         + "; ".join(info["src"]) + ")\n\n**Как исправить:** " + info["fix"] + "\n\n"
                         "- с. 3, стр. 5 — шаг строк 1,15 («Шаг: 1,15»)\n- с. 4, ¶3 — шаг 1,15\n"
                         "- с. 5 — то же\n- вся работа — везде шаг 1,15\n")
        head = "\n**Надо:** " + RULES["HD-07"]["req"] + " ("
        self.assertTrue(section(text, f"### HD-07. {RULES['HD-07']['title']}").startswith(head))
        self.assertIn("\n- стр. 4 — заголовки без отступа\n", text)
        self.assertIn("\n- с. 2 — номера отстают\n", text)               # a rule of the work, said on a page
        self.assertEqual(gravity(text, "FT-05"),
                         "Грубые нарушения" if severity("FT-05", "course") == "major" else "Мелкие замечания")
        told = data["major"] + data["minor"]
        self.assertEqual([(one["rule"], one["page"], one["where"], one["what"], one["quote"]) for one in told], [
            ("TOC-03", None, "с. 2", "номера отстают", None),
            ("FT-05", 3, "стр. 5", "шаг строк 1,15", "Шаг: 1,15"), ("FT-05", 4, "¶3", "шаг 1,15", None),
            ("FT-05", 5, "с. 5", "то же", None), ("FT-05", None, "вся работа", "везде шаг 1,15", None),
            ("HD-07", None, "стр. 4", "заголовки без отступа", None)])
        self.assertTrue(all(one["severity"] in ("major", "minor") and one["title"] == RULES[one["rule"]]["title"]
                            for one in told))
        rows = [line for line in lines(text, "## Приложение. Что и где проверено") if "FT-05" in line]
        # «вся работа» is every page the rule is looked at on — the sheets before the first part too
        self.assertEqual(rows, ["| FT-05 | все (4) | — | все (4) | — | — | — |"])
        rows = [line for line in lines(text, "## Приложение. Что и где проверено") if "| TOC-03 |" in line]
        self.assertEqual(rows, ["| TOC-03 | вся работа | — | вся работа | — | — | — |"])

    def test_told_once(self):
        text, data = self.report(**{PAGES: [("## с. 3\n", "## с. 3\nзамечание: FT-05 | стр. 3 | шаг 1,15\n"
                                                    "замечание: FT-05 | стр. 3 | шаг 1,15\n")]})
        self.assertEqual(len(data["major"]) + len(data["minor"]), 1)
        self.assertEqual(text.count("шаг 1,15"), 1)
        self.assertIn("\n- с. 3 — шаг 1,15\n", text)

    def test_the_kind_decides_how_grave(self):
        text, data = self.report(**{PAGES: [("## с. 4\n", "## с. 4\nзамечание: HD-01 | с. 4 | заголовок не по стилю\n")],
                                 WORK: [("вид работы: курсовая", "вид работы: неизвестен")]})
        self.assertEqual(gravity(text, "HD-01"), "Мелкие замечания")           # the kind not known: an inaccuracy
        self.assertIn("- **Вид работы:** не определён — грубое и мелкое считается по общим правилам.", text)
        self.assertEqual((data["kind"], data["major"], [one["severity"] for one in data["minor"]]),
                         (None, [], ["minor"]))
        text, data = self.report(**{PAGES: [("## с. 4\n", "## с. 4\nзамечание: HD-01 | с. 4 | заголовок не по стилю\n")],
                                 WORK: [("вид работы: курсовая", "вид работы: ВКР")]})
        self.assertEqual(gravity(text, "HD-01"), "Грубые нарушения" if severity("HD-01", "thesis") == "major"
                         else "Мелкие замечания")
        self.assertIn("- **Вид работы:** выпускная квалификационная работа (записан в журнале).", text)
        work = kit.make_work(self.folder / "lab", kind="lab")
        texts = kit.filled(work)
        texts[WORK] = texts[WORK].replace("вид работы: курсовая\n", "")
        kit.write_journal(work, texts)
        text, data = build(work, load(work))
        self.assertIn("- **Вид работы:** отчёт о лабораторной работе (задан при запуске (--kind)).", text)

    def test_notes_outside_the_rules(self):
        text, data = self.report(**{PAGES: [("## с. 6\n", "## с. 6\nзаметка: пустой лист перед разделом 2\n")],
                                  WORK: [("в порядке: ", "заметка: титул похож на бланк прошлого года\nв порядке: ")]})
        self.assertEqual(section(text, "## Заметки вне правил"),
                         "\n- с. 6 — пустой лист перед разделом 2\n- вся работа — титул похож на бланк прошлого года\n")
        self.assertEqual(data["notes"], [{"page": 6, "text": "пустой лист перед разделом 2"},
                                         {"page": None, "text": "титул похож на бланк прошлого года"}])
        self.assertIn("заметок вне правил — 2;", text)

    def test_under_question(self):
        """Looked, not sure whether it is a violation: «под вопросом» speaks of the rule — the
        journal is complete — and is told apart from findings and from remarks outside the rules."""
        line = kit.in_order(self.work, 3)
        self.assertIn("FT-01", line)
        kept = [rule for rule in kit.its_rules(line) if rule != "FT-01"]
        text, data = self.report(**{
            PAGES: [("## с. 3\n", "## с. 3\nне уверен: FT-01 — отдельные слова набраны курсивом\n"),
                    (line + "\n", "в порядке: " + ", ".join(kept) + "\n")],
            WORK: [("в порядке: ", "под вопросом: ST-10 — после приложений стоит лист отзыва\n"
                                   "под вопросом: ST-06 — часть работы повторена\n"
                                   "замечание: ST-06 | вся работа | часть работы повторена дважды\nв порядке: ")]})
        self.assertEqual(data["problems"], [])
        info = RULES["FT-01"]
        # by rule, in the order of the rule base: ST before FT
        self.assertEqual(section(text, "## Под вопросом"), "\nСмотрели, но не уверены, нарушение это или нет, — "
                         "решает преподаватель.\n\n### ST-10. " + RULES["ST-10"]["title"] + "\n\n**Надо:** "
                         + RULES["ST-10"]["req"] + " (" + "; ".join(RULES["ST-10"]["src"]) + ")\n\n"
                         "- вся работа — после приложений стоит лист отзыва\n"
                         "\n### FT-01. " + info["title"] + "\n\n**Надо:** " + info["req"] + " ("
                         + "; ".join(info["src"]) + ")\n\n- с. 3 — отдельные слова набраны курсивом\n")
        self.assertIn("под вопросом — правил 2;", text)
        self.assertNotIn("Как исправить", section(text, "## Под вопросом"))
        self.assertEqual(data["doubts"], [{"rule": "FT-01", "page": 3, "what": "отдельные слова набраны курсивом"},
                                          {"rule": "ST-10", "page": None, "what": "после приложений стоит лист отзыва"}])
        rows = lines(text, "## Приложение. Что и где проверено")
        self.assertIn("| FT-01 | все (4) | с. 2, 4, 5 | — | с. 3 | — | — |", rows)
        self.assertIn("| ST-10 | вся работа | — | — | вся работа | — | — |", rows)
        self.assertIn("| ST-06 | вся работа | — | вся работа | — | — | — |", rows)      # the finding outweighed the doubt

    def test_not_applicable_and_not_looked_at(self):
        line = kit.in_order(self.work, 4)
        self.assertIn("PG-08", line)
        kept = [rule for rule in kit.its_rules(line) if rule != "PG-08"]
        text, _data = self.report(**{
            PAGES: [("## с. 4\n", "## с. 4\nнеприменимо: PG-08 — лист заполнен не до низа\n"),
                    (line + "\n", "в порядке: " + ", ".join(kept) + "\n")]})
        row = [one for one in lines(text, "## Приложение. Что и где проверено") if "| PG-08 |" in one]
        self.assertEqual(row, ["| PG-08 | все (3) | с. 3, 5 | — | — | с. 4 | — |"])
        line = kit.in_order(self.work, 5)
        kept = [rule for rule in kit.its_rules(line) if RULES[rule]["layers"] != "eye"]
        eye = [rule for rule in RULES if rule in kit.its_rules(line) and RULES[rule]["layers"] == "eye"]
        text, _data = self.report(**{PAGES: [(line + "\nкартинка: смотрел\n",
                                             "в порядке: " + short(kept) + "\nкартинка: не смотрел — не открылась\n")]})
        self.assertIn("- **" + short(eye) + "** (с. 5) — картинка листа не смотрелась — не открылась", text)
        self.assertIn("картинки листов смотрелись — 5 из 6", text)


class Commands(Temp):
    def test_journal(self):
        folder = self.work / "journal"
        code, out, err = command("journal", str(self.work))
        self.assertEqual((code, err), (0, ""))
        self.assertEqual(out, f"Журнал: {folder}\n- {PAGES} — записан.\n- work.md — записан.\n"
                              "Дальше: тот, кто проверяет, заполняет файлы журнала — по блоку «## с. N» на лист.\n")
        self.assertEqual(sorted(p.name for p in folder.iterdir()), [PAGES, WORK])
        code, out, _err = command("journal", str(self.work))
        self.assertIn(f"- {PAGES} — уже был, оставлен как есть.\n- work.md — уже был, оставлен как есть.\n", out)
        code, out, _err = command("journal", str(self.work), "--batch", "2")
        self.assertEqual(out, f"Журнал: {folder}\n- pages-01-02.md — записан.\n- pages-03-04.md — записан.\n"
                              "- pages-05-06.md — записан.\n- work.md — уже был, оставлен как есть.\n"
                              "Дальше: тот, кто проверяет, заполняет файлы журнала — по блоку «## с. N» на лист.\n")
        self.assertEqual(sorted(p.name for p in folder.iterdir()),
                         ["pages-01-02.md", "pages-03-04.md", "pages-05-06.md", WORK])
        code, out, _err = command("journal", str(self.work), "--force")
        self.assertIn("- work.md — записан.\n", out)
        self.assertEqual(command("journal", str(self.work), "--batch", "0"), (2, "", "ОШИБКА: --batch: не меньше 1 листа в файле\n"))
        code, out, err = command("journal", str(self.folder / "nowhere"))
        self.assertEqual((code, out), (2, ""))
        self.assertIn("не каталог работы", err)

    def test_report_of_an_unfinished_journal(self):
        command("journal", str(self.work))
        problems = load(self.work).problems
        listed = self.work / "journal" / "problems.txt"
        code, out, err = command("report", str(self.work))
        self.assertEqual((code, out), (1, ""))
        count = len(problems)
        self.assertEqual(err, f"Журнал не полон — {count} замечаний к нему. Отчёт не собран. Все замечания: {listed}\n"
                         + "".join(f"  {one}\n" for one in problems)
                         + "Допишите журнал (формат — в начале каждого его файла) и повторите команду.\n")
        self.assertEqual(listed.read_text(encoding="utf-8"), "\n".join(problems) + "\n")
        self.assertFalse((self.work / REPORT).exists())
        code, out, _err = command("report", str(self.work), "--json")
        self.assertEqual((code, json.loads(out)["problems"]), (1, problems))
        self.assertFalse((self.work / REPORT).exists())

    def test_only_the_first_thirty_problems_are_printed(self):
        pages = [kit.profile(n) for n in range(1, 21)]
        work = kit.make_work(self.folder / "big", profiles=pages)
        command("journal", str(work))
        problems = load(work).problems
        self.assertGreater(len(problems), journals.SHOWN)
        code, _out, err = command("report", str(work))
        self.assertEqual(code, 1)
        self.assertEqual(err.splitlines()[-2], f"  … и ещё {len(problems) - journals.SHOWN} — в файле.")
        self.assertEqual(len([one for one in err.splitlines() if one.startswith("  journal/")]),
                         journals.SHOWN)

    def test_report(self):
        kit.write_journal(self.work, kit.filled(self.work))
        stale = self.work / "journal" / "problems.txt"
        stale.write_text("устарело", encoding="utf-8")
        target = self.work / REPORT
        code, out, err = command("report", str(self.work))
        self.assertEqual((code, err), (0, ""))
        self.assertEqual(out, f"Отчёт: {target} — грубых 0, мелких 0; листов описано 6, картинки смотрелись на 6; "
                              f"правил не проверено {len(LOST)}.\n")
        self.assertEqual(target.read_text(encoding="utf-8"), build(self.work, load(self.work))[0])
        self.assertFalse(stale.exists())
        kit.write_journal(self.work, kit.answered(self.work, **{PAGES: [("## с. 3\n", "## с. 3\n"
                                                                          "замечание: FT-05 | стр. 5 | шаг 1,15\n")]}))
        grave = severity("FT-05", "course") == "major"
        code, out, _err = command("report", str(self.work))
        self.assertEqual(out, f"Отчёт: {target} — грубых {int(grave)}, мелких {int(not grave)}; листов описано 6, "
                              f"картинки смотрелись на 6; правил не проверено {len(LOST)}.\n")
        self.assertIn("\n- с. 3, стр. 5 — шаг 1,15\n", target.read_text(encoding="utf-8"))

    def test_report_elsewhere_and_as_json(self):
        kit.write_journal(self.work, kit.filled(self.work))
        elsewhere = self.folder / "out" / "review.md"
        code, out, _err = command("report", str(self.work), "--out", str(elsewhere))
        self.assertEqual((code, out), (0, f"Отчёт: {elsewhere} — грубых 0, мелких 0; листов описано 6, "
                                          f"картинки смотрелись на 6; правил не проверено {len(LOST)}.\n"))
        self.assertEqual(elsewhere.read_text(encoding="utf-8"), build(self.work, load(self.work))[0])
        self.assertFalse((self.work / REPORT).exists())
        code, out, _err = command("report", str(self.work), "--json")
        self.assertEqual(code, 0)
        said = json.loads(out)
        self.assertEqual((said["file"], said["pages_described"], len(said["coverage"])), ("work.pdf", 6, len(RULES)))
        self.assertFalse((self.work / REPORT).exists())
        code, out, err = command("report", str(self.work), "--no-such-option")
        self.assertEqual((code, out), (2, ""))
        code, _out, err = command("report", str(self.folder / "nowhere"))
        self.assertEqual(code, 2)
        self.assertIn("не каталог работы", err)
        (self.work / "journal" / PAGES).unlink()
        (self.work / "journal" / WORK).unlink()
        code, _out, err = command("report", str(self.work))
        self.assertEqual(code, 2)
        self.assertIn("нет журнала", err)

    def test_rules(self):
        code, out, err = command("rules")
        self.assertEqual((code, err, out), (0, "", rules_markdown() + "\n"))
        code, out, err = command("rules", "--checklist")
        self.assertEqual((code, err, out), (0, "", checklist_markdown()))
        code, out, _err = command("--rules")
        self.assertEqual((code, out), (0, rules_markdown() + "\n"))

    def test_usage_and_a_file_without_a_word(self):
        said = cli.USAGE + "\n"
        code, out, err = command()
        self.assertEqual((code, out, err), (2, "", said))
        self.assertEqual(command("nonsense"), (2, "", said))
        code, out, err = command("--help")
        self.assertEqual((code, err), (0, ""))
        self.assertEqual(out, said)
        for word in ("Виды работ:", "thesis", "course", "practice", "lab"):
            self.assertIn(word, cli.USAGE)
        nothing = self.folder / "notes.txt"
        nothing.write_text("не работа", encoding="utf-8")
        self.assertEqual(command(str(nothing)), (2, "", said))
        (self.folder / "course.docx").write_bytes(h.course_work_bytes())
        work = self.folder / "work-of-the-course"
        code, out, err = command(str(self.folder / "course.docx"), "--work-dir", str(work), "--no-render", "--no-png")
        self.assertEqual((code, err), (0, ""))
        self.assertEqual(out.split("\n")[0], f"Каталог работы: {work}")
        self.assertTrue((work / "work.json").is_file())


if __name__ == "__main__":
    unittest.main()
