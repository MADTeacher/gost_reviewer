"""The work as the checks read it: the sheets, the index and the facts of the file — and what
is derived of them once, before the rules speak: the kind of the work, the rules of every
page, the rows of running text.
"""
from __future__ import annotations

import re
from collections import Counter

from ..extract import Work
from ..indexes import HEAD, Index
from ..rules_meta import WORK as WORK_RULES, looked_here, without
from ..spec import kind_spec, load
from ..textutil import flat


class Context:
    """The sheets, the index and the facts of the file — and what is derived of them once, before
    the rules speak: the kind of the work, the rules of every page, the rows of running text."""

    def __init__(self, work: Work):
        self.work = work
        self.sheets = work.sheets
        self.index: Index = work.index
        self.facts = work.facts
        self.spec = load()
        self.pages = sorted(work.sheets)
        self.docx = work.facts is not None
        self.rendered = any(sheet.get("rendered") for sheet in work.sheets.values())
        self.profiles = {page: work.index.profile(page) for page in self.pages}
        self.kind, self.kind_how = self._kind()
        self.main = next((sheet.get("main") for sheet in work.sheets.values()
                          if sheet.get("main")), None) or {}
        self.first_part = work.index.first_part
        self.looked = {page: {rule for rule in looked_here(self.profiles[page])
                              if not without(rule, self.docx, self.rendered)}
                       for page in self.pages}
        self.work_rules = [rule for rule in WORK_RULES if not without(rule, self.docx, self.rendered)]
        self.named = {page: self._named(page) for page in self.pages}
        self.body = {page: self._body(page) for page in self.pages}

    def _named(self, page: int) -> set[int]:
        """The rows of the page that are not plain text: headings, captions, entries of the
        contents, formulas, notes, sources, continuations, elements of lists, sheets of a blank."""
        names = HEAD + ("caption", "cont", "toc", "formula", "source", "note", "list", "form")
        return {n for u in self.index.by_page.get(page, ()) if any(name in u.marks for name in names)
                for n in u.rows}

    # ---- the kind of the work -------------------------------------------------------------------
    def _kind(self) -> tuple[str | None, str]:
        if self.work.doc.kind:
            return self.work.doc.kind, "задан при запуске (--kind)"
        votes: Counter = Counter(kind for kind, _said, _page, _row in self.index.start["hints"])
        if not votes:
            return None, "на первых листах не найдено названий вида работы"
        best = votes.most_common()
        if len(best) > 1 and best[0][1] == best[1][1]:
            return None, "первые листы называют разные виды работы: " + ", ".join(
                f"{kind} ({n})" for kind, n in best)
        said = next(said for kind, said, _p, _r in self.index.start["hints"] if kind == best[0][0])
        return best[0][0], f"по строкам первых листов («{said}»)"

    def kind_info(self) -> dict:
        return kind_spec(self.spec, self.kind)

    # ---- rows and paragraphs --------------------------------------------------------------------
    def _body(self, page: int) -> list:
        """The paragraphs of running text of the page: not a table, not a heading, a caption, an
        entry of the contents, a formula, a note, a source, a listing or an element of a list."""
        skip = ("heading", "caption", "toc", "formula", "note", "list", "form", "source", "cont",
                "struct", "appendix", "listing")
        return [u for u in self.index.by_page.get(page, ())
                if not u.in_table and u.text.strip() and not u.empty
                and not any(name in u.marks for name in skip)]

    def rows(self, page: int, plain: bool = False) -> list[dict]:
        """The rows of the page as the passport measured them; ``plain`` — only those of running
        text: not the number of the page, not a running head, not a table, not a listing, not a
        heading or another named line."""
        items = [i for i in self.sheets[page].get("items") or []
                 if i["kind"] == "row" and i.get("tag") is None and i["text"].strip()]
        if not plain:
            return items
        listed = {n for u in self.index.by_page.get(page, ()) if "listing" in u.marks
                  for n in u.rows}
        return [i for i in items if not i.get("table") and not i.get("mono")
                and i["n"] not in listed and i["n"] not in self.named[page]]

    def rows_of(self, u) -> list[dict]:
        """The rows of the page that carry the paragraph ``u``."""
        return [i for i in self.rows(u.page) if i["n"] in u.rows]

    def row_at(self, page: int, top: float) -> str:
        """«стр. N» — the first row of the page at or below ``top`` cm from its top edge."""
        for i in self.rows(page):
            if i["top"] >= top - 0.2:
                return f"стр. {i['n']}"
        return f"стр. 1"

    def front_text(self) -> str:
        return " ".join(flat(line) for page in self.index.start["front"]
                        for u in self.index.by_page[page] for line in u.lines)

    def step(self, key: str) -> float | None:
        try:
            return float(key.replace(",", "."))
        except ValueError:
            return None

    def face_ok(self, name: str | None) -> bool:
        """Whether a face is the one the rules ask for — or one they accept in its place."""
        if not name:
            return False
        low = name.lower()
        return any(face.lower() in low for face in [self.spec["font"]["family"]]
                   + self.spec["font"].get("compatible", []))

    def ordered_units(self) -> list:
        return sorted(self.index.units, key=lambda u: (u.page, u.top if u.top is not None else 0))

    @property
    def contents_pages(self) -> set[int]:
        """The pages the contents stands on: those of its heading and of its entries — what is
        written there is not a heading of the work, whatever the parser made of it."""
        pages = {u.page for u in self.index.units if u.marks.get("struct") == "СОДЕРЖАНИЕ"}
        pages |= {u.page for u in self.index.units if "toc" in u.marks}
        return pages

    def level1(self) -> list:
        """The sections of the main part: numbered headings of the first level, with the contents
        and the subsections that carry a number of their own («3. 1. Сортировка» — the dot of
        HD-08, not a section of its own) left out."""
        out = []
        for u in self.index.headings:
            m = u.marks
            n = m.get("number")
            if not n or not n[0].isdigit() or m.get("heading") != 1 or u.page in self.contents_pages:
                continue
            if re.match(r"\d", u.text[len(n):].lstrip(". ")):    # «1 1 Задание» — a subsection
                continue
            out.append((u.page, n, u))
        return out

    def codeish(self, u) -> bool:
        """Whether a paragraph looks like a line of code that was not set in a mono face: no
        first-line indent and pushed to the left edge — running text is not made that way."""
        return (u.sheet.get("indent") is None or u.sheet["indent"] < 0.35) \
            and u.sheet.get("kind") == "по левому краю"
