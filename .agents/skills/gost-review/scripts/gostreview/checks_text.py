"""Text-level checks, part 1: title sheet, parts of the work, headings, table of contents.

Every function takes a :class:`Ctx` and adds findings to ``ctx.find``. A check
that cannot be done on this layer calls ``ctx.find.skip`` so the report says so
instead of staying silent.
"""
from __future__ import annotations

import re

from .classify import auto_number, bold_share, shown
from .findings import Ctx, listing, num, plural
from .rules_meta import STRUCT_ORDER
from .spec import placeholders
from .textutil import STRUCT_TITLES, UNNUMBERED_STRUCTS, YEAR, clip, flat, split_number, squash

# «на рисунках 4 – 7»: a reference to every object of the range (own keyword for each family)
FIG_RANGE = re.compile(r"(?:рисун\w*|рис\.?)\s+(\d+)\s*[-–—]\s*(\d+)", re.I)
TAB_RANGE = re.compile(r"(?:таблиц\w*|табл\.?)\s+(\d+)\s*[-–—]\s*(\d+)", re.I)
ABBR_FIG = re.compile(r"\bрис\.", re.I)
ABBR_TAB = re.compile(r"\bтабл\.", re.I)


# ---- helpers shared by the check modules ------------------------------------------------
def typed_text(block) -> str:
    """Text of a heading without its number, as it looks on the page."""
    text = squash(shown(block))
    if block.number:
        m = re.match(r"^" + re.escape(block.number) + r"\.?\s*", text)
        if m:
            text = text[m.end():]
    return text


def label(block) -> str:
    text = squash(shown(block))
    return f"«{clip(text, 60)}»" if text else ""


def page_note(block) -> str:
    return f" (с. {block.page})" if block.page else ""


def num_key(number: str):
    prefix, parts = split_number(number)
    return (prefix, parts) if parts else (prefix or "", [10 ** 6])


def numbering_problems(items: list) -> list[str]:
    """``items`` are (block, number) in document order; returns up to three descriptions.

    Both numberings GOST allows are understood: running numbers (1, 2, 3…) and
    numbers inside a section (2.1, 2.2…). The one most items use is expected.
    """
    if len(items) < 2:
        return []
    multi = sum(1 for _, num in items if "." in num) * 2 >= len(items)
    problems, counter, section = [], {}, ()
    for block, number in items:
        prefix, parts = split_number(number)
        if prefix or not parts:
            continue
        if multi:
            if len(parts) == 1:
                problems.append(f"«{number}» без номера раздела, хотя остальные пронумерованы по разделам")
                continue
            key = tuple(parts[:-1])
            if key != section:
                section, counter[key] = key, 0
            counter[key] += 1
            if parts[-1] != counter[key]:
                want = ".".join(str(p) for p in key + (counter[key],))
                problems.append(f"«{number}»{page_note(block)} — ожидался «{want}»")
                counter[key] = parts[-1]
        else:
            if len(parts) != 1:
                problems.append(f"«{number}» — остальные объекты пронумерованы сквозно")
                continue
            counter["n"] = counter.get("n", 0) + 1
            if parts[0] != counter["n"]:
                problems.append(f"«{number}»{page_note(block)} — ожидался «{counter['n']}»")
                counter["n"] = parts[0]
    return problems[:3]


def object_number(number: str) -> bool:
    """«12», «2.5», «А.3» is a number of a figure, a table or a formula; «2000» and «2024.5.1» are not."""
    _prefix, parts = split_number(number)
    return bool(parts) and len(parts) <= 3 and all(p <= 99 for p in parts)


def references(ctx: Ctx, pattern, abbr, rng) -> tuple[list, int, list, object]:
    """(referred numbers with their blocks, abbreviation count, ranges, first block with the abbreviation)."""
    numbers, ranges, short, where = [], [], 0, None
    for block in ctx.prose:
        if block.app is not None or not ctx.in_main(block):
            continue
        text = squash(shown(block))
        hits = abbr.findall(text)
        if hits and where is None:
            where = block
        short += len(hits)
        for m in pattern.finditer(text):
            number = next((g for g in m.groups() if g), None)
            # «добавить в таблицу 2000 элементов» is not a reference to table 2000
            if number and object_number(number):
                numbers.append((number, block))
        for m in rng.finditer(text):
            a, b = int(m.group(1)), int(m.group(2))
            if 0 < b - a < 30:
                ranges.extend(str(n) for n in range(a, b + 1))
    return numbers, short, ranges, where


def first_body_page(ctx: Ctx):
    return next((b.page for b in ctx.doc.blocks if b.kind not in ("title", "toc", "empty")), None)


# ---- титульный лист ----------------------------------------------------------------------
HEADER_LINES = ("МИНИСТЕРСТВО", "ФЕДЕРАЛЬНОЕ", "САНКТ-ПЕТЕРБУРГСКИЙ ГОСУДАРСТВЕННЫЙ")
LAB_PARTS = ("lab", "practice")      # kinds for which «Выводы» is an accepted closing part


def _title_pages(titles) -> list[list]:
    pages, current = [], []
    for block in titles:
        if current and block.starts_page:
            pages.append(current)
            current = []
        current.append(block)
    if current:
        pages.append(current)
    return pages


def _block_with(blocks, snippet: str):
    needle = flat(snippet)[:12]
    return next((b for b in blocks if needle and needle in flat(shown(b))), None)


def _line_at(text: str, phrase: str) -> int:
    """Where a line of the blank stands in the title text; -1 when absent."""
    m = re.search(re.escape(phrase) + r"(?![А-ЯA-Z])", text)
    return m.start() if m else -1


def check_title(ctx: Ctx) -> None:
    doc, f, ks = ctx.doc, ctx.find, ctx.ks
    titles = [doc.blocks[i] for i in doc.title_blocks]      # the assignment sheet is not a title
    if not titles:
        f.add("TTL-01", "Титульный лист не найден: первая страница не оформлена по бланку ГУАП.",
              page=1, where="титульный лист")
        for rule in ("TTL-02", "TTL-03", "TTL-05"):
            f.skip(rule, "титульный лист не найден")
        return
    if not doc.title_guap:
        if doc.title_form >= 3:
            # the form of the GUAP blank (кафедра, защита с оценкой, студент…), but «ГУАП» or nothing
            # in place of its header
            f.add("TTL-01", "Титульный лист сделан по форме бланка ГУАП, но без его шапки: нет "
                            "наименования университета (в бланке над кафедрой стоят три строки — "
                            "министерство, учреждение и университет).", block=titles[0], sev="minor")
        else:
            f.add("TTL-01", "Титульный лист оформлен не на бланке ГУАП: нет наименования университета.",
                  block=titles[0])
    pages = _title_pages(titles)
    if len(pages) > 1:
        where = ", ".join(str(p[0].page) for p in pages)
        f.add("TTL-04", f"В документе {len(pages)} {plural(len(pages), 'титульный лист', 'титульных листа', 'титульных листов')}"
                        f" (с. {where}) — должен остаться один.", block=pages[1][0])
    if doc.kind_detected and doc.kind and doc.kind_detected != doc.kind:
        f.add("TTL-02", f"Титульный лист для другого вида работы: на нём «{doc.kind_label}», "
                        f"а проверяется работа как «{ks.get('label', doc.kind)}».", block=titles[0])
        return
    spec_title = ks.get("title") or {}
    first_text = flat(" ".join(shown(b) for b in pages[0]))
    # the blank for distance learning has not got the lines of admission and of the supervisor:
    # when none of them is on the sheet, it is that blank and they are not demanded — as soon
    # as one of them is there, it is the full blank, and all of them are
    full = spec_title.get("not_in_distance_blank", [])
    distance = bool(full) and not any(line in first_text for line in full)
    missing, positions, names, essential = [], [], [], False
    for alts in spec_title.get("lines", []):
        if distance and alts[0] in full:
            continue
        at = max(_line_at(first_text, a) for a in alts)
        if at >= 0:
            positions.append(at)
            names.append(alts[0])
        elif not doc.title_guap and alts[0].startswith(HEADER_LINES):
            continue                 # the header is already reported by TTL-01
        else:
            missing.append(alts[0])
            essential = essential or alts[0].startswith("ДОПУСТИТЬ")
    work_type = spec_title.get("work_type", [])
    if work_type and not any(a in first_text for alts in work_type for a in alts):
        missing.insert(0, "строка с видом работы (" + " или ".join(a[0] for a in work_type) + ")")
        essential = True
    if missing:
        sev = None if essential or len(missing) >= 3 else "minor"
        f.add("TTL-02", "На титульном листе нет " + ("строк" if len(missing) > 1 else "строки")
              + " бланка: " + "; ".join(missing) + ".", block=pages[0][0], sev=sev)
    assignment = [doc.blocks[i] for i in doc.assignment_blocks]
    if assignment:
        a_text = flat(" ".join(shown(b) for b in assignment))

        def absent(lines: list[str]) -> list[str]:
            return [line for line in lines if line not in a_text]

        # the blank comes in two shapes — «Цель работы», «Задачи», «Содержание работы» or numbered
        # sections («1 Основные исходные данные…»): the shape whose lines are mostly there is the
        # one the student kept
        shape = min(spec_title.get("assignment_forms", []), key=lambda lines: len(absent(lines)), default=[])
        a_missing = absent(spec_title.get("assignment_lines", [])) + absent(shape)
        if a_missing:
            f.add("TTL-02", "В задании нет строк бланка: " + "; ".join(a_missing) + ".",
                  block=assignment[0])
    for (pa, na), (pb, nb) in zip(zip(positions, names), zip(positions[1:], names[1:])):
        if pb < pa:
            f.add("TTL-05", f"Строки титульного листа идут не в порядке бланка: «{nb}» стоит "
                            f"раньше «{na}».", block=pages[0][0], sev="minor")
            break
    whole = flat(" ".join(shown(b) for b in titles))
    gaps: list[str] = []
    spans: list[tuple[int, int]] = []
    first_gap = None
    for pattern, comment in placeholders(ctx.spec):
        for m in pattern.finditer(whole):
            if any(m.start() < b and m.end() > a for a, b in spans):
                continue
            spans.append((m.start(), m.end()))
            gaps.append(f"{comment} («{clip(m.group(0).strip(), 30)}»)")
            first_gap = first_gap or _block_with(titles, m.group(0))
    if not YEAR.search(" ".join(shown(b) for b in titles)) and not any("год" in g for g in gaps):
        gaps.append("год")
    if re.search(r"ГР\.?\s*№|ГРУПП[ЫЕ]\s*№", first_text) and \
            not re.search(r"(?:ГР\.?\s*№|ГРУПП[ЫЕ]\s*№)\s*\(?\d", first_text):
        gaps.append("номер группы")
    if gaps:
        unique = list(dict.fromkeys(gaps))
        more = f" и ещё {len(unique) - 8}" if len(unique) > 8 else ""
        f.add("TTL-03", "Не заполнены поля титульного листа: " + "; ".join(unique[:8]) + more + ".",
              block=first_gap or pages[0][0])


# ---- состав и порядок частей ---------------------------------------------------------------
def check_structure(ctx: Ctx) -> None:
    doc, f, ks = ctx.doc, ctx.find, ctx.ks
    names = [s.struct for s in ctx.structs]
    start = first_body_page(ctx)
    for name in ks.get("required_parts", []):
        if name in ("СОДЕРЖАНИЕ", "СПИСОК ИСПОЛЬЗОВАННЫХ ИСТОЧНИКОВ"):
            continue                      # they have their own checks: ST-03 and ST-02
        if name not in names:
            f.add("ST-01", f"Отсутствует {STRUCT_TITLES[name]} — обязательная часть работы.", page=start)
    if ks.get("assignment") and not doc.assignment:
        f.add("ST-01", "Нет задания на выполнение выпускной работы (второй лист ВКР).", page=2)
    seen: dict = {}
    for s in ctx.structs:
        seen.setdefault(s.struct, []).append(s)
    for name, blocks in seen.items():
        if len(blocks) > 1:
            f.add("ST-06", f"«{STRUCT_TITLES.get(name, name)}» встречается {len(blocks)} раза — "
                           f"каждая часть должна быть в одном экземпляре.", block=blocks[1])
    ranked = [(STRUCT_ORDER.index(s.struct), s) for s in ctx.structs if s.struct in STRUCT_ORDER]
    for (ra, a), (rb, b) in zip(ranked, ranked[1:]):
        if rb < ra:
            f.add("ST-04", f"Части работы идут не по порядку: «{STRUCT_TITLES[b.struct]}» стоит "
                           f"раньше «{STRUCT_TITLES[a.struct]}».", block=b)
            break
    sections = [h for h in ctx.headings if h.level == 1 and h.app is None]
    has_intro = ctx.main[0] >= 0
    for h in sections:
        if has_intro and not ctx.in_main(h):
            side = "до введения" if h.idx < ctx.main[0] else "после заключения"
            f.add("ST-04", f"Раздел {h.number} расположен {side}.", block=h)
    if ks.get("required_parts"):
        if not sections:
            f.add("ST-05", "Основная часть не разделена на разделы: заголовков разделов с номерами не найдено.",
                  page=start)
    elif not ctx.headings and (doc.pages or 0) >= 4 and len(ctx.prose) >= 15:
        f.add("ST-05", "В работе нет заголовков: текст не разбит на разделы.", sev="minor", page=start)
    for s in ctx.structs:
        if s.struct in ("СОДЕРЖАНИЕ", "РЕФЕРАТ", "ТЕРМИНЫ И ОПРЕДЕЛЕНИЯ",
                        "ПЕРЕЧЕНЬ СОКРАЩЕНИЙ И ОБОЗНАЧЕНИЙ"):
            continue
        nxt = ctx.next_content(s)
        if nxt is not None and (nxt.kind in ("struct", "appendix")
                                or nxt.kind == "heading" and nxt.level == 1):
            f.add("ST-07", f"«{STRUCT_TITLES.get(s.struct, s.struct)}» пусто: сразу после заголовка "
                           f"идёт {label(nxt)}.", block=s)
    for s in ctx.structs:
        if s.struct in ("ТЕРМИНЫ И ОПРЕДЕЛЕНИЯ", "ПЕРЕЧЕНЬ СОКРАЩЕНИЙ И ОБОЗНАЧЕНИЙ"):
            _glossary(ctx, s)


def _glossary(ctx: Ctx, struct_block) -> None:
    rows: dict = {}
    cells = []
    for block in ctx.doc.blocks[struct_block.idx + 1:]:
        if block.kind in ("struct", "appendix") or block.kind == "heading" and block.level == 1:
            break
        if not block.visible:
            continue
        cells.append(block)
        key = (block.table_id, block.row) if block.in_table else ("loose", block.idx)
        rows.setdefault(key, block)
    terms = [re.split(r"\s+[-—–]\s+|\s+\(", squash(shown(b)), 1)[0].strip() for b in rows.values()]
    if len(terms) >= 4:
        keys = [(1 if t[:1].isascii() else 0, t.lower()) for t in terms if t]
        inversions = sum(1 for a, b in zip(keys, keys[1:]) if b < a)
        if inversions >= max(1, len(keys) // 5):
            ctx.find.add("ST-08", f"Перечень не упорядочен по алфавиту ({inversions} "
                                  f"{plural(inversions, 'нарушение', 'нарушения', 'нарушений')} порядка).",
                         block=struct_block)
    dotted = [b for b in cells if squash(shown(b)).rstrip().endswith((".", ","))]
    if dotted:
        ctx.find.add("ST-09", f"В перечне {len(dotted)} {plural(len(dotted), 'строка', 'строки', 'строк')} "
                              f"заканчивается знаком препинания.", block=dotted[0])


# ---- заголовки -----------------------------------------------------------------------------
def _decorations(ctx: Ctx, block) -> None:
    if squash(shown(block)).rstrip().endswith("."):
        ctx.find.add("HD-05", f"В конце заголовка {label(block)} стоит точка.", block=block)
    total = sum(len(s.text.strip()) for s in block.segs if s.text != "\ufffc")
    if total and sum(len(s.text.strip()) for s in block.segs if s.underline) / total > 0.2:
        ctx.find.add("HD-04", f"Заголовок {label(block)} подчёркнут.", block=block)


def _starts_page(ctx: Ctx, block, what: str, verb: str, sev: str | None = None) -> None:
    rule = ctx.ks.get("new_page") if ctx.doc.kind else None
    if rule is not None:
        # lab and practice reports: in a short report parts may follow one another (spec: new_page)
        if ctx.doc.pages is not None and ctx.doc.pages < rule.get("min_pages", 0):
            ctx.find.skip("HD-11", f"в работе меньше {rule.get('min_pages')} страниц: части короткого отчёта "
                                   f"могут идти подряд")
            return
        sev = rule.get("sev")
    if ctx.opens_page(block) is False:
        ctx.find.add("HD-11", f"{what} не {verb} с новой страницы{page_note(block)}.", block=block, sev=sev)


def check_headings(ctx: Ctx) -> None:
    f = ctx.find
    # in a lab or practice report the GOST style of a structural heading is a recommendation (spec: struct_style);
    # a work of a kind that is not told from its title sheet is checked the same way
    light = ctx.ks.get("struct_style", "minor" if ctx.doc.kind is None else None)
    for s in ctx.structs:
        typed = typed_text(s)
        name = STRUCT_TITLES.get(s.struct, s.struct)
        misnamed = bool(s.title) and flat(typed) != flat(s.title or "")
        if s.number or (auto_number(s) and s.struct in UNNUMBERED_STRUCTS):
            f.add("HD-10", f"«{name}» пронумеровано — у этого элемента номера не ставят.", block=s)
        if misnamed:
            rule = "TOC-09" if s.struct == "СОДЕРЖАНИЕ" else "HD-17"
            # in a lab or practice report the closing part is customarily called «Выводы»
            if not (rule == "HD-17" and ctx.doc.kind in LAB_PARTS and flat(typed) == "ВЫВОДЫ"):
                f.add(rule, f"Часть названа «{typed}», а по ГОСТ — «{s.title}».", block=s)
        if typed and typed != typed.upper():
            f.add("HD-01", f"Заголовок {label(s)} набран не прописными буквами.", block=s, sev=light)
        if s.align != "center":
            f.add("HD-02", f"Заголовок {label(s)} не в середине строки.", block=s, sev=light)
        if bold_share(s) < 0.6:
            f.add("HD-03", f"Заголовок {label(s)} не полужирный.", block=s, sev=light)
        _decorations(ctx, s)
        _starts_page(ctx, s, f"Часть «{name}»", "начата")
    for h in ctx.headings:
        typed = h.title or ""
        if h.sep == "." or (h.marker or "").endswith("."):
            f.add("HD-08", f"После номера заголовка стоит точка: {label(h)}.", block=h)
        if h.level in (1, 2) and bold_share(h) < 0.6:
            f.add("HD-06", f"Заголовок {label(h)} не полужирный.", block=h)
        indent = ctx.indent(h)
        if indent is not None:
            if indent < 0.6:
                f.add("HD-07", f"У заголовка {label(h)} нет абзацного отступа.", block=h)
            elif indent > 2.0 or abs(indent - 1.25) > ctx.tol_indent:
                f.add("HD-07", f"Абзацный отступ заголовка {num(indent)} см вместо 1,25.", block=h)
        if typed:
            if typed[0].islower():
                f.add("HD-09", f"Название в заголовке начинается со строчной буквы: {label(h)}.", block=h)
            elif typed == typed.upper() and len(typed) > 6:
                f.add("HD-09", f"Название в заголовке набрано прописными буквами: {label(h)}.", block=h)
        _decorations(ctx, h)
        if h.level == 1 and h.app is None:
            _starts_page(ctx, h, f"Раздел {h.number}", "начат")
        if h.left_cm and h.left_cm > 0.6 and (h.lines >= 2 or len(typed) > 75):
            f.add("HD-13", f"У заголовка {label(h)} задан левый отступ: перенесённая строка "
                           f"начнётся не от края.", block=h)
        # the official GUAP template separates the number with an ordinary space: only --strict asks for more
        if ctx.strict and ctx.doc.has_docx and not h.marker and re.match(r"\d+(?:\.\d+)* ", h.text.strip()):
            f.add("HD-16", f"Номер в заголовке «{h.title or ''}» отделён обычным пробелом.", block=h)
        if h.carries_text:
            f.add("HD-18", f"Текст раздела набран в одном абзаце с заголовком «{h.title or ''}».",
                  block=h)
    _sequence(ctx)


def _sequence(ctx: Ctx) -> None:
    """Sections follow each other; a subsection continues the section it is in."""
    f, last, app, shown_problems = ctx.find, [], None, 0
    for h in ctx.headings:
        if h.app != app:
            last, app = [], h.app
        if not h.number:
            continue
        prefix, parts = split_number(h.number)
        if prefix or not parts:
            continue
        parts = parts[:3]
        depth = len(parts)
        wrong = None
        if depth == 1:
            if parts[0] != (last[0] + 1 if last else 1):
                wrong = (f"после раздела {last[0]} идёт {parts[0]}" if last
                         else f"нумерация начинается с {parts[0]}, а не с 1")
        elif parts[:-1] != last[:depth - 1]:
            wrong = (f"подраздел {h.number} не продолжает раздел {last[0]}" if last
                     else f"подраздел {h.number} стоит раньше раздела "
                          f"{'.'.join(str(p) for p in parts[:-1])}")
        else:
            want = (last[depth - 1] if len(last) >= depth else 0) + 1
            if parts[-1] != want:
                wrong = f"{h.number} — ожидалось {'.'.join(str(p) for p in parts[:-1] + [want])}"
        if wrong and shown_problems < 3:
            f.add("HD-12", f"Нарушена нумерация: {wrong}.", block=h)
            shown_problems += 1
        last = parts


# ---- содержание ------------------------------------------------------------------------------
def _is_long(ctx: Ctx) -> bool:
    pages = ctx.doc.pages
    if pages:
        return pages > ctx.spec["toc_min_pages"]
    cached = ctx.doc.docx.cached_pages if ctx.doc.docx else None
    return cached > ctx.spec["toc_min_pages"] if cached else len(ctx.paragraphs) >= 120


def _toc_pairs(ctx: Ctx):
    targets = [(typed_text(s), s, 1) for s in ctx.structs if s.struct != "СОДЕРЖАНИЕ"]
    for h in ctx.headings:
        if h.level is None or h.level <= 3:
            targets.append(((h.number + " " if h.number else "") + (h.title or ""), h, h.level or 1))
    for head, title in ctx.appendices:
        key = "ПРИЛОЖЕНИЕ " + head.app + (". " + squash(shown(title)) if title is not None else "")
        targets.append((key, head, 1))
    used, pairs, missing = set(), [], []
    for key, block, _level in targets:
        want = flat(key)
        hit = None
        for entry in ctx.toc_entries:
            if entry.idx in used:
                continue
            got = flat(entry.title or "")
            # a line inside the contents that is not an entry (no page number) matches nothing:
            # every text «starts with» an empty one
            if got and (got == want or len(want) >= 25 and (got.startswith(want[:25]) or want.startswith(got[:25]))):
                hit = entry
                break
        if hit is None:
            missing.append(block)
        else:
            used.add(hit.idx)
            pairs.append((block, hit))
    orphans = [e for e in ctx.toc_entries if e.idx not in used]
    return pairs, missing, orphans


def _toc_offset(ctx: Ctx, entry) -> float:
    """Where the text of an entry starts: paragraph indent plus typed leading spaces."""
    lead = len(entry.text) - len(entry.text.lstrip(" "))
    dominant = entry.dominant()
    size = dominant.size if dominant is not None and dominant.size else 14
    return ctx.offset(entry) + lead * size * 0.25 / 28.35


def check_toc(ctx: Ctx) -> None:
    doc, f = ctx.doc, ctx.find
    entries = ctx.toc_entries
    has_head = "СОДЕРЖАНИЕ" in ctx.struct_names
    need = ctx.ks.get("toc", "if_long") == "always" or _is_long(ctx)
    if not has_head and not entries:
        if need:
            # in lab and practice reports the contents is a warning, not a breach (spec: toc_missing)
            f.add("ST-03", "Отсутствует содержание.", sev=ctx.ks.get("toc_missing"), page=first_body_page(ctx))
        else:
            f.skip("TOC-02", "содержания нет, и по объёму работы оно не обязательно")
        return
    if has_head and not entries:
        f.add("TOC-02", "В содержании нет записей.", block=_struct(ctx, "СОДЕРЖАНИЕ"))
        return
    if not has_head:
        f.add("TOC-09", "Записи содержания есть, а заголовка «СОДЕРЖАНИЕ» над ними нет.", block=entries[0])
    if doc.has_docx and not doc.docx.toc_field and not doc.docx.toc_sdt:
        f.add("TOC-01", "Содержание набрано вручную, а не собрано автоматически по заголовкам.",
              block=entries[0])
    pairs, missing, orphans = _toc_pairs(ctx)
    big = [b for b in missing if b.kind in ("struct", "appendix") or b.kind == "heading" and b.level == 1]
    subs = [b for b in missing if b.kind == "heading" and (b.level or 1) >= 2 and b.number]
    if big:
        names = [typed_text(b) if b.kind == "struct" else squash(shown(b)) for b in big]
        f.add("TOC-02", "В содержании нет: " + "; ".join(clip(n, 40) for n in names[:6]) + ".",
              block=entries[0])
    if subs:
        f.add("TOC-06", f"В содержании нет {len(subs)} {plural(len(subs), 'подраздела', 'подразделов', 'подразделов')}"
                        f" ({listing(h.number for h in subs)}).", block=entries[0])
    if orphans:
        f.add("TOC-05", f"В содержании {len(orphans)} {plural(len(orphans), 'запись', 'записи', 'записей')}, "
                        f"которых нет в тексте: {label(orphans[0])}.", block=orphans[0])
    wrong = [f"«{clip(e.title or '', 30)}» — в содержании {e.number}, фактически {t.page}"
             for t, e in pairs if t.page_exact and e.number and str(t.page) != e.number]
    if wrong:
        f.add("TOC-03", "Номера страниц в содержании не совпадают с фактическими: "
                        + "; ".join(wrong[:3]) + ".", block=entries[0])
    numbers = [int(e.number) for e in entries if e.number and e.number.isdigit()]
    if doc.pages_exact and any(b < a for a, b in zip(numbers, numbers[1:])):
        f.add("TOC-04", "Номера страниц в содержании идут не по возрастанию.", block=entries[0])
    plain = [e for e in entries if e.sep is None]
    if plain:
        f.add("TOC-07", f"У {len(plain)} {plural(len(plain), 'записи', 'записей', 'записей')} содержания нет "
                        f"отточия перед номером страницы.", block=plain[0])
    levelled = [(t, e) for t, e in pairs if t.kind == "heading" and t.level in (1, 2)]
    ones = [_toc_offset(ctx, e) for t, e in levelled if t.level == 1]
    twos = [_toc_offset(ctx, e) for t, e in levelled if t.level == 2]
    if ones and twos and sum(1 for o in twos if o <= max(ones) + 0.2) * 2 >= len(twos):
        f.add("TOC-08", "Обозначения подразделов в содержании не сдвинуты относительно разделов.",
              block=entries[0])


def _struct(ctx: Ctx, name: str):
    return next(s for s in ctx.structs if s.struct == name)
