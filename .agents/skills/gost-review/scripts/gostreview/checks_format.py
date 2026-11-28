"""Text-level checks, part 3: font, spacing, indent, alignment and typography.

The values are the declared ones in a DOCX and the measured ones in a PDF;
``ctx`` hides the difference (an undeclared DOCX spacing is single, an
undeclared indent is zero).
"""
from __future__ import annotations

import re
from collections import Counter

from .classify import bold_share, shown
from .findings import (Ctx, bold_chars, colored, font_families, is_times, main_of, non_tnr_fonts,
                       num, percent, plural, share, underlined)
from .textutil import (DASH_HYPHEN, DOUBLE_SPACE, MINUS_NUMBER, SPACE_BEFORE_PUNCT, code_shape, is_math,
                       is_mono, mixed_words, signs_without_value, squash)

ALIGN_NAMES = {"left": "по левому краю", "center": "по центру", "right": "по правому краю",
               "both": "по ширине"}


def _bucket(value: float, step: float = 0.05) -> float:
    return round(value / step) * step


def _first_with(blocks, test):
    return next((b for b in blocks if test(b)), None)


def typed_prose(block) -> str:
    """The text of a paragraph without code words and formulas typed inside it."""
    parts = []
    for seg in block.segs:
        if seg.text == "\ufffc" or seg.mono or is_mono(seg.font) or is_math(seg.font):
            continue
        parts.append(seg.text.upper() if seg.caps else seg.text)
    return squash("".join(parts))


def check_formatting(ctx: Ctx) -> None:
    doc, f, spec = ctx.doc, ctx.find, ctx.spec
    paragraphs = ctx.paragraphs
    if not paragraphs:
        return
    declared = doc.has_docx

    # ---- font family ------------------------------------------------------------
    fonts = font_families(paragraphs)
    main, main_share, total = main_of(fonts)
    if total >= 200:
        if main is not None and not is_times(main, spec) and not is_mono(main):
            f.add("FT-01", f"Основной текст набран шрифтом {main} ({percent(main_share)} текста) "
                           f"вместо Times New Roman.", block=_first_with(
                               paragraphs, lambda b: b.dominant() and b.dominant().font == main))
        else:
            others = non_tnr_fonts(fonts, spec)
            if sum(others.values()) / total >= 0.15:
                name = others.most_common(1)[0][0]
                f.add("FT-02", f"В тексте {percent(sum(others.values()) / total)} набрано другим "
                               f"шрифтом ({name}).", block=_first_with(
                                   paragraphs, lambda b: b.dominant() and b.dominant().font == name))

    # ---- font size ----------------------------------------------------------------
    sizes, size_where = Counter(), {}
    for block in paragraphs:
        for seg in block.segs:
            n = len(seg.text.strip())
            if n and seg.text != "\ufffc" and not seg.field and seg.size and seg.size >= 9:
                value = round(seg.size * 2) / 2
                sizes[value] += n
                size_where.setdefault(value, block)
    main, main_share, total = main_of(sizes)
    if total >= 200 and main is not None:
        if main not in spec["font"]["sizes_pt"]:
            f.add("FT-03", f"Кегль основного текста {num(main, 1)} пт ({percent(main_share)}) — должен "
                           f"быть 12 или 14 пт.", block=size_where[main])
        else:
            others = sum(n for s, n in sizes.items() if s != main) / total
            if others >= 0.15:
                big = max((s for s in sizes if s != main), key=lambda s: sizes[s])
                f.add("FT-04", f"Смешаны кегли: {num(main, 1)} пт у {percent(main_share)} текста, "
                               f"{num(big, 1)} пт у {percent(sizes[big] / total)}.", block=size_where[big])

    # ---- line spacing -----------------------------------------------------------------
    spacing, spacing_where = Counter(), {}
    for block in paragraphs:
        value = ctx.line_multiple(block)
        if value is not None:
            spacing[_bucket(value)] += block.chars()
            spacing_where.setdefault(_bucket(value), block)
    main, main_share, total = main_of(spacing)
    if total >= 400 and main is not None:
        off = {v: n for v, n in spacing.items() if abs(v - 1.5) > ctx.tol_line}
        if abs(main - 1.5) > ctx.tol_line:
            if main >= 1.9:
                f.add("FT-06", f"Межстрочный интервал {num(main)} вместо полуторного "
                               f"({percent(main_share)} текста).", block=spacing_where[main])
            else:
                f.add("FT-05", f"Межстрочный интервал {num(main)} вместо полуторного "
                               f"({percent(main_share)} текста).", block=spacing_where[main])
        elif sum(off.values()) / total >= 0.2:
            top = max(off, key=off.get)
            f.add("FT-05", f"Межстрочный интервал неодинаков: 1,5 у {percent(1 - sum(off.values()) / total)}"
                           f" текста, {num(top)} у {percent(off[top] / total)}.", sev="minor",
                  block=spacing_where[top])

    # ---- first-line indent -----------------------------------------------------------
    # list paragraphs are left out: their first line carries the marker
    indents, indent_where = Counter(), {}
    for block in paragraphs:
        if block.kind == "list":
            continue
        value = ctx.indent(block)
        if value is not None:
            indents[_bucket(value)] += block.chars()
            indent_where.setdefault(_bucket(value), block)
    main, main_share, total = main_of(indents)
    if total >= 400 and main is not None:
        want = ctx.spec["indent_cm"]["value"]
        off = {v: n for v, n in indents.items() if abs(v - want) > ctx.tol_indent}
        if main < 0.6:
            f.add("FT-07", f"Абзацный отступ отсутствует (меньше 0,6 см) у {percent(main_share)} "
                           f"текста — должен быть 1,25 см.", block=indent_where[main])
        elif abs(main - want) > ctx.tol_indent + 0.15:
            f.add("FT-07", f"Абзацный отступ {num(main)} см вместо 1,25 см ({percent(main_share)} "
                           f"текста).", block=indent_where[main])
        elif sum(off.values()) / total >= 0.25:
            top = max(off, key=off.get)
            f.add("FT-08", f"Абзацный отступ неединообразен: 1,25 см у {percent(1 - sum(off.values()) / total)}"
                           f" текста, {num(top)} см у {percent(off[top] / total)}.", block=indent_where[top])

    # ---- alignment ----------------------------------------------------------------------
    aligns, align_where = Counter(), {}
    for block in paragraphs:
        value = block.align or ("left" if declared else None)
        if value in ALIGN_NAMES:
            aligns[value] += block.chars()
            align_where.setdefault(value, block)
    main, main_share, total = main_of(aligns)
    if total >= 400 and main is not None and main != "both" and share(aligns, "both") < 0.6:
        f.add("FT-09", f"Текст выровнен {ALIGN_NAMES.get(main, main)} у {percent(main_share)} текста — "
                       f"нужно по ширине.", block=align_where[main])

    # ---- emphasis that running text must not carry ------------------------------------
    bold, total = bold_chars(paragraphs)
    if total and bold / total > (0.01 if ctx.strict else 0.03):
        blocks = [b for b in paragraphs if bold_share(b) > 0.5]
        f.add("FT-10", f"Полужирный шрифт вне заголовков: {len(blocks)} "
                       f"{plural(len(blocks), 'абзац', 'абзаца', 'абзацев')}, {percent(bold / total)} текста.",
              block=blocks[0] if blocks else None)
    under, total = underlined(paragraphs)
    if total and under / total > 0.005:
        f.add("FT-11", f"Подчёркнутый текст ({percent(under / total)} текста).", block=_first_with(
            paragraphs, lambda b: any(s.underline and s.text.strip() and not s.link for s in b.segs)))
    colors = colored(paragraphs)
    if total and sum(colors.values()) / total > 0.01:
        names = ", ".join(f"#{c}" for c in list(colors)[:3])
        f.add("FT-12", f"Цветной шрифт ({percent(sum(colors.values()) / total)} текста: {names}).",
              block=_first_with(paragraphs, lambda b: any(
                  s.color not in (None, "000000", "AUTO") and s.text.strip() for s in b.segs)))

    # ---- indent made with spaces or tabs (declared layer only) -------------------------
    if declared:
        spaced = [b for b in paragraphs if re.match(r"\s{2,}|\t", b.text)]
        if len(spaced) >= 3 or spaced and len(spaced) * 5 >= len(paragraphs):
            f.add("FT-13", f"Абзацный отступ сделан пробелами или табуляцией вместо настроек "
                           f"абзаца — в {len(spaced)} "
                           f"{plural(len(spaced), 'абзаце', 'абзацах', 'абзацах')} из {len(paragraphs)}.",
                  block=spaced[0])


def check_typography(ctx: Ctx) -> None:
    doc, f = ctx.doc, ctx.find
    declared = doc.has_docx
    counts: dict = {}
    first: dict = {}
    words: list = []

    def hit(rule: str, block) -> None:
        counts[rule] = counts.get(rule, 0) + 1
        first.setdefault(rule, block)

    for block in ctx.prose:
        if block.kind == "note":
            continue                     # notes have their own rule (LST-02)
        if declared:
            if DOUBLE_SPACE.search(block.text):
                hit("TYP-01", block)
            if SPACE_BEFORE_PUNCT.search(block.text):
                hit("TYP-02", block)
        if block.kind == "body":
            # the rules are for prose: a line of code pasted in the text font is not prose either
            prose = typed_prose(block)
            if code_shape(block.visible):
                continue
            found = [w for w in mixed_words(prose) if w not in words]
            if found:
                words.extend(found)
                hit("TYP-03", block)
            if DASH_HYPHEN.search(prose):
                hit("TYP-04", block)
            if signs_without_value(prose):
                hit("TYP-06", block)
            if MINUS_NUMBER.search(prose):
                hit("TYP-07", block)
    n = counts.get("TYP-01")
    if n:
        f.add("TYP-01", f"Двойные пробелы в {n} {plural(n, 'абзаце', 'абзацах', 'абзацах')}.",
              block=first["TYP-01"])
    n = counts.get("TYP-02")
    if n:
        f.add("TYP-02", f"Пробел перед запятой, точкой с запятой или двоеточием в {n} "
                        f"{plural(n, 'абзаце', 'абзацах', 'абзацах')}.", block=first["TYP-02"])
    if words:
        f.add("TYP-03", "Латинские буквы внутри русских слов: " + ", ".join(
            f"«{w}»" for w in words[:8]) + ".", block=first["TYP-03"])
    n = counts.get("TYP-04")
    if n:
        f.add("TYP-04", f"Дефис вместо тире между словами ({n} {plural(n, 'случай', 'случая', 'случаев')}).",
              block=first["TYP-04"])
    n = counts.get("TYP-06")
    if n:
        f.add("TYP-06", f"Знаки «№», «%», «<», «>», «=» без числового значения в {n} "
                        f"{plural(n, 'абзаце', 'абзацах', 'абзацах')}.", block=first["TYP-06"])
    n = counts.get("TYP-07")
    if n:
        f.add("TYP-07", f"Знак минус перед отрицательным числом в тексте ({n} "
                        f"{plural(n, 'абзац', 'абзаца', 'абзацев')}).", block=first["TYP-07"])
