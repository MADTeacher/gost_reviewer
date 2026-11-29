"""Synthetic PDFs for the tests, written with PyMuPDF: pages set the way Word sets them.

A4, Times New Roman 14 pt (or another serif face with Cyrillic the machine has), 1,5 line
spacing, first-line indent 1,25 cm, margins 3 / 1,5 / 2 / 2 cm, the page number centred at
the bottom. The tests that use this module are skipped where PyMuPDF is not installed.
"""
from __future__ import annotations

from pathlib import Path

CM = 72 / 2.54
SIZE = 14.0
PITCH = SIZE * 1.15 * 1.5            # baseline step of 1,5 spacing, as Word lays it out
LEFT, RIGHT, TOP, BOTTOM = 3.0 * CM, 1.5 * CM, 2.0 * CM, 2.0 * CM
WIDTH, HEIGHT = 21.0 * CM, 29.7 * CM
INDENT = 1.25                        # first-line indent, cm

# (regular, bold) files of a serif face with Cyrillic, in order of preference; the first two are
# the faces the rules accept in place of each other
FACES = {
    "Times New Roman": ("times.ttf", "timesbd.ttf"),
    "Liberation Serif": ("LiberationSerif-Regular.ttf", "LiberationSerif-Bold.ttf"),
    "DejaVu Serif": ("DejaVuSerif.ttf", "DejaVuSerif-Bold.ttf"),
}
DIRS = ("C:/Windows/Fonts", "/usr/share/fonts/truetype/msttcorefonts",
        "/usr/share/fonts/truetype/liberation", "/usr/share/fonts/truetype/dejavu",
        "/usr/share/fonts/TTF/dejavu", "/System/Library/Fonts/Supplemental", str(Path.home() / ".fonts"))
COMPATIBLE = ("Times New Roman", "Liberation Serif")


def font_files() -> tuple[str, Path, Path] | None:
    """(family, regular file, bold file) of the first face both files of which exist, or None."""
    for family, (regular, bold) in FACES.items():
        for folder in DIRS:
            if (Path(folder) / regular).is_file() and (Path(folder) / bold).is_file():
                return family, Path(folder) / regular, Path(folder) / bold
    return None


def available() -> bool:
    """Whether the PDF fixtures can be written on this machine at all."""
    try:
        import pymupdf  # noqa: F401
    except ImportError:
        return False
    return font_files() is not None


def compatible() -> bool:
    """Whether the face is one the rules accept: only then does a correct work come out clean."""
    face = font_files()
    return bool(face and face[0] in COMPATIBLE)


class Writer:
    """One PDF: text is placed line by line, every page but the first carries its number."""

    def __init__(self):
        import pymupdf
        self.pymupdf = pymupdf
        family, regular, bold = font_files()
        self.family = family
        self.regular = pymupdf.Font(fontfile=str(regular))
        self.bold = pymupdf.Font(fontfile=str(bold))
        self.doc = pymupdf.open()
        self.page = None
        self.text = None
        self.y = 0.0                     # baseline of the next line, pt from the top edge
        self.count = 0                   # pages so far

    # ---- pages ---------------------------------------------------------------------------
    def flush(self) -> None:
        if self.text is not None:
            self.text.write_text(self.page, color=(0, 0, 0))
        self.text = None

    def new_page(self, number: bool = True, wide: bool = False) -> None:
        """The next page: portrait, or (``wide``) landscape, with its sides swapped."""
        self.flush()
        self.count += 1
        self.page = self.doc.new_page(width=HEIGHT if wide else WIDTH, height=WIDTH if wide else HEIGHT)
        self.text = self.pymupdf.TextWriter(self.page.rect)
        self.y = TOP + SIZE * self.regular.ascender
        if number:
            self.page_number(self.count)

    def page_number(self, value: int, centre: bool = True) -> None:
        """The number in the footer: in the middle of the text area, or at its left edge."""
        text = str(value)
        side = self.page.rect.width - WIDTH
        at = (LEFT + side + WIDTH - RIGHT - self.regular.text_length(text, fontsize=SIZE)) / 2 \
            if centre else LEFT
        self.text.append((at, self.page.rect.height - 1.25 * CM), text, font=self.regular, fontsize=SIZE)

    def fits(self, count: int = 1) -> bool:
        """Whether ``count`` more lines still fit above the bottom margin."""
        descent = -self.regular.descender * SIZE
        return HEIGHT - BOTTOM - (self.y + (count - 1) * PITCH) >= descent - 0.01

    # ---- text ----------------------------------------------------------------------------
    def wrap(self, text: str, size: float = SIZE, indent: float = INDENT) -> list[list[str]]:
        """The words of ``text`` split into lines of the width of the text area."""
        font = self.regular
        space = font.text_length(" ", fontsize=size)
        lines: list[list[str]] = [[]]
        used = 0.0
        for word in text.split():
            wide = font.text_length(word, fontsize=size)
            if used and used + space + wide > WIDTH - LEFT - RIGHT - (indent * CM if len(lines) == 1 else 0.0):
                lines.append([])
                used = 0.0
            used += (space if used else 0.0) + wide
            lines[-1].append(word)
        return lines

    def write(self, lines: list[list[str]], indent: float = INDENT, size: float = SIZE) -> None:
        """The lines of a paragraph, justified, the first one indented."""
        font = self.regular
        space = font.text_length(" ", fontsize=size)
        for n, words in enumerate(lines):
            widths = [font.text_length(word, fontsize=size) for word in words]
            start = LEFT + (indent * CM if indent and n == 0 else 0.0)
            gaps = len(words) - 1
            gap = space if n == len(lines) - 1 or not gaps \
                else (WIDTH - RIGHT - start - sum(widths)) / gaps
            at = start
            for word, wide in zip(words, widths):
                self.text.append((at, self.y), word, font=font, fontsize=size)
                at += wide + gap
            self.y += PITCH * size / SIZE

    def paragraph(self, text: str, **kwargs) -> None:
        self.write(self.wrap(text), **kwargs)

    def fill(self, text: str, leave: int = 0) -> None:
        """Fills the rest of the page with paragraphs of ``text`` (the last one cut at the margin),
        leaving room for ``leave`` more lines."""
        while self.fits(leave + 1):
            lines = self.wrap(text)
            keep = sum(1 for n in range(len(lines)) if self.fits(leave + n + 1))
            self.write(lines[:keep])

    def line(self, text: str, x: float | None = None, bold: bool = False, size: float = SIZE) -> None:
        """One line as it is: at ``x`` (pt from the left edge) or in the middle of the text area."""
        font = self.bold if bold else self.regular
        at = (LEFT + WIDTH - RIGHT - font.text_length(text, fontsize=size)) / 2 if x is None else x
        self.text.append((at, self.y), text, font=font, fontsize=size)
        self.y += PITCH * size / SIZE

    def centred(self, text: str, bold: bool = False) -> None:
        """A centred heading or line of the title sheet, wrapped when it is longer than the text area."""
        font = self.bold if bold else self.regular
        space = font.text_length(" ", fontsize=SIZE)
        lines: list[list[str]] = [[]]
        used = 0.0
        for word in text.split():
            wide = font.text_length(word, fontsize=SIZE)
            if used and used + space + wide > WIDTH - LEFT - RIGHT:
                lines.append([])
                used = 0.0
            used += (space if used else 0.0) + wide
            lines[-1].append(word)
        for words in lines:
            self.line(" ".join(words), bold=bold)

    def heading(self, text: str, level: int = 1) -> None:
        """A heading of a section or a subsection: bold, from the paragraph indent, on a new page."""
        if level == 1:
            self.new_page()
        self.line(text, x=LEFT + INDENT * CM, bold=True)

    def table(self, rows: list[list[str]], widths: tuple = (6.0, 6.0), ruled: bool = True) -> None:
        """A table: the first row centred (the header), the other rows left-aligned, a row one line high."""
        step = SIZE * 1.15 + 0.25 * CM            # a single-spaced line plus the cell padding
        top = self.y - SIZE * self.regular.ascender - 0.125 * CM
        for n, cells in enumerate(rows):
            if ruled:
                x = LEFT
                for wide in widths:
                    self.page.draw_rect(self.pymupdf.Rect(x, top, x + wide * CM, top + step),
                                        color=(0, 0, 0), width=0.5)
                    x += wide * CM
            baseline = top + 0.125 * CM + SIZE * self.regular.ascender
            x = LEFT
            for wide, cell in zip(widths, cells):
                span = self.regular.text_length(cell, fontsize=SIZE)
                at = x + (wide * CM - span) / 2 if n == 0 else x + 0.15 * CM
                self.text.append((at, baseline), cell, font=self.regular, fontsize=SIZE)
                x += wide * CM
            top += step
        self.y = top + (PITCH - SIZE * 1.15) + SIZE * self.regular.ascender

    def picture(self, image: bytes, width_cm: float = 10.0, height_cm: float = 6.0) -> None:
        """A picture in the middle of the text area, standing on a line of its own."""
        middle = (LEFT + WIDTH - RIGHT) / 2
        top = self.y - SIZE * 0.75
        self.page.insert_image(self.pymupdf.Rect(middle - width_cm * CM / 2, top,
                                                 middle + width_cm * CM / 2, top + height_cm * CM),
                               stream=image)
        self.y = top + height_cm * CM + SIZE * 0.75

    def save(self, path) -> str:
        self.flush()
        self.doc.save(str(path), deflate=True, garbage=3)
        self.doc.close()
        return str(path)


def text_of(sentences, n: int) -> str:
    """The ``n``-th paragraph of a filler text: four sentences in a row."""
    return "".join(sentences[(n + j) % len(sentences)] for j in range(4))


class Work:
    """The correct work of the DOCX fixtures (helpers.work), printed page by page.

    Every step writes its own pages; a test replaces a step to spoil one thing.
    """

    def __init__(self, kind: str = "course"):
        from tests import helpers as h
        self.h = h
        self.kind = kind
        self.w = Writer()
        self.text = list(h.SENTENCES)

    def title(self) -> None:
        h = self.h
        self.w.new_page(number=False)
        for text in h.HEADER:
            self.w.centred(text)
        self.w.y += PITCH
        head, rest = h.TITLE_LINES[self.kind][0], h.TITLE_LINES[self.kind][1:]
        if self.kind == "thesis":
            self.w.centred(head)
            self.w.centred(rest[0])
            self.w.y += PITCH
            rest = rest[1:]
        else:
            self.w.centred(head)
        self.w.centred(h.WORK_TYPE[self.kind])
        for text in rest:
            self.w.centred(text)
        self.w.y += PITCH
        self.w.centred("Санкт-Петербург 2026")

    def assignment(self) -> None:
        self.w.new_page()
        for n, text in enumerate(self.h.ASSIGNMENT_LINES):
            self.w.centred(text)
            if n in (1, 5):                     # the sheet leaves room for the signature and the tasks
                self.w.y += PITCH

    def contents(self) -> None:
        self.w.new_page()
        self.w.centred("СОДЕРЖАНИЕ", bold=True)
        shift = 1 if self.kind == "thesis" else 0         # the sheet of the thesis adds a page before
        for title, page, level in self.h.TOC_ENTRIES:
            # «ВВЕДЕНИЕ.....................3»: the leader fills the line up to its right edge
            width = self.w.regular.text_length
            room = WIDTH - RIGHT - LEFT - level * 0.7 * CM
            number, dot = str(page + shift), width(".", fontsize=SIZE)
            dots = int((room - width(title, fontsize=SIZE) - width(number, fontsize=SIZE)) / dot)
            while width(title + "." * dots + number, fontsize=SIZE) > room:
                dots -= 1
            self.w.line(title + "." * dots + number, x=LEFT + level * 0.7 * CM)

    def introduction(self) -> None:
        self.w.new_page()
        self.w.centred("ВВЕДЕНИЕ", bold=True)
        for n in range(3):
            self.w.paragraph(text_of(self.text, n))
        self.w.paragraph("Цель работы раскрыта в источнике [1]. Методика взята из источника [2].")
        self.w.fill(text_of(self.text, 3))

    def section(self) -> None:
        self.w.heading("1 Название раздела")
        for n in (3, 4):
            self.w.paragraph(text_of(self.text, n))
        self.w.heading("1.1 Название подраздела", level=2)
        self.w.paragraph(text_of(self.text, 5))
        self.w.paragraph("Схема объекта показана на рисунке 1. Данные сведены в таблицу 1.")
        self.w.fill(text_of(self.text, 0))

    def objects(self) -> None:
        self.w.new_page()
        self.w.picture(self.h.png(), 10.0, 6.0)
        self.w.centred("Рисунок 1 — Схема объекта")
        self.w.line("Таблица 1 — Данные объекта", x=LEFT)
        self.w.table([["Параметр", "Значение"], ["Скорость", "10"], ["Ускорение", "20"]])
        self.w.fill(text_of(self.text, 1))

    def conclusion(self) -> None:
        self.w.new_page()
        self.w.centred("ЗАКЛЮЧЕНИЕ", bold=True)
        for n in (6, 7):
            self.w.paragraph(text_of(self.text, n))

    def sources(self) -> None:
        self.w.new_page()
        self.w.centred("СПИСОК ИСПОЛЬЗОВАННЫХ ИСТОЧНИКОВ", bold=True)
        for text in self.h.SOURCES:
            self.w.paragraph(text)

    def steps(self) -> tuple:
        return tuple(name for name in ("title", "assignment", "contents", "introduction", "section",
                                       "objects", "conclusion", "sources")
                     if name != "assignment" or self.kind == "thesis")

    def build(self, path) -> str:
        for name in self.steps():
            getattr(self, name)()
        return self.w.save(path)


def work_pdf(path, kind: str = "course") -> str:
    """A correct work (a course work by default) as a PDF made by a text editor."""
    return Work(kind).build(path)
