"""The indexes of the whole work: what stands where, and what refers to what.

A page is checked one page at a time, but half of the rules are about the work as a whole:
whether the contents names the pages its parts begin on, whether every picture has a caption
and a reference to it, whether the numbers run in order, whether a heading closes its page.
Here the passports of all the pages are read together and joined. What looks like a heading,
a caption, an appendix or a source is collected — and only collected: it is «похоже на …», the
agent confirms it on the page. The entries of the contents are compared with the pages, the
references in the text are joined with what they name. Nothing is called a fault: the agent
gets the places and decides.

The indexes give every page back its due (``Index.for_page``): words about its paragraphs and
lines about its place in the work, which ``pagesheet.markdown`` adds to the passport of the
page — so that the one who checks a page need not read the whole work.

The package: the vocabulary of the index and the paragraph of it (``Unit``) — ``unit.py``; the
``Index`` that collects and joins — ``core.py``; the markdown of ``document.md`` —
``document_md.py``.
"""
from __future__ import annotations

from .document_md import Markdown
from .unit import (AFTER_NUMBER, APPENDIX_HEAD, APPENDIX_REF, AUTO_NUMBER, CAPS, FORM_HEAD,
                   FORMULA_NUMBER, FORMULA_REF, GROUPED, HEAD, LEADER_DOTS, MORE_NUMBERS, NAMED,
                   NUMBERED, OBJECT_WORD, REFERENCES, SHORT_WORD, TERMS, WORD, Unit, appendix,
                   cell, kinds, key, number_in, numbers_after, struct_name)
from ..pagesheet import num, shown
from .core import Index
