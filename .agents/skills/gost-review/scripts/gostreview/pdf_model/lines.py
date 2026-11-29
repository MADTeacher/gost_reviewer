"""A line of the page as the reader holds it (``_Line``) and the vocabulary of the layout:
the units (``CM``, ``A4``), the bits of the span flags, the patterns that recognize a
marker, a caption, a page number, a source line — and how the raw spans of a page
become lines (``_text_line``, ``_glue``, ``_by_columns``, ``_cut``…).
"""
from __future__ import annotations

import re
from collections import Counter
from dataclasses import dataclass, field, replace

from .fonts import MATH_FONT, font_family
from ..model import Block, IMG, Seg
from ..textutil import is_mono


CM = 72 / 2.54                                 # points per centimetre
SUP, ITALIC, MONO, BOLD = 1, 2, 8, 16          # bits of the span flags
A4 = (21.0, 29.7)
BOLD_FACE = re.compile(r"bold|black|heavy|semibold|demi", re.I)
MARKERS = "-–—−•·▪■▫❑➢✓*◦○●◆◇►→"           # characters students type as list markers
LIST_START = re.compile(r"^\s*(?:[" + MARKERS + r"]\s|\d{1,2}[.)]\s+|[а-яёa-z]\)\s)")
ITEM_NUMBER = re.compile(r"^\s*\d{1,3}[.)]?\s*$")
CAPTION_START = re.compile(r"^\s*(?:Рисунок|Рис\.|рис\.|Таблица|Табл\.|табл\.)\s", re.I)
# the word followed by a number: a caption, and not a sentence that happens to start with it
CAPTION_NUMBERED = re.compile(r"^\s*(?:Рисунок|Рис\.|рис\.|Таблица|Табл\.|табл\.)\.?\s*(?:[А-ЯЁA-Z]\.)?\d", re.I)
LEADER_END = re.compile(r"(?:[.…·]{3,}[\t ]*\d{1,3}|[\t ]{2,}\d{1,3}|\s{3,}\d{1,3}|[.…·]{5,})\s*$")
FORMULA_NUMBER = re.compile(r"^\s*\(\d+(?:\.\d+)*\)\s*$")
PAGE_NUMBER = re.compile(r"^\s*[-–—]?\s*(\d{1,3})\s*[.]?\s*[-–—]?\s*$")
PROSE = re.compile(r"[А-Яа-яЁё]")                             # a line of it is Russian text, not a listing
NUMBER_END = re.compile(r"\d\s*$")
ALL_CAPS = re.compile(r"^[^a-zа-яё]*[A-ZА-ЯЁ]{3,}[^a-zа-яё]*$")   # «СОДЕРЖАНИЕ», «ПРИЛОЖЕНИЕ А»
SOURCE_HEAD = re.compile(r"^\s*\d{1,3}[.)]\s+\S")                 # «1. Фамилия, И. О. …»
DASH_START = re.compile(r"^\s*[–—]\s")                             # a line that starts with a dash
HYPHENS = "-\u2010\u2011"
SOFT_IN_WORD = re.compile("\u00ad" r"(?=\w)")        # a soft hyphen that stands before a letter
# a hyphen that is part of a compound word, not a line-break hyphenation
COMPOUND = re.compile(
    r"(?:кто|что|как\w*|какой\w*|чей\w*|где|куда|когда|почему|откуд\w*|кого|кому|кем|чем|все|вс[ея]|то|либо|"
    r"нибудь|один\w*|одн\w*|мног\w*|сущность|связь|данн\w*|баз[аыу]|человек\w*|машин\w*|научн\w*|учебн\w*|"
    r"информа\w*|web|интернет|онлайн|авто|био|видео|аудио|фото|радио|социальн\w*|экономическ\w*|техническ\w*|"
    r"программн\w*|аппаратн\w*|инженерн\w*|вычислительн\w*|объектн\w*|ориентированн\w*|реляционн\w*|"
    r"высоко|низко|много|мало|двух|тр[её]х|четыр[её]х|сверх|микро|макро|кило|мега|гипер|супер|суб|штаб|"
    r"вице|экс|бизнес|дизайн|менедж|маркетинг|инженер)$", re.I)
UNIT_START = re.compile(
    r"^(?:мм|см|дм|км|кг|мг|т|мс|мкс|нс|ч|мин|сут|%|°\s?[CС]|мВ|кВ|МВ|мА|кА|МА|Ом|Вт|кВт|МВт|Гц|кГц|МГц|"
    r"ГГц|бит(?:ов)?|байт|Кбайт|Мбайт|Гбайт|Кб|Мб|Гб|пикселей|px|dpi|об/мин|руб|шт|экз|мл|дал)\b", re.I)
UNIT_ONE = re.compile(r"^[ВАОмгслт]\b")     # one-letter units keep their case: «220 В», not «5 в таблице»


@dataclass
class _Line:
    """A stretch of text that shares a baseline (a row of the page)."""

    page: int
    segs: list[Seg]
    at: list[float]                 # x where every segment starts
    x0: float
    x1: float
    y0: float
    y1: float
    base: float
    size: float
    bold: float = 0.0
    parts: list = field(default_factory=list)     # the pieces a row was glued from
    cell: tuple | None = None                     # (table, row, column) for a line inside a table
    center: bool = False
    used: bool = False                             # taken by a table, a page number or a running header

    @property
    def text(self) -> str:
        return "".join(seg.text for seg in self.segs)

    @property
    def chars(self) -> int:
        return sum(len(seg.text.strip()) for seg in self.segs)

    @property
    def pieces(self) -> list:
        return [self] + self.parts

    @property
    def mono(self) -> bool:
        seg = next((s for s in self.segs if s.text.strip() and s.text != IMG), None)
        return bool(seg and seg.mono)

    @property
    def font(self) -> str | None:
        best: dict = {}
        for seg in self.segs:
            n = len(seg.text.strip())
            if n and seg.text != IMG:
                best[seg.font] = best.get(seg.font, 0) + n
        return max(best, key=best.get) if best else None

    def bold_share(self) -> float:
        total = self.chars
        return sum(len(s.text.strip()) for s in self.segs if s.bold) / total if total else 0.0

    def math(self) -> float:
        """Share of characters set in a mathematical face."""
        total = count = 0
        for seg in self.segs:
            n = len(seg.text.strip())
            if n and seg.text != IMG:
                total += n
                count += n if seg.font and MATH_FONT.search(seg.font) else 0
        return count / total if total else 0.0

    def style(self) -> tuple:
        return self.size, self.bold >= 0.5, self.mono, self.font


def _with_hyphens(text: str) -> str:
    """A soft hyphen that stands before a letter is the hyphen of the font («Санкт-Петербург» read
    from a PDF whose font gives the glyph of the hyphen the code of the soft hyphen); one at the
    end of a line is what it is — the mark of a hyphenation — and is left alone."""
    return SOFT_IN_WORD.sub("-", text)


def _text_line(line: dict, page: int, alias: dict) -> _Line | None:
    spans = [s for s in line["spans"] if s["text"]]
    if not spans or not any(s["text"].strip() for s in spans):
        return None
    # an inline picture is a span of its own with a placeholder for a character: it has a size and
    # an origin that have nothing to do with the text of the row
    real = [s for s in spans if s["text"].strip("\ufffc ").strip()] or spans
    main = max(s["size"] for s in real)
    segs, at = [], []
    for span in spans:
        flags = span["flags"]
        font = font_family(alias.get(span["font"]) or span["font"])
        small = span["size"] < main * 0.78          # an index or a power: not the size of the text
        segs.append(Seg(_with_hyphens(span["text"]), font, None if small else round(span["size"] * 2) / 2,
                        bool(flags & BOLD) or bool(BOLD_FACE.search(span["font"])),
                        bool(flags & ITALIC),
                        color=f"{span['color']:06X}" if span["color"] else None,
                        mono=bool(flags & MONO) or is_mono(font)))
        at.append(span["bbox"][0])
    x0, y0, x1, y1 = line["bbox"]
    tail = segs[-1].text
    spaces = len(tail) - len(tail.rstrip(" "))
    if spaces:
        # Word ends a justified line with a space that is not printed: it must not stretch
        # the line into the margin. The width of a space is taken from the face
        x1 -= spaces * (0.55 if segs[-1].mono else 0.25) * (segs[-1].size or main)
    base = max((s for s in real if s["size"] == main), key=lambda s: len(s["text"]))["origin"][1]
    if tuple(line.get("dir") or (1, 0)) != (1, 0):
        base = y0                                 # turned text is placed by its top edge
    made = _Line(page, segs, at, x0, x1, y0, y1, base, round(main * 2) / 2)
    made.bold = made.bold_share()
    return made


def _glue(row: _Line, line: _Line) -> None:
    """Appends a piece of the same row; a wide jump between the pieces becomes a tab."""
    chars, other = row.chars, line.chars
    gap = line.x0 - row.x1
    if row.segs and line.segs and gap > 1.5 and not row.segs[-1].text[-1:].isspace() \
            and not line.segs[0].text[:1].isspace():
        row.segs.append(Seg("\t" if gap > 1.15 * CM else " "))
        row.at.append(row.x1)
    row.segs.extend(line.segs)
    row.at.extend(line.at)
    row.parts.append(line)
    row.x1 = max(row.x1, line.x1)
    row.y0, row.y1 = min(row.y0, line.y0), max(row.y1, line.y1)
    row.size = max(row.size, line.size)
    row.bold = (row.bold * chars + line.bold * other) / (chars + other) if chars + other else 0.0


def _by_columns(line: _Line, columns: list[tuple[float, float]], words: list) -> list[_Line]:
    """A line PyMuPDF read across the boundary of two columns of its table, cut where the next
    column begins («Платформа Тип» in neighbouring cells of the header row). ``words`` are the
    words of the page as PyMuPDF lists them: (x0, y0, x1, y1, text, …)."""
    if not columns or not line.text.strip():
        return [line]
    mine = sorted((w for w in words if line.y0 <= (w[1] + w[3]) / 2 <= line.y1
                   and line.x0 - 1 <= w[0] and w[2] <= line.x1 + 1), key=lambda w: w[0])
    if len(mine) < 2:
        return [line]
    text, pos, cuts, before, edge = line.text, 0, [], None, line.x0
    for x0, _y0, x1, _y1, word, *_rest in mine:
        while pos < len(text) and text[pos].isspace():
            pos += 1
        if not text.startswith(word, pos):
            return [line]                        # a soft hyphen, a picture: the words are not the text
        middle = (x0 + x1) / 2
        col = next((c for c, (left, right) in enumerate(columns) if left <= middle <= right), None)
        if col is not None and before is not None and col != before:
            cuts.append((pos, edge, x0))         # where the next column's text begins
        before, edge = col, x1
        pos += len(word)
    if not cuts:
        return [line]
    out, start, left = [], 0, line.x0
    for at, right, x0 in cuts + [(len(text), line.x1, line.x1)]:
        piece = _cut(line, start, at)
        if piece is not None:
            piece.x0, piece.x1 = left, right
            out.append(piece)
        start, left = at, x0
    return out


def _cut(line: _Line, start: int, end: int) -> _Line | None:
    """The characters ``start:end`` of a line as a line of their own (without outer spaces)."""
    text = line.text[start:end]
    start += len(text) - len(text.lstrip())
    end -= len(text) - len(text.rstrip())
    if end <= start:
        return None
    segs, at, pos = [], [], 0
    for seg, x in zip(line.segs, line.at):
        stop = pos + len(seg.text)
        if stop > start and pos < end:
            piece = seg.text[max(start, pos) - pos:min(end, stop) - pos]
            if piece:
                segs.append(replace(seg, text=piece))
                at.append(x)
        pos = stop
    made = _Line(line.page, segs, at or [line.x0], line.x0, line.x1, line.y0, line.y1, line.base, line.size)
    made.bold = made.bold_share()
    return made


def _overlap(one: tuple, other: tuple) -> float:
    """How much the smaller of two boxes lies inside the other (share of its area)."""
    wide = min(one[2], other[2]) - max(one[0], other[0])
    high = min(one[3], other[3]) - max(one[1], other[1])
    if wide <= 0 or high <= 0:
        return 0.0
    least = min((one[2] - one[0]) * (one[3] - one[1]), (other[2] - other[0]) * (other[3] - other[1]))
    return wide * high / least if least > 0 else 0.0


def _is_code(block: Block) -> bool:
    """A block whose text is set in a monospaced face (a listing, not running text)."""
    seg = next((s for s in block.segs if s.text.strip() and s.text != IMG), None)
    return bool(seg and seg.mono)


def _mode(counter: Counter, default):
    return counter.most_common(1)[0][0] if counter else default


def _centred(counter: Counter, values: list, default: float) -> float:
    """The most common value, averaged with its neighbours to a fraction of a point."""
    top = _mode(counter, None)
    if top is None:
        return default
    near = [v for v in values if abs(v - top) <= 2]
    return sum(near) / len(near) if near else top
