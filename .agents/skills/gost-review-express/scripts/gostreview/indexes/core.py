"""The ``Index``: the passports of all the pages read together and joined. What looks like a
heading, a caption, an appendix or a source is collected — and only collected; the entries
of the contents are compared with the pages; the references in the text are joined with
what they name. Nothing is called a fault: the agent gets the places and decides. Every
page gets its due back (``for_page``).
"""
from __future__ import annotations

import re
from collections import Counter, defaultdict

from .document_md import Markdown
from ..model import IMG
from ..pagesheet import num, shown
from ..spec import load
from ..textutil import (CAPTION_HEAD, CAPTION_SEPS, CITE, LIST_MARKER, NOTE, NOT_IN_TOC,
                        SOURCE_NUMBER, STRUCT_TITLES, TABLE_CONT, TOC_ENTRY, TOC_LEADER, flat,
                        numbers_in, pages_word, plural, split_number, squash)
from ..traces import across, describe, found
from .unit import (AFTER_NUMBER, AUTO_NUMBER, CAPS, FORMULA_NUMBER, FORM_HEAD, GROUPED, HEAD,
                   LEADER_DOTS, NAMED, OBJECT_WORD, REFERENCES, SHORT_WORD, TERMS, Unit, _led,
                   appendix, key, kinds, number_in, numbers_after, struct_name)


class Index(Markdown):
    """Everything the whole work says about its parts, gathered from the passports of its pages."""

    def __init__(self, sheets: dict[int, dict], doc: Document | None):
        self.sheets, self.doc = sheets, doc
        self.pages = sorted(sheets)
        self.units: list[Unit] = []
        self.by_page: dict[int, list[Unit]] = defaultdict(list)
        self.reading: dict[int, list[Unit]] = defaultdict(list)      # by their place on the page
        self.entries: list[Unit] = []
        self.headings: list[Unit] = []
        self.figures: list[Unit] = []
        self.tables_named: list[Unit] = []
        self.continuations: list[Unit] = []
        self.formulas: list[Unit] = []
        self.appendices: list[Unit] = []
        self.sources: list[Unit] = []
        self.listings: list[list[Unit]] = []
        self.refs: list[dict] = []
        self.objects: dict[tuple[str, str], list[Unit]] = defaultdict(list)
        self.cited: dict[tuple[str, str], list[dict]] = defaultdict(list)
        self.pictures: list[dict] = []
        self.page_tables: list[dict] = []
        self.file_tables: dict[int, dict] = {}
        self.overview: dict = {}
        self.where: dict[int, str] = {}
        self.start: dict = {}
        self.found: dict[str, dict] = {}
        self.numbers: dict = {}
        self.in_contents: set[int] = set()
        self.first_said: dict[str, int] = {}
        self.body_from = 1

    def build(self) -> Index:
        self._collect()
        self._mark()
        self._path()
        self._contents()
        self._pictures()
        self._tables()
        self._references()
        self._numbers()
        self._overview()
        self._traces()
        self._beginning()
        self._words()
        return self

    # ---- collecting --------------------------------------------------------------------------
    def _collect(self) -> None:
        for page in self.pages:
            sheet = self.sheets[page]
            items = {info["n"]: info for info in sheet.get("items", [])}
            text_rows = [i for i in items.values() if i["kind"] == "row" and i.get("tag") is None
                         and i["text"].strip()]
            first = min((i["n"] for i in text_rows), default=None)
            for para in sheet.get("paras") or []:
                rows = [n for n in para.get("rows", []) if n in items]
                if rows and all(items[n].get("tag") for n in rows):
                    continue        # the number of the page, a running head: not a paragraph of the text
                block = None
                if self.doc is not None and para.get("docx") is not None:
                    block = self.doc.blocks[para["docx"]]
                known = block is not None and self.doc is not None
                lines = [(items[n].get("full") or items[n]["text"]) for n in rows if items[n]["kind"] == "row"]
                text = " ".join(block.rtext.replace(IMG, "").split()) if known else " ".join(" ".join(lines).split())
                u = Unit(page, para["id"], rows, lines, {n: items[n] for n in rows}, text,
                         block.text if known else "", block, para.get("docx"), bool(para.get("empty")),
                         para.get("cell"), first is not None and first in rows, para, known)
                self.units.append(u)
                self.by_page[page].append(u)
                if rows:
                    self.reading[page].append(u)
            self.reading[page].sort(key=lambda unit: unit.top)
        if self.doc is not None and self.doc.docx is not None:
            self.file_tables = {table["id"]: table for table in self.doc.docx.tables}

    # ---- what a paragraph looks like --------------------------------------------------------
    def _styled(self, block: Block | None) -> int | None:
        """The level the file gives a paragraph through its style, when it is a heading style."""
        info = self.doc.docx if self.doc is not None else None
        if block is None or info is None:
            return None
        if block.style in info.heading_styles:
            return info.heading_styles[block.style]
        if block.outline is not None and block.outline <= 8:
            return block.outline + 1
        return None

    def _mark(self) -> None:
        """What every paragraph looks like. The first thing that takes a paragraph whole (a part
        of the work, an entry of the contents, a caption, a formula, a source) ends the search."""
        contents = False            # the lines being walked belong to the table of contents
        sources = False             # … to the list of sources
        run: list[Unit] = []        # the lines of a listing being met
        for u in self.units:
            if u.empty or not u.text.strip():
                run = []
                continue
            block, m, text = u.block, u.marks, squash(u.text)
            known = u.doc_is_file
            info = self.doc.docx if self.doc is not None else None
            if known and info is not None and block.style in (info.role_styles or {}):
                m["role"] = info.role_styles[block.style]             # a style of the template
            mono = u.listing()
            run = run if mono and not u.in_table else []
            in_toc = known and block.in_toc
            if in_toc or contents:
                # an entry of the contents ends with its page number, after a tabulation, a line
                # of dots or wide spaces — the file keeps the tabulation the page hides
                whole = self._one_entry(u.typed if known else u.text)
                if in_toc and not whole:
                    m["toc"] = {"text": u.text, "page": None, "leader": ""}       # the field wrote something odd
                    continue
                parts = []
                if len(u.lines) > 1 and (whole is None or _led(whole["text"])):
                    # a contents typed by hand, its lines not ending at one edge: the page layer
                    # glued them into one paragraph — every line is an entry of its own
                    parts = self._split_toc(u)
                if whole is not None and len(parts) < 2:
                    m["toc"] = whole
                    continue
                if parts:
                    m["toc"], m["toc_rest"] = parts[0], parts[1:]
                    continue
                contents = False                  # the contents ended
            got = None if u.in_table else struct_name(text)
            if got:
                m["struct"], m["struct_alias"], m["number"] = got
                contents = got[0] == "СОДЕРЖАНИЕ"
                sources = got[0] == "СПИСОК ИСПОЛЬЗОВАННЫХ ИСТОЧНИКОВ"
                continue
            app = None if u.in_table else appendix(text)
            if app:
                m["appendix"] = app
                contents = sources = False
                continue
            cont = TABLE_CONT.match(flat(text)) if not u.in_table and len(text) <= 80 else None
            if cont:
                m["cont"] = cont.group(3).upper()
                continue
            head = CAPTION_HEAD.match(text) if not u.in_table and len(text) <= 250 else None
            if head:
                rest = head["rest"].strip()
                sep = rest[0] if rest[:1] in CAPTION_SEPS else None
                name = rest[1:].strip() if sep else rest
                if sep is not None or (name and not name[:1].islower() and len(name) <= 80):
                    m["caption"] = "fig" if head["word"].upper().startswith("РИС") else "tab"
                    m["number"], m["word"], m["sep"], m["name"] = head["num"].upper(), head["word"], sep, name
                    m["dot"] = name.rstrip(" )").endswith(".")
                    continue
            formula = (known and (block.formulas or any(im.kind in ("ole", "formula") for im in block.images))) \
                or (block is not None and not known and block.formulas)
            if formula and not u.in_table and len(u.text) <= 60:
                got_number = FORMULA_NUMBER.match(u.text)
                m["formula"] = {"number": got_number["num"] if got_number else None,
                                "text": None if got_number else (u.text.strip() or None)}
                continue
            if sources and not u.in_table:
                number = SOURCE_NUMBER.match(text)
                m["source"] = int(number.group(1)) if number and int(number.group(1)) <= 999 else None
                continue
            level = self._styled(block)
            numbered = number_in(text)
            auto = known and block.marker and block.marker_kind != "bullet" and AUTO_NUMBER.fullmatch(block.marker)
            bold, caps = u.bold(), bool(CAPS.match(text))
            centred = "по центру" in (u.sheet.get("laid") or "")
            before = known and (block.page_break_before or block.keep_next)
            length = len(numbered[1]) if numbered else len(text)
            heading = not u.in_table and (
                level is not None
                or (numbered and numbered[1] and length <= 120
                    and (bold >= 0.5 or caps or centred or u.opens or before))
                or (not numbered and bold >= 0.6 and caps and len(text) <= 80))
            if heading:
                m["heading"] = (level if level is not None else
                                len(split_number(numbered[0])[1]) if numbered else 1)
                m["styled"] = level is not None
                if numbered:
                    m["number"], m["dotted"] = numbered[0], numbered[2]
                m["signals"] = [word for word, on in (
                    ("полужирный", bold >= 0.5), ("прописные", caps), ("по центру", centred),
                    ("первая строка листа", u.opens), ("с новой страницы", known and block.page_break_before),
                    ("номер набран списком", bool(auto))) if on]
                if known and numbered and not auto:
                    after = AFTER_NUMBER.match(block.text)
                    m["after"] = ("неразрывный пробел" if "\u00a0" in after["gap"] else
                                  "табуляция" if "\t" in after["gap"] else "пробел") if after else "ничего"
            elif (known and block.marker) or LIST_MARKER.match(text):
                marker = block.marker if known and block.marker else LIST_MARKER.match(text).group().strip()
                m["list"] = {"auto": bool(known and block.marker), "marker": marker,
                             "bullet": bool(known and block.marker_kind == "bullet")}
            elif NOTE.match(text) and (len(text) < 400 or CAPS.match(text)):
                m["note"] = True
            elif mono and not u.in_table:
                if not run:
                    self.listings.append(run)
                run.append(u)
                m["listing"] = run
                continue
        for run in self.listings:
            for u in run:
                u.marks["listing_lines"] = sum(len(x.rows) for x in run)
        self.entries = [u for u in self.units if "toc" in u.marks]
        self.headings = [u for u in self.units if any(name in u.marks for name in HEAD)]
        self.figures = [u for u in self.units if u.marks.get("caption") == "fig"]
        self.tables_named = [u for u in self.units if u.marks.get("caption") == "tab"]
        self.continuations = [u for u in self.units if "cont" in u.marks]
        self.formulas = [u for u in self.units if "formula" in u.marks]
        self.appendices = [u for u in self.units if "appendix" in u.marks]
        self.sources = [u for u in self.units if "source" in u.marks]

    @staticmethod
    def _one_entry(text: str) -> dict | None:
        """One entry of the contents in ``text`` — «Введение……5», «1.2 Название<TAB>12»; a line
        of the contents whose page number is not read («……» and nothing after); else None."""
        entry = TOC_ENTRY.match(text)
        if entry and 2 <= len(entry["text"].strip()) <= 150:
            return {"text": " ".join(entry["text"].split()), "page": int(entry["page"]),
                    "leader": entry["leader"] or ""}
        loose = TOC_LEADER.match(text)
        if loose and len(loose["text"].strip()) >= 2:
            return {"text": " ".join(loose["text"].split()), "page": None, "leader": loose["leader"] or ""}
        return None

    def _split_toc(self, u: Unit) -> list[dict]:
        """The entries of the contents in the lines of one paragraph of the page layer. The lines
        are taken one by one, a line that is no entry waits for the next — an entry whose title
        runs over two lines is gathered back. ``rows`` of an entry: the lines it lies on."""
        out: list[dict] = []
        rows: list[int] = []
        lines: list[str] = []
        for n, line in zip(u.rows, u.lines):
            rows.append(n)
            lines.append(line.strip())
            one = self._one_entry(" ".join(lines))
            if one is not None:
                out.append(one | {"rows": rows})
                rows, lines = [], []
        return out

    # ---- the part of the work every paragraph belongs to -----------------------------------
    def _path(self) -> None:
        part, heading, label = "начало работы", None, "начало работы"
        for u in self.units:
            m = u.marks
            if part != "начало работы" and u.opens and FORM_HEAD.match(squash(u.text)):
                # the head of the blank where no part of the work stands: a review, a receipt —
                # a sheet of its own that no heading names
                m["form"] = True
                part, heading = "лист с шапкой бланка", None
            elif "struct" in m:
                part, heading = STRUCT_TITLES.get(m["struct"], m["struct"].lower()), None
            elif "appendix" in m:
                part, heading = f"приложение {m['appendix']['letter']}", None
            elif m.get("heading") is not None and "toc" not in m:
                if m["heading"] <= 2:
                    heading = u
                # a heading numbered «1», «2»… opens the main part — unless it is «А.1» inside an appendix
                if m["heading"] == 1 and m.get("number") and m["number"][0].isdigit():
                    part = "основная часть"
            if "toc" in m:
                u.path = "содержание"
            elif heading is not None and heading is not u and heading.marks.get("number") is not None:
                u.path = f"{part}, раздел {heading.marks['number']} «{shown(heading.text, 40)}»"
            else:
                u.path = part
            if heading is not None and heading.marks.get("number") is not None:
                label = f"{part}, раздел {heading.marks['number']} «{shown(heading.text, 40)}»"
            elif part != "начало работы":
                label = part
            if u.page not in self.where and (u.text.strip() or u.empty):
                self.where[u.page] = label

    # ---- the contents against the pages -----------------------------------------------------
    def _contents(self) -> None:
        wanted: dict[str, list[Unit]] = defaultdict(list)
        for u in self.headings:
            if "toc" not in u.marks:
                wanted[key(u.text)].append(u)
        for entry, toc in self.toc_entries():
            k = key(toc["text"])
            hits = list(wanted.get(k, []))
            if not hits and len(k) >= 4:
                for other, units in wanted.items():
                    if len(other) >= 4 and (other.startswith(k) or k.startswith(other)):
                        hits += units
            toc["where"] = sorted({u.page for u in hits})
            leader = toc["leader"] or entry.typed            # the file keeps the tabulation the page hides
            toc["leader_kind"] = ("отточие" if LEADER_DOTS.search(leader) else
                                  "табуляция" if "\t" in leader else
                                  "пробелы" if leader.strip() == "" else "ничего")
            rows = toc.get("rows") or entry.rows
            if rows:
                toc["indent"] = entry.info[min(rows)]["left"]
                toc["number_edge"] = entry.info[max(rows)]["right"]
            for u in hits:
                u.marks.setdefault("in_contents", []).append(toc["page"])
                self.in_contents.add(id(u))

    def toc_entries(self) -> list[tuple[Unit, dict]]:
        """Every entry of the contents: its unit and what was read of it (a paragraph of the page
        layer may hold several)."""
        return [(u, toc) for u in self.entries
                for toc in [u.marks["toc"]] + u.marks.get("toc_rest", [])]

    # ---- pictures and the captions under them ------------------------------------------------
    def _pictures(self) -> None:
        for page in self.pages:
            for info in self.sheets[page].get("items", []):
                if info["kind"] != "picture":
                    continue
                caption = self._caption_after(page, info["n"])
                self.pictures.append({
                    "page": page, "n": info["n"], "type": info.get("type"), "cm": info.get("cm"),
                    "dpi": info.get("dpi"), "top": info.get("top"), "bottom": info.get("bottom"),
                    "left": info.get("left"), "right": info.get("right"),
                    "caption": (caption.page, caption.top, caption.text) if caption else None})
                if caption is not None:
                    caption.marks.setdefault("picture", []).append((page, info["n"]))

    def _caption_after(self, page: int, row: int) -> Unit | None:
        """The first caption of a figure after the picture: on this page, or among the first
        lines of the next one. Several pictures may share one caption, so a picture in between
        is no obstacle."""
        for u in self.reading.get(page, ()):
            if u.top is not None and u.top > row and u.marks.get("caption") == "fig":
                return u
        for u in self.reading.get(page + 1, ())[:2]:
            if u.marks.get("caption") == "fig":
                return u
        return None

    # ---- tables: what the pages show and what stands above them -----------------------------
    def _tables(self) -> None:
        """The tables of the body of the work, one entry for a table whole: its parts lie on one
        page or run over to the next ones (the page shows where a table goes on)."""
        self.body_from = min((u.page for u in self.headings
                              if "struct" in u.marks or "appendix" in u.marks
                              or u.marks.get("styled") or u.marks.get("number")), default=1)
        groups: list[dict] = []
        for page in self.pages:
            for table in self.sheets[page].get("tables") or []:
                if page < self.body_from:
                    continue
                part = self._table(page, table)
                # a table that goes on from the page before — the file says so, or the pages do
                if part.pop("inferred") or table.get("continues") and groups:
                    groups[-1]["parts"].append(part)
                else:
                    groups.append({"id": table.get("id"), "number": None, "parts": [part],
                                   "name": part.pop("name"), "name_unit": part.pop("name_unit")})
        for group in groups:
            unit = group["name_unit"]
            group["number"] = unit.marks.get("number") if unit is not None else None
        self.page_tables = groups

    def _table(self, page: int, table: dict) -> dict:
        """A table as the page shows it, with what stands above it: its name («Таблица N — …»),
        the words that it goes on («Продолжение таблицы N»), or the line that stands there instead."""
        out = {k: v for k, v in table.items() if k != "first_row"}
        out["page"] = page
        top = table["box"][1]
        above = [u for u in self.reading.get(page, ())
                 if not u.in_table and u.bottom <= top + 0.25 and "listing" not in u.marks]
        last = max(above, key=lambda unit: unit.bottom) if above else None
        out.update(name=None, name_unit=None, name_other_page=False, cont=None, above=None,
                   continues=bool(table.get("continues")), inferred=False)
        if table.get("continues"):
            if last is not None:
                out["cont" if "cont" in last.marks else "above"] = (page, last.top, last.text)
            return out
        if last is None and self._runs_on(page, table):
            # the table opens the page right after a page that a table of the same columns closes:
            # without the file nothing else can say it — the columns meeting does
            out["continues"] = out["inferred"] = True
            return out
        if last is not None and last.marks.get("caption") == "tab":
            out["name"], out["name_unit"] = (page, last.top, last.text), last
        elif last is None:
            # the table opens the page: its name may have stayed on the page before
            before = [u for u in self.reading.get(page - 1, ()) if not u.in_table]
            tail = max(before, key=lambda unit: unit.bottom, default=None)
            if tail is not None and tail.marks.get("caption") == "tab" and not self._named_here(tail):
                out["name"], out["name_unit"] = (page - 1, tail.top, tail.text), tail
                out["name_other_page"] = True
            else:
                out["above"] = (page - 1, tail.top, tail.text) if tail is not None else None
        else:
            out["above"] = (page, last.top, last.text)
        return out

    def _named_here(self, caption: Unit) -> bool:
        """Whether a caption of a table has its table under it on its own page: then it does
        not name a table that opens the next one."""
        return any(table["box"][1] >= caption.bottom - 0.25
                   for table in self.sheets[caption.page].get("tables") or [])

    def _runs_on(self, page: int, table: dict) -> bool:
        """Whether the table that closes the page before goes on in ``table``, which opens this
        one: nothing stands below that table, and the columns of the two meet."""
        before = self.sheets.get(page - 1)
        if page - 1 < self.body_from or not before or not before.get("tables"):
            return False
        shut = before["tables"][-1]
        below = [i for i in before.get("items", []) if i["kind"] == "row" and i.get("tag") is None
                 and not i.get("table") and i["text"].strip() and i["top"] >= shut["box"][3]]
        return (not below
                and [round(x, 1) for x in shut["columns"]] == [round(x, 1) for x in table["columns"]])

    # ---- references in the text, joined with what they name ---------------------------------
    def _references(self) -> None:
        objects = self.objects
        for u in self.figures:
            objects["рисунок", u.marks["number"]].append(u)
        for u in self.tables_named:
            objects["таблица", u.marks["number"]].append(u)
        for u in self.appendices:
            objects["приложение", u.marks["appendix"]["letter"]].append(u)
        for u in self.formulas:
            if u.marks["formula"]["number"]:
                objects["формула", u.marks["formula"]["number"]].append(u)
        for u in self.sources:
            if u.marks["source"] is not None:
                objects["источник", str(u.marks["source"])].append(u)
        for u in self.units:
            if any(name in u.marks for name in ("toc", "source", "listing")):
                continue
            for kind, pattern in REFERENCES:
                for match in pattern.finditer(u.text):
                    if match.start() == 0 and any(name in u.marks for name in ("caption", "cont", "appendix")):
                        continue               # a caption, a continuation, an appendix names its own object
                    number = next((g for g in match.groups() if g), "")
                    self._reference(u, kind, number, match)
                    if kind in GROUPED:
                        # «на рисунках 10-13», «рис. 11, 12»: the one word names them all
                        tail = u.text[match.end():]
                        for more, taken in numbers_after(tail, number):
                            self._reference(u, kind, more, match, said=match.group(0) + tail[:taken])
            for match in CITE.finditer(u.text):
                for number in numbers_in(match.group(1)):
                    self._reference(u, "источник", str(number), match)
        for ref in self.refs:
            ref["where"] = sorted({o.page for o in objects.get((ref["kind"], ref["number"]), [])})
            self.cited[ref["kind"], ref["number"]].append(ref)
            if ref["kind"] == "приложение" and ref["where"]:
                self.first_said.setdefault(ref["number"], ref["page"])

    def _reference(self, u: Unit, kind: str, number: str, match, said: str | None = None) -> None:
        """One place in the text where an object is named: what was said, where it stands, whether
        the work has what was named. ``said`` — the words of a reference that names several."""
        said = said or match.group(0)
        word = re.match(r"\S+", said).group(0)
        self.refs.append({"kind": kind, "number": number.upper().rstrip("."), "page": u.page,
                          "row": self._row_of(u, match), "said": said,
                          "short": word.lower().rstrip(".") in SHORT_WORD or "." in word, "unit": u})

    @staticmethod
    def _row_of(u: Unit, match) -> int | None:
        """The row of the paragraph where ``match`` stands."""
        at = 0
        for n, line in zip(u.rows, u.lines):
            at += len(line) + 1
            if match.start() < at:
                return n
        return u.top

    # ---- the numbers of the pages -----------------------------------------------------------
    def _numbers(self) -> None:
        runs: list[dict] = []
        places: Counter = Counter()
        decorated: list[tuple[int, str]] = []
        for page in self.pages:
            number = self.sheets[page].get("number")
            state = (number["value"] - page, number["text"] != str(number["value"])) if number else (None, False)
            if runs and runs[-1]["state"] == state:
                runs[-1]["to"] = page
            else:
                runs.append({"state": state, "from": page, "to": page})
            if number:
                runs[-1].setdefault("first", number)
                runs[-1]["last"] = number
                places[(number["place"], number["align"])] += 1
                if state[1]:
                    decorated.append((page, number["text"]))
            else:
                places[("нет", "")] += 1
        self.numbers = {"runs": runs, "places": places, "decorated": decorated}

    # ---- the pages as a whole ---------------------------------------------------------------
    def _overview(self) -> None:
        sizes: dict[tuple, list[int]] = defaultdict(list)
        left: dict[float, list[int]] = defaultdict(list)
        top: dict[float, list[int]] = defaultdict(list)
        fonts: dict[str, list[int]] = defaultdict(list)
        steps: dict[str, list[int]] = defaultdict(list)
        chars, rows = Counter(), Counter()
        blank, extent = [], {}
        tops, bottoms = [], []
        running: Counter = Counter()
        for page in self.pages:
            sheet = self.sheets[page]
            if sheet.get("size"):
                sizes[tuple(sheet["size"])].append(page)
            edges = sheet.get("edges") or {}
            if edges.get("left") is not None:
                left[round(edges["left"] * 10) / 10].append(page)
            if edges.get("top") is not None:
                top[round(edges["top"] * 10) / 10].append(page)
            for name, n in (sheet.get("fonts") or {}).items():
                chars[name] += n
                fonts[name].append(page)
            for name, n in (sheet.get("steps") or {}).items():
                rows[name] += n
                steps[name].append(page)
            items = sheet.get("items") or []
            text = [i for i in items if i["kind"] == "row" and i.get("tag") is None and i["text"].strip()]
            pictures = [i for i in items if i["kind"] == "picture"]
            for i in items:
                if i.get("tag") == "running":
                    running[i["text"]] += 1
            if sheet.get("rendered") and not text and not pictures:
                blank.append(page)
            if text or pictures:
                extent[page] = (min(i["top"] for i in text + pictures),
                                max(i["bottom"] for i in text + pictures))
            if len(text) >= 5:
                tops.append(min(i["top"] for i in text))
                bottoms.append(max(i["bottom"] for i in text))
        ceiling = sorted(tops)[len(tops) // 4] if len(tops) >= 3 else None
        floor = sorted(bottoms)[-1 - len(bottoms) // 8] if len(bottoms) >= 3 else None
        shares = {page: round((low - ceiling) / (floor - ceiling), 2) for page, (_high, low) in extent.items()
                  if ceiling is not None and floor and low >= ceiling}
        # paragraphs of two lines and more outside the tables and the listings: how they are set
        indents: dict[float, list[int]] = defaultdict(list)      # the indent of the first line -> pages
        kinds: dict[str, list[int]] = defaultdict(list)          # how the paragraph lies -> pages
        for u in self.units:
            if u.sheet.get("indent") is None or u.in_table or "listing" in u.marks \
                    or any(name in u.marks for name in HEAD + NAMED + ("toc", "list", "note")):
                continue
            indents[round(u.sheet["indent"] * 20) / 20].append(u.page)
            kinds[u.sheet.get("kind") or "—"].append(u.page)
        empties: list[tuple[int, int, int, int]] = []
        run: list[Unit] = []
        for u in self.units + [None]:
            if u is not None and u.empty and (not run or run[-1].page == u.page):
                run.append(u)
                continue
            if len(run) >= 2:
                empties.append((run[0].page, run[0].para, run[-1].para, len(run)))
            run = [u] if u is not None and u.empty else []
        self.overview = {
            "sizes": sizes, "left": left, "top": top, "fonts": fonts, "chars": chars, "steps": steps,
            "rows": rows, "blank": blank, "shares": shares, "extent": extent, "ceiling": ceiling,
            "floor": floor, "indents": indents, "kinds": kinds, "empties": empties, "running": running}

    # ---- signs typed in the text ------------------------------------------------------------
    def _traces(self) -> None:
        """Signs typed in the text — not in the tables, the contents and the listings: there a
        tabulation and two spaces are how the thing is made."""
        for u in self.units:
            if u.in_table or any(name in u.marks for name in ("toc", "listing")):
                continue
            # the text of the file as typed; without a file (a PDF alone) — what the page shows
            text = u.typed.strip() or " ".join(u.lines).strip()
            if text:
                places = found(text)
                if "source" in u.marks:
                    # «Название : учебное пособие / И. И. Иванов. – Город : Издательство» — the areas
                    # of a bibliographic record are parted by « : », « / », « , » (ГОСТ 7.0.100)
                    places = [(name, quote) for name, quote in places if name != "пробел перед знаком"]
                if places:
                    u.marks["traces"] = places
                    for name, _quote in places:
                        entry = self.found.setdefault(name, {"count": 0, "pages": []})
                        entry["count"] += 1
                        entry["pages"].append(u.page)
            if len(u.lines) > 1 and "listing" not in u.marks:
                torn = across(u.lines)
                if torn:
                    u.marks["torn"] = torn

    # ---- what the first pages say of the work -----------------------------------------------
    def _beginning(self) -> None:
        """How the first pages call the work, and which lines of its title sheet are found."""
        book = kinds()
        hints: set[tuple[str, str, int, int]] = set()
        for page in self.pages[:4]:
            for u in self.by_page[page]:
                for n, line in zip(u.rows, u.lines):
                    whole = flat(line)
                    for kind, phrases, _label in book:
                        said = next((p for p in sorted(phrases, key=len, reverse=True) if p in whole), None)
                        if said:
                            hints.add((kind, said, page, n))
        front = self.pages[:max(0, min(self.first_part - 1, 4))]      # before the first part of the work
        sheets: dict[str, dict] = {}
        if front:
            text = " ".join(flat(line) for page in front for u in self.by_page[page] for line in u.lines)
            for kind, phrases, _label in book:
                if not any(phrase in text for phrase in phrases):
                    continue
                lines = load()["kinds"][kind].get("title", {}).get("lines", [])
                sheets[kind] = {"found": [one[0] for one in lines if any(alt in text for alt in one)],
                                "missing": [one[0] for one in lines if not any(alt in text for alt in one)]}
        self.start = {"hints": sorted(hints, key=lambda h: (h[2], h[3])), "front": front, "sheets": sheets}

    @property
    def first_part(self) -> int:
        """The page where the first named part of the work stands (the contents, the introduction…)."""
        return min((u.page for u in self.units if "struct" in u.marks or "appendix" in u.marks),
                   default=len(self.pages) + 1)

    # ---- what is said of every paragraph ----------------------------------------------------
    @staticmethod
    def _object_of(u: Unit) -> tuple[str, str] | None:
        """(what it is, its number) of a paragraph that is an object other text may refer to."""
        m = u.marks
        if m.get("caption"):
            return ("рисунок" if m["caption"] == "fig" else "таблица"), m["number"]
        if "appendix" in m:
            return "приложение", m["appendix"]["letter"]
        if m.get("formula", {}).get("number"):
            return "формула", m["formula"]["number"]
        if m.get("source") is not None:
            return "источник", str(m["source"])
        return None

    def _above(self, u: Unit) -> int:
        """How many lines of text stand on the page above the paragraph."""
        return sum(1 for i in self.sheets[u.page].get("items", [])
                   if i["kind"] == "row" and i.get("tag") is None and i["text"].strip() and i["n"] < (u.top or 0))

    def _words(self) -> None:
        from_me: dict[int, list[dict]] = defaultdict(list)
        for ref in self.refs:
            from_me[id(ref["unit"])].append(ref)
        twins: dict[str, set[int]] = defaultdict(set)
        for u in self.headings:
            if len(u.text) <= 80:
                twins[key(u.text)].add(u.page)
        for u in self.units:
            m, words = u.marks, u.words
            if "struct" in m:
                words.append(f"похоже на часть работы «{m['struct']}»"
                             + (f" — в работе набрано «{m['struct_alias']}»" if m.get("struct_alias") else "")
                             + (f"; у части стоит номер {m['number']}" if m.get("number") else ""))
            if m.get("role") in ("struct", "appendix") and m["role"] not in m:
                words.append("стиль абзаца в файле — "
                             + ("структурный элемент шаблона, но текст не распознан как часть работы"
                                if m["role"] == "struct" else
                                "заголовок приложения шаблона, но текст не распознан как «ПРИЛОЖЕНИЕ …»"))
            if m.get("form"):
                words.append("шапка бланка («МИНИСТЕРСТВО…») внутри работы — похоже на отзыв, "
                             "рецензию или иной лист бланка")
            if "appendix" in m:
                app = m["appendix"]
                words.append(f"похоже на заголовок приложения {app['letter']}"
                             + (f" ({app['status']})" if app["status"] else "")
                             + (f" «{shown(app['title'], 40)}»" if app["title"] else ""))
            if "toc" in m:
                rest = m.get("toc_rest") or []
                if rest:
                    words.append("строки содержания, набранные в одном абзаце: " + "; ".join(
                        f"стр. {(toc.get('rows') or [None])[0]} → с. {toc['page']}"
                        for toc in [m["toc"]] + rest))
                else:
                    toc = m["toc"]
                    words.append("строка содержания" + (f" → с. {toc['page']}" if toc["page"]
                                                        else " (номер страницы не читается)"))
            if "cont" in m:
                words.append(f"похоже на «Продолжение таблицы {m['cont']}»")
            if "caption" in m:
                words.append(f"похоже на подпись {'рисунка' if m['caption'] == 'fig' else 'таблицы'} {m['number']}")
            if "formula" in m:
                f = m["formula"]
                words.append("формула" + (f" с номером ({f['number']})" if f["number"] else
                                          " без номера" if not f["text"] else " с текстом рядом"))
            if "source" in m:
                words.append("похоже на источник" + (f" № {m['source']}" if m["source"] is not None
                                                     else " без номера"))
            if "heading" in m:
                words.append(("заголовок по стилю" if m.get("styled") else "похоже на заголовок")
                             + (f" (уровень {m['heading']})" if m["heading"] else "")
                             + (f": {m['number']}" if m.get("number") else "")
                             + (f" ({', '.join(m['signals'])})" if m.get("signals") else ""))
                if m.get("dotted"):
                    words.append("после номера точка")
                if m.get("after"):
                    words.append(f"после номера — {m['after']}")
                if not u.opens and u.top is not None:
                    words.append(f"не первая строка листа (строка {u.top}; выше ещё {self._above(u)})")
                others = sorted(twins.get(key(u.text), set()) - {u.page})
                if others:
                    words.append("такая же строка ещё на " + pages_word(others))
            if self.entries and any(name in m for name in HEAD) and "toc" not in m \
                    and m.get("struct") != "СОДЕРЖАНИЕ" and m.get("struct") not in NOT_IN_TOC:
                # the contents does not name itself — nor the sheets before the first part of the work
                said = m.get("in_contents")
                if said:
                    words.append("в содержании: " + ", ".join(f"с. {p}" if p else "без номера страницы" for p in said))
                elif id(u) not in self.in_contents:
                    words.append("в содержании не найдено")
            if "list" in m:
                one = m["list"]
                words.append("элемент списка: " + (
                    f"маркер «{one['marker']}» задан списком файла" if one["bullet"] else
                    f"номер «{one['marker']}» задан списком файла" if one["auto"] else
                    f"маркер «{one['marker']}» набран вручную"))
            if "note" in m:
                words.append("похоже на примечание")
            if "listing" in m:
                face = u.face() or "моноширинный шрифт"
                size = u.size()
                face += f" {num(size, 1)}" if size else ""
                if m["listing"][0] is u:
                    n = m["listing_lines"]
                    words.append(f"листинг ({n} {plural(n, 'строка', 'строки', 'строк')}, {face})")
                else:
                    n = len(u.rows)
                    words.append(f"продолжение листинга ({n} {plural(n, 'строка', 'строки', 'строк')}, {face})")
            mine = self._object_of(u)
            if mine is not None:
                kind, number = mine
                said = self.cited.get((kind, number), [])
                if said:
                    short = sorted({r["said"] for r in said if r["short"]})
                    words.append("упоминается в тексте: " + pages_word([r["page"] for r in said])
                                 + (f" (сокращённо: {', '.join(short)})" if short else ""))
                elif kind != "формула":
                    words.append("в тексте не упоминается")
                if kind == "приложение" and number in self.first_said:
                    words.append(f"впервые упоминается на с. {self.first_said[number]}")
                if m.get("caption") == "fig":
                    pictures = m.get("picture") or []
                    words.append("рисунок над подписью: " + ", ".join(f"стр. {n}" for _p, n in pictures)
                                 if pictures else "рисунка перед подписью не найдено")
            refs = from_me.get(id(u), [])
            if refs:
                words.append("ссылается: " + "; ".join(
                    f"{r['said']} → {pages_word(r['where'])}" if r["where"] else f"{r['said']} → в работе не найдено"
                    for r in refs))
            if m.get("traces"):
                words.append("поиск: " + describe(m["traces"]))
            if m.get("torn"):
                words.append("единица оторвана от числа: " + "; ".join(
                    f"стр. {u.rows[n]}–{u.rows[n + 1]} «{a} | {b}»" for n, a, b in m["torn"]))

    # ---- what the agent reads ---------------------------------------------------------------
    def for_page(self, page: int) -> dict:
        """The words about the paragraphs of the page and the lines about its place in the work
        (``pagesheet.markdown`` adds them to the passport of the page)."""
        tags = {u.para: list(u.words) for u in self.by_page.get(page, ()) if u.words}
        has = self.describe(self.profile(page))
        return {"tags": tags, "tail": self._tail(page), "has": has}

    def _first_text(self, page: int) -> str | None:
        rows = [i for i in self.sheets.get(page, {}).get("items", [])
                if i["kind"] == "row" and i.get("tag") is None and i["text"].strip()]
        return shown(rows[0]["text"], 60) if rows else None

    def _after(self, page: int) -> str:
        """What the next page begins with — for a page that ends early."""
        following = self._first_text(page + 1)
        return f"дальше строка «{following}»" if following else "дальше строки текста нет"

    def _hint(self, pages) -> str:
        """Where a thing is met: nothing when it is everywhere, « (кроме с. 3, 5)» when almost
        everywhere, « (с. 12–14)» when on few pages."""
        mine, whole = set(pages), set(self.pages)
        if not mine or mine >= whole:
            return ""
        if len(mine) >= len(whole) * 0.6:
            return f" (кроме {pages_word(whole - mine)})"
        return f" ({pages_word(mine)})" if len(mine) <= 16 else f" (на {len(mine)} листах)"

    def _short_name(self, u: Unit) -> str:
        m = u.marks
        if "struct" in m:
            return f"часть работы «{m['struct']}»"
        if "appendix" in m:
            return f"приложение {m['appendix']['letter']}"
        if "heading" in m:
            return (f"заголовок {m.get('number') or ''}".strip() + f" «{shown(u.text, 40)}»")
        if m.get("caption"):
            return f"подпись {'рисунка' if m['caption'] == 'fig' else 'таблицы'} {m['number']}"
        if "cont" in m:
            return f"продолжение таблицы {m['cont']}"
        return ""

    def _tail(self, page: int) -> list[str]:
        sheet = self.sheets[page]
        out = [f"Часть работы: {self.where.get(page, 'начало работы')}."]
        items = sheet.get("items") or []
        text = [i for i in items if i["kind"] == "row" and i.get("tag") is None and i["text"].strip()]
        pictures = [i for i in items if i["kind"] == "picture"]
        if page in self.overview["blank"]:
            out.append("На листе нет ни текста, ни рисунка" + (" — только номер." if sheet.get("number") else "."))
        share = self.overview["shares"].get(page)
        if share is not None and share < 0.5:
            out.append(f"Текст кончается на {num(self.overview['extent'][page][1], 1)} см от верха листа — "
                       f"заполнено около {round(share * 100)} % обычного места текста; {self._after(page)}.")
        last = max((u for u in self.reading.get(page, ()) if not u.in_table), key=lambda unit: unit.top,
                   default=None)
        if last is not None and any(name in last.marks for name in HEAD):
            out.append(f"Последняя строка листа — {self._short_name(last)} «{shown(last.text, 60)}»; "
                       f"{self._after(page)}.")
        for pic in (p for p in self.pictures if p["page"] == page):
            if pic["caption"] is None:
                out.append(f"Рисунок (стр. {pic['n']}): подписи после него не найдено.")
            elif pic["caption"][0] != page:
                out.append(f"Рисунок (стр. {pic['n']}): ближайшая подпись после него — на другом листе "
                           f"(с. {pic['caption'][0]}, стр. {pic['caption'][1]}).")
        for group in self.page_tables:
            here = [p for p in group["parts"] if p["page"] == page]
            if not here:
                continue
            if any(p["page"] == page + 1 for p in group["parts"]):
                out.append(f"Таблица «{group['number']}» переходит на следующий лист (с. {page + 1}).")
            for part in here:
                if not part.get("continues"):
                    continue
                said = (f"над ней — «{shown(part['cont'][2], 40)}» (стр. {part['cont'][1]})"
                        if part.get("cont") else "строки «Продолжение таблицы …» над ней не найдено")
                out.append(f"Таблица на листе — продолжение таблицы «{group['number']}» "
                           f"с предыдущего листа; {said}.")
        incoming = []
        for u in self.by_page[page]:
            mine = self._object_of(u)
            if mine is None:
                continue
            pages = {r["page"] for r in self.cited.get(mine, []) if r["page"] != page}
            if pages:
                incoming.append(f"на {OBJECT_WORD[mine[0]]} {mine[1]} — {pages_word(pages)}")
        if incoming:
            out.append("Из других мест работы есть ссылки: " + "; ".join(incoming))
        return out

    def outline(self) -> list[dict]:
        """One line of facts for every page of the work."""
        out = []
        for page in self.pages:
            sheet = self.sheets[page]
            items = sheet.get("items") or []
            text = [i for i in items if i["kind"] == "row" and i.get("tag") is None and i["text"].strip()]
            marks = [u for u in self.reading.get(page, ())
                     if any(name in u.marks for name in HEAD + ("caption", "cont"))]
            out.append({
                "page": page, "number": sheet.get("number"), "label": self.where.get(page, ""),
                "begins": (text[0]["n"], text[0]["text"]) if text else None,
                "ends": (text[-1]["n"], text[-1]["text"]) if text else None,
                "marks": [(u.top, self._short_name(u)) for u in marks],
                "pictures": [i["n"] for i in items if i["kind"] == "picture"],
                "tables": len(sheet.get("tables") or []),
                "fill": self.overview["shares"].get(page),
                "blank": page in self.overview["blank"]})
        return out

    def profile(self, page: int) -> dict:
        """What the page has. It tells which rules are looked at on it (``journal``) — and the one
        who checks, where to begin."""
        sheet = self.sheets[page]
        items = sheet.get("items") or []
        units = self.by_page.get(page, ())
        rows = [i for i in items if i["kind"] == "row" and i.get("tag") not in ("number", "running")
                and i["text"].strip()]
        listed = {n for u in units if "listing" in u.marks for n in u.rows}
        cells = {i["n"] for i in rows if i.get("table")}
        body = [i for i in rows if i["n"] not in listed and i["n"] not in cells]
        if not items:                                   # the file alone: its paragraphs are all there is
            body = [u for u in units if u.text.strip() and not u.in_table and "listing" not in u.marks]
        heads = [u for u in units if any(name in u.marks for name in HEAD)]
        cell_units = [u for u in units if u.in_table]
        traces: Counter = Counter(name for u in units for name, _quote in u.marks.get("traces") or ())
        torn = sum(len(u.marks["torn"]) for u in units if u.marks.get("torn"))
        if torn:
            traces["единица оторвана от числа"] += torn
        structs = [[u.marks["struct"], u.top] for u in heads if "struct" in u.marks]
        appendices = [[u.marks["appendix"]["letter"], u.top] for u in heads if "appendix" in u.marks]
        numbered = [[u.marks.get("number"), u.marks["heading"], u.top] for u in heads
                    if u.marks.get("heading") is not None]
        pictures = [i["n"] for i in items if i["kind"] == "picture"]
        if items:                                   # the rows of ordinary text: not a listing, not a cell, not a heading
            head_rows = {n for u in heads for n in u.rows}
            plain = sum(1 for i in body if i["n"] not in head_rows)
        else:
            plain = sum(1 for u in body if not any(name in u.marks for name in HEAD))

        def count(mark: str, where=None) -> int:
            return len([u for u in units if mark in u.marks and (where is None or u.marks[mark] == where)])

        return {
            "page": page, "label": self.where.get(page, "начало работы"),
            "front": self.where.get(page, "начало работы") == "начало работы",   # title, task, abstract
            "terms": self.where.get(page) in TERMS,          # a list of terms or abbreviations
            "rendered": bool(sheet.get("rendered")),
            "blank": page in self.overview["blank"],
            "number": bool(sheet.get("number")),
            "text": len(body), "plain": plain, "cells": len(cells) or len(cell_units), "listing": len(listed),
            "struct": structs, "appendix": appendices, "headings": numbered,
            "part": bool(structs or appendices or [h for h in numbered if h[1] == 1 and h[0] and h[0][0].isdigit()]),
            "pictures": pictures, "fig_captions": count("caption", "fig"),
            "tables": len(sheet.get("tables") or []) or len({u.block.table_id for u in cell_units if u.block}),
            "tab_captions": count("caption", "tab"), "cont": count("cont"),
            "toc": sum(1 + len(u.marks.get("toc_rest", [])) for u in units if "toc" in u.marks),
            "sources": count("source"), "formulas": count("formula"),
            "lists": count("list"), "notes": count("note"),
            "traces": dict(traces.most_common()),
        }

    @staticmethod
    def describe(profile: dict) -> list[str]:
        """What the page has, in words — the line «Что есть на листе» of its passport."""
        out = []
        if profile.get("front"):
            out.append("лист начала работы (титул, задание, реферат)")
        if profile.get("blank"):
            out.append("пустой лист")
        if profile.get("text"):
            out.append(f"текст — {profile['text']} строк")
        for name, top in profile.get("struct") or ():
            out.append(f"часть работы «{name}» (стр. {top})")
        for letter, top in profile.get("appendix") or ():
            out.append(f"приложение {letter} (стр. {top})")
        for number, level, top in profile.get("headings") or ():
            out.append(f"заголовок {number or '?'} (стр. {top})")
        if profile.get("toc"):
            out.append(f"содержание — {profile['toc']} записей")
        if profile.get("pictures"):
            out.append("рисунок (стр. " + ", ".join(str(n) for n in profile["pictures"]) + ")")
        if profile.get("fig_captions"):
            out.append(f"подпись рисунка — {profile['fig_captions']}")
        if profile.get("tables"):
            out.append(f"таблица — {profile['tables']}")
        if profile.get("cells"):
            out.append(f"строк в таблицах — {profile['cells']}")
        if profile.get("tab_captions"):
            out.append(f"подпись таблицы — {profile['tab_captions']}")
        if profile.get("cont"):
            out.append("продолжение таблицы")
        if profile.get("formulas"):
            out.append(f"формула — {profile['formulas']}")
        if profile.get("sources"):
            out.append(f"записи источников — {profile['sources']}")
        if profile.get("lists"):
            out.append(f"перечисление — {profile['lists']}")
        if profile.get("notes"):
            out.append("примечание")
        if profile.get("listing"):
            out.append(f"листинг — {profile['listing']} строк" + (
                " (в приложении: шрифт и кегль кода не проверяют)" if profile.get("label", "").startswith("приложение")
                else ""))
        if profile.get("traces"):
            out.append("поиск: " + "; ".join(f"{name} — {n}" if n > 1 else name
                                             for name, n in profile["traces"].items()))
        if profile.get("number"):
            out.append("номер страницы")
        return out


    def as_dict(self) -> dict:
        def unit(u: Unit) -> dict:
            return {"page": u.page, "para": u.para, "docx": u.docx, "rows": u.rows, "text": shown(u.text, 200),
                    "path": u.path, "words": u.words, "marks": {k: v for k, v in u.marks.items()
                                                                 if k not in ("listing", "traces", "toc")} | {
                        "toc": {k2: v2 for k2, v2 in u.marks["toc"].items()} if "toc" in u.marks else {}}}

        return {
            "pages": self.pages, "outline": self.outline(),
            "headings": [unit(u) for u in self.headings], "entries": [unit(u) for u in self.entries],
            "figures": [unit(u) for u in self.figures], "tables": [unit(u) for u in self.tables_named],
            "continuations": [unit(u) for u in self.continuations], "formulas": [unit(u) for u in self.formulas],
            "appendices": [unit(u) for u in self.appendices], "sources": [unit(u) for u in self.sources],
            "pictures": self.pictures,
            "page_tables": [{k: v for k, v in g.items() if k != "name_unit"} for g in self.page_tables],
            "refs": [{k: v for k, v in r.items() if k != "unit"} for r in self.refs],
            "numbers": {"runs": [{k: v for k, v in run.items() if k != "state"} | {"offset": run["state"][0]}
                                 for run in self.numbers["runs"]],
                        "places": [list(k) + [v] for k, v in self.numbers["places"].items()]},
            "found": self.found, "start": self.start,
            "overview": {"blank": self.overview.get("blank"), "shares": self.overview.get("shares"),
                         "fonts": {k: v for k, v in self.overview.get("chars", {}).items()},
                         "steps": dict(self.overview.get("rows", {})),
                         "indents": {str(k): v for k, v in self.overview.get("indents", {}).items()},
                         "kinds": dict(self.overview.get("kinds", {}))},
            "units": [unit(u) for u in self.units],
        }
