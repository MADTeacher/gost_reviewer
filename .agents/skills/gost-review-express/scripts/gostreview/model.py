"""Document model shared by the DOCX and PDF readers and by everything built on them.

Both readers produce the same list of :class:`Block` objects, so what is read
from the text (captions, sources, structure…) is written once. What needs the
document internals (styles, fields) looks at ``doc.docx``; what needs real
layout (margins, where a heading lands on the page) looks at ``doc.pdf`` and
sees nothing when that layer is missing.
"""
from __future__ import annotations

from dataclasses import dataclass, field

IMG = "\ufffc"          # marks the position of a picture or a formula inside Block.text


@dataclass(slots=True)
class Seg:
    """A stretch of text with uniform formatting."""

    text: str
    font: str | None = None
    size: float | None = None
    bold: bool = False
    italic: bool = False
    underline: bool = False
    caps: bool = False
    color: str | None = None
    field: str | None = None      # field keyword while inside the field result
    link: bool = False            # inside a hyperlink
    mono: bool = False            # monospaced face (PDF reader sets it)


@dataclass(slots=True)
class Image:
    kind: str = "image"           # "image" | "ole" | "formula"
    width_cm: float | None = None
    height_cm: float | None = None
    px: tuple[int, int] | None = None
    progid: str | None = None
    floating: bool = False
    x0: float | None = None       # PDF geometry, cm
    x1: float | None = None
    y0: float | None = None
    y1: float | None = None

    @property
    def dpi(self) -> float | None:
        if not self.px or not self.width_cm:
            return None
        return round(self.px[0] / (self.width_cm / 2.54))


@dataclass(slots=True)
class Block:
    idx: int
    text: str
    segs: list[Seg] = field(default_factory=list)
    page: int | None = None
    page_exact: bool = False
    found: bool = False                     # its page was read from a rendering, not inherited
    # paragraph formatting as declared (DOCX) or measured (PDF)
    style: str | None = None
    align: str | None = None
    line: float | None = None              # line spacing as a multiple (1.5 = 1.5)
    line_exact_pt: float | None = None     # exact/at-least spacing, pt (Word) or measured (PDF)
    first_cm: float | None = None          # first-line indent, negative = hanging
    left_cm: float | None = None
    outline: int | None = None
    page_break_before: bool = False
    break_after: bool = False              # explicit page/section break follows
    starts_page: bool | None = None        # True when the block opens its page
    ends_page: bool | None = None          # True when it is the last on its page
    in_table: bool = False
    table_id: int | None = None
    row: int | None = None
    images: list[Image] = field(default_factory=list)
    formulas: int = 0
    fields: list[str] = field(default_factory=list)
    marker: str | None = None              # rendered list marker ("" = list without a marker)
    marker_kind: str | None = None         # numbering format: decimal, bullet, …
    in_toc: bool = False
    comments: int = 0
    hidden: list[str] = field(default_factory=list)
    # geometry in cm from the top-left corner of the page (PDF)
    x0: float | None = None
    x1: float | None = None
    y0: float | None = None
    y1: float | None = None
    # set by the readers and by indexes
    kind: str = "body"        # title, struct, heading, toc, appendix, app_title, caption,
                              # cont, source, sample, list, note, code, formula, empty, cell, body
    level: int | None = None  # heading level 1..; 0 for structural elements and appendices
    struct: str | None = None # canonical name of a structural element
    number: str | None = None # "1.2" for headings, "3" / "А.2" for captions and sources,
                              # page number for a TOC entry
    title: str | None = None  # heading text after the number; caption text after the separator;
                              # the name GOST requires when a structural element was misnamed
    app: str | None = None    # appendix letter the block belongs to
    how: str | None = None    # how a heading was recognised: styled | bold | dotted | typed
    caption: str | None = None  # fig | tab
    word: str | None = None   # the keyword a caption starts with, as typed («Рис.», «Таблица»)
    sep: str | None = None    # separator after the number (captions); leader of a TOC entry
    status: str | None = None  # «обязательное» / «справочное» of an appendix heading
    list_typed: bool = False  # list marker typed as text instead of the list tools
    carries_text: bool = False  # the text of its section is typed in the heading paragraph
    path: str | None = None   # human name of the enclosing part («раздел 2.3», «введение»)
    direct: list = field(default_factory=list)   # properties set directly on the paragraph/runs
    no_hyphenation: bool = False  # automatic hyphenation switched off for the paragraph
    lines: int = 1                # number of text lines (PDF)
    measured: bool = False        # the block comes from a PDF: every value is measured, not declared
    # what else the DOCX says about the paragraph (facts for the agent, filled by the DOCX reader)
    before_pt: float | None = None             # spacing before the paragraph, pt
    after_pt: float | None = None              # spacing after it, pt
    keep_next: bool = False                    # «keep with next»
    marker_suff: str | None = None             # what follows an automatic number: tab | space | nothing
    revisions: dict = field(default_factory=dict)    # tracked changes inside the paragraph, kind -> count
    fills: dict = field(default_factory=dict)        # highlight or shading of its text, colour -> characters
    layout_idx: int | None = None              # the block of the page layer its text was found in (stitch)

    @property
    def visible(self) -> str:
        """Text as displayed in the report: placeholders and line breaks removed."""
        return " ".join(self.text.replace(IMG, "").split())

    @property
    def rtext(self) -> str:
        """Text as it looks on the page: CAPS formatting applied, markers added."""
        parts = []
        for seg in self.segs:
            t = seg.text.upper() if seg.caps else seg.text
            parts.append(t)
        out = "".join(parts)
        if self.marker:
            out = self.marker + " " + out
        return out

    def chars(self) -> int:
        return sum(len(s.text) for s in self.segs if s.text.strip() and s.text != IMG)

    def dominant(self) -> Seg | None:
        """The formatting that carries most of the visible characters."""
        best: dict[tuple, int] = {}
        for seg in self.segs:
            n = len(seg.text.strip())
            if n <= 0 or seg.field or seg.text == IMG:
                continue
            key = (seg.font, seg.size, seg.bold, seg.italic, seg.underline, seg.caps, seg.color, seg.mono)
            best[key] = best.get(key, 0) + n
        if not best:
            return None
        key = max(best, key=best.get)
        return Seg("", key[0], key[1], key[2], key[3], key[4], key[5], key[6], mono=key[7])


@dataclass
class Section:
    """Page setup of one section (DOCX) or, for PDF, of the whole document."""

    width_cm: float | None = None
    height_cm: float | None = None
    landscape: bool = False
    top: float | None = None
    right: float | None = None
    bottom: float | None = None
    left: float | None = None
    first_block: int = 0
    last_block: int = 0
    footer_text: str | None = None
    footer_page_field: bool = False
    footer_align: str | None = None
    header_page_field: bool = False
    title_page_special: bool = False
    page_start: int | None = None      # w:pgNumType/@w:start
    page_format: str | None = None     # w:pgNumType/@w:fmt
    page_field_format: str | None = None   # switches of the PAGE field
    footer_own: bool = False           # the section has its own default footer
    first_footer_text: str | None = None
    first_footer_page_field: bool = False
    header_text: str | None = None


@dataclass
class DocxInfo:
    application: str | None = None
    cached_pages: int | None = None
    auto_hyphenation: bool = False
    track_revisions: bool = False
    comments: list = field(default_factory=list)          # (block idx, author, text)
    revisions: dict = field(default_factory=dict)         # kind -> count
    fields: list = field(default_factory=list)            # (keyword, instruction)
    field_sites: list = field(default_factory=list)       # (keyword, instruction, block idx) of every field
    parts: list = field(default_factory=list)             # headers and footers, see docx_model.add_section
    even_odd_headers: bool = False                        # different headers on even and odd pages
    sections: list = field(default_factory=list)          # [Section]
    tables: list = field(default_factory=list)            # dicts
    styles_used: dict = field(default_factory=dict)       # style name -> paragraphs
    template_styles: list = field(default_factory=list)   # template style names present
    heading_styles: dict = field(default_factory=dict)    # heading style name -> level
    role_styles: dict = field(default_factory=dict)       # template style name -> role
    empty_paragraphs: int = 0
    manual_breaks: int = 0
    textboxes: int = 0
    alt_chunks: int = 0
    toc_field: bool = False
    toc_sdt: bool = False
    math_objects: int = 0


@dataclass
class PdfInfo:
    """What the pages of a PDF show. Everything is measured, nothing is declared."""

    pages: int = 0
    page_sizes: dict = field(default_factory=dict)   # page -> (width, height) cm, pages that are not A4
    margins: dict = field(default_factory=dict)      # side -> distance from the page edge to the text, cm
    fonts: dict = field(default_factory=dict)        # family -> characters
    sizes: dict = field(default_factory=dict)        # size -> characters
    pitch: dict = field(default_factory=dict)        # size -> most common baseline step, pt
    indent: float | None = None                      # most common first-line indent, cm
    justified_share: float | None = None             # share of multi-line paragraphs set justified
    page_numbers: dict = field(default_factory=dict) # page -> printed number (None if absent)
    number_at: tuple | None = None                   # ("верх"|"низ", "center"|"left"|"right") — where they stand
    number_deco: int = 0                             # numbers typed with a dot or dashes
    overflow: int = 0                                # lines that run past the right margin
    scanned: bool = False                            # page pictures without a text layer
    blank_pages: list = field(default_factory=list)  # pages that hold nothing but their number


@dataclass
class Document:
    name: str
    blocks: list[Block] = field(default_factory=list)
    docx: DocxInfo | None = None
    pdf: PdfInfo | None = None
    kind: str | None = None                 # lab | practice | course | thesis
    kind_source: str | None = None          # "argument" | "title"
    kind_note: str | None = None
    kind_detected: str | None = None        # what the title sheet says
    kind_label: str | None = None           # «ВКР (бакалавра)», «отчёт о лабораторной работе»…
    title_blocks: list[int] = field(default_factory=list)
    title_pages: int = 0
    title_guap: bool = False                # the title sheet is on the GUAP blank
    title_form: int = 0                     # lines of the blank it carries when the university name is absent
    assignment: bool = False                # a «ЗАДАНИЕ НА ВЫПОЛНЕНИЕ» page precedes the text
    assignment_blocks: list[int] = field(default_factory=list)
    pages: int | None = None                # best known page count
    pages_exact: bool = False
    notes: list[str] = field(default_factory=list)
    warnings: list[str] = field(default_factory=list)
    facts: dict = field(default_factory=dict)   # derived data shared by everything built on the document

    @property
    def has_docx(self) -> bool:
        return self.docx is not None

    @property
    def has_layout(self) -> bool:
        return self.pdf is not None

    def body(self) -> list[Block]:
        """Blocks with visible text or pictures, outside the title sheet."""
        return [b for b in self.blocks if (b.visible or b.images) and b.kind != "title"]
