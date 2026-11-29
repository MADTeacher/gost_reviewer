"""The report of the work: what the journal says, put in the order the teacher reads it.

Nothing is judged here. A finding is in the report because the one who checked wrote it down;
the rule base gives it its name, its requirement and its gravity; the journal gives it its
places. What was not checked is written down too, with its reason — it must not look checked.
"""
from __future__ import annotations

import re
from pathlib import Path

from .extract import DOCUMENT, read_work
from .journal import DOUBT, EVERYWHERE, FINDING, NA, OK, UNVERIFIED, Journal, said_pages, short
from .rules_meta import RULES, WORK as WORK_RULES, looked_here, severity
from .spec import kind_spec, load
from .textutil import pages_word, plural, span

REPORT = "report.md"
LONG = 12                    # a list of pages longer than this is told in words, not page by page


def build(work_dir, journal: Journal) -> tuple[str, dict]:
    """``(Markdown, data)`` of the report of the work in ``work_dir`` as its ``journal`` tells it."""
    data = read_work(work_dir)
    profiles = {int(page): profile for page, profile in (data.get("profile") or {}).items()}
    pages = journal.pages
    kind = journal.kind
    label = (kind_spec(load(), kind).get("label") or kind) if kind else None
    seen: list = []
    written: set = set()
    for finding in journal.findings:                       # the same line in two files is one finding
        key = (finding.rule, finding.page, finding.where, finding.what, finding.quote)
        if key not in written:
            written.add(key)
            seen.append(finding)
    major = [f for f in seen if severity(f.rule, kind) == "major"]
    minor = [f for f in seen if severity(f.rule, kind) != "major"]
    unverified = [(page, rule) for (page, rule), status in journal.marks.items() if status == UNVERIFIED]
    unverified.sort(key=lambda item: (list(RULES).index(item[1]), item[0] is not None, item[0] or 0))
    # a doubt that a heavier word — a finding, «неприменимо», «не проверено» — has replaced is moot
    doubts = [d for d in _once(journal.doubts) if journal.status(d[0], d[1]) == DOUBT]
    looked = [page for page in pages if journal.looked.get(page)]
    pictures = bool(data.get("images"))

    out = [f"# Отчёт: {data.get('source') or Path(work_dir).name}", ""]
    out += [f"- **Работа:** {data.get('source') or '?'} — {_pages(data)}.",
            f"- **Вид работы:** {label or 'не определён'}" + (
                f" ({journal.kind_source})." if label else " — грубое и мелкое считается по общим правилам."),
            f"- **Проверено:** листов описано — {len(pages)}; картинки листов смотрелись — "
            f"{len(looked)} из {len(pages) if pictures else 0}" + ("" if pictures else " (картинок нет)") + ".",
            f"- **Замечания:** грубых — {len(major)}, мелких — {len(minor)}; под вопросом — правил "
            f"{len({rule for _page, rule, _what in doubts})}; заметок вне правил — "
            f"{len(journal.notes)}; правил не проверено — {len({rule for _page, rule in unverified})}."]
    run = data.get("express")
    if isinstance(run, dict):
        audit = run.get("audit") or []
        out.append("- **Режим:** экспресс — измеримое решено кодом по паспортам листов; зрительное "
                   "взято кропами (" + str(run.get("crops") or 0) + " шт.) и аудитом "
                   + ("с. " + ", с. ".join(str(p) for p in audit) if audit else "без листов")
                   + f" (зерно {run.get('seed')}); полная листовая проверка — навык gost-review.")
    out.append("")
    out += _findings("Грубые нарушения", major)
    out += _findings("Мелкие замечания", minor)
    out += _doubts(doubts)
    out += ["## Заметки вне правил", ""]
    out += [f"- {'вся работа' if page is None else 'с. ' + str(page)} — {text}"
            for page, text, _at in journal.notes] or ["Ничего."]
    out += ["", "## Что не проверено", ""]
    out += _unverified(journal, unverified) or ["Проверено всё, что в этой работе можно проверить."]
    out.append("")
    facts = _file_facts(work_dir)
    if facts:
        out.append(facts)
    out += _coverage(journal, profiles)
    text = "\n".join(out).rstrip() + "\n"
    rows = _rows(journal, profiles)
    structured = {
        "file": data.get("source"), "kind": kind, "kind_source": journal.kind_source,
        "pages": data.get("pages"), "rendered": data.get("rendered"), "pages_described": len(pages),
        "pictures_looked": len(looked), "major": [_one(f, kind) for f in major],
        "minor": [_one(f, kind) for f in minor],
        "notes": [{"page": page, "text": t} for page, t, _at in journal.notes],
        "doubts": [{"rule": rule, "page": page, "what": what} for page, rule, what in doubts],
        "unverified": [{"rule": rule, "page": page, "why": journal.reasons.get((page, rule), "")}
                       for page, rule in unverified],
        "coverage": [dict(zip(("rule", "where", "ok", "findings", "doubt", "na", "unverified"), row))
                     for row in rows],
        "problems": list(journal.problems),
    }
    return text, structured


def _once(doubts: list) -> list[tuple]:
    """The doubts without the same line twice, in the order they were written: ``[(page, rule, what)]``."""
    out, seen = [], set()
    for page, rule, what, _at in doubts:
        if (page, rule, what) not in seen:
            seen.add((page, rule, what))
            out.append((page, rule, what))
    return out


def _pages(data: dict) -> str:
    n = data.get("pages") or 0
    word = f"{n} {plural(n, 'страница', 'страницы', 'страниц')}"
    if not data.get("rendered"):
        return word + " — приблизительно, по разрывам файла: листы не отрендерены"
    return word + (", листы отрендерены через Word" if data.get("file") else ", PDF прочитан как есть")


def _findings(title: str, items: list) -> list[str]:
    out = [f"## {title}", ""]
    by_rule: dict[str, list] = {}
    for finding in items:
        by_rule.setdefault(finding.rule, []).append(finding)
    for rule in [r for r in RULES if r in by_rule]:
        info = RULES[rule]
        out += [f"### {rule}. {info['title']}", "",
                f"**Надо:** {info['req']} ({'; '.join(info['src'])})", "",
                f"**Как исправить:** {info['fix']}", ""]
        for finding in by_rule[rule]:
            line = f"- {_place(finding)} — {finding.what}"
            if finding.quote:
                line += f" («{finding.quote}»)"
            out.append(line)
        out.append("")
    return out + (["Ничего не найдено.", ""] if not items else [])


def _doubts(doubts: list) -> list[str]:
    """«Под вопросом»: a rule with what was doubted on each page — the one who checked looked and is
    not sure; the teacher decides. «Надо» is here because the decision needs it; «Как исправить» is
    not — nothing is found yet."""
    out = ["## Под вопросом", ""]
    if not doubts:
        return out + ["Ничего.", ""]
    out += ["Смотрели, но не уверены, нарушение это или нет, — решает преподаватель.", ""]
    by_rule: dict[str, list] = {}
    for page, rule, what in doubts:
        by_rule.setdefault(rule, []).append((page, what))
    for rule in [r for r in RULES if r in by_rule]:
        info = RULES[rule]
        out += [f"### {rule}. {info['title']}", "",
                f"**Надо:** {info['req']} ({'; '.join(info['src'])})", ""]
        out += [f"- {'вся работа' if page is None else 'с. ' + str(page)} — {what}" for page, what in by_rule[rule]]
        out.append("")
    return out


_ONLY_PAGE = re.compile(r"(?:(?:с|стр)\.?|страница)\s*\d+", re.I)     # a place that is a page number and nothing more


def _place(finding) -> str:
    """Where a finding is, for the line of the report: «с. 5», «с. 5, ¶4», «с. 5, стр. 3–12» — or
    «вся работа»; said of the whole work with its pages named, «стр. 9–12»."""
    where = " ".join((finding.where or "").split())
    if finding.page is None:
        return where if where and where.lower() not in EVERYWHERE else "вся работа"
    if not where or where.lower() in EVERYWHERE:
        return f"с. {finding.page}"
    if _ONLY_PAGE.fullmatch(where) and said_pages(where) == [finding.page]:
        return f"с. {finding.page}"            # the page is named already
    return f"с. {finding.page}, {where}"


def _one(finding, kind: str | None) -> dict:
    return {"rule": finding.rule, "severity": severity(finding.rule, kind), "title": RULES[finding.rule]["title"],
            "page": finding.page, "where": finding.where, "what": finding.what, "quote": finding.quote}


def _unverified(journal: Journal, unverified: list) -> list[str]:
    """A line per reason and set of pages: «**FIG-13, FIG-14** (с. 12, 15) — картинка листа не
    смотрелась — …»; rules with the same pages on one line."""
    by_why: dict[str, dict[str, set]] = {}
    for page, rule in unverified:
        by_why.setdefault(journal.reasons.get((page, rule), "причина не названа"), {}).setdefault(rule, set()).add(page)
    out = []
    for why, its in by_why.items():
        alike: dict[frozenset, set[str]] = {}
        for rule, pages in its.items():
            alike.setdefault(frozenset(pages), set()).add(rule)
        for these, rules in sorted(alike.items(), key=lambda item: (None not in item[0], sorted(item[0]))):
            place = "" if these == {None} else f" ({pages_word(sorted(these))})"
            out.append(f"- **{short([r for r in RULES if r in rules])}**{place} — {why}")
    return out


def _file_facts(work_dir) -> str:
    """The part of document.md that tells what the Word file declares — as a reference."""
    try:
        document = (Path(work_dir) / DOCUMENT).read_text(encoding="utf-8")
    except (OSError, ValueError):
        return ""
    found = re.search(r"^## Файл Word\n(.*?)(?=^## |\Z)", document, re.S | re.M)
    if not found:
        return ""
    body = re.sub(r"^### ", "#### ", found.group(1).strip(), flags=re.M)
    return "## Что задано в файле (справочно)\n\n" + body


def _word(these: set, universe: set) -> str:
    """A list of pages in words: «все (74)», «с. 3, 5–9», «все, кроме с. 12, 15», «40 из 74 листов».
    ``None`` — the whole work — is not a page; one page of one is named, not «все (1)»."""
    these = {page for page in these if page is not None}
    universe = {page for page in universe if page is not None}
    if not these:
        return "—"
    ordered = sorted(these)
    if len(ordered) == 1:
        return f"с. {ordered[0]}"
    if universe and these == universe:
        return f"все ({len(these)})"
    rest = universe - these
    if 0 < len(rest) <= 4 and len(these) > LONG:
        return "все, кроме " + pages_word(sorted(rest))
    ordered = sorted(these)
    return f"с. {span(ordered)}" if len(ordered) <= LONG else f"{len(ordered)} из {len(universe)} листов"


def _rows(journal: Journal, profiles: dict) -> list[tuple]:
    """One line per rule: where it is looked at, and how it stands on the pages."""
    rows = []
    for rule in RULES:
        whole = rule in WORK_RULES
        universe = set() if whole else {page for page, profile in profiles.items() if rule in looked_here(profile)}
        column = {}
        for status in (OK, FINDING, DOUBT, NA, UNVERIFIED):
            pages_ = {page for (page, r), value in journal.marks.items() if r == rule and value == status}
            column[status] = ("вся работа" if pages_ else "—") if whole else _word(pages_, universe)
        rows.append((rule, "вся работа" if whole else _word(universe, universe),
                     column[OK], column[FINDING], column[DOUBT], column[NA], column[UNVERIFIED]))
    return rows


def _coverage(journal: Journal, profiles: dict) -> list[str]:
    out = ["## Приложение. Что и где проверено", "",
           "| Правило | Где смотрится | В порядке | Замечания | Под вопросом | Неприменимо | Не проверено |",
           "|---|---|---|---|---|---|---|"]
    for rule, where, ok, found, doubt, na, lost in _rows(journal, profiles):
        out.append(f"| {rule} | {where} | {ok} | {found} | {doubt} | {na} | {lost} |")
    return out + [""]
