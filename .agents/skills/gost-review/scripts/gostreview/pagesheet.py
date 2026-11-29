"""The passport of a page: what the page holds, measured — and nothing decided.

The agent checks a page by looking at its image next to these data, so the code only
measures. For every row of the rendered page: where it stands (its distance from the
edges of the text area and from the row above), how it is set (size, weight, face,
colour) and what it reads. For the page: its size, the page number, the tables and the
pictures, the edges of the text. And for every paragraph of the DOCX that landed on the
page: what the file declares for it — its style, what was set on it directly, its
fields, comments and empty lines. Whether a distance is too small or a row is a heading
is for the agent to decide.

The passport is a dict (``Passports.build``) that can be written as JSON and is shown
to the agent as Markdown (``markdown``). Rows are numbered the way the image of the
page is labelled (``render.to_png``), so «row 12» means the same line in both. Without
a rendering (no Microsoft Word) the passport is built from the file alone
(``from_docx``): what the paragraphs declare, with no rows.
"""
from __future__ import annotations

import re
import unicodedata
from collections import Counter, defaultdict
from statistics import median

from .model import IMG, Block, Document
from .pdf_model import A4, CM, PdfReader
from .textutil import is_mono

LINE = {"times": 1.15, "courier": 1.133, "consolas": 1.17, "calibri": 1.22, "cambria": 1.17,
        "arial": 1.15, "tahoma": 1.21, "verdana": 1.16}   # the height of a single-spaced line, in sizes
TEXT = 150            # characters of a row shown in the passport
SIGNS = {IMG: "▫", "\t": "⇥", "\u00ad": "¬"}     # an inline picture, a tabulation, a soft hyphen
SUFFIX = {"tab": "табуляция", "space": "пробел", "nothing": "ничего"}
ALIGN = {"both": "по ширине", "center": "по центру", "left": "по левому краю", "right": "по правому краю"}
BLACK = ("000000", "AUTO")
INSERTED = re.compile(r"[\ue000-\uf8ff]")         # characters of a symbol font («Symbol» dashes)
LEADING = re.compile(r"^[ \t\u00a0]+")
LEADER = re.compile(r"[.…·]{6,}")                  # the leaders of an entry of the contents
CELL = " │ "                                      # separates the cells of one table row
EDGE = 0.3            # cm: a line this close to an edge of the text area reaches it
MARK = "\x00"         # begins the key of a listing, where every sign counts
PATIENCE = 12         # blocks a paragraph of the file may wait for its own on the page
DIRECT = {"p:spacing": "интервал", "p:indent": "отступы", "p:align": "выравнивание",
          "rFonts": "шрифт", "sz": "кегль", "b": "полужирный", "u": "подчёркивание", "color": "цвет"}


def line_height(font: str | None) -> float:
    """The height of a single-spaced line of a face, in sizes of its type."""
    name = (font or "").lower()
    return next((k for key, k in LINE.items() if key in name), 1.15)


def _share(share: float) -> float:
    """A line step in shares of a single line, to the precision a sheet allows: Word lays lines
    out in whole twips, so a step within 0.02 of a multiple of 0.05 is that multiple (1,49 and
    1,51 are the one and a half); anything else keeps its hundredths."""
    near = round(share * 20) / 20
    return near if abs(near - share) <= 0.02 else round(share, 2)


def tighten(text: str) -> str:
    """The text without its spaces and invisible characters, in capitals: the key of a
    listing, where «}» and «},» are different lines."""
    return "".join(ch for ch in unicodedata.normalize("NFKC", text).upper()
                   if not ch.isspace() and ch != "\xad" and unicodedata.category(ch) not in ("Cf", "Cc"))


def monospaced(block: Block) -> bool:
    """The block is set in a monospaced face: a listing, where every sign counts and the
    spaces at the start of a line are its indentation."""
    total = kept = 0
    for seg in block.segs:
        n = len(seg.text.strip())
        if n and seg.text != IMG:
            total += n
            kept += n * (seg.mono or is_mono(seg.font))
    return total > 0 and kept * 2 >= total


def same_start(one: str, two: str) -> int:
    """How many characters the two texts share from the start."""
    n = 0
    for a, b in zip(one, two):
        if a != b:
            break
        n += 1
    return n


def same_end(one: str, two: str) -> int:
    """How many characters the two texts share at the end."""
    return same_start(one[::-1], two[::-1])


def num(value: float | None, digits: int = 2) -> str:
    """«1,25»: a number as it is written in Russian texts; «—» when there is none."""
    if value is None:
        return "—"
    if abs(value) < 0.5 * 10 ** -digits:
        value = 0.0
    return f"{value:.{digits}f}".replace(".", ",")


def shown(text: str, limit: int = TEXT) -> str:
    """The text of a row as the agent reads it: a picture, a tabulation and a soft hyphen are
    made visible, the leaders of the contents are shortened, and a long line is cut with «…»."""
    out = "".join(SIGNS.get(ch, ch if ch.isprintable() or ch == " " else " ") for ch in text).strip()
    out = LEADER.sub("……", out)
    return out if len(out) <= limit else out[:limit - 1].rstrip() + "…"


NAMED = {"YELLOW": "жёлтая", "GREEN": "зелёная", "CYAN": "голубая", "MAGENTA": "пурпурная",
         "BLUE": "синяя", "RED": "красная", "DARKBLUE": "тёмно-синяя", "DARKCYAN": "тёмно-голубая",
         "DARKGREEN": "тёмно-зелёная", "DARKMAGENTA": "тёмно-пурпурная", "DARKRED": "тёмно-красная",
         "DARKYELLOW": "тёмно-жёлтая", "DARKGRAY": "тёмно-серая", "LIGHTGRAY": "светло-серая",
         "BLACK": "чёрная", "WHITE": "белая"}      # the highlighting of Word, as the file names it


def colour(code: str | None) -> str | None:
    """«#0563C1 (синий)»: a colour as the file has it and as it is called; None for black.
    A highlighting of Word is called as Word calls it: «жёлтая»."""
    if not code or code.upper() in BLACK:
        return None
    code = code.upper()
    if code in NAMED:
        return NAMED[code]
    try:
        r, g, b = (int(code[i:i + 2], 16) for i in (0, 2, 4))
    except ValueError:
        return f"#{code}"
    high, low = max(r, g, b), min(r, g, b)

    def near(a, b_):
        return abs(a - b_) <= 40

    if high < 60:
        name = "чёрный"
    elif low > 215:
        name = "белый"
    elif high - low < 32:
        name = "серый"
    elif near(r, g) and min(r, g) > b:
        name = "жёлтый"
    elif near(r, b) and min(r, b) > g:
        name = "пурпурный"
    elif near(g, b) and min(g, b) > r:
        name = "голубой"
    else:
        name = {r: "красный", g: "зелёный", b: "синий"}[high]
    return f"#{code} ({name})"


def _flags(row) -> dict:
    """How a line is set, by the share of its characters: weights, faces, colours — and the words in
    italics: a short italic word («UML и BPMN») is a tenth of the line and is not seen in the share."""
    total = sum(len(s.text.strip()) for s in row.segs if s.text != IMG) or 1
    colours: Counter = Counter()
    faces: Counter = Counter()
    italic = under = 0
    for seg in row.segs:
        n = len(seg.text.strip())
        if not n or seg.text == IMG:
            continue
        italic += n if seg.italic else 0
        under += n if seg.underline else 0
        faces[seg.font or "?"] += n
        if seg.color and seg.color.upper() not in BLACK:
            colours[seg.color.upper()] += n
    words = " ".join(s.text.strip() for s in row.segs if s.italic and s.text.strip() and s.text != IMG)
    return {"bold": round(row.bold, 2), "italic": round(italic / total, 2),
            "underline": round(under / total, 2),
            "colour": colours.most_common(1)[0][0] if colours else None,
            "faces": dict(faces),
            "italic_words": words[:80] + ("…" if len(words) > 80 else "")}


def style_code(info: dict, main: dict) -> str:
    """What a line has that the main text has not: «Consolas 10, полужирный, цвет #0563C1 (синий)»."""
    out = []
    if (info["font"] or None) != (main["font"] or None):
        out.append(info["font"] or "неизвестный шрифт")
    if info["size"] != main["size"]:
        out.append(num(info["size"], 1))
    faces = info.get("faces") or {}
    whole = sum(faces.values()) or 1
    out += [f"часть строки {face}" for face in faces if face != info["font"] and faces[face] < whole / 2]
    for flag, word in (("bold", "полужирный"), ("italic", "курсив"), ("underline", "подчёркнут")):
        if info[flag] >= 0.5:
            out.append(word)
        elif info[flag] >= 0.2:
            out.append("часть строки " + word)
    if 0 < info["italic"] < 0.2 and info.get("italic_words"):
        out.append("курсивом: " + info["italic_words"])
    if info["colour"]:
        out.append("цвет " + colour(info["colour"]))
    return ", ".join(out)


def declared(block: Block) -> str:
    """The paragraph format the file declares for a paragraph: «по ширине, интервал 1,5,
    отступ первой строки 1,25 см» — what is known of it."""
    bits = []
    if block.align in ALIGN:
        bits.append(ALIGN[block.align])
    if block.line is not None:
        bits.append(f"интервал {num(block.line)}")
    if block.line_exact_pt is not None:
        bits.append(f"интервал {num(block.line_exact_pt, 1)} пт")
    if block.first_cm is not None:
        bits.append(f"отступ первой строки {num(block.first_cm)} см" if block.first_cm >= 0
                    else f"выступ {num(-block.first_cm)} см")
    if block.left_cm:
        bits.append(f"слева {num(block.left_cm)} см")
    if block.before_pt:
        bits.append(f"до абзаца {num(block.before_pt, 1)} пт")
    if block.after_pt:
        bits.append(f"после абзаца {num(block.after_pt, 1)} пт")
    return ", ".join(bits)


def para_notes(block: Block) -> tuple[list[str], list[str]]:
    """What the file says about a paragraph beyond its style — facts, in words — and the names
    of what was set on it directly."""
    notes: list[str] = []
    if not block.visible and not block.images:
        notes.append("пустой абзац")
    if block.marker:
        if block.marker_kind == "bullet":
            notes.append(f"маркер списка «{block.marker}»")
        else:
            notes.append(f"автонумерация «{block.marker}», после номера "
                         f"{SUFFIX.get(block.marker_suff, block.marker_suff)}")
    if block.in_toc and not block.style:
        notes.append("запись содержания (поле TOC)")
    if block.page_break_before:
        notes.append("с новой страницы")
    if block.keep_next:
        notes.append("не отрывать от следующего")
    if block.break_after:
        notes.append("после абзаца разрыв страницы или раздела")
    direct = set(block.direct)
    # what was set on the paragraph itself — named, not valued: the values are on the sheet,
    # in the rows of the paragraph
    names = [word for key, word in DIRECT.items() if key in direct]
    if block.fills:
        notes.append("заливка или выделение " + ", ".join("#" + c for c in block.fills))
    if block.fields and not block.in_toc:
        notes.append("поля: " + ", ".join(block.fields))
    if block.formulas:
        notes.append(f"формул: {block.formulas}")
    if block.images:
        notes.append("рисунки: " + ", ".join(
            f"{num(i.width_cm, 1)} × {num(i.height_cm, 1)} см" if i.width_cm and i.height_cm else "без размера"
            for i in block.images))
    if block.comments:
        notes.append(f"примечаний: {block.comments}")
    if block.hidden:
        notes.append(f"скрытый текст: {sum(len(t) for t in block.hidden)} знаков")
    if block.revisions:
        notes.append("записанные исправления: " + ", ".join(f"{k} × {v}" for k, v in sorted(block.revisions.items())))
    inserted = INSERTED.findall(block.visible)
    if inserted:
        notes.append(f"вставленные символы шрифта Symbol: {len(inserted)} — на листе они выглядят "
                     f"иначе и делают строку выше, смотрите строку")
    # spaces at the start of a line of code are its indentation, not a typed indent
    lead = LEADING.match(block.text)
    if lead and block.visible and not monospaced(block):
        notes.append(f"начинается с {'табуляции' if chr(9) in lead.group() else 'пробелов'} "
                     f"({len(lead.group())})")
    return notes, names


class Passports:
    """Passports of the pages of a rendered document."""

    def __init__(self, reader: PdfReader, layout: Document, doc: Document | None = None):
        self.reader, self.layout, self.doc = reader, layout, doc
        self.pages = sorted(reader.width)
        self.width = {p: reader.width[p] / CM for p in self.pages}
        self.height = {p: reader.height[p] / CM for p in self.pages}
        info = layout.pdf
        self.main = {"font": max(info.fonts, key=info.fonts.get) if info is not None and info.fonts else None,
                     "size": max(info.sizes, key=info.sizes.get) if info is not None and info.sizes else None}
        self.rows: dict[int, list] = defaultdict(list)
        for row in reader.rows:
            self.rows[row.page].append(row)
        # the edges of the text area of the work, in cm from the left edge of the sheet, for every
        # width of its pages: where the running text of most pages begins and ends
        self.ref: dict[float, tuple[float, float]] = self._reference()
        self.pictures: dict[int, list] = defaultdict(list)
        for page, top, pic in reader.pictures:
            self.pictures[page].append((top, pic))
        self.line_block: dict[int, int] = {}       # id(line) -> the block of the page layer it is in
        for idx, lines in reader.block_rows.items():
            for line in lines:
                self.line_block[id(line)] = idx
        self.layout_by_page: dict[int, list[Block]] = defaultdict(list)
        for block in layout.blocks:
            self.layout_by_page[block.page].append(block)
        self.docx_by_page: dict[int, list[Block]] = defaultdict(list)
        if doc is not None:
            for block in doc.blocks:
                if block.page is not None:
                    self.docx_by_page[block.page].append(block)
        # what every page left of its paragraphs: (paragraph, its key, the text that did not
        # fit on the page — None when all of it did —, whether the text goes on), in file order
        self.walked: dict[int, list[tuple[Block, str, str | None, bool]]] = {}
        self.owners: dict[int, dict[int, list[int]]] = {}

    def _reference(self) -> dict[float, tuple[float, float]]:
        """The edges of the text area, in cm from the left edge of the sheet, for every width
        of the pages: (left, right) — the most common of what the pages show. A page counts when
        it has at least three lines of running text; its left edge is where such a line begins,
        its right edge where one ends."""
        begins: dict[float, Counter] = defaultdict(Counter)
        ends: dict[float, Counter] = defaultdict(Counter)
        for page in self.pages:
            body = [r for r in self.rows.get(page, ()) if not r.used and not r.cell and not r.mono
                    and r.math() < 0.3 and len(r.text.strip()) >= 40]
            if len(body) < 3:
                continue
            wide = round(self.width[page], 1)
            begins[wide][round(min(r.x0 for r in body) / CM, 1)] += 1
            ends[wide][round(max(r.x1 for r in body) / CM, 1)] += 1
        return {wide: (begin.most_common(1)[0][0], ends[wide].most_common(1)[0][0])
                for wide, begin in begins.items()}

    def edges(self, page: int) -> tuple[float, float]:
        """(left, right) edges of the text area of ``page``, in cm from the left edge of the sheet."""
        wide = round(self.width[page], 1)
        if wide in self.ref:
            return self.ref[wide]
        if not self.ref:
            margins = (self.layout.pdf.margins if self.layout.pdf is not None else None) or {}
            return (margins.get("left", self.reader.left / CM),
                    median(self.width.values()) - margins["right"] if "right" in margins
                    else self.reader.right / CM)
        # pages of a width of their own (a landscape sheet): the edges their running text shows
        body = [r for r in self.rows.get(page, ()) if not r.used and not r.cell and not r.mono
                and len(r.text.strip()) >= 40] or [r for r in self.rows.get(page, ()) if not r.used]
        if not body:
            return self.ref[next(iter(self.ref))]
        return (round(min(r.x0 for r in body) / CM, 1), round(max(r.x1 for r in body) / CM, 1))

    def all(self) -> dict[int, dict]:
        return {page: self.build(page) for page in self.pages}

    # ---- one page ----------------------------------------------------------------------
    def build(self, number: int) -> dict:
        # the end of a paragraph is looked for at the top of the next page: the pages are
        # walked in their order, whatever page is asked for
        if self.doc is not None and number - 1 in self.pages and number - 1 not in self.walked:
            self.build(number - 1)
        rows = sorted(self.rows.get(number, ()), key=lambda r: (round(r.y0 / 2), r.x0))
        items: list[list] = [["row", row.y0, [row]] for row in rows]
        items += [["picture", top, pic] for top, pic in self.pictures.get(number, ())]
        # by height on the sheet (to two points: the pieces of one line differ a little), then left to right
        items.sort(key=lambda item: (round(item[1] / 2), item[2][0].x0 if item[0] == "row" else item[2].x0 * CM))
        self._glue_cells(items)
        body = [row for row in rows if not row.used and not row.cell and not row.mono]
        steps = Counter()
        for a, b in zip(body, body[1:]):
            step = b.base - a.base
            if a.size == b.size and 0 < step <= 3 * a.size:
                steps[round(step)] += 1
        expected = steps.most_common(1)[0][0] if steps else None
        number_row = self.reader.number_rows.get(number)
        box = self.edges(number)
        made, band, earlier = [], None, {}
        for kind, _top, thing in items:
            if kind == "picture":
                made.append(self._picture(len(made) + 1, thing, box))
                band, earlier = None, {}
            else:
                last = thing[-1]
                # the step is measured from the nearest row above that begins in the same cell
                # (or outside the tables): the lines of other cells have steps of their own
                cell = thing[0].cell
                here = cell[:2] if cell else None
                if here != band:
                    band, earlier = here, {}
                tag = "number" if last is number_row else ("running" if last.used and not last.cell else None)
                made.append(self._row(len(made) + 1, thing, earlier.get(cell), expected, tag, box))
                earlier[cell] = last
        sheet = {
            "page": number, "of": len(self.pages), "rendered": True,
            "size": [round(self.width[number], 1), round(self.height[number], 1)],
            "number": self._number(number, number_row),
            "edges": self._edges(number, made, box),
            "ref": [round(box[0], 2), round(box[1], 2)],
            "main": self.main, "fonts": self._fonts(rows),
            "steps": self._steps(made, False), "cell_steps": self._steps(made, True),
            "gaps": [[r["n"], r["gap"]] for r in made if r.get("gap")],
            "tables": [], "items": made,
        }
        owner: dict[int, list[int]] = defaultdict(list)
        for info in made:
            lines = info.pop("lines", ())
            if info.get("table"):
                info["columns"] = sorted({line.cell[2] for line in lines if line.cell})
            blocks = [self.line_block.get(id(line)) for line in lines]
            for block in blocks:
                if block is not None:
                    owner[block].append(info["n"])
            if any(block is not None for block in blocks):
                info["blocks"] = blocks
        self.owners[number] = owner                # the rows of every block of the page layer
        sheet["paras"], sheet["direct"] = self._paras(number, owner, {info["n"]: info for info in made})
        sheet["tables"] = self._tables(number, made, sheet["paras"])
        labels: dict[int, list[int]] = defaultdict(list)
        for para in sheet["paras"]:
            for n in para["rows"]:
                labels[n].append(para["id"])
        opens = {min(para["rows"]) for para in sheet["paras"] if para["rows"]}
        for info in made:
            info["paras"] = labels.get(info["n"], [])
            info["first"] = info["n"] in opens
        return sheet

    @staticmethod
    def _glue_cells(items: list[list]) -> None:
        """The cells of one row of a table become one line of the passport."""
        out: list[list] = []
        for item in items:
            if item[0] == "row" and out and out[-1][0] == "row":
                before, line = out[-1][2][-1], item[2][0]
                if line.cell and before.cell and line.cell[:2] == before.cell[:2] \
                        and abs(line.base - before.base) < 3:
                    out[-1][2].append(line)
                    continue
            out.append(item)
        items[:] = out

    def _row(self, n: int, lines: list, prev, expected, tag, box: tuple[float, float]) -> dict:
        first, last = lines[0], lines[-1]
        info = {"n": n, "kind": "row", "y": round(first.base / CM, 1),
                "top": round(min(l.y0 for l in lines) / CM, 2), "bottom": round(max(l.y1 for l in lines) / CM, 2),
                "left": round((first.x0 - box[0] * CM) / CM, 2),
                "right": round((box[1] * CM - last.x1) / CM, 2),
                "font": first.font, "size": first.size, "mono": first.mono, **_flags(first),
                "step": None, "space": None, "gap": None, "tag": tag,
                "table": list(first.cell[:2]) if first.cell else None,
                "text": CELL.join(shown(l.text) for l in lines), "lines": lines}
        whole = CELL.join(l.text.strip() for l in lines)
        if len(whole) > len(info["text"]) + 5:
            info["full"] = whole             # a long line (of a listing, of a cell) as it reads whole
        if len(lines) > 1:
            info["cells"] = [{"left": round((l.x0 - box[0] * CM) / CM, 2),
                              "right": round((box[1] * CM - l.x1) / CM, 2), "font": l.font,
                              "size": l.size, **_flags(l), "text": shown(l.text)} for l in lines]
        if prev is not None and tag is None:
            step = first.base - prev.base
            if abs(step) < 0.6:
                step = 0.0
            if step >= 0:
                info["step"] = round(step, 1)
                info["space"] = _share(step / (max(line_height(first.font), line_height(prev.font))
                                              * max(4.0, (first.size + prev.size) / 2)))
                if expected and not first.cell and not prev.cell and not first.mono and not prev.mono \
                        and step > expected * 1.35 + 2:
                    info["gap"] = round((step - expected) / CM, 1)
        return info

    def _picture(self, n: int, pic, box: tuple[float, float]) -> dict:
        size = f"{num(pic.width_cm, 1)} × {num(pic.height_cm, 1)} см"
        return {"n": n, "kind": "picture", "y": pic.y1, "top": pic.y0, "bottom": pic.y1,
                "left": round(pic.x0 - box[0], 2), "right": round(box[1] - pic.x1, 2),
                "x0": pic.x0, "x1": pic.x1, "cm": [pic.width_cm, pic.height_cm],
                "px": list(pic.px or ()), "dpi": pic.dpi, "type": pic.kind,
                "text": f"[{'рисунок' if pic.kind == 'image' else 'схема'} {size}]"}

    def _number(self, page: int, number_row) -> dict | None:
        if number_row is None:
            return None
        middle = (number_row.x0 + number_row.x1) / 2
        half = self.reader.width[page] / 2
        place = "внизу" if number_row.y0 >= self.reader.height[page] - 2.8 * CM else "вверху"
        align = "по центру" if abs(middle - half) <= 1.0 * CM else ("слева" if middle < half else "справа")
        return {"value": self.reader.numbers.get(page), "text": number_row.text.strip(),
                "place": place, "align": align, "font": number_row.font, "size": number_row.size,
                "y": round(number_row.base / CM, 1)}

    def _edges(self, page: int, made: list[dict], box: tuple[float, float]) -> dict | None:
        body = [r for r in made if r.get("tag") is None]
        if not body:
            return None
        return {"left": round(min(r["left"] for r in body) + box[0], 2),
                "right": round(self.width[page] - box[1] + min(r["right"] for r in body), 2),
                "top": round(min(r["top"] for r in body), 2),
                "bottom": round(self.height[page] - max(r["bottom"] for r in body), 2)}

    def _fonts(self, rows) -> dict:
        fonts: Counter = Counter()
        for row in rows:
            if row.used:
                continue
            for seg in row.segs:
                if seg.text.strip() and seg.text != IMG and seg.size:
                    fonts[f"{seg.font} {num(seg.size, 1)}"] += len(seg.text.strip())
        return dict(fonts.most_common())

    @staticmethod
    def _steps(made: list[dict], cells: bool) -> dict:
        """The line steps of the page in shares of a single line, with how often each is met:
        of the text outside the tables, or (``cells``) of the lines inside them."""
        counts: Counter = Counter()
        for info in made:
            if info["kind"] == "row" and info["space"] and bool(info.get("table")) == cells:
                counts[num(info["space"])] += 1
        return dict(counts.most_common())

    def _tables(self, page: int, made: list[dict], paras: list[dict]) -> list[dict]:
        """The tables the page shows. A table is numbered as the file numbers it when a cell of
        the file lies in it; a table the file does not know (a PDF without a DOCX) is numbered
        as the pages show it."""
        out = []
        for index, table in enumerate(self.reader.tables):
            if table["page"] != page:
                continue
            inside = {r["n"] for r in made if r["kind"] == "row" and r.get("table")
                      and r["table"][0] == table["record"]}
            votes = Counter(p["cell"][0] for p in paras if p.get("cell") and inside.intersection(p["rows"]))
            out.append({"id": votes.most_common(1)[0][0] if votes else table["record"] + 1,
                        "rows": table["rows"], "cols": table["cols"],
                        "borders": table["borders"], "continues": table["record"] != index,
                        "box": [round(table["x0"] / CM, 2), round(table["y0"] / CM, 2),
                                round(table["x1"] / CM, 2), round(table["y1"] / CM, 2)],
                        "columns": [round(x / CM, 2) for x in table["starts"]],
                        "first_row": table["first_row"]})
        return out

    # ---- paragraphs of the file on the page ------------------------------------------------
    def _paras(self, page: int, owner: dict[int, list[int]], made: dict[int, dict]) -> list[dict]:
        """Paragraphs of the page in the order of the file; every row of the page belongs to one."""
        pairs = self._couple(page, owner, made) if self.doc is not None else self._plain(page, owner, made)
        # a paragraph that holds a picture has no text to be found by: it takes the picture
        # of the page in its turn
        loose = [info["n"] for info in made.values() if info["kind"] == "picture"]
        for block, rows, _goes in pairs:
            if block is not None and block.images and not rows and loose:
                rows.append(loose.pop(0))
            rows.sort()
        out = [self._para(k, *pair, page, made) for k, pair in enumerate(pairs, 1)]
        first: dict[int, int] = {}
        for para in out:
            for n in para["rows"]:
                first.setdefault(n, para["id"])
        for para in out:
            other = next((first[n] for n in para["rows"] if first[n] != para["id"]), None)
            if other is not None:
                para["notes"].insert(0, f"та же строка, что ¶{other}")
        # what was set directly on most paragraphs of the page is said of the page, not of each
        counts: Counter = Counter(name for para in out for name in para["direct"])
        common = {name for name, n in counts.items() if n >= 5}
        for para in out:
            para["direct"] = [name for name in para["direct"] if name not in common]
        return out, [[name, counts[name]] for name in DIRECT.values() if name in common]

    def _couple(self, page: int, owner: dict[int, list[int]], made: dict[int, dict]
                ) -> list[tuple[Block | None, list[int], bool]]:
        """For every paragraph of the file on the page — the rows of the page it takes, as
        (paragraph, rows, whether the paragraph began on the page before), in the order of the
        file; the rows the file does not know come as (None, rows, False) where they stand.

        The texts of the file and of the page are read as two streams and walked together:
        while they read the same, the paragraph and the block of the page that are being read
        share the rows — a paragraph may run over several blocks, and several paragraphs may
        stand in one block (the lines of a listing the page shows without borders). Where the
        streams diverge, the block that fits is looked for a few blocks ahead on either side
        (the cells of a row come in another order than the file has them). What finds no pair
        is said so: a paragraph of the file with no row is hidden or drawn elsewhere, rows
        with no paragraph belong to a header, a text box or a footnote.
        """
        def fits(short: str, other: str) -> bool:
            """``short`` is ``other`` or the beginning of it. Three letters at least, or every
            second word would fit every first one; two signs are enough in a listing and for
            a number («20» may begin «2025»)."""
            least = 3 if short.startswith(MARK) else 2 if short.isdigit() else 3
            return short == other or len(short) >= least and other.startswith(short)

        def ahead(keys: list[str], order: list[int], other: str) -> int | None:
            """How far ahead in ``order`` the next block lies whose text fits ``other``."""
            for test in (lambda key: key == other, lambda key: fits(key, other) or fits(other, key)):
                for k in range(1, 8):
                    if k >= len(order):
                        break
                    if test(keys[order[k]]):
                        return k
            return None

        def body(key: str) -> str:
            """The key without its mark: texts are joined and cut by their bodies."""
            return key.removeprefix(MARK)

        def mark(key: str) -> str:
            """The mark of a key: a text cut out of it keeps the kind of its text."""
            return MARK if key.startswith(MARK) else ""

        own = [b for b in self.docx_by_page.get(page, ()) if b.visible]
        pairs = [(b, owner[b.idx]) for b in self.layout_by_page.get(page, ()) if owner.get(b.idx)]
        # the end of a paragraph that began on the page before: its lines are part of the block
        # of that page, and they are the first thing this page shows
        pairs[:0] = sorted([(self.layout.blocks[idx], rows) for idx, rows in owner.items()
                            if rows and self.layout.blocks[idx].page < page], key=lambda p: min(p[1]))
        seen = [self._page_key(block, page) for block, _rows in pairs]
        # what the page before left without an end. The paragraph whose text goes on begins
        # the page; the paragraphs that found no rows there follow it — they stand at the top
        # of this page, the file only could not tell the pages apart
        opening = "".join(body(key) for key in seen[:3])
        last = self.walked.get(page - 1, ())
        open_: list[tuple[Block, str, bool]] = [
            (block, left, part) for block, _key, left, part in last if left is not None]
        cut = next((n for n in range(len(open_) - 1, -1, -1) if open_[n][2]), None)
        if cut is not None:
            tail = open_[cut:]             # the paragraph that goes on and what follows it in the file
        else:
            tail = []
            for block, _key, left, part in reversed(last):   # the last paragraphs of the page before
                if left is None:
                    break
                tail.append((block, left, part))
            tail.reverse()

        def leads(*rest: str) -> bool:
            """The texts, one after another, begin the page."""
            text = "".join(body(part) for part in rest)
            return bool(opening) and len(text) >= 12 and (opening.startswith(text) or text.startswith(opening))

        head: list[tuple[Block, str, bool]] = []
        for start in range(len(tail)):
            end = start
            while end + 1 < len(tail) and leads(*(rest for _b, rest, _p in tail[start:end + 2])):
                end += 1
            if leads(*(rest for _b, rest, _p in tail[start:end + 1])):
                head = tail[start:end + 1]
                head[0] = (head[0][0], head[0][1], start == 0 and head[0][2])
                break
        docx = [block for block, _rest, _part in head] + own
        mine = [rest for _block, rest, _part in head] + [self._keys(block) for block in own]
        goes = [part for _block, _rest, part in head] + [False] * len(own)
        di = list(range(len(docx)))
        lj = list(range(len(pairs)))
        read: dict[int, int] = defaultdict(int)                 # characters of a paragraph read on the page
        inside: dict[int, list[int]] = defaultdict(list)        # the paragraphs standing in a block
        share: dict[tuple[int, int], int] = defaultdict(int)    # characters a paragraph has in a block
        age: dict[int, int] = defaultdict(int)                  # how long a head has waited for its pair

        def took(i: int, j: int, n: int) -> None:
            read[i] += n
            share[i, j] += n
            if not inside[j] or inside[j][-1] != i:
                inside[j].append(i)

        while di and lj:
            i, j = di[0], lj[0]
            at_i = at_j = 0                  # how far the paragraph and the block are read
            while True:
                text, here = body(mine[i])[at_i:], body(seen[j])[at_j:]
                same = len(text) if text == here else 0
                if not same and text.startswith(here):
                    same = len(here)
                elif not same and here.startswith(text):
                    same = len(text)
                if not same:
                    break                   # the texts diverge
                took(i, j, same)
                at_i += same
                at_j += same
                if same == len(here) and lj:
                    lj.pop(0)
                    at_j, j = 0, lj[0] if lj else j
                if same == len(text) and di:
                    di.pop(0)
                    at_i, i = 0, di[0] if di else i
                if not (di and lj):
                    break
            if not (di and lj):
                break
            # the texts diverge: the block that fits is looked for a few blocks ahead and
            # brought here — the paragraph of the file waits for its own block (the cells of
            # a row come in another order than the file has them)
            text, here = body(mine[i])[at_i:], body(seen[j])[at_j:]
            step, skip = ahead(mine, di, mark(seen[j]) + here), ahead(seen, lj, mark(mine[i]) + text)
            same = same_start(text, here)
            if step is not None and (skip is None or step <= skip):
                di.insert(0, di.pop(step))
                age[i] += 1
            elif skip is not None:
                lj.insert(0, lj.pop(skip))
                age[j] += 1
            elif same >= (4 if mine[i].startswith(MARK) else 8) \
                    and min(len(text), len(here)) == same + same_end(text, here) \
                    and abs(len(text) - len(here)) <= 12:
                # the same text, but the page does not give back a sign of it (a character of
                # a font it cannot read)
                read[i] = max(read[i], len(text))
                took(i, j, len(here))
                di.pop(0)
                lj.pop(0)
            else:
                # no pair near: the one that has waited longest or is shorter is left alone —
                # a paragraph of the file that the page does not show here, or rows that the
                # file does not know
                if age[i] >= PATIENCE or (age[j] < PATIENCE and len(text) <= len(here)):
                    di.pop(0)
                else:
                    lj.pop(0)
        state = []
        for k in range(len(docx)):
            rest = body(mine[k])[read[k]:]
            state.append((docx[k], mine[k], None if read[k] and not rest else mark(mine[k]) + rest,
                          bool(read[k] and rest)))
        self.walked[page] = state
        rows: dict[int, list[int]] = defaultdict(list)
        for j, who in sorted(inside.items()):
            whole = pairs[j][1]
            if len(who) == 1:
                rows[who[0]].extend(whole)
                continue
            # the rows of the block are divided among its paragraphs by the length of the texts
            tight = seen[j].startswith(MARK)
            marks, upto = [], 0
            for n in whole:
                upto += len(tighten(made[n]["text"]) if tight else self._key(made[n]["text"]))
                marks.append(upto)
            scale = sum(share[i, j] for i in who) / max(upto, 1)
            marks = [round(n * scale) for n in marks]
            want, upto, at = [], 0, 0
            for i in who:
                upto += share[i, j]
                want.append(upto)
            ends = []
            for stop in want:
                while at + 1 < len(whole) and marks[at] < stop:
                    at += 1
                ends.append(at)
            begin = 0
            for i, end in zip(who, ends):
                if end < begin:
                    rows[i].append(whole[begin - 1])        # its text ends in the row taken before
                    continue
                rows[i].extend(whole[begin:end + 1])
                begin = end + 1
            rows[who[-1]].extend(whole[begin:])
        out: list[tuple[Block | None, list[int], bool]] = [
            (docx[k], sorted(rows[k]), goes[k]) for k in range(len(head)) if rows[k]]
        place = {block.idx: len(head) + k for k, block in enumerate(own)}
        out += [(block, sorted(rows[place[block.idx]]), False) if block.idx in place else (block, [], False)
                for block in self.docx_by_page.get(page, ())]
        for j in (j for j in range(len(pairs)) if j not in inside):
            here = pairs[j][1]
            at = next((n for n, pair in enumerate(out) if pair[1] and min(pair[1]) > min(here)), len(out))
            out.insert(at, (None, here, False))
        return out

    def _plain(self, page: int, owner: dict[int, list[int]], made: dict[int, dict]
               ) -> list[tuple[Block | None, list[int], bool]]:
        """Without a file (a PDF alone) the paragraphs of the page are those the page layer
        shows; the rows no paragraph claims are said to be outside the running text."""
        pairs = [(block, owner[block.idx]) for block in self.layout_by_page.get(page, ())
                 if owner.get(block.idx)]
        taken = {n for _block, rows in pairs for n in rows}
        pairs += [(None, [info["n"]]) for info in made.values()
                  if info["kind"] == "row" and info["n"] not in taken]
        pairs.sort(key=lambda pair: min(pair[1]))
        return [(block, rows, False) for block, rows in pairs]

    def _page_key(self, block: Block, page: int) -> str:
        """The key of the part of ``block`` that stands on ``page``: a paragraph that runs over
        to the next page is compared with what the page shows of it."""
        lines = self.reader.block_rows.get(block.idx, ())
        here = [line for line in lines if line.page == page]
        if len(here) == len(lines):
            return self._keys(block)
        return self._keys(block, "".join(line.text for line in here))

    def _keys(self, block: Block, text: str | None = None) -> str:
        """The text of a block as the walk compares it: letters and digits — the file and the
        sheet must read the same — or, for a listing and for a text without letters and digits,
        every sign but the spaces: in a listing «}» and «},» are different lines."""
        text = (block.rtext if text is None else text).replace(IMG, "")
        plain = self._key(text)
        return MARK + tighten(text) if monospaced(block) or not plain else plain

    @staticmethod
    def _key(text: str) -> str:
        """Text reduced to letters and digits: the file and the sheet must read the same."""
        return "".join(ch for ch in unicodedata.normalize("NFKC", text).upper() if ch.isalnum())

    def _para(self, k: int, block: Block | None, rows: list[int], goes: bool, page: int,
              made: dict[int, dict]) -> dict:
        """One paragraph of the page as the passport shows it."""
        known = block is not None and self.doc is not None      # a paragraph of the file
        notes, direct = para_notes(block) if known else ([], [])
        if goes:
            notes.insert(0, f"начало абзаца на с. {block.page}")
        if block is None and self.doc is not None:
            notes.insert(0, "в основном тексте файла не найден: надпись, колонтитул, сноска или текст "
                            "вне основного потока")
        infos = [made[n] for n in rows if n in made and made[n]["kind"] == "row"]
        steps = [i["step"] for i in infos[1:] if i.get("step")]
        pictures = [n for n in rows if n in made and made[n]["kind"] == "picture"]
        align = block.align if block is not None else None
        # the indent of the first line is a fact only of a paragraph of two lines and more
        shape = lying(infos, align, goes_before=goes) if len(infos) > 1 else None
        if pictures:
            where = ", ".join(f"строка {n} — рисунок" for n in pictures)
        elif block is not None and block.in_table and rows:
            # in a cell the alignment is what the file says: the lines of the row belong to all
            # the cells of the row at once
            where = f"строки {min(rows)}–{max(rows)}" if len(rows) > 1 else f"строка {min(rows)}"
        else:
            where = shape["text"] if shape else laid(infos, align, goes_before=goes)
        return {"id": k, "docx": block.idx if known else None,
                "style": block.style if known else None, "rows": rows, "notes": notes,
                "direct": direct,
                "cell": [block.table_id, block.row + 1] if block is not None and block.in_table else None,
                "text": shown(block.rtext) if block is not None and not rows else None,
                "empty": known and not block.visible and not block.images,
                "laid": where,
                "kind": shape["kind"] if shape else None,
                "indent": shape["first"] if shape else None,
                "declared": declared(block) if block is not None and block.in_table else None,
                "pitch_pt": round(median(steps), 1) if steps else None}


def lying(infos: list[dict], declared: str | None = None, goes_before: bool = False) -> dict | None:
    """How a paragraph lies on the sheet, judged by its rows — the facts ``laid`` puts in words:
    ``kind`` («по ширине», «по центру»…), ``first`` — the indent of its first line in cm against
    the lines after it (None for one line and for a paragraph set to the right edge), ``own`` —
    how far the lines after the first stand from the left edge of the text area, ``text`` — the
    words of ``laid``."""
    if not infos:
        return None
    one = len(infos) == 1
    centred = all(abs(i["left"] - i["right"]) <= (0.15 if one else 0.25) for i in infos) \
        and any(i["left"] > EDGE for i in infos) and declared not in ("both", "left", "right")
    if centred:
        return {"kind": "по центру", "first": None, "own": None,
                "text": "одна строка, по центру" if one else "по центру"}
    # to the right edge: every line ends there and they begin in different places (one line
    # alone says nothing — it may just as well be a full line of text)
    right = not one and all(i["right"] <= EDGE for i in infos) \
        and len({round(i["left"], 1) for i in infos[1:]}) > 1
    full = any(i["right"] <= EDGE for i in infos)
    kind = ("по правому краю" if right else "по ширине" if full and not one else
            "по левому краю" if not one else "одна строка")
    if one or goes_before:
        return {"kind": kind, "first": None, "own": None, "text": kind}
    bits = [kind]
    own = min(i["left"] for i in infos[1:])
    first = infos[0]["left"] - own
    if kind != "по правому краю":
        if abs(first) >= 0.1:
            bits.append(f"отступ 1-й строки {num(first)} см" if first > 0 else f"выступ {num(-first)} см")
        else:
            bits.append("без отступа")
        if own > EDGE:
            bits.append(f"слева {num(own)} см")
    return {"kind": kind, "first": first if kind != "по правому краю" else None,
            "own": own if kind != "по правому краю" else None, "text": ", ".join(bits)}


def laid(infos: list[dict], declared: str | None = None, goes_before: bool = False) -> str | None:
    """How a paragraph lies on the sheet, in words: «по ширине, отступ 1-й строки 1,25 см»,
    «по центру», «одна строка, выступ 0,64 см, слева 0,64 см». The left and right values of a
    row are its distances from the edges of the text area.

    ``declared``: the alignment the file gives the paragraph. One line says nothing about
    alignment by itself, so the word of the file decides whether it is centred.
    ``goes_before``: the paragraph began on another page — only its continuation is here, and
    the indent of its first line is not on this page.
    """
    how = lying(infos, declared, goes_before)
    return how["text"] if how else None


def from_docx(doc: Document) -> dict[int, dict]:
    """Passports without a rendering: the pages are estimated by the file itself, and every
    paragraph brings what it declares; there are no rows to measure."""
    pages: dict[int, list[Block]] = defaultdict(list)
    for block in doc.blocks:
        if block.page is not None:
            pages[block.page].append(block)
    total = doc.pages or max(pages, default=0)
    out = {}
    for page, blocks in pages.items():
        paras = []
        for k, b in enumerate(blocks, 1):
            notes, direct = para_notes(b)
            paras.append({"id": k, "docx": b.idx, "style": b.style, "rows": [], "notes": notes,
                          "direct": direct, "declared": declared(b), "text": shown(b.rtext, 600),
                          "laid": None, "kind": None, "indent": None,
                          "cell": [b.table_id, b.row + 1] if b.in_table else None,
                          "empty": not b.visible and not b.images})
        out[page] = {"page": page, "of": total, "rendered": False, "size": None, "number": None,
                     "edges": None, "ref": None, "main": None, "fonts": {}, "steps": {}, "cell_steps": {},
                     "gaps": [], "tables": [], "items": [], "paras": paras}
    return out


def markdown(sheet: dict, context: dict | None = None) -> str:
    """The passport as the agent reads it.

    ``context`` is what the whole work says of this page (``indexes.for_page``): ``tags`` — words
    added to the lines of its paragraphs («похоже на заголовок», «в содержании: с. 6»), ``tail`` —
    lines about the place of the page in the work.
    """
    context = context or {}
    tags = context.get("tags") or {}
    page = sheet["page"]
    out = [f"# Страница {page}" + (f" из {sheet['of']}" if sheet.get("of") else ""), ""]
    if context.get("has"):
        out += ["Что есть на листе: " + "; ".join(context["has"]) + ".", ""]
    if not sheet.get("rendered"):
        out += ["Страницы не отрендерены: есть только то, что объявлено в файле, — без строк, "
                "полей и номеров страниц (номера страниц приблизительные).", ""]
        out += _paras(sheet, plain=True, tags=tags)
        if context.get("tail"):
            out += ["", "## Место страницы в работе"] + context["tail"]
        return "\n".join(out).rstrip() + "\n"
    main = sheet.get("main") or {}
    size = sheet.get("size") or []
    if size:
        portrait = size[0] <= size[1]
        kind = "A4" if abs(size[0] - A4[0]) <= 0.4 and abs(size[1] - A4[1]) <= 0.4 else (
            "A4 альбомная" if abs(size[0] - A4[1]) <= 0.4 and abs(size[1] - A4[0]) <= 0.4 else "не A4")
        out.append(f"Лист {num(size[0], 1)} × {num(size[1], 1)} см — {kind}.")
    number = sheet.get("number")
    if number:
        deco = "" if number["text"] == str(number["value"]) else f", напечатан как «{number['text']}»"
        face = ", ".join(x for x in (number.get("font"), num(number.get("size"), 1)) if x)
        out.append(f"Номер страницы: «{number['text']}» {number['place']} {number['align']}"
                   + (f" ({face})" if face else "") + deco + ".")
    else:
        out.append("Номер страницы на листе не найден.")
    edges = sheet.get("edges")
    if edges:
        out.append(f"Края текста на листе (от краёв листа до текста): слева {num(edges['left'], 1)}, "
                   f"справа {num(edges['right'], 1)}, сверху {num(edges['top'], 1)}, "
                   f"снизу {num(edges['bottom'], 1)} см.")
    ref = sheet.get("ref") or [None, None]
    out.append(f"Графы «слева» и «справа» — расстояния в см от краёв текста работы: "
               f"слева {num(ref[0])} см и справа {num(ref[1])} см от левого края листа.")
    fonts = [(k, v) for k, v in (sheet.get("fonts") or {}).items() if v]
    if fonts:
        whole = sum(v for _k, v in fonts) or 1
        head, rest = fonts[0], fonts[1:4]
        line = f"Шрифты на странице: {head[0]} — {round(100 * head[1] / whole)} % знаков"
        if rest:
            line += "; ещё " + "; ".join(f"{k} — {round(100 * v / whole)} %" for k, v in rest)
        out.append(line + ".")
    steps = [(k, v) for k, v in (sheet.get("steps") or {}).items() if v]
    if steps:
        line = "Шаг строк (в долях одинарного интервала; 1,50 — полуторный): " + \
               ", ".join(f"{k} ({v})" for k, v in steps[:5])
        gaps = sheet.get("gaps") or []
        if gaps:
            line += ". Пустоты между строками: " + ", ".join(
                f"перед стр. {n} — {num(g, 1)} см" for n, g in gaps)
        out.append(line + ".")
    cell_steps = [(k, v) for k, v in (sheet.get("cell_steps") or {}).items() if v]
    for table in sheet.get("tables") or []:
        box = table["box"]
        out.append(f"Таблица {table['id']} ({'с линиями' if table['borders'] == 'lines' else 'без линий'}), "
                   f"{table['rows']} × {table['cols']}: сверху с {num(box[1], 1)} до {num(box[3], 1)} см, "
                   f"слева с {num(box[0], 1)} до {num(box[2], 1)} см"
                   + ("; продолжение таблицы с предыдущей страницы" if table.get("continues") else "")
                   + "; границы граф от левого края листа: "
                   + " · ".join(num(x, 1) for x in list(table["columns"]) + [table["box"][2]])
                   + (". Шаг строк в таблице: " + ", ".join(f"{k} ({v})" for k, v in cell_steps[:3]) if cell_steps else "")
                   + ".")
    pictures = [r for r in sheet.get("items", []) if r["kind"] == "picture"]
    for pic in pictures:
        dpi = f", {pic['dpi']} dpi" if pic.get("dpi") else ""
        out.append(f"Стр. {pic['n']}: {pic['text'][1:-1]}{dpi}, сверху с {num(pic['top'], 1)} "
                   f"до {num(pic['bottom'], 1)} см, слева с {num(pic['x0'], 1)} до {num(pic['x1'], 1)} см.")
    running = [r for r in sheet.get("items", []) if r.get("tag") == "running"]
    for row in running:
        out.append(f"Повторяющийся текст (колонтитул), стр. {row['n']}: «{row['text']}».")
    out += ["", "| № | сверху, см | слева | справа | шрифт | интервал | абз. | текст |",
            "|---|---|---|---|---|---|---|---|"]
    for info in sheet.get("items", []):
        n = info["n"]
        if info["kind"] == "picture":
            labels = info.get("paras") or []
            out.append(f"| {n} | {num(info['top'], 1)} | {num(info['left'])} | {num(info['right'])} "
                       f"| | | {('¶' + str(labels[0])) if labels else ''} | {info['text']} |")
            continue
        code = style_code(info, main)
        if info.get("cells"):
            codes = []
            for cell in info["cells"]:
                word = style_code(cell, main)
                if word and word not in codes:
                    codes.append(word)
            code = " / ".join(codes)
        if info["step"] is None:
            step = "—"
        elif info["step"] == 0:
            step = "та же строка"
        else:
            step = num(info["space"]) + (f" + пусто {num(info['gap'], 1)} см" if info.get("gap") else "")
        labels = info.get("paras") or []
        if info.get("table") or not labels:
            mark = ""
        else:
            mark = f"¶{labels[0]}" if info.get("first") else "″"
        text = info["text"].replace("|", "¦")
        if info.get("tag") == "number":
            text = f"номер страницы: «{text}»"
        elif info.get("tag") == "running":
            text = f"колонтитул: {text}"
        out.append(f"| {n} | {num(info['y'], 1)} | {num(info['left'])} | {num(info['right'])} "
                   f"| {code} | {step} | {mark} | {text} |")
    out.append("")
    out += _paras(sheet, tags=tags)
    if context.get("tail"):
        out += ["", "## Место страницы в работе"] + context["tail"]
    return "\n".join(out).rstrip() + "\n"


# ---- the paragraphs of the page, one line each ----------------------------------------------

def _alike(one: dict, two: dict) -> bool:
    """Whether two empty paragraphs in a row are described the same way (they take one line)."""
    return bool(one.get("empty") and two.get("empty") and one.get("style") == two.get("style")
                and one.get("notes") == two.get("notes") and one.get("direct") == two.get("direct")
                and (one.get("docx") is not None) == (two.get("docx") is not None))


def _paras(sheet: dict, plain: bool = False, tags: dict | None = None) -> list[str]:
    """The paragraphs of the page, one line each. ``tags``: {№ of a paragraph: [words said of it
    by the indexes of the work]}."""
    tags = tags or {}
    paras = sheet.get("paras") or []
    if not paras:
        return []
    out = ["Абзацы файла (стиль; как задано в файле; особые признаки; текст):" if plain else
           "Абзацы файла на странице (№ — графа «абз.» таблицы; стиль файла; как легло на лист; "
           "особые признаки):"]
    if not plain and sheet.get("direct"):
        out.append("Напрямую задано не меньше чем в пяти абзацах страницы (дальше не повторяется): "
                   + ", ".join(f"{name} — {n}" for name, n in sheet["direct"]) + ".")
    rows: list[list[dict]] = []      # consecutive empty paragraphs described alike take one line
    for para in paras:
        if rows and _alike(rows[-1][-1], para):
            rows[-1].append(para)
        else:
            rows.append([para])
    cells = [tuple(row[0].get("cell") or ()) for row in rows]
    for k, row in enumerate(rows):
        para, cell = row[0], cells[k]
        first = k == 0 or cells[k - 1] != cell
        last = k == len(rows) - 1 or cells[k + 1] != cell
        if cell and not plain:
            if first and not last:
                # the paragraphs of one cell of a table are listed under the name of the cell
                end = k
                while end + 1 < len(cells) and cells[end + 1] == cell:
                    end += 1
                out.append(f"- Таблица {cell[0]} файла, строка {cell[1]} — ¶{row[0]['id']}–¶{rows[end][-1]['id']}:")
        if para.get("style"):
            bits = [f"¶{para['id']} — «{para['style']}»"]
        elif plain or para.get("docx") is not None:
            bits = [f"¶{para['id']} (без стиля)"]
        else:
            bits = [f"¶{para['id']}"]
        bits += tags.get(para["id"], [])
        if len(row) > 1:
            bits[0] += f"–¶{row[-1]['id']}"
        if plain:
            if para.get("declared"):
                bits.append(para["declared"])
        elif para.get("rows"):
            bits.append("на листе: " + ", ".join(
                x for x in (para.get("laid"), f"шаг {num(para['pitch_pt'], 1)} пт" if para.get("pitch_pt") else None)
                if x))
            if para.get("declared"):
                bits.append("в файле: " + para["declared"])
        if para.get("direct"):
            bits.append("напрямую: " + ", ".join(para["direct"]))
        if cell and first and last and not plain:
            bits.append(f"таблица {cell[0]} файла, строка {cell[1]}")
        bits += para.get("notes") or []
        line = "; ".join(bits)
        if para.get("text"):
            line += f" — «{para['text']}»"
        out.append(("  - " if cell and not plain and not (first and last) else "- ") + line)
    return out
