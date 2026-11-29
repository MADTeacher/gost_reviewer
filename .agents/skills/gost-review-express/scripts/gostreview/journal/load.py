"""The journals of a work directory read and weighed (``load``): what is written there, what
is wrong with it (``problems``), and how every rule of every page stands.
"""
from __future__ import annotations

from pathlib import Path

from ..extract import WorkError, read_work
from .model import (
        DOUBT, FINDING, Finding, JOURNAL, Journal, NA, OK, SAID, UNVERIFIED, WHOLE, short)
from .parse import EVERYWHERE, LOOKED_WORDS, because, parse, rules_in, said_pages
from ..rules_meta import RULES, WORK as WORK_RULES, kind_of, looked_here, without
from ..textutil import plural


def load(work_dir) -> Journal:
    """The journals of a work directory read and weighed: what is written there, and what is wrong
    with it (``problems``). Raises ``WorkError`` when there is no journal at all."""
    data = read_work(work_dir)
    profiles = {int(page): profile for page, profile in (data.get("profile") or {}).items()}
    pages = sorted(profiles)
    docx, rendered = data.get("file") is not None, bool(data.get("rendered"))
    pictures = bool(data.get("images"))
    journal = Journal(pages, rendered)
    problems = journal.problems
    folder = Path(work_dir) / JOURNAL
    files = sorted(folder.glob("*.md")) if folder.is_dir() else []
    if not files:
        raise WorkError(f"в «{work_dir}» нет журнала: каталог {JOURNAL}/ пуст или его нет. Его начинает команда "
                        f"journal, заполняет тот, кто проверяет листы.")
    entries: list[tuple[str, object, str, str]] = []
    for path in files:
        try:
            text = path.read_text(encoding="utf-8")
        except (OSError, ValueError) as exc:
            problems.append(f"{JOURNAL}/{path.name}: файл не читается ({exc})")
            continue
        got, wrong = parse(text, path.name)
        entries += got
        problems += wrong

    # ---- the blocks: one for every page, one for the whole work ---------------------------------
    blocks: dict[object, list[str]] = {}
    for at, block, key, _value in entries:
        if key == "block":
            blocks.setdefault(block, []).append(at)
    for block, where in blocks.items():
        if block != WHOLE and block not in profiles:
            problems.append(f"{where[0]}: в работе {len(pages)} {plural(len(pages), 'лист', 'листа', 'листов')} — "
                            f"листа {block} в ней нет")
        elif len(where) > 1:
            problems.append(f"{'вся работа' if block == WHOLE else 'с. ' + str(block)} описано дважды: "
                            + ", ".join(where))
    page_at = {page: where[0] for page, where in blocks.items() if page != WHOLE}
    whole_at = blocks.get(WHOLE, [None])[0]
    for page in pages:
        if page not in page_at:
            problems.append(f"нет блока «## с. {page}» — лист не описан (его начинает команда journal)")

    # ---- the lines --------------------------------------------------------------------------------
    kind_said: list[tuple[str, str]] = []
    lines: list[tuple[str, object, str, str]] = []            # of the pages and of the work, after the pictures
    for at, block, key, value in entries:
        if key == "block":
            continue
        if key == "kind":
            if block != WHOLE:
                problems.append(f"{at}: вид работы пишут в блоке «## вся работа»")
            kind_said.append((at, value))
        elif key == "picture":
            if block == WHOLE:
                problems.append(f"{at}: «картинка:» пишут в блоке листа, а не всей работы")
                continue
            reason = because(value)[1]
            if value.lower().startswith("не"):
                journal.looked[block], journal.why_not[block] = False, reason or "картинка не смотрелась"
            elif not pictures:
                problems.append(f"{at}: картинки листов не построены — смотреть было нечего; уберите строку")
            elif value.lower().startswith(LOOKED_WORDS):
                journal.looked[block] = True
            else:
                problems.append(f"{at}: «картинка:» — напишите «смотрел» или «не смотрел — причина» "
                                f"(а не «{value}»)")
        else:
            lines.append((at, block, key, value))
    for page in pages:
        if pictures and page not in journal.looked:
            problems.append(f"{page_at.get(page, f'нет блока «## с. {page}»')}: нет строки «картинка: смотрел» "
                            f"или «картинка: не смотрел — причина»")

    def uncheckable(page: int | None, rule: str) -> str | None:
        """Why the rule cannot be checked here — None when it can."""
        why = without(rule, docx, rendered)
        if why is None and RULES[rule]["layers"] == "eye":
            if not pictures:
                why = "картинки листов не построены"
            elif page is None or not journal.looked.get(page):
                why = "картинка листа не смотрелась — " + (
                    journal.why_not.get(page, "причина не названа") if page is not None else "")
        return why

    for at, block, key, value in lines:
        page = None if block == WHOLE else block
        if key == "note":
            journal.notes.append((page, value, at))
            continue
        if key == "finding":
            parts = [part.strip() for part in value.split("|")]
            if len(parts) < 3 or not all(parts[:3]):
                problems.append(f"{at}: замечание пишут так: ID | где | что не так (| «цитата») — а здесь "
                                f"{len(parts)} {plural(len(parts), 'часть', 'части', 'частей')}")
                continue
            quote = parts[3].strip(" «»„“”\"'") if len(parts) > 3 and parts[3] else None
            for rule in rules_in(parts[0], at, problems):
                if page is not None and rule in WORK_RULES:
                    # said on a page, a rule of the whole work: it is a word about the whole work
                    journal.findings.append(Finding(rule, parts[1], parts[2], quote, None, at))
                    journal.mark(None, rule, FINDING)
                    continue
                if page is None and rule in WORK_RULES:
                    # said of the whole work, a rule of the whole work: whatever its place names,
                    # the word is about the whole work
                    journal.findings.append(Finding(rule, parts[1], parts[2], quote, None, at))
                    journal.mark(None, rule, FINDING)
                    continue
                if page is None:
                    # said of the whole work, a rule of the pages is spoken of on the pages its place
                    # names — or on every page it is looked at, when the place is «вся работа»
                    named = said_pages(parts[1])
                    if named is None and parts[1].strip().lower() in EVERYWHERE:
                        named = [p for p in pages if rule in looked_here(profiles[p])]
                    if named is None:
                        problems.append(f"{at}: {rule} смотрят на листах — назовите листы в поле «где» "
                                        f"(«стр. 9–12», «листы 9, 12») или напишите «вся работа»")
                        continue
                    journal.findings.append(Finding(rule, parts[1], parts[2], quote, None, at))
                    for one in named:
                        if one not in profiles:
                            problems.append(f"{at}: листа {one} в работе нет (в ней {len(pages)})")
                            continue
                        journal.mark(one, rule, FINDING)
                    continue
                journal.findings.append(Finding(rule, parts[1], parts[2], quote, page, at))
                journal.mark(page, rule, FINDING)
            continue
        if key in (NA, UNVERIFIED, DOUBT):
            listed, reason = because(value)
            if not reason:
                problems.append(f"{at}: нужна причина — «{SAID[key]}: ID — потому что…»")
        else:
            # «в порядке: PG-01, PG-02 — лист 21,0 × 29,7 см»: what follows the list is what confirms
            # it — it is kept with the mark and is not read as numbers of rules
            listed, reason = because(value, colon=True)
        for rule in rules_in(listed, at, problems):
            if page is None and rule not in WORK_RULES:
                problems.append(f"{at}: {rule} смотрят на каждом листе — перенесите в блоки листов «## с. N»")
                continue
            if page is not None and rule in WORK_RULES:
                problems.append(f"{at}: {rule} смотрят по всей работе — перенесите в блок «## вся работа»")
                continue
            why = uncheckable(page, rule)
            if why and key in (OK, DOUBT):
                problems.append(f"{at}: {rule} отмечено «{SAID[key]}», а проверить его здесь нельзя: {why}")
                continue
            journal.mark(page, rule, key, reason)
            if key == DOUBT:
                journal.doubts.append((page, rule, reason, at))

    # ---- what was not spoken of, and what cannot be checked ---------------------------------------
    for page in pages:
        missing = []
        for rule in looked_here(profiles[page]):
            why = uncheckable(page, rule)
            if why:
                if journal.status(page, rule) in (OK, DOUBT):
                    problems.append(f"{page_at.get(page, '?')}: {rule} отмечено «{SAID[journal.status(page, rule)]}», "
                                    f"а проверить его нельзя: {why}")
                    journal.marks.pop((page, rule), None)
                journal.mark(page, rule, UNVERIFIED, why)
            elif journal.status(page, rule) is None:
                missing.append(rule)
        if missing:
            problems.append(f"{page_at.get(page, f'нет блока «## с. {page}»')}: на с. {page} не отмечено: "
                            f"{short(missing)}")
    missing = []
    for rule in WORK_RULES:
        why = uncheckable(None, rule)
        if why:
            if journal.status(None, rule) in (OK, DOUBT):
                problems.append(f"{whole_at or 'нет блока «## вся работа»'}: {rule} отмечено "
                                f"«{SAID[journal.status(None, rule)]}», а проверить его нельзя: {why}")
                journal.marks.pop((None, rule), None)
            journal.mark(None, rule, UNVERIFIED, why)
        elif journal.status(None, rule) is None:
            missing.append(rule)
    if missing:
        problems.append(f"{whole_at or 'нет блока «## вся работа»'}: для всей работы не отмечено: {short(missing)}")

    # ---- the kind of the work ---------------------------------------------------------------------
    if len(kind_said) > 1:
        problems.append("вид работы написан дважды: " + ", ".join(at for at, _value in kind_said))
    if kind_said:
        at, value = kind_said[0]
        try:
            journal.kind, journal.kind_source = kind_of(value), "записан в журнале"
        except ValueError as exc:
            problems.append(f"{at}: {exc}")
    elif data.get("kind"):
        journal.kind, journal.kind_source = data["kind"], "задан при запуске (--kind)"
    else:
        problems.append(f"{whole_at or 'нет блока «## вся работа»'}: не написан вид работы — напишите «вид "
                        f"работы: ВКР / курсовая / практическая / лабораторная / неизвестен»")
    return journal
