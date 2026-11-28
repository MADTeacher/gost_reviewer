"""The report the teacher reads: Russian Markdown built from the findings.

The report is complete by itself — an agent hands it over or writes it to a
file without having to interpret anything else. Findings are grouped by rule,
every rule says what is required and where the requirement comes from.
"""
from __future__ import annotations

import re

from .findings import Ctx, plural
from .rules_meta import RULES
from .word_usage import word_usage

EXAMPLES = 3                 # findings shown per rule before «и ещё N»
KIND_SOURCE = {"title": "по титульному листу", "text": "по тексту — титульного листа нет",
               "argument": "задан параметром --kind"}
VERDICT_MARK = {"да": "да", "частично": "частично", "нет": "**нет**", "—": "—"}
VISUAL_NOTE = ("то, что видно только глазом (читаемость, обрезанные таблицы, наложение рисунка на текст), "
               "— изображения страниц не строились: запустите с --png")
_PATH_ONLY = re.compile(r"^с\. (?:~?\d+|\?)(?:, |$)")     # the page is printed apart from the place


def _page(finding) -> str:
    if not finding.page:
        return "с. ?"
    return f"с. {finding.page}" if finding.page_exact else f"с. ~{finding.page}"


def _place(item) -> str:
    """«с. 12, раздел 2.1 «Название»»; ``~`` marks a page that is only estimated."""
    path = _PATH_ONLY.sub("", item.where, count=1)
    return ", ".join(part for part in (_page(item) if item.page else "", path) if part)


def _rule_block(rule: str, items: list) -> list[str]:
    info = RULES[rule]
    sources = f" *({'; '.join(info['src'])})*" if info["src"] else ""
    out = [f"### {rule}. {info['title']} — {len(items)}", "",
           f"- **Надо:** {info['req']}{sources}",
           f"- **Как исправить:** {info['fix']}"]
    for item in items[:EXAMPLES]:
        quote = f" — «{item.quote}»" if item.quote and item.quote not in item.message else ""
        place = _place(item)
        out.append(f"- **{place}** — {item.message}{quote}" if place else f"- {item.message}{quote}")
    if len(items) > EXAMPLES:
        rest, seen = [], set()
        for item in items[EXAMPLES:]:
            page = _page(item)
            if page not in seen:
                seen.add(page)
                rest.append(page)
        out.append(f"- и ещё {len(items) - EXAMPLES}: " + ", ".join(rest[:10])
                   + ("…" if len(rest) > 10 else ""))
    out.append("")
    return out


def _findings(ctx: Ctx, major: bool) -> list[str]:
    by_rule: dict[str, list] = {}
    for item in ctx.find.unique():
        if (item.severity == "major") == major:
            by_rule.setdefault(item.rule, []).append(item)
    order = {rule: index for index, rule in enumerate(RULES)}
    out: list[str] = []
    for rule in sorted(by_rule, key=order.get):
        out += _rule_block(rule, by_rule[rule])
    return out


def _word_section(ctx: Ctx) -> list[str]:
    out = ["## Использование средств Word", ""]
    if not ctx.doc.has_docx:
        return out + ["Файл — не документ Word: по нему не видно, какими средствами сделана работа. "
                      "Этот раздел заполняется, когда есть исходный файл .docx.", ""]
    out += ["| № | Средство | Использовано | Что видно |", "|---|---|---|---|"]
    for row in word_usage(ctx):
        if row["verdict"] == "—" and not row["comment"]:
            continue                      # nothing in the work to judge this by
        out.append(f"| {row['id']} | {row['title']} | {VERDICT_MARK.get(row['verdict'], row['verdict'])} "
                   f"| {row['comment']} |")
    out += ["", "Строки, которых нет в таблице, — средства, которых в работе нет совсем (например, формул).", ""]
    return out


def _unchecked(ctx: Ctx, images) -> list[str]:
    by_reason: dict[str, list[str]] = {}
    for rule, why in ctx.find.unchecked.items():
        by_reason.setdefault(why, []).append(rule)
    out = []
    for why, rules in by_reason.items():
        ids = ", ".join(rules[:14]) + (f" и ещё {len(rules) - 14}" if len(rules) > 14 else "")
        out.append(f"- {why} — {ids}")
    if not images:
        out.append(f"- {VISUAL_NOTE}")
    return out


def look_pages(ctx: Ctx, limit: int = 12) -> list[int]:
    """Pages worth looking at with the eye: the title, the contents, where parts and sections begin,
    pages with pictures and tables, the last page."""
    doc = ctx.doc
    if not doc.pages:
        return []
    wanted = {1, doc.pages}
    for block in ctx.structs + ctx.headings + ctx.toc_entries:
        if block.page:
            wanted.add(block.page)
    for block in doc.blocks:
        if (block.images or block.in_table) and block.page:
            wanted.add(block.page)
    if doc.kind == "thesis":
        wanted.add(2)
    pages = sorted(page for page in wanted if 1 <= page <= doc.pages)
    if len(pages) <= limit:
        return pages
    step = (len(pages) - 1) / (limit - 1)
    return sorted({pages[round(i * step)] for i in range(limit - 1)} | {pages[-1]})


def build_report(ctx: Ctx, meta: dict) -> str:
    """``meta``: name, kind, kind_label, kind_source, fmt, pages, strict, typography, images (dir or
    None), images_temp, notes."""
    items = ctx.find.unique()
    major = sum(1 for item in items if item.severity == "major")
    minor = len(items) - major
    unchecked = _unchecked(ctx, meta.get("images"))
    source = f" ({KIND_SOURCE[meta['kind_source']]})" if meta.get("kind") and meta["kind_source"] \
        in KIND_SOURCE else ""
    out = [f"# Проверка оформления: {meta['name']}", "",
           f"- **Вид работы:** {meta['kind_label']}{source}",
           f"- **Файл:** {meta['fmt']}",
           f"- **Объём:** {meta['pages']}",
           f"- **Режим:** {'строгий' if meta['strict'] else 'обычный'}"
           + ("" if meta["typography"] else ", без проверки шрифтовых мелочей (тире, пробелы, знаки)"),
           f"- **Итог:** грубых нарушений — {major}, мелких замечаний — {minor}"
           + (f"; не проверено — {len(ctx.find.unchecked)} {plural(len(ctx.find.unchecked), 'правило', 'правила', 'правил')}"
              if unchecked else ""), ""]
    out += [f"## Грубые нарушения ({major})", ""]
    out += _findings(ctx, True) or ["Не найдены.", ""]
    out += [f"## Мелкие замечания ({minor})", ""]
    out += _findings(ctx, False) or ["Не найдены.", ""]
    out += _word_section(ctx)
    if unchecked:
        out += ["## Что не проверено", ""] + unchecked + [""]
    if meta.get("images"):
        pages = look_pages(ctx)
        out += ["## Визуальная проверка", "",
                f"Изображения страниц: `{meta['images']}` (page-NN.png)."
                + (" Это временный каталог — удалите его, когда проверка закончена."
                   if meta.get("images_temp") else "")
                + (" Начните с страниц: " + ", ".join(str(p) for p in pages) + "." if pages else ""),
                "Смотрите по чек-листу `references/visual_checklist.md`; всё, что увидите сами, "
                "добавьте к отчёту отдельным пунктом с номером страницы.", ""]
    notes = list(ctx.find.notes) + list(meta.get("notes") or [])
    if notes:
        out += ["## Примечания", ""] + [f"- {note}" for note in notes] + [""]
    return "\n".join(out).rstrip() + "\n"
