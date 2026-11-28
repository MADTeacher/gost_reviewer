"""The separate «Использование средств Word» section: is the work built with Word's own tools?

Every line answers one question with «да», «частично», «нет» or «—» (nothing to
judge) and says what was seen. Only a DOCX can answer these.
"""
from __future__ import annotations

from .findings import Ctx, plural
from .rules_meta import WORD_FEATURES

YES, PARTLY, NO, NA = "да", "частично", "нет", "—"
ROLE_OF_STYLE = ("heading", "struct", "appendix", "caption")


def verdict(share: float, yes: float = 0.9, partly: float = 0.5) -> str:
    if share >= yes:
        return YES
    return PARTLY if share >= partly else NO


def _styled(block, doc) -> bool:
    """The paragraph takes its look from a heading (or template role) style."""
    info = doc.docx
    if info is None or block.style is None:
        return False
    return block.style in info.heading_styles or info.role_styles.get(block.style) in ROLE_OF_STYLE


def word_usage(ctx: Ctx) -> list[dict]:
    """One row per Word capability: id, title, verdict, comment."""
    doc, info = ctx.doc, ctx.doc.docx
    rows = {code: {"id": code, "title": title, "verdict": NA, "comment": ""}
            for code, title in WORD_FEATURES}

    def setv(code: str, result: str, comment: str) -> None:
        rows[code].update(verdict=result, comment=comment)

    heads = ctx.headings + ctx.structs
    if heads:
        styled = [h for h in heads if h.how == "styled" or _styled(h, doc)]
        comment = f"{len(styled)} из {len(heads)} заголовков — стилями заголовков"
        if len(styled) < len(heads):
            comment += ", остальные набраны как обычный текст (полужирным, номером вручную)"
        setv("W-01", verdict(len(styled) / len(heads)), comment)

    body = [b for b in ctx.prose if b.chars() >= 15 and not b.images]
    if body:
        # highlighting alone (the template marks its sample text yellow) is not «manual formatting»
        direct = [b for b in body if any(p != "highlight" for p in b.direct)]
        setv("W-02", verdict(1 - len(direct) / len(body), 0.9, 0.6),
             f"прямое форматирование (шрифт, размер, выделение) в {len(direct)} из {len(body)} "
             f"абзацев текста")

    if info.toc_field or info.toc_sdt:
        setv("W-03", YES, "автособираемое оглавление (поле TOC)")
    elif ctx.toc_entries:
        setv("W-03", NO, f"содержание набрано вручную ({len(ctx.toc_entries)} "
                         f"{plural(len(ctx.toc_entries), 'строка', 'строки', 'строк')})")

    if info.sections:
        if any(s.footer_page_field or s.header_page_field or s.first_footer_page_field
               for s in info.sections):
            setv("W-04", YES, "номер страницы — полем PAGE в колонтитуле")
        else:
            setv("W-04", NO, "поля номера страницы в колонтитулах нет")

    if ctx.captions:
        have = sum(1 for c in ctx.captions if "SEQ" in c.fields)
        setv("W-05", verdict(have / len(ctx.captions)),
             f"«Вставить название» (поле SEQ) использовано для {have} из {len(ctx.captions)} подписей")

    if len(ctx.fig_captions) + len(ctx.tab_captions) + len(ctx.by_kind["formula"]):
        if info.ref_fields:
            setv("W-06", YES, f"перекрёстные ссылки — полями ({info.ref_fields})")
        else:
            setv("W-06", NO, "ссылки на рисунки, таблицы и формулы набраны вручную")

    items = ctx.by_kind["list"]
    if items:
        tools = [b for b in items if not b.list_typed]
        setv("W-07", verdict(len(tools) / len(items)),
             f"{len(tools)} из {len(items)} элементов перечисления — средствами списков"
             + (", остальные с маркером, набранным вручную" if len(tools) < len(items) else ""))

    tops = [h for h in ctx.headings if h.level == 1] + ctx.structs
    if tops:
        with_break = [h for h in tops if h.page_break_before]
        comment = f"«С новой страницы» задано у {len(with_break)} из {len(tops)} разделов и частей работы"
        if not with_break:
            comment += " (разрывы вставлены вручную или отсутствуют)"
        setv("W-08", verdict(len(with_break) / len(tops)), comment)

    formulas = ctx.by_kind["formula"]
    if formulas or info.math_objects:
        pictures = sum(1 for b in formulas for im in b.images if im.kind in ("image", "vector"))
        if info.math_objects and not pictures:
            setv("W-09", YES, "формулы набраны редактором формул")
        elif info.math_objects:
            setv("W-09", PARTLY, f"редактор формул и {pictures} "
                                 f"{plural(pictures, 'формула-картинка', 'формулы-картинки', 'формул-картинок')}")
        else:
            setv("W-09", NO, "формулы вставлены картинками")

    long_tables = [t for t in ctx.tables if t["rows"] >= 30]
    if long_tables:
        with_header = [t for t in long_tables if t.get("header_repeat")]
        setv("W-10", verdict(len(with_header) / len(long_tables)),
             f"повтор заголовков граф включён у {len(with_header)} из {len(long_tables)} длинных таблиц")

    if info.template_styles:
        setv("W-11", YES, "использованы стили шаблона ГУАП: " + ", ".join(info.template_styles[:4]))
    elif doc.title_guap:
        setv("W-11", PARTLY, "титульный лист на бланке ГУАП, стили шаблона не используются")
    else:
        setv("W-11", NO, "титульный лист и стили не из шаблона ГУАП")

    return list(rows.values())
