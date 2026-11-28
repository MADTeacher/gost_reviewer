"""What a check reports, and the shared view of the document the checks work with."""
from __future__ import annotations

import re
from collections import Counter, defaultdict
from dataclasses import dataclass

from .model import IMG, Block, Document
from .rules_meta import RULES
from .spec import kind_spec
from .textutil import clip, code_shape, flat, is_mono, squash

from .classify import shown  # noqa: E402  (circular-safe: classify does not import this module)

PROSE_KINDS = ("body", "list", "note")             # running text: references are looked up here
PARAGRAPH_KINDS = PROSE_KINDS + ("source",)        # everything set as running text
QUOTE_LEN = 90


@dataclass
class Finding:
    rule: str
    message: str
    where: str = ""
    page: int | None = None
    page_exact: bool = False
    quote: str = ""
    sev: str | None = None       # overrides the severity of the rule
    layer: str = ""              # text | docx | pdf

    @property
    def severity(self) -> str:
        return self.sev or RULES[self.rule]["sev"]

    @property
    def key(self) -> tuple:
        # the message too: two different remarks about one place (the title sheet and the
        # assignment sheet begin with the same lines) are not repeats of each other
        return self.rule, self.page, self.where, self.quote, self.message


class Findings:
    """All findings of one document, plus the list of what could not be checked."""

    def __init__(self, exact_pages: bool = False):
        self.items: list[Finding] = []
        self.unchecked: dict[str, str] = {}      # rule id -> why it was not checked
        self.notes: list[str] = []
        self.exact_pages = exact_pages           # every page number of this document is real

    def add(self, rule: str, message: str, block: Block | None = None, page: int | None = None,
            quote: str = "", sev: str | None = None, where: str | None = None) -> Finding:
        if block is not None:
            page = block.page if page is None else page
            if where is None:
                where = _where(block)
            if not quote:
                quote = clip(block.visible, QUOTE_LEN)
        exact = bool(block and block.page_exact) or (
            block is None and page is not None and self.exact_pages)
        item = Finding(rule, message, where or "", page, exact, quote, sev,
                       RULES.get(rule, {}).get("layers", "*"))
        self.items.append(item)
        return item

    def skip(self, rule: str, why: str) -> None:
        self.unchecked.setdefault(rule, why)

    def unique(self) -> list[Finding]:
        """Findings without exact repeats (the same rule, place and quote)."""
        seen, out = set(), []
        for item in self.items:
            if item.key not in seen:
                seen.add(item.key)
                out.append(item)
        return out

    def by_rule(self) -> dict[str, list[Finding]]:
        out: dict[str, list[Finding]] = {}
        for item in self.unique():
            out.setdefault(item.rule, []).append(item)
        return out


def _where(block: Block) -> str:
    parts = []
    if block.page:
        parts.append(f"с. {block.page}")
    if block.path:
        parts.append(block.path)
    return ", ".join(parts)


def quote_of(text: str, start: int = 0, length: int = QUOTE_LEN) -> str:
    return squash(text)[start:start + length]


# ---- paragraph formatting, the same for declared (DOCX) and measured (PDF) values ---------
def line_multiple(block: Block) -> float | None:
    """Line spacing as a multiple of the single line; None when not declared."""
    if block.line:
        return block.line
    dominant = block.dominant()
    if block.line_exact_pt and dominant and dominant.size:
        return round(block.line_exact_pt / (dominant.size * 1.15), 2)
    return None


def effective_indent(block: Block) -> float | None:
    """Where the first line starts relative to the left edge of the text, cm."""
    first = block.first_cm
    if first is None:
        return None
    if first >= 0:
        return round(first, 2)
    return round(max(0.0, (block.left_cm or 0.0) + first), 2)


def char_format(blocks, key) -> Counter:
    """Characters of running text per value of a segment property (``None`` skipped)."""
    out: Counter = Counter()
    for block in blocks:
        for seg in block.segs:
            n = len(seg.text.strip())
            if n and seg.text != IMG and not seg.field:
                value = key(seg)
                if value is not None:
                    out[value] += n
    return out


def font_families(blocks) -> Counter:
    return char_format(blocks, lambda s: s.font)


def font_sizes(blocks) -> Counter:
    return char_format(blocks, lambda s: round(s.size * 2) / 2 if s.size else None)


def share(counter: Counter, value) -> float:
    total = sum(counter.values())
    return counter[value] / total if total else 0.0


def percent(part: float) -> str:
    return f"{round(part * 100)} %"


def num(value: float, digits: int = 2) -> str:
    """A number as printed in a Russian text, with a decimal comma: 1,25."""
    text = f"{value:.{digits}f}"
    if "." in text:
        text = text.rstrip("0").rstrip(".")
    return text.replace(".", ",")


def main_of(counter: Counter):
    """(most common value, its share, total weight)."""
    if not counter:
        return None, 0.0, 0
    total = sum(counter.values())
    value, weight = counter.most_common(1)[0]
    return value, weight / total, total


def bold_chars(blocks) -> tuple[int, int]:
    total = count = 0
    for block in blocks:
        for seg in block.segs:
            n = len(seg.text.strip())
            if n and seg.text != IMG and not seg.field:
                total += n
                count += n if seg.bold else 0
    return count, total


def colored(blocks) -> Counter:
    out: Counter = Counter()
    for block in blocks:
        for seg in block.segs:
            n = len(seg.text.strip())
            if n and seg.text != IMG and seg.color not in (None, "000000", "AUTO"):
                out[seg.color] += n
    return out


def underlined(blocks) -> tuple[int, int]:
    total = count = 0
    for block in blocks:
        for seg in block.segs:
            n = len(seg.text.strip())
            if n and seg.text != IMG and not seg.link and not seg.field:
                total += n
                count += n if seg.underline else 0
    return count, total


def _family_key(family: str | None) -> str:
    """«Times New Roman», «times new roman» and «TimesNewRoman» are one face."""
    return re.sub(r"[\s_-]", "", family or "").lower()


def non_tnr_fonts(counter: Counter, spec: dict) -> Counter:
    """Characters in fonts that are neither Times New Roman nor a code face."""
    good = _good_faces(spec)
    out: Counter = Counter()
    for family, n in counter.items():
        name = (family or "").strip().lower()
        if _family_key(family) in good or is_mono(name) or not name:
            continue
        out[family] += n
    return out


def _good_faces(spec: dict) -> set:
    return {_family_key(f) for f in [spec["font"]["family"]] + list(spec["font"]["compatible"])}


def is_times(family: str | None, spec: dict) -> bool:
    return _family_key(family) in _good_faces(spec)


class Ctx:
    """Block lists and page facts every check needs, computed once."""

    def __init__(self, doc: Document, spec: dict, strict: bool = False, typography: bool = True):
        self.doc, self.spec, self.strict = doc, spec, strict
        self.typography = typography
        self.find = Findings(exact_pages=bool(doc.pages_exact))
        self.ks = kind_spec(spec, doc.kind)
        self.tol_line = spec["line_spacing"]["tolerance"] * (0.6 if strict else 1)
        self.tol_indent = spec["indent_cm"]["tolerance"] * (0.5 if strict else 1)
        self.by_kind: dict[str, list[Block]] = defaultdict(list)
        for block in doc.blocks:
            self.by_kind[block.kind].append(block)
        self.structs: list[Block] = self.by_kind["struct"]
        self.struct_names = {s.struct for s in self.structs}
        self.headings: list[Block] = self.by_kind["heading"]
        self.main_headings = [h for h in self.headings if h.app is None]
        self.toc_entries: list[Block] = self.by_kind["toc"]
        self.sources: list[Block] = self.by_kind["source"]
        self.notes: list[Block] = self.by_kind["note"]
        self.prose: list[Block] = [b for k in PROSE_KINDS for b in self.by_kind[k]
                                   if b.visible and not b.in_table]
        self.paragraphs: list[Block] = [b for k in PARAGRAPH_KINDS for b in self.by_kind[k]
                                        if b.visible and not b.in_table and b.chars() >= 15]
        self.captions = self.by_kind["caption"]
        self.fig_captions = [c for c in self.captions if c.caption == "fig"]
        self.tab_captions = [c for c in self.captions if c.caption == "tab"]
        self.appendices = _appendices(doc)
        self.tables = _tables(doc)
        self._captions_for: dict[int, Block | None] = {}
        self.uncertain_pages = False     # some page starts cannot be judged without a PDF
        self.main = _main_range(doc, self.structs, self.headings)

    # ---- positions -----------------------------------------------------------------
    def in_main(self, block: Block) -> bool:
        start, end = self.main
        return start <= block.idx <= end

    def next_content(self, block: Block) -> Block | None:
        for nxt in self.doc.blocks[block.idx + 1:]:
            if nxt.visible or nxt.images:
                return nxt
        return None

    def prev_content(self, block: Block) -> Block | None:
        for prev in reversed(self.doc.blocks[:block.idx]):
            if prev.visible or prev.images:
                return prev
        return None

    def caption_before(self, block: Block) -> Block | None:
        """The table caption or «Продолжение таблицы» line right above a block."""
        prev = self.prev_content(block)
        while prev is not None and prev.kind == "cont":
            prev = self.prev_content(prev)
        if prev is not None and prev.kind == "caption" and prev.caption == "tab":
            return prev
        return None

    def section_of(self, block: Block) -> str | None:
        """Number of the level-1 section the block is in («2»)."""
        for heading in reversed(self.headings):
            if heading.idx < block.idx and heading.level == 1 and heading.app is None:
                return heading.number
        return None

    # ---- formatting, declared (DOCX) or measured (PDF) -------------------------------
    def indent(self, block: Block) -> float | None:
        """First-line indent in cm; in a DOCX an undeclared indent means none."""
        value = effective_indent(block)
        return 0.0 if value is None and self.doc.has_docx else value

    def offset(self, block: Block) -> float:
        """Left offset of the block: paragraph indent in a DOCX, position in a PDF."""
        return (block.left_cm or 0.0) if self.doc.has_docx else (block.x0 or 0.0)

    def line_multiple(self, block: Block) -> float | None:
        """Line spacing as a multiple; in a DOCX an undeclared spacing is single."""
        value = line_multiple(block)
        return 1.0 if value is None and self.doc.has_docx else value

    # ---- pages -------------------------------------------------------------------------
    def opens_page(self, block: Block) -> bool | None:
        """Whether the block is the first on its page; None when the DOCX alone cannot tell.

        Word leaves no trace of a page break that falls before a paragraph without
        runs (an empty line) or before the first part that follows a full title sheet,
        so without a rendered PDF such places are reported as uncertain.
        """
        if block.starts_page:
            return True
        if self.doc.has_layout:
            return False
        prev = self.prev_content(block)
        if prev is None or prev.kind == "title" or any(
                not b.segs for b in self.doc.blocks[prev.idx + 1:block.idx]):
            self.uncertain_pages = True
            return None
        return False


def _appendices(doc: Document) -> list[tuple[Block, Block | None]]:
    out = []
    for block in doc.blocks:
        if block.kind != "appendix":
            continue
        nxt = next((b for b in doc.blocks[block.idx + 1:] if b.visible), None)
        out.append((block, nxt if nxt is not None and nxt.kind == "app_title" else None))
    return out


def _tables(doc: Document) -> list[dict]:
    records = doc.docx.tables if doc.docx is not None else doc.facts.get("tables", [])
    blocks = doc.blocks
    out = []
    for record in records:
        first, last = record["first_block"], record["last_block"]
        inside = blocks[first:last + 1] if first < len(blocks) else []
        if not inside and not record.get("bbox"):
            continue
        kinds = {b.kind for b in inside}
        prev = next((b for b in reversed(blocks[:first]) if b.visible), None) if inside else None
        out.append({
            **record,
            "title_page": bool(inside) and kinds <= {"title", "empty"},
            "layout": record.get("borders") == "none" or record["rows"] <= 1
            or record["rows"] * max(record["cols"], 1) <= 2,
            "listing": _is_listing(inside, prev, record),
            "spans_pages": bool(record.get("spans_pages")),
        })
    return out


LISTING_HEAD = re.compile(r"^Листинг\s", re.I)


def _is_listing(inside: list, prev, record: dict) -> bool:
    """A box drawn around program text or its output: it is not a table, whatever lines it has.

    Students often put a listing into a bordered table; the page then shows ruled
    lines and columns where the text happens to break. Such a box has far fewer
    filled cells than a table of the same size, and its text is a program.
    """
    if not inside:
        return False
    if prev is not None and not prev.in_table and LISTING_HEAD.match(prev.visible):
        return True
    mono = total = lines = shaped = 0
    for block in inside:
        for seg in block.segs:
            n = len(seg.text.strip())
            if n and seg.text != IMG:
                total += n
                mono += n if (seg.mono or is_mono(seg.font)) else 0
        for line in block.text.split("\n"):
            if len(line.strip()) >= 8:
                lines += 1
                shaped += code_shape(line.strip())
    filled = record.get("filled")
    sparse = filled is None or filled <= 1.6 * max(record["rows"], 1) or record["cols"] <= 1
    return sparse and total > 0 and (mono * 2 >= total or (lines >= 4 and shaped * 2 >= lines))


def _main_range(doc: Document, structs: list[Block], headings: list[Block]) -> tuple[int, int]:
    """Block indexes between the introduction and the conclusion (the numbered part)."""
    by_name: dict[str, Block] = {}
    for s in structs:
        by_name.setdefault(s.struct, s)
    intro = by_name.get("ВВЕДЕНИЕ")
    conclusion = by_name.get("ЗАКЛЮЧЕНИЕ")
    first = intro.idx if intro is not None else -1
    last = conclusion.idx if conclusion is not None else len(doc.blocks) - 1
    if intro is None:
        firsts = [h.idx for h in headings if h.level == 1 and h.app is None]
        if firsts:
            first = firsts[0] - 1
    if conclusion is None:
        tail = [s.idx for s in structs if s.struct == "СПИСОК ИСПОЛЬЗОВАННЫХ ИСТОЧНИКОВ"]
        if tail:
            last = tail[0]
        apps = [b.idx for b in doc.blocks if b.kind == "appendix"]
        if apps:
            last = min(last, apps[0])
    return first, last


def listing(values, limit: int = 6, fmt=str) -> str:
    """«1, 2, 3 и ещё 4» for a list of values."""
    values = list(values)
    if len(values) <= limit:
        return ", ".join(fmt(v) for v in values)
    return ", ".join(fmt(v) for v in values[:limit]) + f" и ещё {len(values) - limit}"


def plural(n: int, one: str, few: str, many: str) -> str:
    n10, n100 = n % 10, n % 100
    if n10 == 1 and n100 != 11:
        return one
    if 2 <= n10 <= 4 and not 12 <= n100 <= 14:
        return few
    return many


def flat_text(block: Block) -> str:
    return flat(shown(block))
