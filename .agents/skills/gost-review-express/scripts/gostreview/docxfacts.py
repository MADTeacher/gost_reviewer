"""What the Word file itself says — facts a sheet cannot show, or shows only indirectly.

The page is checked by what is printed on it; but half of the causes live in the file: the
section that switches the numbering, the footer inherited from another section, the style that
carries the font, the empty paragraphs that hold the title sheet together, the field that was
not updated. They are read here as facts with places (pages, paragraphs) — and nothing more:
whether a fact is a fault is for the agent to decide on the page.

``build`` gathers the facts into a dict (it goes to ``work.json`` as it is), ``markdown`` puts
them into words for ``document.md``.
"""
from __future__ import annotations

import re
from collections import Counter, defaultdict

from .model import IMG, DocxInfo, Document
from .pagesheet import ALIGN, BLACK, INSERTED, LEADING, colour, monospaced, num, shown
from .textutil import code_shape, is_math, plural, span

BODY_LEAST = 60            # characters: a paragraph of the running text, not a line of a title sheet
SMALL = 8.0                # pt: text smaller than this is said so whatever it is
# what Word prints instead of a field it could not build («Ошибка!» is followed by various words)
FIELD_ERROR = re.compile(r"Ошибка!|Error!|No table of contents|Reference source|источник ссылки не найден|"
                         r"Элемент указателя не найден|не определён текст")
TYPED = {"header": "верхний", "footer": "нижний"}
TYPED_KIND = {"default": "основной", "first": "для первой страницы", "even": "для чётных страниц"}
# how a section numbers its pages (``w:pgNumType/@w:fmt``)
FORMATS = {"decimal": "арабские цифры", "lowerRoman": "римские строчные", "upperRoman": "римские прописные",
           "lowerLetter": "строчные латинские буквы", "upperLetter": "прописные латинские буквы",
           "none": "без номера"}
FAMILY = ("SEQ",)           # a field whose second word says what it numbers: «SEQ Рисунок»


def _share(n: int, whole: int) -> str:
    """«100», «99,5», «0,4»: the share in percent, with a digit only when it says something."""
    value = round(1000 * n / whole) / 10
    return str(int(value)) if value == int(value) else f"{value:.1f}".replace(".", ",")


def _range(pages) -> str:
    """«с. 28, 30, 32» — every page as it is; «—» when there are none."""
    pages = sorted({p for p in pages if p is not None})
    return f"с. {span(pages)}" if pages else "—"


def _pages(items) -> list[int]:
    return sorted({p for p in items if p is not None})


def cell(text: str) -> str:
    return text.replace("|", "¦")


def _words_of_style(st) -> str:
    """What a style declares, in words (its chain resolved): «Times New Roman 14 пт, полужирный,
    интервал 1,50, по центру»."""
    r, p = st.chain_r or {}, st.chain_p or {}
    bits = []
    face = " ".join(x for x in (r.get("font"), f"{num(r['size'], 1)} пт" if r.get("size") else None) if x)
    if face:
        bits.append(face)
    bits += [word for key, word in (("b", "полужирный"), ("i", "курсив"), ("caps", "прописные"),
                                    ("smallCaps", "капитель"), ("u", "подчёркивание")) if r.get(key)]
    if r.get("color"):
        bits.append(f"цвет {colour(r['color'])}")
    if p.get("line") is not None:
        bits.append(f"интервал {num(p['line'], 2)}")
    if p.get("line_pt") is not None:
        bits.append(f"интервал точно {num(p['line_pt'], 1)} пт")
    if p.get("first_cm"):
        bits.append(("отступ 1-й строки " if p["first_cm"] > 0 else "выступ ") + num(abs(p["first_cm"])) + " см")
    if p.get("left_cm"):
        bits.append(f"слева {num(p['left_cm'])} см")
    if p.get("align") in ALIGN:
        bits.append(ALIGN[p["align"]])
    if p.get("before_pt") is not None or p.get("after_pt") is not None:
        bits.append("до/после " + "/".join(num(x or 0, 1) for x in (p.get("before_pt"), p.get("after_pt"))) + " пт")
    if st.level:
        bits.append(f"уровень {st.level}")
    return ", ".join(bits) or "ничего своего"


def _footer(part: dict) -> str:
    bits = []
    if part.get("text"):
        bits.append(f"«{shown(part['text'], 40)}»")
    if part.get("page_field"):
        # the switches of the field as the file has them, «PAGE» and the mere «\* MERGEFORMAT» left out
        switches = [s for s in (part.get("field_format") or "").split() if s not in ("PAGE", "\\*", "MERGEFORMAT")]
        bits.append("поле PAGE" + (f" (формат {' '.join(switches)})" if switches else ""))
    if part.get("align") in ALIGN:
        bits.append(ALIGN[part["align"]])
    return ", ".join(bits) or "пустой"


def build(doc: Document, sheets: dict | None = None, book=None) -> dict:
    """The facts of the file. ``sheets`` — the passports of the pages (they know the № a paragraph
    of the file has in the passport of its page); ``book`` — the styles of the file."""
    info = doc.docx or DocxInfo()
    blocks = doc.blocks
    labels: dict[tuple[int, int], int] = {}
    for sheet in (sheets or {}).values():
        for para in sheet.get("paras") or []:
            if para.get("docx") is not None:
                labels[sheet["page"], para["docx"]] = para["id"]

    def place(idx: int | None) -> str:
        """«с. 5 ¶3» — where a paragraph of the file stands."""
        if idx is None or idx >= len(blocks) or blocks[idx].page is None:
            return "—"
        para = labels.get((blocks[idx].page, idx))
        return f"с. {blocks[idx].page}" + (f" ¶{para}" if para else "")

    # ---- sections, and the headers and footers the file keeps -------------------------------
    sections = []
    for n, sec in enumerate(info.sections, 1):
        sections.append({
            "n": n, "pages": _pages(b.page for b in blocks[sec.first_block:sec.last_block + 1]),
            "size": [sec.width_cm, sec.height_cm] if sec.width_cm and sec.height_cm else None,
            "landscape": sec.landscape,
            "margins": {side: getattr(sec, side) for side in ("left", "right", "top", "bottom")},
            "title_page": sec.title_page_special, "start": sec.page_start, "format": sec.page_format,
            "footer": {"own": sec.footer_own, "text": sec.footer_text, "page_field": sec.footer_page_field,
                       "field_format": sec.page_field_format, "align": sec.footer_align},
            "first_footer": {"text": sec.first_footer_text, "page_field": sec.first_footer_page_field},
            "header": {"text": sec.header_text, "page_field": sec.header_page_field}})
    parts = []
    for part in info.parts:
        sec = sections[part["section"] - 1] if part["section"] <= len(sections) else None
        if part["type"] == "even":
            printed = info.even_odd_headers
            why = "колонтитулы чётных и нечётных страниц в файле не различаются"
        elif part["type"] == "first":
            printed = bool(sec and sec["title_page"])
            why = "у секции первая страница не особая"
        else:
            printed, why = True, ""
        parts.append({"section": part["section"], "kind": part["kind"], "type": part["type"],
                      "text": part["text"], "align": part["align"], "printed": printed, "why": why,
                      "fields": [kw for kw, _instr in part["fields"]]})

    # ---- fields ------------------------------------------------------------------------------
    keywords = Counter(kw for kw, _instr, _idx in info.field_sites) or Counter(kw for kw, _i in info.fields)
    sites = [(idx, kw, instr) for kw, instr, idx in info.field_sites
             if kw != "PAGE" and idx < len(blocks)]
    errors = []
    for idx, b in enumerate(blocks):
        found = FIELD_ERROR.search(b.rtext) if b.rtext else None
        if found:
            # the words Word printed, to the end of their sentence
            words = b.rtext[found.start():found.start() + 80]
            stop = words.find(".")
            errors.append((idx, shown(words[:stop + 1] if stop >= 0 else words, 80)))
    outside = []                    # the fields of the text itself, with what each of them builds
    for idx, kw, instr in sites:
        second = instr.split()[1:2]
        outside.append({"where": place(idx), "keyword": kw, "instruction": shown(instr, 60),
                        "family": second[0] if second and kw in FAMILY else ""})

    # ---- styles ------------------------------------------------------------------------------
    styles: dict[str, dict] = {}
    by_name = {st.name: st for st in (book.styles.values() if book is not None else ())}
    for name, count in sorted(info.styles_used.items(), key=lambda item: -item[1]):
        st = by_name.get(name)
        styles[name] = {"n": count, "level": info.heading_styles.get(name), "role": info.role_styles.get(name),
                        "template": name in info.template_styles,
                        "declared": _words_of_style(st) if st is not None else None,
                        "pages": _pages(b.page for b in blocks if b.style == name)}

    # ---- counts, with the pages they are on ---------------------------------------------------
    empty = _pages(b.page for b in blocks if not b.visible and not b.images)
    breaks = _pages(b.page for b in blocks if b.break_after)
    counts = {
        "empty_paragraphs": info.empty_paragraphs, "empty_pages": empty,
        "manual_breaks": info.manual_breaks, "break_pages": breaks,
        "textboxes": info.textboxes, "alt_chunks": info.alt_chunks,
        "math_objects": info.math_objects, "tables": len(info.tables)}

    # ---- what the file declares for the running text (outside the tables) --------------------
    body = [b for b in blocks if not b.in_table and not b.in_toc and len(b.rtext.strip()) >= BODY_LEAST
            and (b.style or "") not in info.heading_styles]
    fonts: Counter = Counter()
    font_pages: dict = defaultdict(set)
    colours: Counter = Counter()
    colour_pages: dict = defaultdict(set)
    for b in body:
        for seg in b.segs:
            n = len(seg.text.strip())
            if not n or seg.text == IMG or seg.field:
                continue
            face = f"{seg.font} {num(seg.size, 1)}" if seg.font and seg.size else (seg.font or "—")
            fonts[face] += n
            font_pages[face].add(b.page)
            if seg.color and seg.color.upper() not in BLACK:
                colours[seg.color.upper()] += n
                colour_pages[seg.color.upper()].add(b.page)

    def spread(field: str, digits: int = 2) -> dict:
        """{value: [how many paragraphs, on what pages]} of a declared paragraph property."""
        out: dict = defaultdict(lambda: [0, set()])
        for b in body:
            value = getattr(b, field)
            if value is not None:
                key = value if isinstance(value, str) else round(value, digits)
                out[key][0] += 1
                out[key][1].add(b.page)
        return {k: [n, _pages(p)] for k, [n, p] in out.items()}

    declared = {
        "paragraphs": len(body), "pages": _pages(b.page for b in body),
        "fonts": {k: [n, _pages(font_pages[k])] for k, n in fonts.items()},
        "colours": {k: [n, _pages(colour_pages[k])] for k, n in colours.items()},
        "line": spread("line"), "line_pt": spread("line_exact_pt", 1), "first_cm": spread("first_cm"),
        "before_after": None, "align": spread("align")}
    gaps: dict = defaultdict(lambda: [0, set()])
    for b in body:
        key = (None if b.before_pt is None else round(b.before_pt, 1),
               None if b.after_pt is None else round(b.after_pt, 1))
        gaps[key][0] += 1
        gaps[key][1].add(b.page)
    declared["before_after"] = [{"before": a, "after": z, "n": n, "pages": _pages(p)}
                                for (a, z), [n, p] in sorted(gaps.items(), key=lambda item: -item[1][0])]

    # ---- text with signs of its own -----------------------------------------------------------
    hidden, leading = [], []
    symbol, small, under, capsed, links = Counter(), Counter(), Counter(), Counter(), Counter()
    fills: Counter = Counter()
    fill_pages: set = set()
    for idx, b in enumerate(blocks):
        for text in b.hidden:
            hidden.append((b.page, shown(text, 60)))
        found = LEADING.match(b.text)
        if found and b.rtext.strip() and not (monospaced(b) or code_shape(b.rtext)):   # not a line of a listing
            leading.append((b.page, labels.get((b.page, idx)), "табуляция" if "\t" in found.group() else "пробелы"))
        for seg in b.segs:
            n = len(seg.text.strip())
            if not n or seg.text == IMG:
                continue
            if seg.font and (is_math(seg.font) or seg.font.lower().startswith("symbol")) \
                    or INSERTED.search(seg.text):
                symbol[b.page] += n
            if seg.size and seg.size < SMALL:
                small[b.page] += n
            if seg.link:
                links[b.page] += n
            elif seg.underline:
                under[b.page] += n
            if seg.caps:
                capsed[b.page] += n
        for name, n in (b.fills or {}).items():
            fills[name] += n
            fill_pages.add(b.page)
    text = {
        "hidden": hidden, "leading": leading,
        "symbol": [sum(symbol.values()), _pages(symbol)], "small": [sum(small.values()), _pages(small)],
        "underlined": [sum(under.values()), _pages(under)], "caps": [sum(capsed.values()), _pages(capsed)],
        "links": [sum(links.values()), _pages(links)],
        "fills": {k: [n, _pages(fill_pages)] for k, n in fills.items()}}
    return {
        "application": info.application, "cached_pages": info.cached_pages, "pages": doc.pages,
        "auto_hyphenation": info.auto_hyphenation, "track_revisions": info.track_revisions,
        "revisions": [{"kind": k, "n": n, "pages": _pages(b.page for b in blocks if b.revisions.get(k))}
                      for k, n in sorted(info.revisions.items())],
        "comments": [{"where": place(idx), "author": author, "text": shown(text, 80)}
                     for idx, author, text in info.comments],
        "even_odd": info.even_odd_headers, "sections": sections, "parts": parts,
        "fields": dict(keywords), "toc_field": info.toc_field, "toc_sdt": info.toc_sdt,
        "sites": outside,
        "errors": [{"where": place(idx), "text": text} for idx, text in errors],
        "styles": styles,
        "default_style": _words_of_style(book.default_para) if book is not None and book.default_para else None,
        "counts": counts, "declared": declared, "text": text,
    }


# ---- words ------------------------------------------------------------------------------------
def markdown(facts: dict, rendered: int | None = None) -> str:
    """The facts in words; ``rendered`` — how many pages were rendered (None when none were)."""
    out = ["## Файл Word", ""]
    for part in (_general, _sections, _parts, _fields, _styles, _counts, _declared, _text):
        out += part(facts, rendered)
    return "\n".join(out).rstrip() + "\n"


def _general(facts: dict, rendered: int | None) -> list[str]:
    out = []
    app = facts.get("application")
    out.append(f"- Создан в: {app}." if app else "- Программа, создавшая файл, не записана.")
    if facts.get("cached_pages"):
        tail = f"; отрендерено {rendered}" if rendered and rendered != facts["cached_pages"] else ""
        out.append(f"- В файле записано страниц: {facts['cached_pages']}{tail}.")
    out.append("- Автоматический перенос слов: " + ("включён." if facts["auto_hyphenation"] else "выключен."))
    if facts["track_revisions"] or facts["revisions"]:
        out.append("- Запись исправлений: " + ("режим включён" if facts["track_revisions"] else "режим выключен")
                   + ("; непринятых исправлений нет." if not facts["revisions"] else "; непринятые исправления: "
                      + "; ".join(f"{r['kind']} — {r['n']} ({_range(r['pages'])})" for r in facts["revisions"]) + "."))
    if facts["comments"]:
        out.append(f"- Примечания (комментарии) в файле — {len(facts['comments'])}: "
                   + "; ".join(f"{c['where']} «{c['text']}»" + (f" ({c['author']})" if c["author"] else "")
                               for c in facts["comments"][:8])
                   + (" и ещё " + str(len(facts["comments"]) - 8) if len(facts["comments"]) > 8 else "") + ".")
    if facts["even_odd"]:
        out.append("- Колонтитулы чётных и нечётных страниц заданы разные.")
    return out + [""]


def _sections(facts: dict, _rendered=None) -> list[str]:
    if not facts["sections"]:
        return []
    out = ["### Секции файла", "",
           "| № | Страницы | Лист, см | Поля: лев. / прав. / верх. / низ. | Первая страница особая | "
           "Нумерация | Нижний колонтитул | Верхний колонтитул |",
           "|---|---|---|---|---|---|---|---|"]
    for s in facts["sections"]:
        m = s["margins"]
        size = " × ".join(num(x, 1) for x in s["size"]) + (" (альбомная)" if s["landscape"] else "") \
            if s["size"] else "—"
        margins = " / ".join(num(m[side], 1) if m[side] is not None else "—"
                             for side in ("left", "right", "top", "bottom"))
        number = "—"
        if s["start"] is not None or s["format"]:
            how = FORMATS.get(s["format"], "формат " + s["format"]) if s["format"] else ""
            number = (("начинается с " + str(s["start"])) if s["start"] is not None else "") + \
                     (((", " if s["start"] is not None else "") + how) if how else "")
        f = s["footer"]
        footer = (("свой: " if f["own"] else "своего нет, берётся из предыдущей секции: ") + _footer(f))
        if s["first_footer"]["text"] or s["first_footer"]["page_field"]:
            footer += f"; для первой страницы: {_footer(s['first_footer'])}"
        header = _footer(s["header"]) if s["header"]["text"] or s["header"]["page_field"] else "—"
        out.append(f"| {s['n']} | {_range(s['pages'])} | {size} | {margins} | "
                   f"{'да' if s['title_page'] else 'нет'} | {number} | {cell(footer)} | {cell(header)} |")
    return out + [""]


def _parts(facts: dict, _rendered=None) -> list[str]:
    if not facts["parts"]:
        return []
    out = ["### Колонтитулы файла", ""]
    for p in facts["parts"]:
        name = f"{TYPED.get(p['kind'], p['kind'])}, {TYPED_KIND.get(p['type'], p['type'])} (секция {p['section']})"
        said = []
        if p["text"]:
            said.append(f"«{shown(p['text'], 60)}»")
        if "PAGE" in p["fields"]:
            said.append("поле PAGE")
        if p.get("align") in ALIGN:
            said.append(ALIGN[p["align"]])
        out.append(f"- {name}: " + (", ".join(said) or "пустой") + "."
                   + ("" if p["printed"] else f" Не печатается: {p['why']}."))
    return out + [""]


def _fields(facts: dict, _rendered=None) -> list[str]:
    fields = facts.get("fields") or {}
    if not fields:
        return ["### Поля", "", "Полей в файле нет.", ""]
    out = ["### Поля", "", "- По типам: " + "; ".join(f"{k} — {n}" for k, n in
                                                      sorted(fields.items(), key=lambda item: -item[1])) + "."]
    toc = "поле TOC" if facts["toc_field"] else "блок содержания" if facts["toc_sdt"] else "не найдено"
    out.append(f"- Содержание сделано: {toc}.")
    if facts["sites"]:
        groups: dict = defaultdict(list)
        for site in facts["sites"]:
            groups[site["keyword"], site["family"]].append(site)
        for (kw, family), ones in sorted(groups.items(), key=lambda item: (-len(item[1]), item[0])):
            pages = sorted({int(s["where"].split()[1]) for s in ones if s["where"].startswith("с. ")})
            out.append(f"- {kw} {family}".rstrip() + f" — {len(ones)}" + (f" ({_range(pages)})" if pages else "")
                       + (": " + "; ".join(f"{s['where']} «{s['instruction']}»" for s in ones[:4])
                          if len(ones) <= 4 else "") + ".")
    if facts["errors"]:
        out.append("- Надписи полей об ошибке: " + "; ".join(
            f"{e['where']} «{e['text']}»" for e in facts["errors"][:10]) + ".")
    return out + [""]


def _styles(facts: dict, _rendered=None) -> list[str]:
    styles = facts.get("styles") or {}
    if not styles:
        return []
    out = ["### Стили, которыми набран текст", "",
           "| Стиль | Абзацев | Уровень / роль | Что задаёт стиль (с учётом родительских) | Страницы |",
           "|---|---|---|---|---|"]
    if facts.get("default_style"):
        out.append(f"| (основной стиль файла) | — | — | {cell(facts['default_style'])} | — |")
    for name, st in styles.items():
        if st["level"]:
            role = f"уровень {st['level']}"
        elif st["role"] in ("struct", "appendix"):
            role = "структурный элемент шаблона" if st["role"] == "struct" else "заголовок приложения шаблона"
        else:
            role = "стиль шаблона" if st["template"] else ""
        out.append(f"| «{cell(name or 'без стиля')}» | {st['n']} | {cell(role)} | {cell(st['declared'] or '—')} | "
                   f"{_range(st['pages'])} |")
    return out + [""]


def _counts(facts: dict, _rendered=None) -> list[str]:
    c = facts["counts"]

    def line(name: str, key: str, pages: str | None, one: str, few: str, many: str) -> str | None:
        n = c.get(key) or 0
        if not n:
            return None
        where = _range(c.get(pages) or []) if pages else "—"
        return f"{name} — {n} {plural(n, one, few, many)}" + (f" ({where})" if where != "—" else "")

    rows = [
        line("Пустых абзацев", "empty_paragraphs", "empty_pages", "абзац", "абзаца", "абзацев"),
        line("Разрывов страниц, вставленных вручную", "manual_breaks", "break_pages", "разрыв", "разрыва", "разрывов"),
        line("Текстовых окон (надписей)", "textboxes", None, "окно", "окна", "окон"),
        line("Вставок из других документов (altChunk)", "alt_chunks", None, "вставка", "вставки", "вставок"),
        line("Объектов-формул", "math_objects", None, "объект", "объекта", "объектов"),
    ]
    out = [f"- {r}." for r in rows if r]
    if c.get("tables"):
        out.append(f"- Таблиц в файле — {c['tables']}.")
    return ["### Что ещё есть в файле", ""] + (out or ["- Ничего особого."]) + [""]


def _declared(facts: dict, _rendered=None) -> list[str]:
    d = facts["declared"]
    if not d["paragraphs"]:
        return []
    n = d["paragraphs"]
    out = [f"### Что задано в файле для основного текста ({n} {plural(n, 'абзац', 'абзаца', 'абзацев')} "
           f"от {BODY_LEAST} знаков, вне таблиц и содержания)", ""]
    everywhere = len(d["pages"])

    def where(pages) -> str:
        return f" ({_range(pages)})" if pages and len(pages) < 12 and len(pages) != everywhere else ""

    whole = sum(n for n, _p in d["fonts"].values()) or 1
    named = [(name, n, p) for name, (n, p) in sorted(d["fonts"].items(), key=lambda item: -item[1][0])
             if 100 * n / whole >= 1][:6]
    rest = whole - sum(n for _name, n, _p in named)
    out.append("- Шрифты: " + "; ".join(f"{name} — {_share(n, whole)} % знаков{where(p)}" for name, n, p in named)
               + (f"; прочие — {_share(rest, whole)} %" if 100 * rest / whole >= 0.5 else "") + ".")
    if d["colours"]:
        out.append("- Цвет шрифта, кроме чёрного: " + "; ".join(
            f"{colour(k) or k} — {n} знаков{where(p)}"
            for k, (n, p) in sorted(d["colours"].items(), key=lambda item: -item[1][0])[:6]) + ".")
    for word, table, digits in (("Интервал (в долях одинарного; 1,50 — полуторный)", d["line"], 2),
                                ("Интервал точным значением, пт", d["line_pt"], 1),
                                ("Отступ первой строки, см", d["first_cm"], 2)):
        if table:
            out.append(f"- {word}: " + "; ".join(
                f"{num(k, digits) if isinstance(k, float) else k} — {n}{where(p)}"
                for k, (n, p) in sorted(table.items(), key=lambda item: -item[1][0])[:5]) + ".")
    if d["before_after"]:
        bits = []
        for x in d["before_after"][:5]:
            if x["before"] is None and x["after"] is None:
                bits.append(f"не задан — {x['n']}{where(x['pages'])}")
            else:
                bits.append(f"{num(x['before'], 1) if x['before'] is not None else '—'} / "
                            f"{num(x['after'], 1) if x['after'] is not None else '—'} — {x['n']}{where(x['pages'])}")
        out.append("- Интервал до / после абзаца, пт: " + "; ".join(bits) + ".")
    if d["align"]:
        out.append("- Выравнивание: " + "; ".join(
            f"{ALIGN.get(k, k)} — {n}{where(p)}"
            for k, (n, p) in sorted(d["align"].items(), key=lambda item: -item[1][0])) + ".")
    return out + [""]


def _text(facts: dict, _rendered=None) -> list[str]:
    t = facts["text"]
    out = []
    for name, key in (("Набрано с переключателем «прописные»", "caps"), ("Подчёркнуто (не гиперссылки)", "underlined"),
                      ("Кегль меньше 8 пт", "small"),
                      ("Символы математического или символьного шрифта (Symbol, Cambria Math)", "symbol"),
                      ("Гиперссылки", "links")):
        n, pages = t[key]
        if n:
            out.append(f"- {name}: {n} знаков" + (f" ({_range(pages)})" if pages else "") + ".")
    if t["fills"]:
        out.append("- Заливка текста: " + "; ".join(
            f"{colour(k) or k} — {n} знаков" + (f" ({_range(p)})" if len(p) < 12 else "")
            for k, (n, p) in sorted(t["fills"].items(), key=lambda item: -item[1][0])) + ".")
    if t["hidden"]:
        out.append(f"- Скрытый текст (не печатается): {len(t['hidden'])} "
                   f"{plural(len(t['hidden']), 'фрагмент', 'фрагмента', 'фрагментов')} — "
                   + "; ".join(f"с. {p} «{x}»" for p, x in t["hidden"][:6]) + ".")
    if t["leading"]:
        out.append(f"- Абзацы, начинающиеся с пробелов или табуляции: {len(t['leading'])} — "
                   + "; ".join(f"с. {p}" + (f" ¶{k}" if k else "") + f" ({kind})"
                               for p, k, kind in t["leading"][:10]) + ".")
    return ["### Текст с особыми признаками", ""] + (out or ["- Ничего особого."]) + [""]
