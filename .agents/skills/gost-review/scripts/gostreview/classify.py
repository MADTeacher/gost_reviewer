"""Turns the flat block list into a structured picture of the work.

The same code runs on a DOCX model (style names known) and on a PDF model
(only fonts and positions known), so every guess is made from the text first
and confirmed by whatever extra signals the layer provides. Nothing here
writes a finding: a block that was not recognised simply stays ``body`` and
is checked with the rules for running text.
"""
from __future__ import annotations

import re
from dataclasses import replace

from .model import IMG, Block, Document
from .spec import load
from .textutil import (APPENDIX, CAPTION_HEAD, CAPTION_SEPS, CITY_YEAR, LIST_MARKER, NOTE,
                       SECTION_NUMBERED, SECTION_NUMBERED_DOT, SECTION_PREFIXED, SOURCE_NUMBER,
                       STRUCTS, STRUCT_TITLES, TABLE_CONT, TOC_ENTRY, TOC_LEADER, CODE_HEAD, clip,
                       code_shape, flat, is_mono, plausible, split_number, squash, strip_end_dots)

TITLE_SIGNATURES = ("АЭРОКОСМИЧЕСКОГО ПРИБОРОСТРОЕНИЯ", "ГОСУДАРСТВЕННЫЙ УНИВЕРСИТЕТ")
# the lines of the GUAP blank that stay when a student replaces its header with «ГУАП»
FORM_SIGNATURES = ("КАФЕДРА", "ЗАЩИЩЕН С ОЦЕНКОЙ", "ЗАЩИЩЁН С ОЦЕНКОЙ", "ЗАЩИЩЕНА С ОЦЕНКОЙ",
                   "ДОПУСТИТЬ К ЗАЩИТЕ", "ПРЕПОДАВАТЕЛЬ", "РУКОВОДИТЕЛЬ", "РАБОТУ ВЫПОЛНИЛ",
                   "СТУДЕНТ", "ОБУЧАЮЩИЙСЯ")
THESIS_DEFENCE = "ДОПУСТИТЬ К ЗАЩИТЕ"
# «Задание на выполнение выпускной квалификационной работы» in the blanks of the institute,
# «Задание на дипломную работу» / «Задание на дипломный проект (дипломную работу)» in the older ones
ASSIGNMENT = re.compile(r"ЗАДАНИЕ НА (?:ВЫПОЛНЕНИЕ|ДИПЛОМН)")
# the last lines of the assignment sheet: the date and the student who took it
ASSIGNMENT_END = ("ЗАДАНИЕ ПРИНЯЛ", "ПРИНЯЛ К ИСПОЛНЕНИЮ", "СРОК СДАЧИ", "СРОК ПРЕДСТАВЛЕНИ")
# the title sheet of a реферат: «РЕФЕРАТ» with its «Объём реферата…» stands on the title sheet itself
REFERAT_FORM = "ОЦЕНКА РЕФЕРАТА"
ASSIGNMENT_TAIL = ASSIGNMENT_END + ("СОДЕРЖАНИЕ РАБОТЫ", "ОСНОВНЫЕ РАЗДЕЛЫ", "ИСХОДНЫЕ ДАННЫЕ",
                                    "ПЕРЕЧЕНЬ ГРАФИЧЕСКОГО")
# what the assignment sheet carries besides its title («Задание на выполнение лабораторной работы»
# is also a heading students give to a section of a lab report)
ASSIGNMENT_FORM = ASSIGNMENT_TAIL + ("СТУДЕНТ", "РУКОВОДИТЕЛЬ", "ТЕМА", "ОБЪЕКТ", "ПРЕДМЕТ")
GENERIC_TITLE = ("СТУДЕНТ", "ПРЕПОДАВАТЕЛЬ", "РУКОВОДИТЕЛЬ", "ВЫПОЛНИЛ", "ПРОВЕРИЛ",
                 "ПО ДИСЦИПЛИНЕ", "ДИСЦИПЛИНЕ", "ГРУПП", "ЛАБОРАТОРН", "ПРАКТИЧЕСК", "ОТЧЕТ",
                 "КУРСОВ", "ВЫПУСКНАЯ", "КАФЕДР", "ФАКУЛЬТЕТ", "ИНСТИТУТ", "САНКТ-ПЕТЕРБУРГ",
                 "МОСКВ", "20")
# (kind, phrases that identify it on the title sheet, label), most specific first
KINDS = [
    ("thesis", ("БАКАЛАВРСКАЯ РАБОТА", "МАГИСТЕРСКАЯ ДИССЕРТАЦИЯ", "МАГИСТЕРСКАЯ РАБОТА",
                "ДИПЛОМНАЯ РАБОТА", "ДИПЛОМНЫЙ ПРОЕКТ", "ВЫПУСКНАЯ КВАЛИФИКАЦИОННАЯ"),
     "выпускная квалификационная работа"),
    ("course", ("ПОЯСНИТЕЛЬНАЯ ЗАПИСКА", "КУРСОВАЯ РАБОТА", "КУРСОВОЙ ПРОЕКТ"),
     "пояснительная записка к курсовой работе (проекту)"),
    ("practice", ("ОТЧЕТ О ПРАКТИЧЕСКОЙ РАБОТЕ", "ОТЧЕТ ПО ПРАКТИЧЕСКОЙ РАБОТЕ", "ПРАКТИЧЕСКАЯ РАБОТА",
                  "ОТЧЕТ ПО ПРАКТИК", "ОТЧЕТ О ПРАКТИК", "ОТЧЕТ ПО УЧЕБНОЙ ПРАКТИК",
                  "ОТЧЕТ ПО ПРОИЗВОДСТВЕННОЙ ПРАКТИК"), "отчёт о практической работе"),
    ("lab", ("ОТЧЕТ О ЛАБОРАТОРНОЙ РАБОТЕ", "ОТЧЕТ ПО ЛАБОРАТОРНОЙ РАБОТЕ",
             "ЛАБОРАТОРНАЯ РАБОТА"), "отчёт о лабораторной работе"),
]
THESIS_LEVELS = (("бакалавра", "БАКАЛАВРСКАЯ"), ("магистра", "МАГИСТЕРСКАЯ"),
                 ("специалиста", "ДИПЛОМНАЯ"), ("специалиста", "ДИПЛОМНЫЙ"))
NUMBERED_STRUCT = re.compile(r"^(\d+(?:\.\d+)*)\.?\s+(\S.*)$", re.S)
FORMULA_LINE = re.compile(r"^\(?(\d+|[А-ЯA-Z]?\d+(\.\d+)*)\)?$")
AUTO_NUMBER = re.compile(r"\d+(?:\.\d+)*[.)]?")
# a listing typed in an ordinary proportional face is recognised by its first keywords
CODE_LINE = re.compile(
    r"^(?:SELECT\s|FROM\s+\[|FROM\s+\S+\s+(?:INNER|LEFT|RIGHT|FULL)?\s*JOIN\b|(?:INNER|LEFT|RIGHT)\s+JOIN\b|"
    r"GROUP\s+BY\b|ORDER\s+BY\b|HAVING\s|INSERT\s+INTO\b|"
    r"CREATE\s+(?:TABLE|DATABASE|INDEX|VIEW|QUERY|PROCEDURE|USER)\b|ALTER\s+TABLE\b|DELETE\s+FROM\b|"
    r"DROP\s+TABLE\b|UNION\s+(?:ALL\s+)?SELECT\b|UPDATE\s+\S+\s+SET\b|"
    r"Private\s+(?:Sub|Function)\b|Public\s+(?:Sub|Function)\b|End\s+(?:Sub|Function|If|Class|While)\b|"
    r"Dim\s+\w+\s+As\s|ElseIf\b|#include\s*[<\"]|(?:from\s+\w+\s+)?import\s+\w|def\s+\w+\s*\(|"
    r"class\s+\w+\s*[:(]|printf\s*\(|cout\s*<<|WHERE\s+\S+\s*=)",
    re.I)


# ---- small helpers --------------------------------------------------------------
def shown(block: Block) -> str:
    """Text as it looks on the page: CAPS formatting applied, marker added, pictures removed."""
    return " ".join(block.rtext.replace(IMG, "").split())


def bold_share(block: Block) -> float:
    """Share of visible characters set in bold."""
    total = count = 0
    for seg in block.segs:
        n = len(seg.text.strip())
        if seg.text == IMG or seg.field:
            continue
        total += n
        count += n if seg.bold else 0
    return count / total if total else 0.0


def struct_name(block: Block) -> tuple[str, str | None, str | None] | None:
    """(canonical name, name GOST requires when an alias was typed, number) or None."""
    text = flat(strip_end_dots(shown(block)))
    if len(text) > 80:
        return None
    numbered = NUMBERED_STRUCT.match(text)
    if numbered:
        text, number = numbered.group(2), numbered.group(1)
    else:
        number = None
    for canonical, pattern, proper in STRUCTS:
        if pattern.match(text):
            return canonical, proper, number
    return None


def split_rest(rest: str) -> tuple[str | None, str]:
    """(separator, name) from the text after a number: « — Название» → («—», «Название»)."""
    s = rest.strip()
    if s[:1] and s[0] in CAPTION_SEPS:
        return s[0], s[1:].strip()
    return None, s


def auto_number(block: Block) -> str | None:
    """Number a list gave the paragraph («1.2» for headings numbered by a multilevel list)."""
    if block.marker and block.marker_kind != "bullet" and AUTO_NUMBER.fullmatch(block.marker):
        return block.marker.rstrip(".)")
    return None


def typed_number(block: Block) -> tuple[str, str, bool] | None:
    """(number, rest, dotted) for «2.1 Название» or «2.1. Название»; else None."""
    return number_in(squash(shown(block)))


def number_in(text: str) -> tuple[str, str, bool] | None:
    m = SECTION_NUMBERED.match(text)
    if m and not text.endswith("."):
        return m.group(1), m.group(2).strip(), False
    m = SECTION_NUMBERED_DOT.match(text)
    if m:
        return m.group(1), m.group(2).strip(), True
    m = SECTION_PREFIXED.match(text)
    if m and not text.endswith("."):
        return m.group(1), m.group(2).strip(), False
    return None


def heading_cut(block: Block) -> int:
    """Length of the heading part of a paragraph that also carries running text; 0 if none."""
    raw = "".join(seg.text for seg in block.segs)
    cut = raw.find("\t")
    if cut >= 0 and not raw[cut + 1:].strip():
        cut = -1                       # a tab left after the heading carries no text
    if cut < 0:
        pos, was_bold = 0, False
        for seg in block.segs:
            if seg.text.strip():
                if was_bold and not seg.bold:
                    cut = pos
                    break
                was_bold = seg.bold
            pos += len(seg.text)
    if cut <= 0 or cut > 120 or not raw[cut:].strip():
        return 0
    return cut


def heading_prefix(block: Block) -> str | None:
    raw = "".join(seg.text for seg in block.segs)
    cut = heading_cut(block)
    return raw[:cut].strip() if cut else None


def _detach_text(block: Block) -> Block | None:
    """Moves the text typed after the heading into a paragraph of its own."""
    cut = heading_cut(block)
    if not cut:
        return None
    head, tail, pos = [], [], 0
    for seg in block.segs:
        end = pos + len(seg.text)
        if end <= cut:
            head.append(seg)
        elif pos >= cut:
            tail.append(seg)
        else:
            k = cut - pos
            head.append(replace(seg, text=seg.text[:k]))
            tail.append(replace(seg, text=seg.text[k:]))
        pos = end
    tail = [replace(seg, text=seg.text.lstrip("\t")) if n == 0 else seg
            for n, seg in enumerate(tail)]
    head = [seg for seg in head if seg.text]
    tail = [seg for seg in tail if seg.text]
    if not head or not tail:
        return None
    block.segs, block.text = head, "".join(seg.text for seg in head)
    return Block(-1, "".join(seg.text for seg in tail), tail, page=block.page,
                 page_exact=block.page_exact, found=block.found, style=block.style, align=block.align,
                 line=block.line,
                 line_exact_pt=block.line_exact_pt, first_cm=block.first_cm, left_cm=block.left_cm,
                 in_table=block.in_table, table_id=block.table_id, row=block.row,
                 path=block.path, kind="body")


def _split_headings(doc: Document) -> None:
    """Headings that carry the text of their section are split into heading + paragraph."""
    out: list[Block] = []
    shift: dict[int, int] = {}
    moved = 0
    for block in doc.blocks:
        shift[block.idx] = block.idx + moved
        out.append(block)
        if block.kind == "heading" and block.carries_text and not block.images:
            tail = _detach_text(block)
            if tail is not None:
                moved += 1
                out.append(tail)
    if moved:
        for index, block in enumerate(out):
            block.idx = index
        doc.blocks = out
        doc.title_blocks = [shift[i] for i in doc.title_blocks]
        doc.assignment_blocks = [shift[i] for i in doc.assignment_blocks]


def _styled_level(block: Block, doc: Document) -> int | None:
    info = doc.docx
    if info and block.style in info.heading_styles:
        return info.heading_styles[block.style]
    if block.outline is not None and block.outline <= 8:
        return block.outline + 1
    return None


def _has_role(block: Block, doc: Document, *roles: str) -> bool:
    info = doc.docx
    return bool(info and info.role_styles.get(block.style) in roles)


def _next_content(doc: Document, index: int) -> Block | None:
    for block in doc.blocks[index + 1:]:
        if block.visible or block.images:
            return block
    return None


def _has_formula(block: Block) -> bool:
    if block.formulas:
        return True
    return any(im.kind == "ole" and (im.progid or "").lower().startswith(("equation", "mathtype"))
               for im in block.images)


def is_formula(block: Block) -> bool:
    """A display formula: an equation object and nothing but a (number) around it.

    In a PDF the formula is text set in a mathematical face; the reader marks
    such a paragraph with ``formulas`` and ``measured``.
    """
    if not _has_formula(block):
        return False
    if block.measured and block.formulas:
        return True
    rest = block.visible.strip()
    return len(rest) <= 15 or FORMULA_LINE.fullmatch(rest) is not None


# ---- title sheet --------------------------------------------------------------------
def _is_title_sheet(group: list[Block]) -> bool:
    # case-insensitive: the template sets the header in caps by formatting, the blanks by typing
    return any(sig in flat(shown(b)) for b in group for sig in TITLE_SIGNATURES)


def _form_lines(group: list[Block]) -> int:
    """How many lines of the GUAP blank a title sheet carries."""
    text = flat(" ".join(shown(b) for b in group))
    return sum(1 for sig in FORM_SIGNATURES if sig in text)


def _looks_like_title(group: list[Block]) -> bool:
    """A title sheet that is not on the GUAP blank (another university, self-made)."""
    text = flat(" ".join(shown(b) for b in group))
    lines = [b for b in group if b.visible]
    if not lines or len(text) > 1200 or max(len(b.visible) for b in lines) > 200:
        return False
    hits = sum(1 for marker in GENERIC_TITLE if marker in text)
    centered = sum(1 for b in lines if b.align == "center")
    return hits >= 3 or (hits >= 2 and centered / len(lines) >= 0.5)


def _body_like(block: Block) -> bool:
    return len(block.visible) >= 300 or bool(block.formulas) or \
        bool(block.images) and not block.in_table


def _split_title(group: list[Block]) -> tuple[list[Block], list[Block]]:
    """Cuts the title sheet from the text that follows it on the same page."""
    body_at = next((i for i, b in enumerate(group) if i > 2 and _body_like(b)), None)
    city_at = next((i for i, b in enumerate(group) if i > 2 and len(b.visible) < 60
                    and CITY_YEAR.search(flat(shown(b)))), None)
    cuts = [c for c in (body_at, city_at + 1 if city_at is not None else None) if c is not None]
    cut = min(cuts) if cuts else len(group)
    tail = group[cut:]
    if not any(b.visible or b.images for b in tail):
        return group, []
    return group[:cut], tail


def _kind_label(kind: str, phrase: str) -> str:
    if kind != "thesis":
        return dict((k, label) for k, _, label in KINDS)[kind]
    level = next((name for name, word in THESIS_LEVELS if phrase.startswith(word)), None)
    return f"ВКР ({level})" if level else "ВКР"


def _group_text(group: list[Block]) -> str:
    return flat(" ".join(shown(b) for b in group))


def _title(doc: Document) -> None:
    groups: list[list[Block]] = []
    current: list[Block] = []
    for block in doc.blocks:
        if current and (block.starts_page or current[-1].break_after):
            groups.append(current)
            current = []
        name = struct_name(block)
        if name and not (name[0] == "РЕФЕРАТ" and not groups and REFERAT_FORM in _group_text(current)):
            break                # on the title sheet of a реферат «РЕФЕРАТ» is part of the blank
        current.append(block)
    if current:
        groups.append(current)

    queue, pages = list(groups), []
    while queue:
        group = queue.pop(0)
        if not any(b.visible or b.images for b in group):
            continue
        text = _group_text(group)
        first = not pages
        role = None
        if ASSIGNMENT.search(text) and THESIS_DEFENCE not in text and len(pages) <= 1 \
                and sum(1 for marker in ASSIGNMENT_FORM if marker in text) >= 2:
            role = "assignment"                # the sheet that follows the title sheet of a thesis
        elif pages and pages[-1][1] == "assignment" and (
                any(marker in text for marker in ASSIGNMENT_TAIL)
                # a middle page of the blank (its sections 3–6) carries none of these words: the sheet
                # ends with them a page or two later
                or any(end in _group_text(group) for group in queue[:2] for end in ASSIGNMENT_END)):
            role = "assignment"                # its next page, whatever lines of the title sheet it repeats
        elif len(text) <= 2500 and (_is_title_sheet(group) or
                                    (first and _looks_like_title(group))):
            role = "title"
            if len(group) > 45 or len(text) > 1400:
                head, tail = _split_title(group)
                if tail:
                    queue.insert(0, tail)
                    group = head
        if role is None:
            if pages:
                break
            continue
        pages.append((group, role))

    titles = [group for group, role in pages if role == "title"]
    for group, _role in pages:
        for block in group:
            block.kind = "title"
            block.path = "титульный лист"
    doc.title_blocks = [b.idx for group in titles for b in group]
    doc.title_pages = len(titles)
    doc.title_guap = any(_is_title_sheet(group) for group in titles)
    doc.title_form = max((_form_lines(group) for group in titles), default=0)
    doc.assignment = any(role == "assignment" for _, role in pages)
    doc.assignment_blocks = [b.idx for group, role in pages if role == "assignment" for b in group]
    if titles:
        text = flat(" ".join(shown(b) for b in titles[0]))
        for kind, phrases, label in KINDS:
            phrase = next((p for p in phrases if p in text), None)
            if phrase:
                doc.kind_detected = kind
                doc.kind_label = _kind_label(kind, phrase)
                break
    if doc.kind is None:
        doc.kind, doc.kind_source = doc.kind_detected, "title"


# ---- the passes --------------------------------------------------------------------
def _base(doc: Document) -> None:
    def mono(block: Block) -> bool:
        dominant = block.dominant()
        return dominant is not None and (dominant.mono or is_mono(dominant.font))

    body = [b for b in doc.blocks if b.kind == "body"]
    mono_chars = sum(b.chars() for b in body if mono(b))
    other_chars = sum(b.chars() for b in body if not mono(b))
    # a work typed entirely in a monospaced face is running text, not one big listing; a report
    # on programming, on the contrary, may carry more characters of code than of text
    whole_document_mono = mono_chars > 200 and (other_chars < 300 or other_chars * 20 < mono_chars)
    for block in doc.blocks:
        if block.in_toc:
            block.kind = "toc"
        elif block.kind == "body" and not block.visible and not block.images:
            block.kind = "empty"
        elif block.kind == "body" and is_formula(block):
            block.kind = "formula"
        elif block.kind == "body" and not block.in_table and not whole_document_mono and \
                (mono(block) or CODE_LINE.match(block.visible)):
            block.kind = "code"
    if whole_document_mono and mono_chars > 200:
        doc.notes.append("Основной текст набран моноширинным шрифтом")
    _code_runs(doc)


def _code_runs(doc: Document) -> None:
    """A listing pasted without its font: statement-like paragraphs in a row."""
    run: list[Block] = []
    stray = 0        # a wrapped tail of a long line: no statement, but no prose either
    for block in list(doc.blocks) + [None]:
        if block is not None and block.kind == "empty":
            continue
        text = "" if block is None else block.visible
        loose = block is not None and block.kind == "body" and not block.in_table and len(text) <= 400
        # lines found before (a monospaced face, a keyword) keep the run going
        shaped = block is not None and block.kind == "code" and not block.in_table
        shaped = shaped or (loose and (code_shape(text) or CODE_HEAD.match(text)))
        tail = loose and len(text) < 200 and not _prose_like(text)
        if shaped:
            run.append(block)
            stray = 0
        elif run and tail and stray == 0:
            stray += 1
        else:
            strong = sum(1 for item in run if code_shape(item.visible))
            if len(run) >= 3 or (len(run) >= 2 and strong):
                for item in run:
                    item.kind = "code"
            run, stray = [], 0


def _prose_like(text: str) -> bool:
    """Three words or more and none of the punctuation of a program: a sentence."""
    return not re.search(r"[\[\]{};=<>]|::|\(\)", text) and \
        len(re.findall(r"[\wА-Яа-яЁё]{2,}", text)) >= 3


def _enclosed_code(doc: Document) -> None:
    """A short paragraph between two paragraphs of a listing is a line of that listing
    (a wrapped line, or a statement with Russian names of tables)."""
    for _pass in range(2):
        for index, block in enumerate(doc.blocks):
            if block.kind != "body" or block.in_table or block.images or len(block.visible) > 200 \
                    or _prose_like(block.visible):
                continue
            around = []
            for step in (-1, 1):
                at = index + step
                while 0 <= at < len(doc.blocks) and not (doc.blocks[at].visible or doc.blocks[at].images):
                    at += step
                around.append(doc.blocks[at] if 0 <= at < len(doc.blocks) else None)
            before, after = around
            if before is not None and after is not None and before.kind == "code" and after.kind == "code":
                block.kind = "code"


def parse_appendix(block: Block, doc: Document) -> tuple[str, str | None, str | None] | None:
    """(designation, status, title) for «ПРИЛОЖЕНИЕ А (обязательное). Заголовок»."""
    text = shown(block)
    if len(text) > 200:
        return None
    m = APPENDIX.match(squash(text))
    if not m:
        return None
    rest = m.group(2).strip()
    status = None
    st = re.match(r"^\(([^)]{1,30})\)\s*", rest)
    if st:
        status, rest = st.group(1), rest[st.end():]
    title = rest.lstrip(CAPTION_SEPS).strip(" .") or None
    if title is None or block.align == "center" or block.starts_page or \
            _styled_level(block, doc) is not None or _has_role(block, doc, "appendix") or \
            bold_share(block) >= 0.5:
        return m.group(1).upper(), status, title
    # «Приложение А содержит …» is a sentence, not a heading
    if len(rest) <= 100 and (rest[:1].isupper() or rest[:1].isdigit()):
        return m.group(1).upper(), status, title
    return None


def _structure(doc: Document) -> None:
    pending: Block | None = None      # appendix heading whose title is on the next line
    for block in doc.blocks:
        if block.kind in ("title", "toc", "empty"):
            continue
        found = struct_name(block)
        if found:
            block.kind, block.struct, block.level = "struct", found[0], 0
            block.number, block.title = found[2], found[1]
            pending = None
            continue
        got = parse_appendix(block, doc)
        if got:
            block.kind, block.level, block.number = "appendix", 0, got[0]
            block.app, block.status, block.title = got[0], got[1], got[2]
            pending = block if block.title is None else None
            continue
        if pending is not None and block.kind == "body" and len(block.visible) <= 150:
            block.kind, block.app = "app_title", pending.app
            pending = None


def _toc_entry(block: Block) -> bool:
    text = block.text.strip()
    m = TOC_ENTRY.match(text)
    if m and len(m.group("text").strip()) >= 2:
        block.kind = "toc"
        block.title = " ".join(m.group("text").split())
        block.number, block.sep = m.group("page"), m.group("leader") or None
        return True
    m = TOC_LEADER.match(text)          # the page number is not visible (white or beyond the margin)
    if m and len(m.group("text").strip()) >= 2:
        block.kind = "toc"
        block.title = " ".join(m.group("text").split())
        block.number, block.sep = None, m.group("leader")
        return True
    return False


def _toc(doc: Document) -> None:
    """TOC entries: the DOCX field is flagged by the reader; a hand-typed or PDF one is
    recognised as the lines with a page number that follow the «СОДЕРЖАНИЕ» heading."""
    head: Block | None = None
    for block in doc.blocks:
        if block.kind == "struct":
            head = block if block.struct == "СОДЕРЖАНИЕ" else None
            continue
        if block.kind == "toc" or block.in_toc:
            _toc_entry(block)
            continue
        if head is None:
            continue
        if block.kind in ("empty", "cell"):
            continue
        if block.kind != "body" or not _toc_entry(block):
            head = None


def _image_near(doc: Document, index: int) -> bool:
    """A picture in the caption's own paragraph or in the two paragraphs before it."""
    for block in doc.blocks[max(0, index - 2):index + 1]:
        if any(im.kind == "image" for im in block.images):
            return True
    return False


def _table_follows(doc: Document, index: int) -> bool:
    nxt = _next_content(doc, index)
    return nxt is not None and nxt.in_table


def _captions(doc: Document) -> None:
    for index, block in enumerate(doc.blocks):
        if block.kind != "body":
            continue
        text = squash(shown(block))
        if len(text) > 250:
            continue
        cont = TABLE_CONT.match(flat(text))
        if cont:
            block.kind, block.number = "cont", cont.group(3)
            continue
        head = CAPTION_HEAD.match(text)
        if not head:
            continue
        sep, name = split_rest(head.group("rest"))
        word = head.group("word")
        family = "fig" if word.upper().startswith("РИС") else "tab"
        centered = block.align == "center"
        if not name:
            ok = not block.in_table and (centered or (family == "tab" and
                                                       _table_follows(doc, index)))
        elif sep is not None:
            ok = True
        else:
            # «Рисунок 3 показывает …» is a sentence that follows a picture
            ok = not name[:1].islower() and (_image_near(doc, index) or
                                             (centered and len(text) <= 130))
        if ok:
            block.kind, block.caption, block.word = "caption", family, word
            block.number, block.title, block.sep = head.group("num"), name, sep


def _sources(doc: Document) -> None:
    inside = False
    for block in doc.blocks:
        if block.kind == "struct":
            inside = block.struct == "СПИСОК ИСПОЛЬЗОВАННЫХ ИСТОЧНИКОВ"
            continue
        if block.kind in ("appendix", "app_title"):
            inside = False
        if not inside or block.in_table or block.kind in ("empty", "title", "toc", "heading", "caption", "cont",
                                                           "note", "appendix", "app_title"):
            continue
        block.kind = "source"
        m = SOURCE_NUMBER.match(squash(block.text))
        block.number = auto_number(block) or (m.group(1) if m else None)


def _strong_heading(block: Block, doc: Document) -> bool:
    """Recognised without knowing the other headings (used to look one block ahead)."""
    if _styled_level(block, doc) is not None:
        return True
    numbered = typed_number(block)
    return bool(numbered and plausible(numbered[0]) and bold_share(block) >= 0.6)


def _headings(doc: Document) -> None:
    last = [0, 0, 0, 0]
    in_sources = False
    for index, block in enumerate(doc.blocks):
        if block.kind == "struct":
            in_sources = block.struct == "СПИСОК ИСПОЛЬЗОВАННЫХ ИСТОЧНИКОВ"
            continue
        if block.kind == "appendix":
            last, in_sources = [0, 0, 0, 0], False
            continue
        if block.kind != "body" or block.in_table:
            continue
        styled = _styled_level(block, doc)
        if in_sources and styled is None:
            continue          # numbered lines of the bibliography are not headings
        auto = auto_number(block)
        prefix = None
        if styled is not None and not auto:
            # «2.1 Название<TAB>Текст раздела …»: the heading is the numbered part only
            candidate = heading_prefix(block)
            got = number_in(squash(candidate)) if candidate else None
            if got and plausible(got[0]):
                prefix = candidate
        numbered = (auto, squash(block.visible), False) if auto else \
            number_in(squash(prefix) if prefix else squash(shown(block)))
        how, number, rest, dotted = None, None, None, False
        if styled is not None:
            how = "styled"
        if numbered:
            number, rest, dotted = numbered
            if not rest or not plausible(number) or len(rest) > 120 or \
                    rest.rstrip().endswith((".", ";", ",")) or block.marker and not auto:
                numbered = None
                if how != "styled":
                    continue
        if how is None and numbered:
            letter, parts = split_number(number)
            bold = bold_share(block)
            capitalized = bool(rest[:1].isupper())
            if letter:
                how = "bold" if bold >= 0.6 or block.align == "center" else None
            elif dotted and len(parts) >= 2 and capitalized:
                how = "dotted"
            elif bold >= 0.6 and capitalized:
                how = "bold"
            elif (dotted and capitalized) or bold >= 0.25:
                how = "typed"
        if how == "typed":
            # an unstyled, unbold numbered line is a heading only if it continues the sequence
            # and is followed by real content, not by another step of an instruction
            letter, parts = split_number(number)
            nxt = _next_content(doc, index)
            fits = not letter and (parts == last[:len(parts) - 1] + [last[len(parts) - 1] + 1] or
                                   (len(parts) == 1 and parts[0] == 1 and last[0] == 0))
            substance = nxt is None or len(nxt.visible) >= 120 or bool(nxt.images) or \
                nxt.in_table or nxt.kind in ("caption", "cont", "list", "note", "formula") or \
                _strong_heading(nxt, doc)
            if not (fits and substance):
                how = None
        if how is None:
            continue
        block.kind, block.how = "heading", how
        block.carries_text = prefix is not None
        if numbered:
            block.number, block.title, block.sep = number, rest, ("." if dotted else None)
            _letter, parts = split_number(number)
            if parts:
                for depth, value in enumerate(parts):
                    last[depth] = value
                for depth in range(len(parts), 4):
                    last[depth] = 0
            block.level = len(parts) if parts else (styled or 1)
        else:
            block.title = squash(block.visible) or None
            block.level = styled or 1
        if _has_role(block, doc, "appendix"):
            block.level = styled or 1


def _lists_and_notes(doc: Document) -> None:
    numbered_notes = None      # style of a «Примечания» header whose items follow as «1 …», «2 …»
    for block in doc.blocks:
        if block.kind != "body":
            continue
        text = squash(shown(block))
        style = (block.style or "").lower()
        numbered = NOTE.match(text) and (len(text) < 400 or re.match(
            r"^П\s?р\s?и\s?м\s?е\s?ч\s?а\s?н\s?и\s?[ея]\s*[:—–\-−]", text, re.I))
        if numbered or style.startswith("примечан") or (
                numbered_notes and block.style == numbered_notes and block.marker
                and re.fullmatch(r"\d+[.)]?", block.marker)):
            block.kind = "note"
            if flat(text) in ("ПРИМЕЧАНИЯ", "ПРИМЕЧАНИЕ"):
                numbered_notes = block.style
        elif block.in_table:
            block.kind = "cell"
        elif block.marker:
            block.kind = "list"
        elif LIST_MARKER.match(text):
            block.kind, block.list_typed = "list", True


def _sample_sources(doc: Document) -> None:
    """The sample bibliography of the GUAP template, when a student left it in the work.

    It is reported once as a leftover (CLN-04) and is not checked as a source list.
    """
    spec = load()
    heading = spec.get("template_source_heading", "")
    keys = list(spec.get("template_sources", []))
    head: Block | None = None
    hits: list[Block] = []
    inside = False
    for block in doc.blocks:
        if block.kind == "struct":
            inside = block.struct == "СПИСОК ИСПОЛЬЗОВАННЫХ ИСТОЧНИКОВ"
            continue
        if block.kind in ("appendix", "app_title"):
            inside = False
        if not inside or block.kind in ("empty", "cell"):
            continue
        text = flat(block.visible)          # without the list marker «1.»
        if heading and heading in text:
            head = head or block
        elif any(text.startswith(key) for key in keys):
            hits.append(block)
    if len(hits) < 3:
        return
    for block in hits:
        block.kind = "sample"
    if head is not None:
        start = min(block.idx for block in [head] + hits)
        for block in doc.blocks[start:]:
            if block.kind in ("struct", "appendix", "app_title"):
                break
            if block.kind not in ("empty", "cell"):
                block.kind = "sample"
    doc.facts["sample_sources"] = True


def _paths(doc: Document) -> None:
    label: str | None = None
    heading: Block | None = None
    app: str | None = None
    for block in doc.blocks:
        if block.kind == "struct":
            heading, app = None, None
            label = STRUCT_TITLES.get(block.struct, block.struct.lower())
        elif block.kind == "appendix":
            heading = None
            app = block.app
            label = f"приложение {app}"
        elif block.kind == "heading" and (block.level or 9) <= 2:
            heading = block
        if app:
            block.app = app
        if block.kind == "title":
            continue
        if heading is not None:
            name = clip(heading.title or "", 40)
            where = f"{label}, " if app else ""
            block.path = f"{where}раздел {heading.number} «{name}»" if heading.number \
                else f"{where}раздел «{name}»"
        else:
            block.path = label


# how the kind of a work shows in its text when the title sheet is missing
TEXT_KINDS = (
    ("thesis", re.compile(r"ВЫПУСКНАЯ КВАЛИФИКАЦИОННАЯ|МАГИСТЕРСКАЯ ДИССЕРТАЦИЯ|"
                          r"ДИПЛОМН(?:АЯ|ЫЙ) (?:РАБОТА|ПРОЕКТ)")),
    ("practice", re.compile(r"ПРАКТИЧЕСК(?:АЯ|ОЙ|ОГО) РАБОТ|ОТЧЕТ ПО ПРАКТИК|ОТЧЕТ О ПРАКТИК")),
    ("lab", re.compile(r"ЛАБОРАТОРН(?:АЯ|ОЙ|ОГО) РАБОТ")),
    ("course", re.compile(r"ПОЯСНИТЕЛЬНАЯ ЗАПИСКА|КУРСОВ(?:АЯ|ОЙ|ОГО) (?:РАБОТ|ПРОЕКТ)")),
)
# the parts a lab report is divided into; «Цель работы …» alone opens the introduction of any work,
# so the kind is told by them only when two different ones are met
LAB_PARTS = re.compile(r"^(ЦЕЛЬ РАБОТЫ|ХОД РАБОТЫ|ПОРЯДОК ВЫПОЛНЕНИЯ РАБОТЫ|ВЫПОЛНЕНИЕ РАБОТЫ|"
                       r"ЗАДАНИЕ НА ЛАБОРАТОРНУЮ РАБОТУ)\b")


def _kind_from_text(doc: Document) -> None:
    """A report without a title sheet is told from its first pages by what it calls itself."""
    if doc.kind is not None or doc.title_blocks:
        return
    texts = [flat(shown(b)) for b in doc.blocks
             if b.page is None or b.page <= 3][:60] if doc.blocks else []
    texts = [t for t in texts if t and len(t) <= 600]
    for kind, pattern in TEXT_KINDS:
        if any(pattern.search(t) for t in texts):
            doc.kind, doc.kind_source = kind, "text"
            doc.kind_note = "Титульного листа нет — вид работы определён по тексту первых страниц."
            return
    parts = {m.group(1) for t in texts if (m := LAB_PARTS.match(t))}
    if len(parts) >= 2:
        doc.kind, doc.kind_source = "lab", "text"
        doc.kind_note = "Титульного листа нет — вид работы определён по тексту первых страниц."


def classify(doc: Document) -> Document:
    """Fills ``kind`` and the structural fields of every block."""
    for block in doc.blocks:
        block.kind = "body"
    _title(doc)
    _base(doc)
    _structure(doc)
    _toc(doc)
    _captions(doc)
    _headings(doc)
    _split_headings(doc)
    _sources(doc)
    _sample_sources(doc)
    _lists_and_notes(doc)
    _enclosed_code(doc)
    _paths(doc)
    _kind_from_text(doc)
    return doc
