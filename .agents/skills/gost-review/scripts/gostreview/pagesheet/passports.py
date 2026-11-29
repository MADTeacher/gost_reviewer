"""The passport of a page: what stands on it and where — read off the layout of the PDF
and, when the work is a DOCX, agreed with the file (``Passports``). ``from_docx`` builds
passports of a file that was never rendered.
"""
from __future__ import annotations

import unicodedata
from collections import Counter, defaultdict
from statistics import median

from .couple import couple
from .lines import (
        CELL, DIRECT, MARK, _flags, _share, declared, laid, line_height, lying, monospaced, num, para_notes, shown, tighten)
from ..model import Block, Document, IMG
from ..pdf_model import CM, PdfReader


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
        pairs = couple(self, page, owner, made) if self.doc is not None else self._plain(page, owner, made)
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
