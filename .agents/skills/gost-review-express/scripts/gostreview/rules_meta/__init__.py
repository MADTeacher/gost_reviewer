"""The rule book of the skill: the base of the rules (``base.py``), where every rule is
looked at (``looked.py``) — and here, the functions the rest of the package reads them through.

``places`` names the places of a page from what ``extract`` wrote of it into work.json;
``looked_here`` gives the rules looked at on a page; ``trace_rule`` maps a sign found by
search to its rule; ``without`` says why a rule cannot be checked in a given work;
``severity`` — how grave a breach of a rule is in a work of the given kind; ``kind_of`` reads
the kind of the work as the journal writes it. ``rules_markdown`` and ``checklist_markdown``
write the tables of ``references/rules.md`` and ``references/page_checklist.md`` — the same
data as the one who checks reads it.
"""
from __future__ import annotations

import re

from .base import B, E, EXPRESS, G, GEN, GROUPS, LAYERS, M, R, RULES, T, U, _rule
from .looked import (CHECKLIST, DECISIONS, DECISIONS_OF_THE_WORK, KIND_WORDS, LOOK, NO_KIND,
                     NUMBERS, PLACES, TRACE_RULES, TRACED, WORK, _of, ids)
from ..spec import kind_spec, kinds_markdown, load


def rules_markdown(spec: dict | None = None) -> str:
    """The rule table for references/rules.md and the ``--rules`` command."""
    out = ["# Правила проверки оформления", "",
           "Каждое замечание в отчёте ссылается на идентификатор правила из этой таблицы. "
           "Грубые нарушения — те, за которые нормоконтроль возвращает работу; мелкие — "
           "неточности. Серьёзность в таблицах — базовая; для лабораторных и практических "
           "работ часть правил мягче (первая таблица). Где какое правило смотрят — в "
           "`page_checklist.md`.", ""]
    out += [kinds_markdown(spec or load()).rstrip(), ""]
    for code, title in GROUPS:
        out += [f"## {code}. {title}", "", "| ID | Серьёзность | Проверка | Требование | Источник |",
                "|---|---|---|---|---|"]
        for rid, r in RULES.items():
            if r["group"] != code:
                continue
            sev = "грубое" if r["sev"] == "major" else "мелкое"
            cells = [rid, sev, r["title"], r["req"], "; ".join(r["src"])]
            out.append("| " + " | ".join(c.replace("|", "/").replace("\n", " ") for c in cells) + " |")
        out.append("")
    notes = [(rid, r["note"]) for rid, r in RULES.items() if r["note"]]
    if notes:
        out += ["## Расхождения между источниками", ""]
        out += [f"- **{rid}**: {note}" for rid, note in notes]
        out.append("")
    out += ["## Решения, не зафиксированные в источниках", "",
            "Источники этого не задают — выбор сделан при создании навыка и подлежит проверке "
            "преподавателем. Решения о листах стоят и в чек-листе, под таблицами разделов этих "
            "листов.", ""]
    for title, lines in DECISIONS.items():
        out += [f"**{title}:**", ""] + [f"- {line}" for line in lines] + [""]
    out += [f"- {line}" for line in DECISIONS_OF_THE_WORK] + [""]
    return "\n".join(out)


def trace_rule(name: str) -> str | None:
    """The rule a sign found by search may break; a sign of the template comes with its name
    after a colon («заглушка шаблона: год»)."""
    return TRACE_RULES.get(name) or next((rule for key, rule in TRACE_RULES.items()
                                           if name.startswith(key + ":")), None)


def places(profile: dict) -> list[str]:
    """The places of a page — which rules are looked at on it. ``profile`` is what ``extract``
    wrote of the page into work.json."""
    out = ["title"] if profile["front"] and profile["page"] == 1 else ["front" if profile["front"] else "page"]
    if profile["blank"]:
        out.append("blank")
    elif profile["rendered"] and profile["page"] != 1:     # a number is seen on a rendered page only
        out.append("number" if profile["number"] else "nonumber")
    if profile["front"]:                                   # the title sheet, the assignment, the abstract:
        return out                                         # no text of the work on them
    for place, flag in (("text", "text"), ("struct", "struct"), ("heading", "headings"), ("toc", "toc"),
                        ("figure", "pictures"), ("figcap", "fig_captions"), ("formula", "formulas"),
                        ("appendix", "appendix"), ("sources", "sources"), ("listing", "listing"),
                        ("list", "lists"), ("note", "notes"), ("terms", "terms")):
        if profile.get(flag):
            out.append(place)
    if profile["tables"] or profile["cells"] or profile["tab_captions"]:
        out.append("table")
    if profile["part"]:
        out.append("part")
    if "listing" in out and profile.get("label", "").startswith("приложение"):
        # a listing in an appendix: its font and its size are not demanded of it
        out[out.index("listing")] = "code"
        if "text" in out and not profile.get("plain"):
            # nothing on the page but headings, the code and tables: of the rules of the text only
            # those of its place on the sheet stay
            out[out.index("text")] = "layout"
    return out


def looked_here(profile: dict) -> list[str]:
    """The rules looked at on the page whose profile ``profile`` is, in the order of the rule
    base: by what the page has, and by the signs search found on it."""
    found: set[str] = set()
    for place in places(profile):
        found.update(PLACES[place])
    for name in profile.get("traces") or {}:
        rule = trace_rule(name)
        if rule:
            found.add(rule)
    return [rid for rid in RULES if rid in found]


def without(rid: str, docx: bool, rendered: bool) -> str | None:
    """Why ``rid`` cannot be checked in this work — None when it can. A rule of the file cannot
    be checked without a Word file; a rule of the layout, without rendered pages. (Whether the
    picture of a page was looked at is known from the journal of the page itself.)"""
    need = RULES[rid]["layers"]
    if need == "docx" and not docx:
        return "нужно прочитать файл .docx: внутреннего состояния файла здесь нет"
    if need == "pdf" and not rendered:
        return "листы не отрендерены: их не измерить"
    return None


def severity(rid: str, kind: str | None = None) -> str:
    """How grave a breach of ``rid`` is in a work of kind ``kind``: ``major`` — the work is sent
    back for it, ``minor`` — an inaccuracy. The base is that of the rule; a laboratory or a
    practice report is judged softer where the specification says so; when the kind is not
    known, the look and the placing of the headings of the parts are an inaccuracy."""
    base = RULES[rid]["sev"]
    if not kind:
        return "minor" if rid in ("HD-01", "HD-02", "HD-03", "HD-11") else base
    info = kind_spec(load(), kind)
    if rid in ("ST-01", "ST-05"):
        return "major" if info.get("required_parts") else "minor"
    if rid == "ST-02":
        return info.get("sources", base)
    if rid == "ST-03":
        return info.get("toc_missing", "major") if info.get("toc") != "always" else "major"
    if rid in ("HD-01", "HD-02", "HD-03"):
        return info.get("struct_style", base)
    if rid == "HD-11" and info.get("new_page"):
        return info["new_page"].get("sev", base)
    return base


def kind_of(word: str) -> str | None:
    """The kind of the work as the journal writes it («ВКР», «курсовая», «practice»,
    «лабораторная»): ``thesis``, ``course``, ``practice``, ``lab`` — or None when it is not known."""
    text = " ".join(word.strip().lower().split())
    if not text or text in ("-", "—", "?", "нет") or any(text.startswith(start) for start in NO_KIND):
        return None
    for kind, words in KIND_WORDS.items():
        if any(re.search(r"\b" + part, text) for part in words):
            return kind
    raise ValueError(f"вид работы записан непонятно: «{word.strip()}» — напишите ВКР, курсовая, "
                     f"практическая или лабораторная работа (thesis, course, practice, lab) либо «неизвестен»")


def checklist_markdown() -> str:
    """``references/page_checklist.md``: what is looked at on a page and where — for the one who
    checks, page by page. Every rule of the base stands in it, under the place it belongs to;
    the requirement with the clause of the GOST is in ``rules.md``, by the number of the rule."""
    out = ["# Чек-лист проверки листа", "",
           "Скрипт измеряет и ищет, а решает проверяющий — по каждому листу отдельно: паспорт "
           "листа говорит, что на нём измерено, картинка листа — как он выглядит. Чек-лист "
           "говорит, какие правила на каком листе смотрят, где читать и что там должно быть.", "",
           "## Числа, которые считаются верными", "",
           "| Что | Норма | Допуск |", "|---|---|---|"]
    out += [f"| {what} | {norm} | {tolerance} |" for what, norm, tolerance in NUMBERS]
    out += ["",
            "В паспорте «слева» и «справа» — расстояния строки от краёв текста работы в см: у полной "
            "строки «справа» около 0; у первой строки абзаца «слева» — абзацный отступ, у остальных "
            "строк — 0. «сверху, см» — расстояние от верхнего края листа. Графа «абз.» связывает "
            "строку с абзацем файла: ¶N — первая строка абзаца, ″ — его продолжение. Как читать "
            "паспорт — в `passport.md`.", "",
            "## Как решать", "",
            "1. Откройте паспорт листа и его картинку. Идите по тем разделам чек-листа, что есть на "
            "этом листе, — их перечисляют строка «Что есть на листе» паспорта и строка «Правила:» "
            "журнала.",
            "2. Сначала — числа паспорта, потом — то, что числами не берётся: читается ли текст на "
            "рисунке, наезжает ли что-то, на месте ли изображение.",
            "3. «В порядке» пишите только тому, что вы действительно посмотрели на этом листе. "
            "Картинку не смотрели — напишите об этом в строке «картинка:» и не отмечайте правила "
            "«на картинке».",
            "4. Правило нарушено — «замечание» с местом и тем, что не так. Правило к этому листу не "
            "относится, а журнал его называет — «неприменимо» с причиной. Смотреть не смогли — "
            "«не проверено» с причиной.",
            "5. Смотрели, но не уверены, нарушение это или нет, — «под вопросом» с тем, что смущает: "
            "решает преподаватель. Наблюдение, которое к правилу не относится, — «заметка».", ""]
    for title, intro, rules in CHECKLIST:
        out += [f"## {title}", ""]
        if intro:
            out += [intro, ""]
        if rules is not None:
            out += _table(rules)
        elif title.startswith("Признаки"):
            out += ["| Знак | Правило | Где смотреть | Что должно быть |", "|---|---|---|---|"]
            for rid in TRACED:
                signs = "; ".join(f"«{name}»" for name, rule in TRACE_RULES.items() if rule == rid)
                where, what = LOOK[rid]
                out.append(f"| {signs} | **{rid}** — {RULES[rid]['req']} | {where} | {what} |")
            out.append("")
        if title in DECISIONS:
            out += [f"- {line}" for line in DECISIONS[title]] + [""]
    out += ["## Вся работа", "",
            "Эти правила смотрят один раз по `document.md` (и по паспортам там, где названы листы) — "
            "после того, как пройдены все листы.", ""]
    out += _table([rid for rid in RULES if rid in WORK])
    return "\n".join(out).rstrip() + "\n"


def _table(these: list[str]) -> list[str]:
    out = ["| ID | Надо | Где смотреть | Что должно быть |", "|---|---|---|---|"]
    for rid in these:
        where, what = LOOK[rid]
        out.append(f"| **{rid}** | {RULES[rid]['req']} | {where} | {what} |")
    return out + [""]
