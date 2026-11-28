"""Checks that need the pages as they look: margins, page numbers, page breaks.

They run on a PDF model. When a DOCX was rendered to PDF, the DOCX answers the
questions about settings and this module adds only what a page can show: a
heading hyphenated at a line end, a unit torn from its number, a table carried
over without «Продолжение таблицы», a picture beyond the margins.
"""
from __future__ import annotations

import re

from .checks_objects import figure_blocks, size_label
from .checks_text import first_body_page, label, listing
from .findings import Ctx, num, plural
from .rules_meta import RULES
from .textutil import flat

NUMBER_END = re.compile(r"\((\d+(?:\.\d+)*)\)\s*$")
A4 = (21.0, 29.7)
# side of the page, what the rules ask, how much less and how much more than that is tolerated (cm)
MARGIN_SLACK = (("левое", "left", 0.5, 0.5), ("правое", "right", 0.5, 0.7),
                ("верхнее", "top", 0.7, 1.0), ("нижнее", "bottom", 0.7, 2.0))
PLACE = {("верх", "center"): "Номер страницы стоит в верхнем колонтитуле, а нужен в центре нижней "
                             "части листа.",
         ("верх", "left"): "Номер страницы стоит в левом верхнем углу, а нужен в центре нижней части "
                           "листа.",
         ("верх", "right"): "Номер страницы стоит в правом верхнем углу, а нужен в центре нижней части "
                            "листа.",
         ("низ", "left"): "Номер страницы выровнен по левому краю, а нужно по центру.",
         ("низ", "right"): "Номер страницы выровнен по правому краю, а нужно по центру."}


def mark_unchecked(ctx: Ctx) -> None:
    why = ("нужен PDF или DOCX, отрендеренный в PDF: по одному документу Word не видно, "
           "как легли страницы")
    for rule, rule_info in RULES.items():
        if rule_info["layers"] == "pdf":
            ctx.find.skip(rule, why)
    if not ctx.doc.has_docx:          # in a DOCX underlining is read from the runs themselves
        ctx.find.skip("FT-11", "в PDF подчёркивание не отличается от линии: проверьте по изображению "
                               "страницы")


def run(ctx: Ctx, layout: Ctx | None = None) -> None:
    """``layout`` is the context of the PDF model when ``ctx`` describes a DOCX."""
    pages = layout or ctx
    if layout is None:
        check_pages(pages)
        check_page_numbers(pages)
    check_hyphenation(pages)
    check_units(pages)
    check_carry_over(pages)
    check_bounds(pages)
    check_toc_edge(pages)
    check_appendix_top(pages)
    check_empty_pages(pages)
    check_orphans(ctx, pages)


def _page_size(ctx: Ctx, page: int) -> tuple:
    return ctx.doc.pdf.page_sizes.get(page, A4)


# ---- пустые страницы и «оторванные» заголовки ------------------------------------------------
def check_empty_pages(ctx: Ctx) -> None:
    """A page with nothing but its number: a leftover page or section break."""
    pages = ctx.doc.pdf.blank_pages
    if pages and not ctx.doc.pdf.scanned:
        ctx.find.add("PG-05", f"Пустые страницы: {listing(pages)} — удалите лишние разрывы страниц "
                             f"и разделов.", page=pages[0])


def check_orphans(ctx: Ctx, pages: Ctx) -> None:
    """A heading or a caption that stayed the last line of its page, away from what it belongs to.

    Only blocks whose page was read in the rendering (``found``) are compared: one that inherited
    the page of its neighbour would tell nothing. Pictures are taken from the pages themselves:
    there a picture and its caption stand exactly as printed.
    """
    if ctx.doc.pdf.scanned:
        return
    for block in ctx.doc.blocks:
        if not block.found:
            continue
        nxt = ctx.next_content(block)
        if nxt is None or nxt.page == block.page:
            continue
        if block.kind == "heading" and block.level:
            ctx.find.add("HD-19", f"Заголовок {label(block)} — последняя строка страницы, "
                                  f"текст раздела начинается на следующей.", block=block)
        elif block.kind == "caption" and block.caption == "tab":
            ctx.find.add("TAB-10", f"Наименование {label(block)} стоит на другой странице, "
                                   f"чем сама таблица.", block=block)
    for block in pages.doc.blocks:
        if block.kind != "caption" or block.caption != "fig":
            continue
        prev, after = pages.prev_content(block), pages.next_content(block)
        # the caption belongs to the picture right before it — or, when it is typed above the
        # picture, to the one right after it; either way both must be on one page
        above = prev is not None and prev.images and prev.page == block.page
        below = after is not None and after.images and after.page == block.page
        if not above and not below and prev is not None and prev.images:
            ctx.find.add("FIG-12", f"Подпись {label(block)} стоит на другой странице, "
                                   f"чем сам рисунок.", page=block.page, quote=block.visible)


# ---- страница и поля ----------------------------------------------------------------------
def check_pages(ctx: Ctx) -> None:
    info, f, spec = ctx.doc.pdf, ctx.find, ctx.spec
    for page, (wide, high) in sorted(info.page_sizes.items())[:1]:
        where = next((b for b in ctx.doc.blocks if b.page == page), None)
        if high > wide:
            f.add("PG-04", f"Есть альбомные страницы (с. {page}: {num(wide, 1)} × {num(high, 1)} см) — "
                           f"работу печатают в книжной ориентации.", block=where)
        elif wide > A4[0] + 0.4 or high > A4[1] + 0.4:
            f.add("PG-04", f"Формат страницы больше A4 ({num(wide, 1)} × {num(high, 1)} см).", block=where)
        else:
            f.add("PG-01", f"Формат страницы не A4: {num(wide, 1)} × {num(high, 1)} см вместо "
                           f"21 × 29,7 см.", block=where)
    if not info.margins:
        f.skip("PG-02", "слишком мало страниц с текстом: поля не измерить")
        return
    wrong = []
    for side, key, less, more in MARGIN_SLACK:
        value = info.margins.get(key)
        if value is None:
            continue
        want = spec["margins_cm"][key]
        slack = more / 2 if ctx.strict else more
        if value < want - less or value > want + slack:
            wrong.append(f"{side} {num(value, 1)} см вместо {num(want, 1)}")
    if wrong:
        where = next((b for b in ctx.doc.blocks if b.kind != "title"), None)
        f.add("PG-02", "Поля страницы: " + ", ".join(wrong) + ".", block=where)


# ---- нумерация страниц ------------------------------------------------------------------------
def check_page_numbers(ctx: Ctx) -> None:
    info, f, doc = ctx.doc.pdf, ctx.find, ctx.doc
    if info.scanned:
        for rule in ("NUM-01", "NUM-02", "NUM-05", "NUM-06"):
            f.skip(rule, "в PDF нет текстового слоя: номер страницы не распознать")
        return
    shown = {page: value for page, value in info.page_numbers.items() if value is not None}
    first = 2 if any(doc.blocks[i].page == 1 for i in doc.title_blocks) else 1
    small = info.pages <= 3
    if not shown:
        f.add("NUM-01", "Номера страниц не проставлены: ни на одной странице нет номера.",
              page=first_body_page(ctx), sev="minor" if small else None)
        f.skip("NUM-02", "номера страниц не проставлены")
        f.skip("NUM-06", "номера страниц не проставлены")
        return
    if first == 2:
        if 1 in shown:
            f.add("NUM-03", "На титульном листе проставлен номер страницы.", page=1, where="титульный лист")
        if shown.get(2) == 1:
            f.add("NUM-04", "Титульный лист не включён в общую нумерацию: вторая страница — номер 1, "
                            "а должна быть 2.", page=2)
    missing = [page for page in range(first, info.pages + 1) if page not in shown]
    if missing:
        body = first_body_page(ctx) or info.pages + 1
        inside = [page for page in missing if page >= body]
        where = next((b for b in doc.blocks if b.page == missing[0]), None)
        f.add("NUM-05", f"Номер страницы отсутствует на {len(missing)} "
                        f"{plural(len(missing), 'странице', 'страницах', 'страницах')}: "
                        f"{listing(missing)} — нумерация должна быть сквозной.", block=where,
              sev=None if inside else "minor")
    ordered = sorted(shown)
    for before, after in zip(ordered, ordered[1:]):
        if shown[after] != shown[before] + 1 and after == before + 1:
            where = next((b for b in doc.blocks if b.page == after), None)
            f.add("NUM-05", f"Нарушена сквозная нумерация: на странице {after} стоит номер "
                            f"{shown[after]} после {shown[before]}.", block=where)
            break
    if len(shown) >= 2 and info.number_at in PLACE:
        f.add("NUM-02", PLACE[info.number_at], page=first_body_page(ctx))
    if info.number_deco >= max(1, len(shown) // 2):
        where = next((b for b in doc.blocks if b.page == ordered[0] and b.kind != "title"), None)
        f.add("NUM-06", "Номер страницы набран с точкой или отделён чёрточками — его пишут одними "
                        "арабскими цифрами.", block=where)


# ---- переносы слов в заголовках ------------------------------------------------------------------
def check_hyphenation(ctx: Ctx) -> None:
    hyphenated = ctx.doc.facts.get("hyphenated") or ()
    heads = ctx.headings + ctx.structs + [title for _head, title in ctx.appendices if title is not None]
    hit = [b for b in heads if b.idx in hyphenated]
    if hit:
        ctx.find.add("HD-14", f"В {len(hit)} {plural(len(hit), 'заголовке', 'заголовках', 'заголовках')} "
                              f"перенесено слово (переносы в заголовках не допускаются).", block=hit[0])


# ---- единица измерения на другой строке ---------------------------------------------------------------
def check_units(ctx: Ctx) -> None:
    torn = ctx.doc.facts.get("split_units") or ()
    hit = [b for b in ctx.prose if b.idx in torn and b.kind != "note"]
    if hit:
        ctx.find.add("TYP-05", f"Единица измерения оторвана от числа при переносе строки "
                               f"({len(hit)} {plural(len(hit), 'случай', 'случая', 'случаев')}).",
                     block=hit[0])


# ---- таблица, перенесённая на другую страницу ------------------------------------------------------------
def check_carry_over(ctx: Ctx) -> None:
    doc, f = ctx.doc, ctx.find
    for part in doc.facts.get("table_parts", []):
        first = doc.blocks[part["first_block"]]
        record = next((t for t in ctx.tables if t["id"] == part["record"]), None)
        if record is not None and record.get("listing"):
            continue
        if ctx.caption_before(first) is not None:
            continue
        f.add("TAB-06", f"Таблица перенесена на страницу {first.page} без строки «Продолжение таблицы "
                        f"N» над перенесённой частью.", block=first)
        head = [flat(t) for t in record["first_row"] if t] if record else []
        top = [b.visible for b in doc.blocks[part["first_block"]:part["last_block"] + 1] if b.row == 0]
        if head and record["rows"] >= 10 and sum(1 for h in head if h in [flat(t) for t in top]) \
                < max(1, len(head) // 2):
            f.add("TAB-07", "При переносе таблицы на другую страницу заголовки граф не повторены.",
                  block=first)


# ---- рисунки и текст за полями -------------------------------------------------------------------------------
def check_bounds(ctx: Ctx) -> None:
    info, f = ctx.doc.pdf, ctx.find
    if info.overflow >= 3:
        f.notes.append(f"{info.overflow} строк текста выходят за правое поле (длинные ссылки или "
                       f"формулы, которые не перенесли).")
    if not info.margins:
        return
    left, right = info.margins["left"], info.margins["right"]
    for block, pics in figure_blocks(ctx):
        wide, high = _page_size(ctx, block.page)
        for pic in pics:
            if pic.x0 is None:
                continue
            beyond = []
            if pic.x0 < left - 0.4:
                beyond.append("выходит в левое поле")
            if pic.x1 > wide - right + 0.4:
                beyond.append("выходит в правое поле")
            if pic.y0 < 0.5 or pic.y1 > high - 0.5:
                beyond.append("выходит за верхний или нижний край")
            if beyond:
                f.add("FIG-09", f"Изображение {num(pic.width_cm, 1)} × {num(pic.height_cm, 1)} см "
                                f"{' и '.join(beyond)} — ширина текста здесь "
                                f"{num(wide - left - right, 1)} см.", block=block, quote=size_label(pic))
                break


# ---- содержание: номера страниц у правого края ---------------------------------------------------------------
def check_toc_edge(ctx: Ctx) -> None:
    info, f = ctx.doc.pdf, ctx.find
    entries = [e for e in ctx.toc_entries if e.number and e.x1 is not None]
    if len(entries) < 3 or not info.margins:
        return
    loose = [e for e in entries if e.x1 < _page_size(ctx, e.page)[0] - info.margins["right"] - 0.8]
    if len(loose) * 3 >= len(entries):
        f.add("TOC-07", f"Номера страниц в содержании не выровнены по правому краю "
                        f"({len(loose)} из {len(entries)} записей).", block=loose[0])


# ---- приложения и формулы: положение на странице ---------------------------------------------------------------
def check_appendix_top(ctx: Ctx) -> None:
    top = ctx.doc.pdf.margins.get("top")
    for head, _title in ctx.appendices:
        if head.starts_page and top is not None and head.y0 is not None and head.y0 - top > 3.0:
            ctx.find.add("APP-02", f"Слово «ПРИЛОЖЕНИЕ {head.app}» стоит на {num(head.y0 - top, 1)} см "
                                   f"ниже верхнего поля, а его помещают в верхней части страницы.",
                         block=head, sev="minor")


def check_formula_numbers(ctx: Ctx) -> None:
    right = ctx.doc.pdf.margins.get("right")
    loose = [b for b in ctx.by_kind["formula"] if (m := NUMBER_END.search(b.visible)) and b.x1 is not None
             and right is not None and b.x1 < _page_size(ctx, b.page)[0] - right - 1.5]
    if loose:
        ctx.find.add("EQ-01", f"Номер формулы стоит не у правого края строки ({len(loose)} "
                              f"{plural(len(loose), 'формула', 'формулы', 'формул')}).", block=loose[0])
