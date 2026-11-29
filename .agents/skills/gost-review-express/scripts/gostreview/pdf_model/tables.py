"""The pictures and the tables the layout shows: a cluster of filled shapes is a drawing
(``_vector_pictures``, ``_merge``), a table is what stands between ruled lines or a run
of rows that keep their columns (``_table_lines``, ``_layout_table``, ``_take_table``…).
A mixin of ``PdfReader``.
"""
from __future__ import annotations

from collections import defaultdict

from .lines import CM, ITEM_NUMBER, LIST_START, _Line, _by_columns, _overlap
from ..model import Image
from ..textutil import squash


class Tables:


    def _vector_pictures(self, page, number: int, raw: list[_Line], placed: list[tuple]) -> None:
        """A cluster of filled shapes is a drawing (a chart, a diagram), not text."""
        try:
            drawings = page.get_drawings()
        except Exception:
            return
        boxes = []
        for drawing in drawings:
            rect = drawing["rect"]
            wide, high = rect.width, rect.height
            if wide < 1.5 * CM or high < 1.5 * CM:
                continue                        # rules, underlines, highlights, bullets
            if not drawing.get("fill") and rect.get_area() / (wide ** 2 + high ** 2) ** 0.5 < 3:
                continue                        # a thin stroke: a frame or a line
            if wide >= page.rect.width - 4 and high >= page.rect.height - 4:
                continue                        # a border around the whole page
            boxes.append([rect.x0, rect.y0, rect.x1, rect.y1])
        for box in self._merge(boxes):
            if any(_overlap(box, other) >= 0.5 for other in placed):
                continue                        # a frame or an overlay of a picture: the same figure
            inside = [line for line in raw if box[1] <= (line.y0 + line.y1) / 2 <= box[3]]
            covered = sum(line.y1 - line.y0 for line in inside)
            if len(inside) >= 8 or covered > 0.6 * (box[3] - box[1]):
                continue                        # a background behind text, not a picture
            self.pictures.append((number, box[1], Image(
                "vector", width_cm=round((box[2] - box[0]) / CM, 2), height_cm=round((box[3] - box[1]) / CM, 2),
                x0=round(box[0] / CM, 2), x1=round(box[2] / CM, 2),
                y0=round(box[1] / CM, 2), y1=round(box[3] / CM, 2))))

    @staticmethod
    def _merge(boxes: list, gap: float = 0.4 * CM) -> list:
        out = [list(box) for box in boxes]
        again = True
        while again:
            again, kept = False, []
            while out:
                one = out.pop()
                for other in kept:
                    if one[0] - gap <= other[2] and other[0] - gap <= one[2] \
                            and one[1] - gap <= other[3] and other[1] - gap <= one[3]:
                        other[0], other[1] = min(one[0], other[0]), min(one[1], other[1])
                        other[2], other[3] = max(one[2], other[2]), max(one[3], other[3])
                        again = True
                        break
                else:
                    kept.append(one)
            out = kept
        return out

    def _table_lines(self, page, number: int, raw: list[_Line]) -> None:
        """Lines between ruled lines become cells of a table."""
        try:
            found = page.find_tables()
        except Exception:
            return
        page_tables = []
        try:
            words = page.get_text("words") if found.tables else []
        except Exception:
            words = []
        for table in found.tables:
            x0, y0, x1, y1 = table.bbox
            cells = [tuple(c) for c in table.cells if c]
            inside = [line for line in raw
                      if x0 - 2 <= (line.x0 + line.x1) / 2 <= x1 + 2 and y0 - 2 <= line.base <= y1 + 2]
            if not inside or not cells or not table.row_count:
                continue
            index = len(self.tables)
            bands = sorted({(round(c[1], 1), round(c[3], 1)) for c in cells})
            columns = sorted({(round(c[0], 1), round(c[2], 1)) for c in cells})
            # a line read across two columns of the table is cut at the boundary
            split = [(line, _by_columns(line, columns, words)) for line in inside]
            for line, pieces in reversed(split):
                if len(pieces) > 1:
                    at = next(i for i, other in enumerate(raw) if other is line)
                    raw[at:at + 1] = pieces
            inside = [piece for _line, pieces in split for piece in pieces]
            groups: dict[tuple, list[_Line]] = defaultdict(list)
            for line in inside:
                line.used = True
                row = next((r for r, (top, bottom) in enumerate(bands)
                            if top - 2 <= line.base <= bottom + 2), None)
                if row is None:
                    row = min(range(len(bands)), key=lambda r: abs((bands[r][0] + bands[r][1]) / 2 - line.base))
                col = next((c for c, (left, right) in enumerate(columns)
                            if left - 2 <= line.x0 <= right + 2), None)
                if col is None:
                    col = min(range(len(columns)), key=lambda c: abs(columns[c][0] - line.x0))
                line.cell = (index, row, col)
                groups[(row, col)].append(line)
            first = []
            try:
                first = [squash(t) for t in (table.extract() or [[]])[0] if t and t.strip()]
            except Exception:
                pass
            page_tables.append({"page": number, "x0": x0, "y0": y0, "x1": x1, "y1": y1,
                                "rows": len(bands), "cols": len(columns), "first_row": first,
                                "borders": "lines", "cells": groups,
                                "starts": sorted({left for left, _right in columns}), "record": None})
        page_tables.sort(key=lambda t: (t["y0"], t["x0"]))
        self.tables.extend(page_tables)


    def _layout_table(self, rows: list[_Line]) -> None:
        """Rows of two or more pieces that keep their columns are a table without borders."""
        group: list[_Line] = []
        for row in list(rows) + [None]:
            fits = row is not None and (not group or (
                len(row.pieces) == len(group[-1].pieces)
                and all(abs(a.x0 - b.x0) <= 0.35 * CM for a, b in zip(row.pieces, group[-1].pieces))
                and 0 < row.base - group[-1].base <= self.pitch * 2.2))
            if fits:
                group.append(row)
            else:
                if len(group) >= 3:
                    self._take_table(group)
                group = [row] if row is not None else []

    def _take_table(self, group: list[_Line]) -> None:
        first = group[0].pieces
        items = sum(1 for row in group if LIST_START.match(row.text) or ITEM_NUMBER.fullmatch(row.text))
        if items * 2 >= len(group) or first[-1].x1 - first[0].x0 < 0.35 * (self.right - self.left):
            return                                   # a numbered list, or a line too narrow to be a table
        index = len(self.tables)
        cells: dict[tuple, list[_Line]] = {}
        for r, row in enumerate(group):
            for c, piece in enumerate(row.pieces):
                piece.used, piece.cell = True, (index, r, c)
                cells[(r, c)] = [piece]
        tops = [p.y0 for row in group for p in row.pieces]
        bottoms = [p.y1 for row in group for p in row.pieces]
        self.tables.append({"page": group[0].page, "x0": first[0].x0, "y0": min(tops), "x1": first[-1].x1,
                            "y1": max(bottoms), "rows": len(group), "cols": len(first),
                            "first_row": [p.text.strip() for p in first], "borders": "none", "cells": cells,
                            "starts": sorted({round(p.x0) for p in group[len(group) // 2].pieces}),
                            "record": None})

    def _continue_tables(self) -> None:
        """A table that runs over the page break is one table in two parts."""
        order: dict[int, list[int]] = defaultdict(list)
        for index, table in enumerate(self.tables):
            table["record"] = index
            order[table["page"]].append(index)
        for page in sorted(order):
            following = order.get(page + 1)
            if not following:
                continue
            last = max(order[page], key=lambda i: self.tables[i]["y0"])
            first = min(following, key=lambda i: self.tables[i]["y0"])
            before, after = self.tables[last], self.tables[first]
            above = [row for row in self.rows if row.page == page + 1 and not row.cell
                     and row.y0 < after["y0"]]
            same = sum(1 for x in after["starts"] if any(abs(x - y) <= 8 for y in before["starts"]))
            # a table re-made on the next page may keep only one column boundary and its width
            alike = same >= 2 or (same >= 1 and before["cols"] == after["cols"]
                                  and before["rows"] >= 3 and after["rows"] >= 3)
            if before["borders"] == after["borders"] == "lines" and alike \
                    and before["y1"] >= self.height[page] - 4.5 * CM \
                    and (not above or len(above) == 1 and after["y0"] - above[0].y1 <= 0.8 * CM) \
                    and not any(p == page + 1 and top < after["y0"] for p, top, _pic in self.pictures):
                after["record"] = before["record"]
                self.parts.append({"page": page + 1, "record": before["record"]})

    # ---- blocks ------------------------------------------------------------------------------
    def _cell_groups(self, lines: list[_Line]) -> list[list[_Line]]:
        groups: list[list[_Line]] = []
        for line in sorted(lines, key=lambda l: l.base):
            prev = groups[-1][-1] if groups else None
            split = prev is None or (
                line.base - prev.base > max(self.pitch * 1.6, 2.2 * max(prev.size, line.size))
                or (prev.bold >= 0.5) != (line.bold >= 0.5) or abs(prev.size - line.size) >= 1)
            if split:
                groups.append([line])
            else:
                groups[-1].append(line)
        return groups
