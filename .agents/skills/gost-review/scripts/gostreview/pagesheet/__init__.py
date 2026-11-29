"""The passport of a page: what stands on it and where, as the one who checks reads it.

The layout of the page is read off the rendered PDF (``Passports``): its rows with their text,
their indents and their faces, the pictures, the tables, the numbers of the pages — and, when
the work is a DOCX, the rows are agreed with the paragraphs of the file (``couple``). The
passport is written as ``passport/page-NN.md`` (``markdown``) and read back by the indexes of
the whole work.

The package: the line of the page and its vocabulary — ``lines.py``; the passports —
``passports.py``; the joining of the file with the page — ``couple.py``; the markdown —
``sheet_md.py``.
"""
from __future__ import annotations

from .couple import couple
from .lines import (ALIGN, BLACK, CELL, DIRECT, EDGE, INSERTED, LEADING, LEADER, LINE, MARK,
                    NAMED, PATIENCE, SIGNS, SUFFIX, TEXT, _flags, _share, colour, declared,
                    laid, line_height, lying, monospaced, num, para_notes, same_end,
                    same_start, shown, style_code, tighten)
from .passports import Passports, from_docx
from .sheet_md import markdown
