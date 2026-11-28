"""Checks that need the document internals: page setup, page numbers, cleanliness.

They run only on a DOCX model. On a PDF the same rules are either re-implemented
from the page (checks_pdf.py) or reported as not checked.
"""
from __future__ import annotations

import re

from .checks_text import first_body_page, page_note
from .findings import Ctx, num, plural
from .rules_meta import RULES
from .textutil import FIELD_ERROR, clip, flat

TYPED_PAGE = re.compile(r"^\d{1,3}$")
WHITE = ("FFFFFF", "FFFFFE")
FIELD_WORD_FORMAT = re.compile(r"\\\*\s*(roman|alph|cardtext|ordtext|hex|dash|Ordinal)", re.I)


def mark_unchecked(ctx: Ctx) -> None:
    why = "нужен документ Word (.docx): по PDF внутренние настройки не видны"
    for rule, rule_info in RULES.items():
        if rule_info["layers"] == "docx":
            ctx.find.skip(rule, why)


def run(ctx: Ctx) -> None:
    check_pages(ctx)
    check_page_numbers(ctx)
    check_hyphenation(ctx)
    check_cleanliness(ctx)


def _is_front(ctx: Ctx, section) -> bool:
    """A section that holds nothing but the title sheet and the assignment."""
    blocks = ctx.doc.blocks[section.first_block:section.last_block + 1]
    visible = [b for b in blocks if b.visible]
    return bool(visible) and all(b.kind == "title" for b in visible)


def _sections(ctx: Ctx) -> tuple[list, list]:
    """(sections with the text of the work, all sections that hold blocks)."""
    blocks = ctx.doc.blocks
    sections = [s for s in ctx.doc.docx.sections if s.first_block < len(blocks)]
    return [s for s in sections if not _is_front(ctx, s)], sections


def _where(ctx: Ctx, section):
    blocks = ctx.doc.blocks
    return blocks[min(section.first_block, len(blocks) - 1)] if blocks else None


# ---- страница и поля ----------------------------------------------------------------------
def check_pages(ctx: Ctx) -> None:
    f, spec = ctx.find, ctx.spec
    body, sections = _sections(ctx)
    if not sections:
        return
    page, want = spec["page"], spec["margins_cm"]
    tol = page["tolerance_cm"]
    mtol = want["tolerance_cm"] + (0.0 if ctx.strict else 0.1)
    for sec in sections:
        where = _where(ctx, sec)
        wide, high = sec.width_cm or 0, sec.height_cm or 0
        if not wide or (abs(wide - page["width_cm"]) <= tol and abs(high - page["height_cm"]) <= tol):
            pass
        elif sec.landscape and abs(wide - page["height_cm"]) <= tol and abs(high - page["width_cm"]) <= tol:
            f.add("PG-04", "Есть альбомные страницы (повёрнутый A4) — работу печатают в книжной "
                           "ориентации.", sev="minor", block=where)
        elif wide > page["width_cm"] + tol or high > page["height_cm"] + tol:
            f.add("PG-04", f"Формат страницы больше A4 ({num(wide, 1)} × {num(high, 1)} см).",
                  sev="minor", block=where)
        else:
            f.add("PG-01", f"Формат страницы не A4: {num(wide, 1)} × {num(high, 1)} см вместо "
                           f"21 × 29,7 см.", block=where)
    for sec in body:
        if sec.left is None:
            continue
        wrong = [(side, value, target) for side, value, target in (
            ("левое", sec.left, want["left"]), ("правое", sec.right, want["right"]),
            ("верхнее", sec.top, want["top"]), ("нижнее", sec.bottom, want["bottom"]))
                 if value is not None and abs(value - target) > mtol]
        if not wrong:
            continue
        where = _where(ctx, sec)
        if len(wrong) == 1 and wrong[0][0] == "правое" \
                and abs(wrong[0][1] - want["title_right_cm"]) <= mtol:
            f.add("PG-03", f"Правое поле {num(wrong[0][1], 1)} см — как в бланке титульного листа; для "
                           f"основного текста нужно 1,5 см.", block=where)
        else:
            f.add("PG-02", "Поля страницы: " + ", ".join(
                f"{side} {num(value, 1)} см вместо {num(target, 1)}" for side, value, target in wrong)
                + ".", block=where)


# ---- нумерация страниц ------------------------------------------------------------------------
def _typed_page_numbers(ctx: Ctx) -> list:
    """Page numbers typed as text: a paragraph that consists of a number alone."""
    return [b for b in ctx.doc.blocks
            if b.kind == "body" and not b.in_table and not b.marker and not b.images
            and TYPED_PAGE.fullmatch(b.visible) and b.align in (None, "center", "right")]


def check_page_numbers(ctx: Ctx) -> None:
    doc, f = ctx.doc, ctx.find
    body, sections = _sections(ctx)

    def numbered(sec) -> bool:
        return bool(sec.footer_page_field or sec.header_page_field or sec.first_footer_page_field)

    if not any(numbered(sec) for sec in body or sections):
        typed = _typed_page_numbers(ctx)
        if len(typed) >= 2:
            f.add("NUM-07", f"Номера страниц набраны вручную ({len(typed)} "
                            f"{plural(len(typed), 'строка', 'строки', 'строк')} из одних цифр) — нужен "
                            f"номер страницы в колонтитуле.", block=typed[0])
        else:
            f.add("NUM-01", "Номера страниц не проставлены: в колонтитулах нет номера страницы.",
                  page=first_body_page(ctx))
            f.skip("NUM-02", "номера страниц не проставлены")
            f.skip("NUM-06", "номера страниц не проставлены")
        return
    for sec in body:
        if sec.header_page_field and not sec.footer_page_field:
            f.add("NUM-02", "Номер страницы стоит в верхнем колонтитуле, а нужен в центре нижней "
                            "части листа.", block=_where(ctx, sec))
        elif sec.footer_page_field and sec.footer_align in ("left", "right"):
            f.add("NUM-02", "Номер страницы выровнен "
                            f"{'по левому' if sec.footer_align == 'left' else 'по правому'} краю, "
                            f"а нужно по центру.", block=_where(ctx, sec))
    if sections and doc.title_blocks:
        first = sections[0]
        if (first.footer_page_field and not first.title_page_special) or first.first_footer_page_field:
            f.add("NUM-03", "На титульном листе проставлен номер страницы — включите «Особый колонтитул "
                            "для первой страницы».", page=1, where="титульный лист")
    for sec in sections[1:]:
        if sec.page_start == 1:
            where = _where(ctx, sec)
            f.add("NUM-05", "Нумерация страниц начинается заново с 1"
                            f"{page_note(where) if where else ''} — она должна быть сквозной.",
                  block=where)
    for sec in sections:
        if sec.page_start == 0:
            f.add("NUM-04", "Нумерация страниц начинается с 0: титульный лист не входит в общую "
                            "нумерацию, а должен быть первой страницей.", page=1, where="титульный лист")
    for sec in body:
        where = _where(ctx, sec)
        fmt = (sec.page_format or "").lower()
        if fmt and fmt != "decimal":
            f.add("NUM-06", f"Номера страниц набраны в формате «{sec.page_format}» — нужны арабские "
                            f"цифры.", block=where)
        elif sec.page_field_format and FIELD_WORD_FORMAT.search(sec.page_field_format):
            f.add("NUM-06", "Номер страницы выводится не арабскими цифрами (поле «"
                            + sec.page_field_format.strip() + "»).", block=where)
        elif sec.footer_text and re.search(r"\d\s*[.,;]$", sec.footer_text.strip()):
            f.add("NUM-06", "После номера страницы стоит знак («" + sec.footer_text.strip()[-12:]
                            + "») — номер пишут без точки.", block=where)


# ---- переносы слов в заголовках -------------------------------------------------------------------
def check_hyphenation(ctx: Ctx) -> None:
    f = ctx.find
    if not ctx.doc.docx.auto_hyphenation:
        return
    headings = ctx.headings + ctx.structs + [head for head, _title in ctx.appendices]
    loose = [h for h in headings if not h.no_hyphenation]
    if loose:
        f.add("HD-15", f"Включён автоматический перенос слов, и у {len(loose)} "
                       f"{plural(len(loose), 'заголовка', 'заголовков', 'заголовков')} он не запрещён — "
                       f"в заголовках переносы не допускаются.", block=loose[0])


# ---- чистота и целостность ------------------------------------------------------------------------
def _empty_runs(ctx: Ctx, minimum: int = 3) -> list[list]:
    out, current = [], []
    for block in ctx.doc.blocks:
        if block.kind == "empty" and not block.in_table:
            current.append(block)
            continue
        if len(current) >= minimum:
            out.append(current)
        current = []
    if len(current) >= minimum:
        out.append(current)
    return out


def _template_leftovers(ctx: Ctx) -> list:
    """Paragraphs that still carry the sample text of the GUAP template."""
    keys = [flat(k) for k in ctx.spec.get("template_leftovers", [])]
    names = {flat(n) for n in ctx.spec.get("template_caption_names", [])}
    out = []
    if not keys and not names:
        return out
    for block in ctx.doc.blocks:
        if block.kind in ("title", "empty", "cell", "toc", "sample") or not block.visible:
            continue
        if block.kind == "caption":
            if block.title and flat(block.title) in names:
                out.append(block)
        elif len(block.visible) <= 400 and any(flat(block.visible).startswith(key) for key in keys):
            out.append(block)
    return out


def check_cleanliness(ctx: Ctx) -> None:
    doc, f, info, blocks = ctx.doc, ctx.find, ctx.doc.docx, ctx.doc.blocks
    if info.comments:
        first = next((blocks[i] for i, _a, _t in info.comments
                      if i < len(blocks) and blocks[i].visible), None)
        f.add("CLN-01", f"В документе {len(info.comments)} "
                        f"{plural(len(info.comments), 'примечание', 'примечания', 'примечаний')} "
                        f"(комментариев) — перед сдачей их удаляют: «{clip(info.comments[0][2], 60)}».",
              block=first)
    if info.revisions:
        kinds = ", ".join(f"{name} — {count}" for name, count in sorted(info.revisions.items()))
        f.add("CLN-02", f"В документе остались непринятые исправления ({kinds}) — примите или "
                        f"отклоните их.", page=first_body_page(ctx))
    elif info.track_revisions:
        f.add("CLN-02", "Включён режим записи исправлений: перед сдачей его выключают, а исправления "
                        "принимают.", page=first_body_page(ctx))
    broken = [b for b in blocks if b.visible and FIELD_ERROR.search(b.visible)]
    if broken:
        f.add("CLN-03", "Не обновлённые поля: " + "; ".join(f"«{clip(b.visible, 50)}»" for b in broken[:3])
                        + " — выделите весь текст (Ctrl+A) и нажмите F9.", block=broken[0])
    if info.toc_field and not ctx.toc_entries:
        f.add("CLN-03", "Поле содержания пустое — обновите оглавление.", page=first_body_page(ctx))
    leftovers = _template_leftovers(ctx)
    sample = bool(doc.facts.get("sample_sources"))
    if leftovers or sample:
        parts = []
        if leftovers:
            parts.append(f"{len(leftovers)} {plural(len(leftovers), 'абзац', 'абзаца', 'абзацев')}: "
                         + "; ".join(f"«{clip(b.visible, 50)}»" for b in leftovers[:3]))
        if sample:
            parts.append("образец списка источников из шаблона ГУАП")
        f.add("CLN-04", "Остался текст-образец шаблона — " + ", ".join(parts) + ".",
              block=leftovers[0] if leftovers else None)
    hidden = [b for b in blocks if any(t.strip() for t in b.hidden)]
    if hidden:
        f.add("CLN-05", f"В документе есть скрытый текст ({len(hidden)} "
                        f"{plural(len(hidden), 'абзац', 'абзаца', 'абзацев')}): "
                        f"«{clip(' '.join(t for t in hidden[0].hidden if t.strip()), 60)}».",
              block=hidden[0])
    invisible = [b for b in blocks if any(
        s.text.strip() and s.text != "\ufffc" and (
            (s.color or "").upper() in WHITE or (s.size is not None and s.size < 6))
        for s in b.segs)]
    if invisible:
        f.add("CLN-06", f"Белый или нечитаемо мелкий текст ({len(invisible)} "
                        f"{plural(len(invisible), 'абзац', 'абзаца', 'абзацев')}).", block=invisible[0])
    runs = _empty_runs(ctx)
    if runs:
        total = sum(len(r) for r in runs)
        before = next((b for b in reversed(blocks[:runs[0][0].idx]) if b.visible), None)
        f.add("CLN-07", f"Интервалы сделаны пустыми абзацами: {total} пустых "
                        f"{plural(total, 'строка', 'строки', 'строк')} группами по три и больше"
                        + (f" (например, после «{clip(before.visible, 40)}»)" if before is not None else "")
                        + ".", block=runs[0][0])
    if info.textboxes:
        f.notes.append(f"В документе {info.textboxes} текстовых "
                       f"{plural(info.textboxes, 'надпись', 'надписи', 'надписей')} поверх текста — "
                       f"их содержимое не проверялось.")
    if info.alt_chunks:
        f.notes.append("В документе есть вставленные фрагменты (altChunk) — они не читаются, "
                       "проверьте их вручную.")
