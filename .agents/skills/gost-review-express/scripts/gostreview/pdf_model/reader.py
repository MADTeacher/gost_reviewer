"""The PDF reader (``PdfReader``): nothing is declared in a PDF, so everything is measured —
fonts and sizes come from the text spans, paragraphs are guessed from indents, line
lengths and line pitch, page numbers are the digits that stand alone. ``open_pdf`` opens
the file; the result is the same list of blocks the DOCX reader produces.
"""
from __future__ import annotations

import os
from collections import Counter, defaultdict
from dataclasses import replace
from statistics import median

from .fonts import OPAQUE_FONT, _embedded_family
from .lines import (
        A4, ALL_CAPS, CAPTION_NUMBERED, CAPTION_START, CM, COMPOUND, DASH_START, FORMULA_NUMBER, HYPHENS, LEADER_END, LIST_START, NUMBER_END, PAGE_NUMBER, PROSE, SOURCE_HEAD, UNIT_ONE, UNIT_START, _Line, _centred, _glue, _is_code, _mode, _overlap, _text_line)
from ..model import Block, Document, IMG, Image, PdfInfo, Seg
from .tables import Tables
from ..textutil import CODE_HEAD, flat


class NeedPyMuPDF(RuntimeError):
    """PyMuPDF, the only third-party package of the skill, is not installed."""


class BadPdf(RuntimeError):
    """The file is not a readable PDF: damaged, not a PDF at all or password-protected."""


def open_pdf(path: str):
    try:
        import pymupdf
    except ImportError:
        try:
            import fitz as pymupdf                # the old name of the same package
        except ImportError:
            raise NeedPyMuPDF("для чтения PDF нужен пакет PyMuPDF: запустите проверку через uv "
                              "(он поставит его сам) или выполните python -m pip install pymupdf") from None
    try:
        document = pymupdf.open(path)
    except Exception as exc:  # noqa: BLE001 — what the library throws differs from version to version
        why = str(exc).splitlines()[0][:120]
    else:
        if document.needs_pass:
            document.close()
            raise BadPdf("PDF защищён паролем — снимите защиту и повторите проверку.")
        return document
    # Raised outside the ``except`` on purpose: the library's own exception keeps the half-opened
    # file in hand for as long as it lives — and on Windows a file in hand cannot be deleted.
    raise BadPdf(f"файл не читается как PDF ({why})")


class PdfReader(Tables):
    def __init__(self, path: str):
        self.path = path
        self.pdf = open_pdf(path)
        self.lines: list[_Line] = []
        self.rows: list[_Line] = []
        self.pictures: list[tuple[int, float, Image]] = []      # page, top edge, a picture standing alone
        self.tables: list[dict] = []
        self.parts: list[dict] = []                             # table parts that continue on a new page
        self.marks: list[tuple[str, Block]] = []                # ("hyphen" | "unit", block)
        self.width: dict[int, float] = {}
        self.height: dict[int, float] = {}
        self.numbers: dict[int, int] = {}
        self.number_rows: dict[int, _Line] = {}        # the row the page number was read from
        self.block_rows: dict[int, list[_Line]] = {}   # block idx -> the rows it was made of
        self.number_at: Counter = Counter()
        self.decorated = 0                           # page numbers with a dot, dashes and the like
        self.running: list[str] = []
        self.alias: dict[str, str] = {}             # font name in the PDF -> family found inside the font
        self.left = self.right = self.pitch = 0.0
        self.mono_pitch = 0.0                       # line pitch of listings, pt
        self.main_size = 14.0
        self.indent: float | None = None
        self.short_gap = 0.8 * CM

    def _font_aliases(self) -> None:
        """Some producers do not keep font names («CIDFont+F1»); the family is inside the font program.

        Fonts are matched by their base name only: the resource name of a page («F2») is
        reused from page to page for different fonts.
        """
        seen: set[str] = set()
        for page in self.pdf:
            try:
                fonts = page.get_fonts(full=True)
            except Exception:
                continue
            for xref, _ext, _type, basefont, _resource in (row[:5] for row in fonts):
                basefont = str(basefont).split("+", 1)[-1]
                if basefont in seen or not OPAQUE_FONT.fullmatch(basefont):
                    continue
                seen.add(basefont)
                try:
                    content = self.pdf.extract_font(xref)[3]
                except Exception:
                    continue
                family = _embedded_family(content)
                if family:
                    for key in {basefont, "CIDFont+" + basefont}:
                        self.alias[key] = family

    def read(self) -> Document:
        try:
            document = self._read()
        finally:
            self.close()                          # everything is read; the file must not stay locked
        return document

    def close(self) -> None:
        """Lets the file go. ``read`` closes it itself — after success and after a failure alike:
        the teacher's file must not stay locked because a page could not be read."""
        if not self.pdf.is_closed:
            self.pdf.close()

    def _read(self) -> Document:
        self._font_aliases()
        for index, page in enumerate(self.pdf):
            self._page(page, index + 1)
        self.rows = self._glue_rows()
        self._page_numbers()
        self._running()
        self._edges()
        self._borderless()
        self._continue_tables()
        blocks = self._blocks()
        document = Document(os.path.basename(self.path), blocks, pdf=self._info(blocks))
        document.pages, document.pages_exact = len(self.width), True
        document.facts["tables"] = self._records(blocks)
        document.facts["hyphenated"] = sorted({b.idx for tag, b in self.marks if tag == "hyphen"})
        document.facts["split_units"] = sorted({b.idx for tag, b in self.marks if tag == "unit"})
        if self.running:
            document.notes.append("Повторяющийся текст в верхней или нижней части листа не проверялся: «"
                                  + "», «".join(self.running[:3]) + "».")
        if document.pdf.scanned:
            document.notes.append("В PDF нет текстового слоя (скан): проверены только страницы, поля "
                                  "и номера страниц; остальное смотрите по изображениям.")
        return document

    # ---- one page ----------------------------------------------------------------------
    def _page(self, page, number: int) -> None:
        if page.rotation and hasattr(page, "remove_rotation"):
            page.remove_rotation()              # everything below is measured on the visible page
        self.width[number], self.height[number] = page.rect.width, page.rect.height
        raw: list[_Line] = []
        inline: list[tuple] = []
        placed: list[tuple] = []
        for item in page.get_image_info():
            box = tuple(item["bbox"])
            if any(_overlap(box, other) >= 0.9 for other in placed):
                continue                         # the same picture (or its mask) is listed twice
            placed.append(box)
            x0, y0, x1, y1 = box
            wide, high = (x1 - x0) / CM, (y1 - y0) / CM
            if wide < 1.0 and high < 1.0:
                continue                         # a bullet, an icon or a decoration
            pic = Image("image", width_cm=round(wide, 2), height_cm=round(high, 2),
                        px=(item["width"], item["height"]), x0=round(x0 / CM, 2), x1=round(x1 / CM, 2),
                        y0=round(y0 / CM, 2), y1=round(y1 / CM, 2))
            if high <= 1.6:
                inline.append((x0, y0, x1, y1, pic))
            else:
                self.pictures.append((number, y0, pic))
        for item in page.get_text("dict")["blocks"]:
            if item["type"] != 0:
                continue                         # pictures come from get_image_info()
            for line in item["lines"]:
                made = _text_line(line, number, self.alias)
                if made is not None:
                    raw.append(made)
        for x0, y0, x1, y1, pic in inline:
            home = next((l for l in raw if l.y0 - 3 <= (y0 + y1) / 2 <= l.y1 + 3
                         and l.x0 - 4 <= x0 <= l.x1 + 50), None)
            if home is None:
                self.pictures.append((number, y0, pic))
                continue
            at = sum(1 for x in home.at if x <= x0)
            home.segs.insert(at, Seg(IMG, size=None))
            home.at.insert(at, x0)
        raw.sort(key=lambda line: (line.base, line.x0))
        self._table_lines(page, number, raw)
        self._vector_pictures(page, number, raw, placed)
        self.lines.extend(raw)


    # ---- rows, page numbers, running headers ----------------------------------------------
    def _glue_rows(self) -> list[_Line]:
        rows: list[_Line] = []
        for line in sorted(self.lines, key=lambda l: (l.page, l.base, l.x0)):
            prev = rows[-1] if rows else None
            if prev is not None and prev.page == line.page and prev.cell == line.cell \
                    and abs(line.base - prev.base) <= max(3.0, 0.4 * max(prev.size, line.size)) \
                    and line.x0 >= prev.x1 - 2:
                _glue(prev, line)
            else:
                rows.append(line)
        return rows

    def _page_numbers(self) -> None:
        found: dict[int, tuple[int, _Line, bool]] = {}
        for row in self.rows:
            m = PAGE_NUMBER.fullmatch(row.text)
            if not m or row.parts or row.cell:
                continue
            top, bottom = row.y1 <= 2.4 * CM, row.y0 >= self.height[row.page] - 2.8 * CM
            if top or bottom:
                found[row.page] = (int(m.group(1)), row, top)
        if not found:
            return
        offsets = Counter(value - page for page, (value, _row, _top) in found.items())
        offset = min(offsets, key=lambda o: (-offsets[o], abs(o)))
        for page, (value, row, top) in found.items():
            if value - page != offset:
                continue
            row.used = True
            self.numbers[page] = value
            self.number_rows[page] = row
            self.decorated += row.text.strip() != str(value)
            middle = (row.x0 + row.x1) / 2
            place = "center" if abs(middle - self.width[page] / 2) <= 1.0 * CM \
                else ("left" if middle < self.width[page] / 2 else "right")
            self.number_at[("верх" if top else "низ", place)] += 1

    def _running(self) -> None:
        """The same short line at the same place on most pages is a header or a footer."""
        sizes: Counter = Counter()
        for row in self.rows:
            if not row.mono:
                sizes[row.size] += row.chars
        self.main_size = _mode(sizes, 14.0)
        groups: dict[tuple, list[_Line]] = defaultdict(list)
        for row in self.rows:
            if row.used or row.cell or not 0 < len(row.text.strip()) <= 80:
                continue
            small = row.size <= self.main_size - 1.5
            edge = row.y1 <= 2.4 * CM or row.y0 >= self.height[row.page] - 2.8 * CM
            if small or edge:
                groups[(flat(row.text)[:60], round(row.y0 / 4), round(row.x0 / 8))].append(row)
        need = max(3, len(self.width) // 2)
        for (text, _y, _x), rows in groups.items():
            if len({row.page for row in rows}) >= need:
                for row in rows:
                    row.used = True
                self.running.append(text)

    def _edges(self) -> None:
        """Where the running text begins and ends, and how its lines are spaced.

        Listings in a monospaced face are left out: they have a pitch, an indent and
        margins of their own, and in a report on programming they carry more characters
        than the text itself.
        """
        free = [row for row in self.rows if not row.used and not row.cell]
        text = [row for row in free if not row.mono]
        starts, ends, sizes, steps, code_steps = Counter(), Counter(), Counter(), Counter(), Counter()
        for row in free:
            n = row.chars
            if n < 3:
                continue
            ends[round(row.x1 / 3) * 3] += n
            if not row.mono:
                starts[round(row.x0 / 3) * 3] += n
                sizes[row.size] += n
        self.right = _centred(ends, [row.x1 for row in free if row.chars >= 3], self.width[1] - 42.5)
        # a line that reaches the right margin is a continuation line of a paragraph:
        # it begins where the text begins, whatever the first lines and the headings do
        full = [row for row in text if row.chars >= 3 and row.x1 >= self.right - 0.3 * CM]
        if len(full) >= max(6, 0.15 * len(text)):
            self.left = _centred(Counter(round(row.x0 / 3) * 3 for row in full), [row.x0 for row in full], 85.0)
        else:
            self.left = _centred(starts, [row.x0 for row in text if row.chars >= 3], 85.0)
        self.main_size = _mode(sizes, self.main_size)
        indents: Counter = Counter()
        for row in text:
            if row.x0 > self.left + 0.3 * CM:
                indents[round((row.x0 - self.left) / CM, 1)] += 1
        self.indent = _mode(indents, None) if sum(indents.values()) >= 4 else None
        for row in text:
            left, right = row.x0 - self.left, self.right - row.x1
            indented = self.indent is not None and abs(left / CM - self.indent) <= 0.3
            caps, caption = ALL_CAPS.match(row.text), CAPTION_NUMBERED.match(row.text)
            # a line that starts exactly at the paragraph indent is an indented line, even when its
            # length happens to leave equal gaps; a caption or a heading set with the indent of the
            # document is shifted right by half of it and may come up to the right margin
            row.center = left >= 0.35 * CM and (
                (right >= 0.35 * CM and self._balanced(left, right, 0.0)
                 and not (indented and not caps and not caption))
                or (right < 0.35 * CM and indented and (caps or caption)))
        by_page: dict[int, list[_Line]] = defaultdict(list)
        for row in free:
            by_page[row.page].append(row)
        pairs = flush = 0
        for rows in by_page.values():
            for a, b in zip(rows, rows[1:]):
                step = b.base - a.base
                if not 0 < step <= 4 * max(a.size, b.size):
                    continue
                if a.mono and b.mono:
                    code_steps[round(step)] += 1
                elif not a.mono and not b.mono:
                    steps[round(step)] += 1
                    pairs += 1
                    flush += a.x1 >= self.right - 0.3 * CM
        self.pitch = _mode(steps, 1.725 * self.main_size)
        self.mono_pitch = _mode(code_steps, 0.0)
        # a justified line ends exactly at the margin, so any line that stops short of it is the last
        # of its paragraph; ragged text leaves a much wider gap
        self.short_gap = 0.3 * CM if pairs and flush / pairs >= 0.5 else 2.5 * CM

    # ---- tables without borders -------------------------------------------------------------
    def _borderless(self) -> None:
        by_page = defaultdict(list)
        for row in self.rows:
            # a line that ends with a leader and a number is an entry of the contents: its page
            # number stands in a column of its own, but it is no table
            if not row.used and not row.cell and row.parts and row.math() < 0.3 \
                    and not FORMULA_NUMBER.fullmatch(row.parts[0].text.strip()) \
                    and not LEADER_END.search(row.text):
                by_page[row.page].append(row)
        for rows in by_page.values():
            self._layout_table(rows)


    def _paragraphs(self, rows: list[_Line]) -> list[list[_Line]]:
        out: list[list[_Line]] = []
        for row in rows:
            if out and not self._starts(out[-1], row):
                out[-1].append(row)
            else:
                out.append([row])
        return out

    def _complete(self, cur: list[_Line]) -> bool:
        """Whether the paragraph ends with the page (it does unless its last line is full)."""
        last = cur[-1]
        return last.center or last.x1 < self.right - self.short_gap \
            or len(last.text.strip()) < 45 or last.bold >= 0.6 or bool(LEADER_END.search(last.text))

    def _wrapped_entry(self, prev: _Line, line: _Line) -> bool:
        """The first line of a contents entry that did not reach its page number, and the second one."""
        return prev.x1 < self.right - 0.3 * CM and bool(LEADER_END.search(line.text)) \
            and line.x0 <= self.left + 0.3 * CM and not LIST_START.match(line.text) \
            and prev.style() == line.style()

    def _pitch(self, one: _Line, two: _Line) -> float:
        """The line pitch to expect between two lines: that of listings when both are listings."""
        return self.mono_pitch if self.mono_pitch and one.mono and two.mono else self.pitch

    def _listing(self, cur: list[_Line], line: _Line) -> bool:
        """A listing broken by hand: the lines after the first one start at the margin."""
        if not cur[-1].page == line.page or not CODE_HEAD.match(cur[0].text) or line.center \
                or line.x0 > self.left + 0.3 * CM or line.base - cur[-1].base > self._pitch(cur[-1], line) * 1.3 \
                or CAPTION_NUMBERED.match(line.text) or ALL_CAPS.match(line.text) \
                or CODE_HEAD.match(line.text) or cur[-1].style() != line.style():
            return False
        return True

    def _source_wrap(self, cur: list[_Line], line: _Line) -> bool:
        """The «. – » between the areas of a bibliographic record fell at the start of a line."""
        return bool(SOURCE_HEAD.match(cur[0].text) and DASH_START.match(line.text)
                    and cur[-1].text.rstrip().endswith("."))

    def _starts(self, cur: list[_Line], line: _Line) -> bool:
        """Whether ``line`` opens a new paragraph after the lines of ``cur``."""
        prev = cur[-1]
        same = prev.page == line.page
        size = max(prev.size, line.size, 8.0)
        if same and line.base - prev.base > max(self._pitch(prev, line) * 1.45, 2.2 * size):
            return True                             # an empty line or a spacing before the paragraph
        if not same and self._complete(cur):
            return True
        math = prev.math() >= 0.4 and line.math() >= 0.4
        if prev.center or line.center:
            # the second line of a long caption is centred under a first line that fills the width
            if line.center and not math and CAPTION_NUMBERED.match(cur[0].text) \
                    and prev.x1 >= self.right - 2.5 * CM and prev.style() == line.style() \
                    and not LIST_START.match(line.text):
                return False
            return True
        if self._wrapped_entry(prev, line):
            return False
        if self._listing(cur, line) or self._source_wrap(cur, line):
            return False
        if same and prev.x1 < self.right - self.short_gap:
            return True                             # the previous line is short: the paragraph ended
        if line.x0 - prev.x0 >= 0.55 * CM and line.x0 >= self.left + 0.5 * CM:
            return True                             # a first-line indent
        if not math and prev.style() != line.style():
            return True                             # another size, weight or face
        if same and prev.mono and line.mono and prev.x1 < self.right - 1.5 * CM:
            return True                             # a listing: one line of code, one paragraph
        # «Таблица 3 содержит …» or «- это …» at the start of a full line is a wrapped sentence;
        # a caption with a number is a paragraph of its own, and so is a marker in ragged text
        if CAPTION_NUMBERED.match(line.text) \
                or (line.x0 > self.left + 0.5 * CM and CAPTION_START.match(line.text)) \
                or (self.short_gap > 1 * CM and LIST_START.match(line.text)) \
                or LEADER_END.search(prev.text) or LEADER_END.search(line.text):
            return True
        return prev.bold >= 0.6 and prev.x1 < self.right - 1.0 * CM

    def _align(self, lines: list[_Line]) -> str:
        width = self.right - self.left
        gaps = [(line.x0 - self.left, self.right - line.x1) for line in lines]
        if len(lines) == 1:
            left, right = gaps[0]
            if lines[0].center:
                return "center"
            short = lines[0].x1 - lines[0].x0 < 0.6 * width
            return "right" if right < 0.4 * CM <= left and short else "left"
        # justified: every line but the last reaches the right margin, the rest start at the margin
        if all(right < 0.3 * CM for _left, right in gaps[:-1]) \
                and all(left < 0.3 * CM for left, _right in gaps[1:]):
            return "both"
        # centred: no line but the first starts at the margin, and every short line keeps equal gaps
        if all(left >= 0.3 * CM for left, _right in gaps[1:]) and gaps[-1][1] >= 0.3 * CM \
                and all(self._balanced(left, right, width) for left, right in gaps if right >= 0.3 * CM):
            return "center"
        if all(right < 0.4 * CM for _left, right in gaps) and all(left >= 0.5 * CM for left, _right in gaps):
            return "right"
        return "left"

    def _balanced(self, left: float, right: float, width: float) -> bool:
        """Equal gaps on both sides (the first line may be shifted by its indent)."""
        if abs(left - right) <= max(1.0 * CM, 0.1 * width):
            return True
        return self.indent is not None and abs(left - right - self.indent * CM) <= 0.6 * CM

    def _block(self, lines: list[_Line], **extra) -> Block:
        segs: list[Seg] = []
        tag = None
        for n, line in enumerate(lines):
            if n:
                tail, head = segs[-1].text, line.segs[0].text
                bare = tail.rstrip("\u00ad")
                unit = line.text.lstrip()
                if NUMBER_END.search(lines[n - 1].text) and not line.mono \
                        and (UNIT_START.match(unit) or UNIT_ONE.match(unit)):
                    tag = tag or "unit"             # «10» at the end of a line, «мм» at the start of the next
                word = head.lstrip()[:1]
                if bare[-1:] in HYPHENS and word.isalpha() \
                        and not segs[-1].mono and not line.segs[0].mono:
                    if word.islower() and not COMPOUND.search(bare[:-1]):
                        segs[-1] = replace(segs[-1], text=bare[:-1])     # a word hyphenated at the line end
                        tag = tag or "hyphen"
                    elif not head[:1].isspace():
                        tag = tag or "hyphen"         # «БХВ-Петербург», broken after its own hyphen
                elif not tail[-1:].isspace() and not head[:1].isspace():
                    segs.append(Seg(" "))
            segs.extend(line.segs)
        text = "".join(seg.text for seg in segs)
        x0, x1 = min(l.x0 for l in lines), max(l.x1 for l in lines)
        y0, y1 = lines[0].y0, max(l.y1 for l in lines)
        steps = [b.base - a.base for a, b in zip(lines, lines[1:]) if b.page == a.page]
        align = self._align(lines)
        rest = lines[1:]
        edge = min(l.x0 for l in rest) if rest else self.left
        if align in ("center", "right"):
            first_cm = None
        else:
            first_cm = round((lines[0].x0 - edge) / CM, 2)
        chars = sum(l.chars for l in lines)
        math = sum(l.math() * l.chars for l in lines) / chars if chars else 0.0
        formula = int(math >= 0.4 and len(lines) <= 4 and not LIST_START.match(text))
        block = Block(-1, text, segs, page=lines[0].page, page_exact=True, found=True, align=align,
                      line_exact_pt=round(median(steps), 1) if steps else None,
                      first_cm=first_cm, left_cm=round(max(0.0, edge - self.left) / CM, 2),
                      lines=len(lines), formulas=formula, measured=True,
                      x0=round(x0 / CM, 2), x1=round(x1 / CM, 2), y0=round(y0 / CM, 2), y1=round(y1 / CM, 2),
                      **extra)
        if tag:
            self.marks.append((tag, block))
        return block

    def _blocks(self) -> list[Block]:
        made: list[tuple[tuple, Block, list]] = []
        for table in self.tables:
            for (row, _col), lines in sorted(table["cells"].items()):
                # a row glued of several words is in the cell together with its pieces
                pieces = {id(part) for line in lines for part in line.parts}
                for group in self._cell_groups([line for line in lines if id(line) not in pieces]):
                    key = (table["y0"], row, group[0].x0)
                    made.append((key, self._block(group, in_table=True, table_id=table["record"], row=row),
                                 group))
        for group in self._paragraphs([row for row in self.rows if not row.used]):
            made.append(((group[0].y0, group[0].x0), self._block(group), group))
        for page, top, pic in self.pictures:
            block = Block(-1, IMG, [Seg(IMG, size=None)], page=page, page_exact=True, found=True,
                          images=[pic], lines=0, x0=pic.x0, x1=pic.x1, y0=pic.y0, y1=pic.y1)
            made.append(((top, pic.x0 * CM), block, []))
        made.sort(key=lambda item: (item[1].page, item[0]))
        blocks = [block for _key, block, _lines in made]
        for index, block in enumerate(blocks):
            block.idx = index
        # the rows every block was made of: the passport of a page goes through them
        self.block_rows = {block.idx: lines for block, (_key, _block, lines) in zip(blocks, made)}
        for page in {block.page for block in blocks}:
            mine = [block for block in blocks if block.page == page]
            mine[0].starts_page = True
            text = next((block for block in mine if block.visible), None)
            if text is not None:
                text.starts_page = True
            mine[-1].ends_page = True
        return blocks

    def _records(self, blocks: list[Block]) -> list[dict]:
        out = []
        for index, table in enumerate(self.tables):
            if table["record"] != index:
                continue
            mine = [t for t in self.tables if t["record"] == index]
            inside = [block.idx for block in blocks if block.table_id == index]
            out.append({"id": index, "rows": sum(t["rows"] for t in mine), "cols": table["cols"],
                        "filled": sum(len(t["cells"]) for t in mine),
                        "first_block": min(inside), "last_block": max(inside),
                        "first_row": table["first_row"], "borders": table["borders"],
                        "spans_pages": len(mine) > 1, "header_repeat": None})
        for part in self.parts:
            inside = [block.idx for block in blocks
                      if block.table_id == part["record"] and block.page == part["page"]]
            part["first_block"], part["last_block"] = min(inside), max(inside)
        return out

    # ---- what the pages show ---------------------------------------------------------------------
    def _info(self, blocks: list[Block]) -> PdfInfo:
        info = PdfInfo(pages=len(self.width))
        for page, width in self.width.items():
            size = (round(width / CM, 1), round(self.height[page] / CM, 1))
            if abs(size[0] - A4[0]) > 0.4 or abs(size[1] - A4[1]) > 0.4:
                info.page_sizes[page] = size
        # Lines of Russian prose tell where the text area is. A listing in a box has indents of its
        # own and may fill most pages of a report; formulas and program output are left out for
        # the same reason.
        free = [row for row in self.rows if not row.used and not row.cell and not row.mono
                and len(PROSE.findall(row.text)) >= 3]
        by_page: dict[int, list[_Line]] = defaultdict(list)
        for row in free:
            by_page[row.page].append(row)
        pages = [page for page in sorted(by_page)[1:] if len(by_page[page]) >= 3] or \
            [page for page in sorted(by_page) if len(by_page[page]) >= 3]
        width = median(self.width.values())
        height = median(self.height.values())
        if pages and sum(len(by_page[page]) for page in pages) >= 30:
            # pages end short where a heading or a picture moved to the next page: the pages where the
            # text comes closest to the edges tell where the text area really ends
            low = lambda values: sorted(values)[len(values) // 4]
            high = lambda values: sorted(values)[-1 - len(values) // 8]
            info.margins = {
                "left": round(low([min(r.x0 for r in by_page[p]) for p in pages]) / CM, 2),
                "right": round((width - high([max(r.x1 for r in by_page[p]) for p in pages])) / CM, 2),
                "top": round(low([min(r.y0 for r in by_page[p]) for p in pages]) / CM, 2)}
            # a screenshot or a listing under the text makes the prose end high, so the lowest content
            # of the whole document is the witness of the bottom margin (the second lowest when there
            # are enough pages: one footnote is not a margin either)
            if len(self.width) >= 3:
                lowest: dict[int, float] = {}
                for row in self.rows:
                    if not row.used:
                        lowest[row.page] = max(lowest.get(row.page, 0.0), row.y1)
                for page, _top, pic in self.pictures:
                    if pic.y1 is not None:
                        lowest[page] = max(lowest.get(page, 0.0), pic.y1)
                bottoms = sorted(lowest.values())
                if len(bottoms) >= 3:
                    info.margins["bottom"] = round(
                        (height - bottoms[-2 if len(bottoms) >= 5 else -1]) / CM, 2)
        fonts, sizes = Counter(), Counter()
        steps: dict[float, Counter] = defaultdict(Counter)
        for row in self.rows:
            if row.used or row.cell:
                continue
            for seg in row.segs:
                n = len(seg.text.strip())
                if n and seg.text != IMG:
                    fonts[seg.font] += n
                    if seg.size:
                        sizes[seg.size] += n
        info.fonts = dict(fonts.most_common())
        info.sizes = dict(sorted(sizes.items()))
        for rows in by_page.values():
            for a, b in zip(rows, rows[1:]):
                step = b.base - a.base
                if 0 < step <= 4 * max(a.size, b.size):
                    steps[a.size][round(step, 1)] += 1
        info.pitch = {size: _mode(counter, 0.0) for size, counter in steps.items()
                      if sum(counter.values()) >= 3}
        running = [b for b in blocks if not b.in_table and b.visible and b.lines >= 2 and not _is_code(b)]
        indented = [b for b in running if b.first_cm is not None]
        indents = Counter(round(b.first_cm / 0.05) * 0.05 for b in indented)
        info.indent = _mode(indents, None) if len(indented) >= 3 else None
        info.justified_share = round(sum(1 for b in running if b.align == "both") / len(running), 2) \
            if running else None
        info.page_numbers = {page: self.numbers.get(page) for page in self.width}
        info.number_at = self.number_at.most_common(1)[0][0] if self.number_at else None
        info.number_deco = self.decorated
        info.overflow = sum(1 for row in self.rows
                            if not row.used and not row.cell and row.x1 > self.right + 0.7 * CM
                            and row.x0 < self.right)
        blank = [page for page in self.width if not any(
            row.page == page and not row.used and not row.cell for row in self.rows)]
        info.scanned = len(blank) * 10 >= len(self.width) * 6 and \
            any(page in blank for page, _top, _pic in self.pictures)
        # empty for the reader: nothing but its number and the running header, and no picture.
        # (a page that holds only a table is not empty: its lines are cells)
        info.blank_pages = [page for page in self.width
                            if not any(row.page == page and (row.cell or not row.used)
                                       for row in self.rows)
                            and not any(p == page for p, _top, _pic in self.pictures)]
        return info
