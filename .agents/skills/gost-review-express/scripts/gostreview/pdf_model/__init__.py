"""PDF reader: builds the same document model from the pages of a PDF (PyMuPDF).

Nothing is declared in a PDF, so everything is measured here. Fonts and sizes
come from the text spans; a table is what PyMuPDF finds between ruled lines, or
a run of rows whose pieces keep their columns; paragraphs are guessed from
indents, line lengths and line pitch; page numbers are the digits that stand
alone at the top or the bottom of the page. The result is the same list of
blocks the DOCX reader produces, so what is read from the text does not know
the difference.

The package: the font families — ``fonts.py``; the line of the page and the vocabulary of the
layout — ``lines.py``; the pictures and the tables — ``tables.py``; the reader itself and
``open_pdf`` — ``reader.py``.
"""
from __future__ import annotations

from .fonts import FONT_TAIL, OPAQUE_FONT, font_family
from .lines import (A4, ALL_CAPS, BOLD, BOLD_FACE, CAPTION_NUMBERED, CAPTION_START, CM, COMPOUND,
                    DASH_START, FORMULA_NUMBER, HYPHENS, ITALIC, ITEM_NUMBER, LEADER_END,
                    LIST_START, MARKERS, MATH_FONT, MONO, NUMBER_END, PAGE_NUMBER, PROSE, SUP,
                    SOFT_IN_WORD, SOURCE_HEAD, UNIT_ONE, UNIT_START, _Line)
from .reader import BadPdf, NeedPyMuPDF, PdfReader, open_pdf
