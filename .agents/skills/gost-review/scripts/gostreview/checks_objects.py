"""Text-level checks, part 2: figures, tables, formulas, appendices, sources, lists."""
from __future__ import annotations

import re
from collections import Counter

from .checks_text import (ABBR_FIG, ABBR_TAB, FIG_RANGE, TAB_RANGE, first_body_page, label, num_key,
                          numbering_problems, page_note, references)
from .classify import bold_share, shown
from .findings import Ctx, listing, num, plural
from .textutil import (ACCESS_DATE, APPENDIX_FORBIDDEN, APP_REF, CITE, FIG_REF, TAB_REF, URL_BARE,
                       URL_LABEL, YEAR, clip, numbers_in, split_number, squash)

FIGURE_KINDS = ("image", "vector")
NUMBER_END = re.compile(r"\((\d+(?:\.\d+)*)\)\s*$")
TINY_CM = 1.2
DASHES = ("—", "–")


def _tiny(image) -> bool:
    return bool(image.width_cm and image.height_cm and image.width_cm < TINY_CM
                and image.height_cm < TINY_CM)


def _formula_like(image) -> bool:
    """A wide and low picture standing alone in a paragraph is usually a formula."""
    return bool(image.height_cm and image.width_cm and image.height_cm <= 1.6
                and image.width_cm <= 12 and image.width_cm / image.height_cm >= 2)


def figure_blocks(ctx: Ctx) -> list:
    """(block, pictures) for every illustration outside tables and the title sheet."""
    out = []
    for block in ctx.doc.blocks:
        if block.kind == "title" or block.in_table:
            continue
        pics = [im for im in block.images if im.kind in FIGURE_KINDS and not _tiny(im)]
        if not pics:
            continue
        if not block.visible and len(pics) == 1 and _formula_like(pics[0]):
            nxt = ctx.next_content(block)
            if not (nxt is not None and nxt.kind == "caption" and nxt.caption == "fig"):
                continue
        out.append((block, pics))
    return out


def size_label(pic) -> str:
    """«изображение 16,5 × 8,6 см» — the quote of a remark about one picture of several on a page:
    the size tells one of them from another."""
    if pic.width_cm and pic.height_cm:
        return f"изображение {num(pic.width_cm, 1)} × {num(pic.height_cm, 1)} см"
    return ""


def _caption_problems(cap) -> list[str]:
    problems = []
    proper = "Рисунок" if cap.caption == "fig" else "Таблица"
    if cap.word != proper:
        problems.append(f"«{cap.word}» вместо «{proper}»")
    name = cap.title or ""
    if not name:
        problems.append("нет названия")
    elif cap.sep is None:
        problems.append("нет тире между номером и названием")
    elif cap.sep not in DASHES:
        problems.append(f"между номером и названием «{cap.sep}» вместо тире")
    if name:
        if name[0].islower():
            problems.append("название со строчной буквы")
        if name.endswith("."):
            problems.append("точка в конце названия")
    return problems


def _check_references(ctx: Ctx, captions, no_ref: str, ghost: str, abbr: str, pattern,
                      abbr_pattern, rng, abbr_text: str, one: str, many: str) -> None:
    f = ctx.find
    numbers, short, ranges, where = references(ctx, pattern, abbr_pattern, rng)
    have = {c.number: c for c in captions if c.app is None}
    have_app = {c.number for c in captions if c.app is not None}
    cited = {n for n, _ in numbers} | set(ranges)
    uncited = sorted((n for n in have if n not in cited), key=num_key)
    if uncited:
        f.add(no_ref, f"В тексте нет ссылки на {one} {listing(uncited)} — на каждый объект должна быть "
                      f"ссылка.", block=have[uncited[0]])
    missing = sorted((n for n in cited if n not in have and n not in have_app), key=num_key)
    if missing:
        block = next((b for n, b in numbers if n == missing[0]), None)
        f.add(ghost, f"Ссылка на несуществующий объект: {many} {listing(missing)}.", block=block)
    if short and where is not None:
        f.add(abbr, f"В тексте {short} {plural(short, 'ссылка', 'ссылки', 'ссылок')} с сокращением "
                    f"«{abbr_text}» — пишут слово полностью.", block=where)


def _figure_groups(ctx: Ctx) -> list[list]:
    """Pictures that stand together (nothing but text between them is a line of the same figure).

    A tall screenshot is often cut into several pictures; they all have one caption.
    """
    groups, current = [], []
    for block, pics in figure_blocks(ctx):
        if current and any(b.visible for b in ctx.doc.blocks[current[-1][0].idx + 1:block.idx]):
            groups.append(current)
            current = []
        current.append((block, pics))
    if current:
        groups.append(current)
    return groups


def check_figures(ctx: Ctx) -> None:
    doc, f = ctx.doc, ctx.find
    used = set()
    for group in _figure_groups(ctx):
        block, pics = group[0][0], [pic for _b, p in group for pic in p]
        last = group[-1][0]
        ahead = [b for b in ctx.doc.blocks[last.idx + 1:last.idx + 3] if b.visible or b.images]
        nxt = ahead[0] if ahead else None
        # a short explanatory line («Подрисуночный текст») may stand between picture and caption
        caption = next((b for b in ahead[:2] if b.kind == "caption" and b.caption == "fig"
                        and (b is nxt or (len(nxt.visible) <= 150 and not nxt.images))), None)
        if caption is not None:
            used.add(caption.idx)
        else:
            prev = ctx.prev_content(block)
            if prev is not None and prev.kind == "caption" and prev.caption == "fig":
                used.add(prev.idx)
                f.add("FIG-07", "Подпись рисунка стоит над рисунком, а должна быть под ним.", block=prev)
            else:
                f.add("FIG-01", "Рисунок без подписи вида «Рисунок N — Название».", block=block)
        for pic in pics:
            dpi = pic.dpi
            if dpi and dpi < 110:
                f.add("FIG-08", f"Изображение вставлено с разрешением около {dpi} dpi — при печати оно "
                                f"будет размытым.", block=block, quote=size_label(pic))
    if doc.has_docx:
        for cap in ctx.fig_captions:
            near = any(im.kind in FIGURE_KINDS for b in doc.blocks[max(0, cap.idx - 3):cap.idx + 1]
                       for im in b.images)
            if cap.idx not in used and not near:
                f.add("FIG-01", "Есть подпись рисунка, а самого рисунка перед ней нет.", block=cap)
    for cap in ctx.fig_captions:
        problems = _caption_problems(cap)
        if problems:
            f.add("FIG-02", "Подпись рисунка не вида «Рисунок N — Название»: " + "; ".join(problems) + ".",
                  block=cap)
        if cap.align != "center":
            f.add("FIG-07", "Подпись рисунка не по центру.", block=cap)
        if cap.app is not None and cap.number and not split_number(cap.number)[0]:
            f.add("FIG-10", f"Рисунок в приложении пронумерован «{cap.number}» без обозначения "
                            f"приложения — нужно «{cap.app}.{cap.number}».", block=cap)
        if cap.lines >= 2 and (ctx.line_multiple(cap) or 1.0) > 1.2:
            f.add("FIG-11", "Многострочная подпись рисунка набрана не через один интервал.", block=cap)
    problems = numbering_problems([(c, c.number) for c in ctx.fig_captions
                                   if c.app is None and c.number])
    if problems:
        first = next(c for c in ctx.fig_captions if c.app is None and c.number)
        f.add("FIG-03", "Нумерация рисунков нарушена: " + "; ".join(problems) + ".", block=first)
    _check_references(ctx, ctx.fig_captions, "FIG-04", "FIG-05", "FIG-06", FIG_REF, ABBR_FIG, FIG_RANGE,
                      "рис.", "рисунок", "рисунки")


def check_tables(ctx: Ctx) -> None:
    doc, f, blocks = ctx.doc, ctx.find, ctx.doc.blocks
    for table in ctx.tables:
        if table["title_page"] or table["layout"] or table.get("listing") or table.get("continued"):
            continue
        first = blocks[table["first_block"]]
        if ctx.caption_before(first) is not None:
            continue
        prev = ctx.prev_content(first)
        if prev is not None and prev.kind == "cont":
            continue
        sample = clip(", ".join(t for t in table.get("first_row", []) if t), 60)
        f.add("TAB-01", "Таблица без наименования «Таблица N — Название» над ней.", block=first,
              quote=sample)
        # a rendered PDF shows the repeated header itself (checks_pdf); the DOCX setting alone is used then
        if doc.has_docx and not doc.has_layout and table["rows"] >= 36 and not table["header_repeat"]:
            f.add("TAB-07", "У длинной таблицы не повторяются заголовки граф при переносе.", block=first,
                  quote=sample)
        if doc.has_docx:
            weak = [t for t in table.get("first_row", [])[:12]
                    if t and (t.rstrip().endswith(".") or t[0].islower())]
            if weak:
                f.add("TAB-09", "Заголовки граф таблицы — с прописной буквы и без точки в конце: "
                                + listing(weak[:3], fmt=lambda t: f"«{clip(t, 25)}»") + ".", block=first)
    if doc.has_docx:
        for cap in ctx.tab_captions:
            nxt = ctx.next_content(cap)
            if nxt is None or not nxt.in_table:
                f.add("TAB-02", "Есть наименование таблицы, а самой таблицы под ним нет.", block=cap)
    for cap in ctx.tab_captions:
        problems = _caption_problems(cap)
        if cap.align in ("center", "right"):
            problems.append("наименование не слева, а " + ("по центру" if cap.align == "center" else "справа"))
        if (ctx.indent(cap) or 0) > 0.5:
            problems.append("с абзацным отступом — наименование пишут без отступа")
        if problems:
            f.add("TAB-02", "Наименование таблицы не вида «Таблица N — Название» слева над таблицей: "
                            + "; ".join(problems) + ".", block=cap)
        if cap.app is not None and cap.number and not split_number(cap.number)[0]:
            f.add("TAB-08", f"Таблица в приложении пронумерована «{cap.number}» без обозначения "
                            f"приложения — нужно «{cap.app}.{cap.number}».", block=cap)
    problems = numbering_problems([(c, c.number) for c in ctx.tab_captions
                                   if c.app is None and c.number])
    if problems:
        first = next(c for c in ctx.tab_captions if c.app is None and c.number)
        f.add("TAB-03", "Нумерация таблиц нарушена: " + "; ".join(problems) + ".", block=first)
    _check_references(ctx, ctx.tab_captions, "TAB-04", "TAB-05", "TAB-05", TAB_REF, ABBR_TAB, TAB_RANGE,
                      "табл.", "таблицу", "таблицы")


def check_formulas(ctx: Ctx) -> None:
    f = ctx.find
    formulas = ctx.by_kind["formula"]
    with_number = [(b, m.group(1)) for b in formulas if (m := NUMBER_END.search(b.visible))]
    if len(with_number) < len(formulas):
        block = next(b for b in formulas if not NUMBER_END.search(b.visible))
        f.add("EQ-01", f"Формул без номера {len(formulas) - len(with_number)} из {len(formulas)} — номер "
                       f"ставят в круглых скобках у правого края строки («(1)»).", block=block)
    problems = numbering_problems(with_number)
    if problems:
        f.add("EQ-01", "Нумерация формул нарушена: " + "; ".join(problems) + ".", block=with_number[0][0])
    for block in formulas:
        nxt = ctx.next_content(block)
        if nxt is not None and nxt.kind in ("body", "list") and nxt.app == block.app and \
                re.match(r"где\s*:", squash(shown(nxt)), re.I):
            f.add("EQ-02", "После слова «где» не ставят двоеточие.", block=nxt)


def check_appendices(ctx: Ctx) -> None:
    f, apps = ctx.find, ctx.appendices
    allowed = ctx.spec["appendix_letters"]
    for index, (head, title) in enumerate(apps):
        typed = re.match(r"ПРИЛОЖЕНИЕ\s+(\S+)", squash(shown(head)), re.I)
        designator = typed.group(1) if typed else (head.app or "")
        if not squash(shown(head)).startswith("ПРИЛОЖЕНИЕ"):
            f.add("APP-02", "Слово «ПРИЛОЖЕНИЕ» набрано не прописными буквами.", block=head)
        if head.align != "center":
            f.add("APP-02", "«ПРИЛОЖЕНИЕ» не в середине строки.", block=head)
        if ctx.opens_page(head) is False:
            f.add("APP-01", f"Приложение {head.app} не начато с новой страницы{page_note(head)}.",
                  block=head)
        if title is None:
            nxt = ctx.next_content(head)
            if nxt is not None and nxt.app == head.app and nxt.kind not in ("caption", "cont"):
                f.add("APP-03", f"У приложения {head.app} нет заголовка: название записывают отдельной "
                                f"строкой под словом «ПРИЛОЖЕНИЕ».", block=head)
        else:
            text = squash(shown(title))
            problems = []
            if text and text[0].islower():
                problems.append("заголовок начинается со строчной буквы")
            if text == text.upper() and len(text) > 6:
                problems.append("заголовок набран прописными буквами")
            if bold_share(title) < 0.6:
                problems.append("заголовок не полужирный")
            if title.align != "center":
                problems.append("заголовок не по центру")
            if text.endswith("."):
                problems.append("в конце заголовка точка")
            if problems:
                f.add("APP-03", "Заголовок приложения оформлен не по правилам: " + "; ".join(problems)
                      + ".", block=title)
        upper = designator.upper()
        if upper.isdigit() and index < len(allowed):
            f.add("APP-04", f"Приложение обозначено цифрой «{designator}» — обозначают прописными "
                            f"буквами, начиная с А.", block=head)
        elif upper in APPENDIX_FORBIDDEN:
            f.add("APP-04", f"Приложение обозначено буквой «{designator}», которую ГОСТ исключает.",
                  block=head)
        elif designator.islower():
            f.add("APP-04", f"Приложение обозначено строчной буквой «{designator}».", block=head)
        elif not upper.isdigit() and index < len(allowed) and upper != allowed[index] \
                and (index == 0 or apps[index - 1][0].app == allowed[index - 1]):
            f.add("APP-04", f"Приложение обозначено «{designator}», а по порядку должно быть "
                            f"«{allowed[index]}».", block=head)
    if len(apps) == 1 and apps[0][0].app and apps[0][0].app != "А" and not apps[0][0].app.isdigit() \
            and not apps[0][0].app.isascii():
        f.add("APP-04", "Единственное приложение обозначают «ПРИЛОЖЕНИЕ А».", block=apps[0][0])
    # references to the appendices in the main text
    first_ref: dict = {}
    for block in ctx.prose:
        if block.app is not None:
            continue
        for m in APP_REF.finditer(squash(shown(block))):
            first_ref.setdefault(m.group(1).upper(), block)
    for head, _title in apps:
        if head.app and head.app.upper() not in first_ref:
            f.add("APP-05", f"В тексте нет ссылки на приложение {head.app}.", block=head)
    cited = [(first_ref[head.app.upper()].idx, head.app) for head, _t in apps
             if head.app and head.app.upper() in first_ref]
    for (ia, a), (ib, b) in zip(cited, cited[1:]):
        if ib < ia:
            f.add("APP-06", f"Приложение {b} упоминается в тексте раньше приложения {a} — приложения "
                            f"располагают в порядке ссылок.", block=first_ref[b])
            break


def _description(block) -> str:
    return re.sub(r"^\d{1,3}[.)]?\s*", "", squash(shown(block)))


def check_sources(ctx: Ctx) -> None:
    doc, f, ks = ctx.doc, ctx.find, ctx.ks
    if doc.facts.get("sample_sources"):
        for rule in ("SRC-01", "SRC-02", "SRC-03", "SRC-04", "SRC-05", "SRC-06", "SRC-07", "SRC-08"):
            f.skip(rule, "в работе остался образец списка источников из шаблона ГУАП (см. CLN-04)")
        return
    sources = ctx.sources
    numbered = [s for s in sources if s.number]
    if not numbered:
        sev = ks.get("sources", "minor")
        has_head = "СПИСОК ИСПОЛЬЗОВАННЫХ ИСТОЧНИКОВ" in ctx.struct_names
        cited = any(CITE.search(squash(shown(b))) for b in ctx.prose)
        if has_head:
            f.add("ST-02", "Список использованных источников пуст.",
                  block=next(s for s in ctx.structs if s.struct == "СПИСОК ИСПОЛЬЗОВАННЫХ ИСТОЧНИКОВ"))
        elif sev == "major" or cited:
            f.add("ST-02", "Отсутствует список использованных источников.", sev=sev,
                  page=first_body_page(ctx))
        return
    odd = []
    for s in sources:
        text = squash(shown(s))
        if s.marker:
            if not re.fullmatch(r"\d+\.", s.marker):
                odd.append(s)
        elif s.number:
            m = re.match(r"^(\d{1,3})([.)]?)\s*", squash(s.text))
            if m and m.group(2) != ".":
                odd.append(s)
        elif not (len(text) <= 60 and not YEAR.search(text) and not text.endswith((".", "—", "-"))):
            odd.append(s)
    if odd:
        f.add("SRC-01", f"Источники пронумерованы не по ГОСТ («1. …»): {len(odd)} "
                        f"{plural(len(odd), 'запись', 'записи', 'записей')}.", block=odd[0])
    problems = numbering_problems([(s, s.number) for s in numbered])
    if problems:
        f.add("SRC-02", "Нумерация источников нарушена: " + "; ".join(problems) + ".",
              block=numbered[0])
    indents = [i for i in (ctx.indent(s) for s in sources) if i is not None]
    if indents and sum(1 for i in indents if i < 0.6) * 2 >= len(indents):
        f.add("SRC-02", "Источники печатают с абзацного отступа 1,25 см, а здесь отступа нет.",
              block=numbered[0])
    first_cite: dict = {}
    for block in ctx.prose:
        if block.app is not None:
            continue
        for m in CITE.finditer(squash(shown(block))):
            for n in numbers_in(m.group(1)):
                if n:
                    first_cite.setdefault(n, block)
    have = {int(s.number) for s in numbered if s.number.isdigit()}
    uncited = sorted(n for n in have if n not in first_cite)
    if uncited:
        block = next(s for s in numbered if s.number.isdigit() and int(s.number) == uncited[0])
        f.add("SRC-03", f"Источники {listing(uncited)} не упоминаются в тексте — на каждый источник "
                        f"нужна ссылка [N].", block=block)
    ghost = sorted(n for n in first_cite if n not in have)
    if ghost:
        f.add("SRC-04", f"В тексте есть ссылки на источники, которых нет в списке: {listing(ghost)}.",
              block=first_cite[ghost[0]])
    order = sorted(first_cite, key=lambda n: first_cite[n].idx)
    inversions = sum(1 for a, b in zip(order, order[1:]) if b < a)
    if len(order) >= 4 and inversions * 5 >= len(order):
        f.add("SRC-05", "Источники располагают в порядке появления ссылок на них в тексте "
                        f"({inversions} нарушений порядка).", block=first_cite[order[0]])
    dashes: Counter = Counter()
    for s in numbered:
        text = _description(s)
        problems = []
        if not text.endswith((".", ")")):
            problems.append("в конце описания нет точки")
        has_url = bool(URL_BARE.search(text))
        if " / " in text and not has_url and not any(d in text for d in (" – ", " — ")):
            problems.append("области описания не разделены знаком «. – »")
        if problems:
            f.add("SRC-06", "Описание не по ГОСТ Р 7.0.100-2018: " + "; ".join(problems) + ".", block=s)
        if URL_BARE.search(text) or URL_LABEL.search(text):
            gaps = []
            if not URL_LABEL.search(text):
                gaps.append("адрес не приведён после «URL:»")
            if not ACCESS_DATE.search(text):
                gaps.append("нет даты обращения")
            if gaps:
                f.add("SRC-07", "Электронный ресурс: " + "; ".join(gaps) + ".", block=s)
        if " / " in text or "//" in text:
            if re.search(r"\s-\s", re.sub(r"https?://\S+|www\.\S+", "", text)):
                dashes["дефис"] += 1
            if " – " in text:
                dashes["–"] += 1
            if " — " in text:
                dashes["—"] += 1
    if dashes["дефис"]:
        f.add("SRC-08", f"Между областями описания стоит дефис вместо тире ({dashes['дефис']} "
                        f"{plural(dashes['дефис'], 'запись', 'записи', 'записей')}).", block=numbered[0])
    elif dashes["–"] and dashes["—"]:
        f.add("SRC-08", "Описания оформлены неодинаково: тире «–» в {n1} и «—» в {n2} записях.".format(
            n1=dashes["–"], n2=dashes["—"]), block=numbered[0])


def check_lists(ctx: Ctx) -> None:
    doc, f = ctx.doc, ctx.find
    items = ctx.by_kind["list"]

    def glyph(block):
        if block.marker:
            return block.marker
        if block.list_typed:
            return squash(shown(block))[:1] or None
        return None

    odd = [b for b in items if (g := glyph(b)) and g not in DASHES + ("-",)
           and not re.fullmatch(r"[а-яёa-z]\)|\d{1,2}\)", g)]
    if odd:
        marks = listing(sorted({glyph(b) for b in odd}), fmt=lambda g: f"«{g}»")
        f.add("LST-01", f"Перечисления оформлены маркерами {marks} ({len(odd)} "
                        f"{plural(len(odd), 'абзац', 'абзаца', 'абзацев')}) — перед элементом "
                        f"перечисления ставят тире.", block=odd[0])
    if ctx.strict:
        dotted = [b for b in items if (g := glyph(b)) and re.fullmatch(r"\d+[.)]", g)]
        if dotted:
            f.add("LST-01", f"Перечисления пронумерованы «1.», а по ГОСТ после цифры ставят скобку "
                            f"({len(dotted)}).", block=dotted[0])
    notes = ctx.notes
    i = 0
    while i < len(notes):
        block = notes[i]
        text = squash(shown(block))
        bare = re.sub(r"\s+", "", text.lower())
        if bare.startswith("примечани") and not re.sub(r"^примечани[ея]", "", bare):
            j, group = i + 1, []
            while j < len(notes) and re.match(r"^\d{1,2}[.)]?\s", squash(shown(notes[j]))):
                group.append(notes[j])
                j += 1
            for item in group:
                if re.match(r"^\d{1,2}\.", squash(shown(item))):
                    f.add("LST-02", "Номера нескольких примечаний пишут без точки («1 Текст примечания»).",
                          block=item)
            if not group:
                f.add("LST-02", "После слова «Примечания» нет пронумерованных примечаний.", block=block)
            i = j
            continue
        problems = []
        m = re.match(r"^примечание\s*([:—–\-−.]?)", text.lower())
        mark = m.group(1) if m else ""
        if text[:1].islower():
            problems.append("слово «Примечание» со строчной буквы")
        if mark == ":":
            problems.append("после «Примечание» двоеточие вместо тире")
        elif mark in ("-", "−", "."):
            problems.append("после «Примечание» стоит «" + mark + "» вместо тире")
        elif mark == "":
            problems.append("после слова «Примечание» нет тире")
        rest = text[m.end():].strip() if m else ""
        if rest and rest[0].islower():
            problems.append("текст примечания со строчной буквы")
        if re.match(r"^примечание\s+\d", text.lower()):
            problems.append("одно примечание не нумеруют")
        if problems:
            f.add("LST-02", "Примечание оформлено не по правилам: " + "; ".join(problems) + ".", block=block)
        i += 1
