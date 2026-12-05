"""The commands: ``extract`` a work into a work directory (the default when a file is named),
``find`` a text in its pages, ``zoom`` a part of a page, ``journal`` — the journal as it begins,
``report`` — the report of the work from the filled journal, ``rules`` — the rule base and the
check-list of a page, ``doctor`` — what of the machine the skill needs."""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

from . import build_report, doctor, express as express_pass, extract as extraction, journal as journals, render
from .pdf_model import NeedPyMuPDF
from .rules_meta import checklist_markdown, rules_markdown
from .textutil import plural

KINDS = extraction.KINDS
REPORT_NAME = build_report.REPORT
COMMANDS = ("extract", "find", "zoom", "journal", "report", "rules", "express", "doctor")
USAGE = f"""Использование:
  gost_review.py extract ФАЙЛ [--work-dir КАТАЛОГ] [--kind ВИД] [--no-render] [--no-png] [--dpi N] [--json]
  gost_review.py ФАЙЛ [те же параметры]      — то же, что extract
  gost_review.py find КАТАЛОГ ОБРАЗЕЦ [--limit N] [--json]
  gost_review.py zoom КАТАЛОГ --page N (--rows A-B | --box X0,Y0,X1,Y1) [--dpi N]
  gost_review.py journal КАТАЛОГ [--batch N] [--force]
  gost_review.py report КАТАЛОГ [--out ФАЙЛ] [--json]
  gost_review.py express ФАЙЛ [--work-dir КАТАЛОГ] [--kind ВИД] [--no-render] [--dpi N]
                         [--audit N] [--seed N] [--json]
  gost_review.py rules [--checklist]
  gost_review.py doctor                      — что из нужного есть на машине (Python, PyMuPDF, uv, Word/LibreOffice)

Виды работ: {", ".join(KINDS)}. Файл работы: .docx, .doc, .rtf, .pdf."""


def main(argv=None) -> int:
    argv = list(sys.argv[1:] if argv is None else argv)
    for stream in (sys.stdout, sys.stderr):
        if hasattr(stream, "reconfigure"):
            stream.reconfigure(encoding="utf-8", errors="replace")
    if argv and argv[0] in COMMANDS:
        return _command(argv)
    if argv and argv[0] in ("-h", "--help", "help"):
        print(USAGE)
        return 0
    if argv and argv[0] == "--rules":                  # as the skill asked before
        return _command(["rules"])
    if argv and Path(argv[0]).suffix.lower() in extraction.INPUTS:
        return _command(["extract"] + argv)
    print(USAGE, file=sys.stderr)
    return 2


WHAT = {
    "extract": "Извлечь из работы всё, что нужно для проверки оформления: паспорта листов "
               "(passport/page-NN.md), изображения листов (pages/page-NN.png), указатели всей "
               "работы (document.md) и данные для find, zoom и journal (work.json). Ничего не оценивает: "
               "решение принимает тот, кто смотрит листы.",
    "find": "Найти текст в строках листов извлечённой работы (текст или регулярное выражение, "
            "без учёта регистра) и показать места: лист, строка, что стоит вокруг.",
    "zoom": "Увеличенная часть листа (300 dpi): строки паспорта (--rows) или область листа (--box).",
    "journal": "Начать журнал проверки: по файлу на партию листов с блоком каждого листа "
               "(какие правила на нём смотрят) и файлом всей работы. Заполняет тот, кто проверяет.",
    "report": "Собрать отчёт из журнала проверки. Если журнал не полон или противоречит себе — "
              "перечисляет, чего не хватает, и отчёт не пишет (код возврата 1).",
    "rules": "Напечатать таблицу всех правил с источниками (references/rules.md) — или, с --checklist, "
             "чек-лист страницы (references/page_checklist.md) — и выйти.",
    "express": "Извлечь работу и решить измеримое кодом: журнал с готовыми решениями "
               "(journal/pages-auto.md и journal/eye.md) плюс зрительный пакет — кропы, аудит 1–2 "
               "листов и дайджест (express/eye-digest.md) для одного прохода проверяющего.",
    "doctor": "Проверить установку навыка на этой машине: версию Python, наличие PyMuPDF, uv "
              "и Word/LibreOffice — что найдено, чего не хватает и что это значит для проверки. "
              "Ничего не меняет, в интернет не ходит.",
}


def _command(argv: list) -> int:
    name, rest = argv[0], argv[1:]
    parser = argparse.ArgumentParser(prog=f"gost_review.py {name}", description=WHAT[name])
    if name == "extract":
        parser.add_argument("file", help="файл работы: .docx, .doc, .rtf или .pdf")
        parser.add_argument("--work-dir", metavar="DIR",
                            help="каталог работы; без него каждой проверке даётся свой — "
                                 "gost-review/дата время имя файла/ (путь печатается)")
        parser.add_argument("--kind", choices=KINDS, help="вид работы, если титульный лист его не выдаёт")
        parser.add_argument("--no-render", action="store_true",
                            help="не рендерить документ Word: листы не измерены, страницы приблизительные")
        parser.add_argument("--no-png", action="store_true", help="не писать изображения листов")
        parser.add_argument("--dpi", type=int, default=render.PNG_DPI,
                            help=f"разрешение изображений листов (по умолчанию {render.PNG_DPI})")
        parser.add_argument("--json", action="store_true", help="результат в JSON")
    elif name == "find":
        parser.add_argument("work_dir", help="каталог работы (его пишет команда extract)")
        parser.add_argument("pattern", help="что искать: текст или регулярное выражение, без учёта регистра")
        parser.add_argument("--limit", type=int, default=60, help="сколько мест показывать (по умолчанию 60)")
        parser.add_argument("--json", action="store_true", help="результат в JSON")
    elif name == "zoom":
        parser.add_argument("work_dir", help="каталог работы (его пишет команда extract)")
        parser.add_argument("--page", type=int, required=True, help="номер листа")
        parser.add_argument("--rows", metavar="N-M", help="строки паспорта листа: первая и последняя (или одна)")
        parser.add_argument("--box", metavar="X0,Y0,X1,Y1",
                            help="область листа в сантиметрах от его левого верхнего угла")
        parser.add_argument("--dpi", type=int, default=render.ZOOM_DPI,
                            help=f"разрешение (по умолчанию {render.ZOOM_DPI})")
    elif name == "journal":
        parser.add_argument("work_dir", help="каталог работы (его пишет команда extract)")
        parser.add_argument("--batch", type=int, default=journals.BATCH, metavar="N",
                            help=f"листов в одном файле журнала (по умолчанию {journals.BATCH})")
        parser.add_argument("--force", action="store_true",
                            help="переписать и те файлы журнала, что уже есть (заполненные пропадут)")
    elif name == "report":
        parser.add_argument("work_dir", help="каталог работы (его пишет команда extract)")
        parser.add_argument("--out", metavar="FILE",
                            help=f"записать отчёт в этот файл вместо {REPORT_NAME} в каталоге работы")
        parser.add_argument("--json", action="store_true", help="результат в JSON вместо отчёта")
    elif name == "rules":
        parser.add_argument("--checklist", action="store_true",
                            help="чек-лист страницы вместо таблицы правил")
    elif name == "express":
        parser.add_argument("file", help="файл работы: .docx, .doc, .rtf или .pdf")
        parser.add_argument("--work-dir", metavar="DIR",
                            help="каталог работы; без него каждой проверке даётся свой — "
                                 "gost-review/дата время имя файла/ (путь печатается)")
        parser.add_argument("--kind", choices=KINDS, help="вид работы, если первые листы его не выдают")
        parser.add_argument("--no-render", action="store_true",
                            help="не рендерить документ Word: листы не измерены, кропов не будет")
        parser.add_argument("--dpi", type=int, default=express_pass.CROP_DPI,
                            help=f"разрешение листов и кропов (по умолчанию {express_pass.CROP_DPI})")
        parser.add_argument("--audit", type=int, default=1, metavar="N",
                            help=f"сколько листов взять на контрольный аудит (по умолчанию 1, "
                                 f"не больше {express_pass.AUDIT_MAX})")
        parser.add_argument("--seed", type=int, help="зерно выбора листов аудита (по умолчанию случайно)")
        parser.add_argument("--json", action="store_true", help="результат в JSON")
    args = parser.parse_args(rest)
    try:
        if name == "extract":
            return _extract(args)
        if name == "find":
            return _find(args)
        if name == "zoom":
            return _zoom(args, parser)
        if name == "journal":
            return _journal(args)
        if name == "report":
            return _report(args)
        if name == "express":
            return _express(args)
        if name == "doctor":
            return _doctor(args)
        sys.stdout.write(checklist_markdown() if args.checklist else rules_markdown() + "\n")
        return 0
    except extraction.InputError as exc:
        print(f"ОШИБКА: {exc}", file=sys.stderr)
        return 2
    except extraction.WorkError as exc:
        print(f"ОШИБКА: {exc}", file=sys.stderr)
        return 2
    except render.RenderError as exc:
        print(f"ОШИБКА: {exc}", file=sys.stderr)
        return 2
    except NeedPyMuPDF as exc:
        print(f"ОШИБКА: {exc}", file=sys.stderr)
        return 3
    except Exception as exc:  # noqa: BLE001 — the agent gets one readable line, not a traceback
        print(f"ОШИБКА: не удалось выполнить команду ({type(exc).__name__}: {str(exc)[:200]})",
              file=sys.stderr)
        return 1


def _extract(args) -> int:
    work = extraction.extract(args.file, args.kind, args.work_dir, not args.no_png, not args.no_render, args.dpi)
    data = work.to_dict()
    if args.json:
        print(json.dumps(data, ensure_ascii=False, indent=1))
        return 0
    print(f"Каталог работы: {work.work_dir}")
    print(f"Файл: {data['file']} — листов {len(work.sheets)}"
          + ("; листы отрендерены" if work.rendered else "; листы НЕ отрендерены")
          + f"; вид работы: {data['kind'] or 'не задан'}.")
    print(f"Записано: {extraction.DOCUMENT}, {extraction.WORK}, "
          f"{extraction.PASSPORTS}/page-NN.md" + (f", {extraction.PAGES}/page-NN.png" if work.images else "")
          + ".")
    for note in work.notes:
        print(f"Замечание: {note}")
    print(f"Дальше: gost_review.py journal \"{work.work_dir}\" — начнёт журнал проверки.")
    return 0


def _express(args) -> int:
    work = extraction.extract(args.file, args.kind, args.work_dir, True, not args.no_render, args.dpi)
    if args.audit < 0:
        raise extraction.WorkError("--audit: не меньше 0 листов")
    summary = express_pass.prepare(work, args.audit, args.seed, args.dpi)
    if args.json:
        print(json.dumps(summary, ensure_ascii=False, indent=1))
        return 0
    kind = summary["kind"]
    print(f"Каталог работы: {summary['work_dir']}")
    print(f"Файл: {args.file} — листов {summary['pages']}; вид работы: "
          f"{kind or 'не определён'} ({summary['kind_how']}).")
    decided = summary["decided"]
    print("Код решил: " + ", ".join(f"{k} — {v}" for k, v in decided.items()) + ".")
    print(f"Сомнительных случаев: {summary['doubts']}; листы проверяющего: "
          + (", ".join(f"с. {p}" for p in summary["agent_pages"]) or "нет")
          + "; правила по тексту: " + (", ".join(summary["agent_whole"]) or "нет") + ".")
    print(f"Кропы: {summary['crops']} в express/; дайджест зрительного прохода: {summary['digest']}.")
    print(f"Аудит: " + (", ".join(f"с. {p}" for p in summary["audit"]) or "листы не выбраны")
          + f" (зерно {summary['seed']}).")
    for w in summary["warnings"]:
        print(f"Замечание кода: {w}")
    for note in summary["notes"]:
        print(f"Замечание: {note}")
    print(f"Дальше: один подагент зрительного прохода по дайджесту (промпт — "
          f"references/eye_prompt.md навыка gost-review-express), затем "
          f"gost_review.py report \"{summary['work_dir']}\".")
    return 0


def _find(args) -> int:
    found = extraction.find(args.work_dir, args.pattern, args.limit)
    if args.json:
        print(json.dumps(found, ensure_ascii=False, indent=1))
        return 0
    if not found:
        print("Не найдено.")
        return 0
    print(f"Найдено мест: {len(found)}" + (" (показаны не все — уточните поиск или поднимите --limit)"
                                           if len(found) >= args.limit else "") + ".")
    rendered = (extraction.read_work(args.work_dir) or {}).get("rendered")
    word = "стр." if rendered else "¶"
    for place in found:
        print(f"с. {place['page']}, {word} {place['row']}: {place['before']}**{place['match']}**{place['after']}")
    return 0


def _zoom(args, parser) -> int:
    rows = _rows(args.rows) if args.rows else None
    box = _box(args.box) if args.box else None
    if rows is None and box is None:
        parser.error("укажите --rows N-M или --box X0,Y0,X1,Y1")
    made = extraction.zoom(args.work_dir, args.page, rows, box, args.dpi)
    if "rows" in made:
        what = f"строки {made['rows'][0]}" + (f"–{made['rows'][1]}" if made['rows'][1] != made['rows'][0] else "")
    else:
        what = "область " + " × ".join(f"{a:g}–{b:g} см" for a, b in zip(made["box"][:2], made["box"][2:]))
    print(f"Увеличено: {made['path']} — лист {made['page']}, {what}, {made['dpi']} dpi.")
    return 0


def _journal(args) -> int:
    if args.batch < 1:
        raise extraction.WorkError("--batch: не меньше 1 листа в файле")
    files = journals.write_skeleton(args.work_dir, args.batch, args.force)
    print(f"Журнал: {Path(args.work_dir) / journals.JOURNAL}")
    for path, written in files:
        print(f"- {path.name} — {'записан' if written else 'уже был, оставлен как есть'}.")
    print("Дальше: тот, кто проверяет, заполняет файлы журнала — по блоку «## с. N» на лист.")
    return 0


def _report(args) -> int:
    journal = journals.load(args.work_dir)
    if journal.problems:
        if args.json:
            _text, data = build_report.build(args.work_dir, journal)
            print(json.dumps(data, ensure_ascii=False, indent=1))
        else:
            listed = journals.write_problems(args.work_dir, journal.problems)
            count = len(journal.problems)
            print(f"Журнал не полон — {count} {plural(count, 'замечание', 'замечания', 'замечаний')} к нему. "
                  f"Отчёт не собран. Все замечания: {listed}", file=sys.stderr)
            for problem in journal.problems[:journals.SHOWN]:
                print(f"  {problem}", file=sys.stderr)
            if count > journals.SHOWN:
                print(f"  … и ещё {count - journals.SHOWN} — в файле.", file=sys.stderr)
            print("Допишите журнал (формат — в начале каждого его файла) и повторите команду.",
                  file=sys.stderr)
        return 1
    journals.drop_problems(args.work_dir)
    text, data = build_report.build(args.work_dir, journal)
    if args.json:
        print(json.dumps(data, ensure_ascii=False, indent=1))
        return 0
    target = Path(args.out) if args.out else Path(args.work_dir) / REPORT_NAME
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(text, encoding="utf-8")
    looked = sum(1 for page in journal.pages if journal.looked.get(page))
    print(f"Отчёт: {target} — грубых {len(data['major'])}, мелких {len(data['minor'])}; листов описано "
          f"{len(journal.pages)}, картинки смотрелись на {looked}; правил не проверено "
          f"{len({one['rule'] for one in data['unverified']})}.")
    return 0


def _doctor(args) -> int:
    facts = doctor.measure()
    for item in doctor.items(facts):
        print(item.line if item.good else f"Замечание: {item.line}")
    print(f"Итог: {doctor.summary(facts)}")
    return 0


def _rows(text: str) -> tuple[int, int]:
    first, _, last = text.partition("-")
    if not (first.strip().isdigit() and (last.strip().isdigit() or not last.strip())):
        raise extraction.WorkError(f"--rows: номера строк паспорта через дефис, например 5-8 (а не «{text}»)")
    a = int(first)
    b = int(last) if last.strip() else a
    if a > b:
        raise extraction.WorkError(f"--rows: первая строка не больше последней (а не «{text}»)")
    return a, b


def _box(text: str) -> tuple[float, float, float, float]:
    parts = [v.strip() for v in text.replace(";", ",").split(",")]
    try:
        if len(parts) != 4:
            raise ValueError
        return tuple(float(v) for v in parts)  # type: ignore[return-value]
    except ValueError:
        raise extraction.WorkError(f"--box: четыре числа через запятую, от левого верхнего угла листа: "
                                   f"X0,Y0,X1,Y1 (а не «{text}»)") from None
