"""Joining the model of a DOCX to the pages of its rendering.

A DOCX keeps no page numbers: where a paragraph, a heading or a table lands is
decided when Word lays the document out. When the DOCX has been rendered to PDF
(:mod:`render`), the PDF tells the pages: every block of the DOCX is looked up
in the text of the pages and gets the page it stands on. The model of the pages
itself becomes the layout layer of the document, so what needs real pages (a
picture beyond the margins, a table carried over…) is measured as for a PDF.
"""
from __future__ import annotations

import re
import unicodedata
from bisect import bisect_right
from collections import Counter

from .model import IMG, Block, Document
from .textutil import CAPTION_HEAD, TOC_ENTRY, TOC_LEADER

_NOT_WORD = re.compile(r"[\W_]+", re.UNICODE)
PAGE_ONLY = re.compile(r"\d{1,3}")
CONTENTS = {"СОДЕРЖАНИЕ", "ОГЛАВЛЕНИЕ"}      # the heading after which the lines are entries
MIN_KEY = 6          # shorter texts («1», «да») take the page of the block before them
FAR_KEY = 20         # so long a text is looked for on any page that follows; shorter ones only nearby
NEEDLE = 60          # with so many first characters a text is looked for; the rest may be broken in the page


def shown(block: Block) -> str:
    """Text as it looks on the page (CAPS applied, markers added), without pictures and line breaks."""
    return " ".join(block.rtext.replace(IMG, "").split())


def _key(text: str) -> str:
    """Text reduced to letters and digits: spaces, dashes of hyphenation and punctuation do not count."""
    return _NOT_WORD.sub("", unicodedata.normalize("NFKC", text.upper()))


def _entry(block: Block) -> bool:
    """A line of the contents: a text, a leader and a page number — «Введение……5», «1.2 Название<TAB>12»;
    or a leader and nothing that was read after it."""
    text = shown(block)
    found = TOC_ENTRY.match(text)
    if found and 2 <= len(found["text"].strip()) <= 150:
        return True
    loose = TOC_LEADER.match(text)
    return bool(loose and len(loose["text"].strip()) >= 2)


def _contents(blocks: list[Block], running: set[str] = frozenset()) -> set[int]:
    """The blocks that are entries of the contents: those the file flags as such (``in_toc`` — a TOC
    field), and — for a contents typed by hand or read from a PDF — the lines that are entries,
    from the heading «СОДЕРЖАНИЕ» up to the first line of text that is not one. A page number
    or a running head (``running``) between the lines does not end the contents."""
    out: set[int] = set()
    open_ = False
    for block in blocks:
        if not block.visible or block.in_table:
            continue
        if block.in_toc:
            out.add(block.idx)
            continue
        key = _key(shown(block))
        if PAGE_ONLY.fullmatch(key) or key in running:
            continue
        if open_:
            if _entry(block):
                out.add(block.idx)
                continue
            open_ = False
        if key in CONTENTS:
            open_ = True
    return out


class _Corpus:
    """The text of every page as it is searched, built of the blocks of the pages that are given to
    it. ``running`` — the keys of the running heads: the one at the top of a page is left out when
    the place where the text of the page begins is looked for — the heading that repeats it further
    down the page is the heading."""

    def __init__(self, blocks, running: set[str]):
        self.texts: dict[int, str] = {}                      # page -> its text as one line of keys
        self.starts: dict[int, list[tuple[int, int]]] = {}   # page -> [(offset, block idx)]: where every text begins
        self.ends: dict[int, set[int]] = {}                  # page -> offsets where a paragraph of the page ends
        self.head_at: dict[int, int] = {}                    # page -> where its text begins that is not a running head
        tops: dict[int, set[str]] = {}                       # page -> the running heads already left out at its top
        for block in blocks:
            key = _key(shown(block)) if block.visible else ""
            if not key:
                continue
            text = self.texts.get(block.page, "")
            if block.page not in self.head_at:
                left = tops.setdefault(block.page, set())
                if key in running and key not in left:
                    left.add(key)
                elif not PAGE_ONLY.fullmatch(key):
                    self.head_at[block.page] = len(text)
            self.starts.setdefault(block.page, []).append((len(text), block.idx))
            self.texts[block.page] = text + key
            self.ends.setdefault(block.page, set()).add(len(text) + len(key))


class _Place:
    """Where the last block found stands on the page it was found on — in one corpus."""

    def __init__(self):
        self.page, self.at = 0, -1

    def remember(self, page: int, at: int) -> None:
        self.page, self.at = page, at

    def offset(self, page: int) -> int:
        return self.at if self.page == page else -1


def _only_place(needle: str, corpus: _Corpus, aligned: bool) -> list[int] | None:
    """[page, offset] of a text that stands on the pages once; None when it is nowhere or in several places.

    A short text counts only where a paragraph of the page ends with it: «СОДЕРЖАНИЕ» is the heading,
    «Содержание работы — …» a line of the assignment sheet that happens to begin with the same word.
    """
    if sum(text.count(needle) for text in corpus.texts.values()) != 1:
        return None
    for page, text in corpus.texts.items():
        at = text.find(needle, corpus.head_at.get(page, 0))
        if at >= 0:
            return [page, at] if not aligned or at + len(needle) in corpus.ends[page] else None
    return None                    # the only place is a running head above the text of the page


def _in_order(places: dict[int, list[int]]) -> set[int]:
    """Blocks whose places do not grow from block to block: on pages they are, but not in this order.

    The pages of the anchors must not decrease along the document — a table set to float, a text
    box and the like come off a page in another order than the file keeps them. The longest
    non-decreasing run of pages is taken for the anchors; the rest are looked for as any other block.
    """
    order = sorted(places)
    tails: list[int] = []          # the smallest page a run of length k + 1 ends with
    last: list[int] = []           # for each length: the position in ``order`` the run ends at
    prev: list[int] = []
    for pos, idx in enumerate(order):
        page = places[idx][0]
        k = bisect_right(tails, page)
        if k == len(tails):
            tails.append(page)
            last.append(pos)
        else:
            tails[k] = page
            last[k] = pos
        prev.append(last[k - 1] if k else -1)
    stray = set(order)
    pos = last[-1] if last else -1
    while pos >= 0:
        stray.discard(order[pos])
        pos = prev[pos]
    return stray


def _owner(starts: list[tuple[int, int]], where: int) -> int | None:
    """The block of the pages whose text covers the offset ``where``: [(offset, block idx), …]."""
    owner = None
    for start, idx in starts:
        if start > where:
            break
        owner = idx
    return owner


def attach(doc: Document, layout: Document) -> int:
    """Gives the blocks of ``doc`` the pages they occupy in ``layout``; returns how many were found.

    ``layout`` is the model of the rendered pages. It is stored as
    the layout layer of ``doc``, and its page count becomes the page count of ``doc``.

    The blocks that stand on the pages once — and once in the file — are anchors:
    their page is known, and they must not decrease along the document. Every
    other block is looked for from the page of the block before it up to the page
    of the next anchor, and in order on the page: the same short line of a listing
    is met on many pages, and it must not carry the blocks after it ahead of the
    next heading.

    The entries of the contents are apart from the rest: the contents repeats every
    heading, so the headings are looked for in the pages without its lines, and the
    entries themselves in their lines only. A short text (a heading, a caption)
    must end where a paragraph of the page ends: «СОДЕРЖАНИЕ» is the heading,
    «Содержание работы — …» a line of the assignment sheet that happens to begin
    with the same word.
    """
    running: set[str] = set()
    if doc.docx is not None:
        for sec in doc.docx.sections:
            for value in (sec.header_text, sec.footer_text, sec.first_footer_text):
                if value:
                    running.add(_key(value))
    mine, theirs = _contents(doc.blocks), _contents(layout.blocks, running)
    whole = _Corpus((b for b in layout.blocks if b.idx not in theirs), running)
    listed = _Corpus((b for b in layout.blocks if b.idx in theirs), running)

    keys = [_key(shown(b)) if b.visible else "" for b in doc.blocks]
    wanted = Counter(key[:NEEDLE] for block, key in zip(doc.blocks, keys)
                     if len(key) >= MIN_KEY and block.idx not in mine)
    places: dict[int, list[int]] = {}       # block -> [page, offset] of the anchors
    for block, key in zip(doc.blocks, keys):
        if len(key) >= MIN_KEY and block.idx not in mine and wanted[key[:NEEDLE]] == 1:
            place = _only_place(key[:NEEDLE], whole, len(key) < FAR_KEY)
            if place:
                places[block.idx] = place
    for idx in _in_order(places):
        del places[idx]
    kept = sorted(places)

    def locate(corpus: _Corpus, key: str, current: int, at: int, whole_text: bool,
               lo: int, hi: int) -> tuple[int, int]:
        """(page, offset) where ``key`` is found near ``current``; (0, -1) when it is nowhere.

        ``at``: where the block before stands on ``current`` — the text is looked for from there.
        ``whole_text``: the text is short enough to be one paragraph of the page. A match that ends
        where a paragraph of the page ends is taken over the nearest match — but only on the page
        of the nearest match or the page after it.
        """
        near = [page for page in (current, current + 1, current - 1, current + 2, current + 3)
                if page in corpus.texts and lo <= page <= hi]
        rest = [page for page in sorted(corpus.texts) if lo <= page <= hi and page not in near]

        def search(aligned: bool, upto: int | None = None) -> tuple[int, int]:
            for page in near + rest:
                if upto is not None and page > upto:
                    continue
                start = corpus.head_at.get(page, 0)   # a running head is not where the heading stands
                if page == current and at > start:
                    start = at + 1                   # the block stands after the one before it
                for needle in (key[:NEEDLE], key[:25], key[-25:]):
                    if len(needle) < MIN_KEY:
                        continue
                    found = corpus.texts[page].find(needle, start)
                    # a text as short as «Паспорт» is met on many pages: it is looked for
                    # on the page of the block before it and on the next one only
                    if found < 0 or (page not in (current, current + 1) and len(needle) < FAR_KEY):
                        continue
                    if not aligned or needle == key and found + len(key) in corpus.ends[page]:
                        return page, found
            return 0, -1

        loose = search(False)
        if not whole_text or loose[1] < 0:
            return loose
        tight = search(True, upto=loose[0] + 1)
        return tight if tight[1] >= 0 else loose

    opens: set[int] = set()              # blocks whose text is the first on their page
    opened: set[int] = set()             # pages whose first text has been claimed
    current = 1
    counted = 1                          # the page the file itself counts for the last block
    last = {False: _Place(), True: _Place()}   # where the last block found stands — apart for the entries
    number = 0                           # how many anchors have been passed
    for block, key in zip(doc.blocks, keys):
        entry = block.idx in mine
        if block.idx in places:
            page, where = places[block.idx]
            # the anchor knows its page; the file may count a hard break before it all the same
            if block.page is not None and block.page > counted:
                counted = block.page
        else:
            before = places[kept[number - 1]][0] if number else 1
            after = places[kept[number]][0] if number < len(kept) else layout.pages
            # the file counts a page for every hard break: such a block stands at least as many pages
            # further than the file says. The header lines of the assignment sheet are not the header
            # lines of the title sheet, whatever they read.
            if block.page is not None and block.page > counted:
                current = min(current + block.page - counted, after)
                for place in last.values():
                    place.at = -1
                counted = block.page
            page, where = (locate(listed if entry else whole, key, current, last[entry].offset(current),
                                  len(key) <= NEEDLE, before, after)
                           if len(key) >= MIN_KEY else (0, -1))
            if where < 0:
                # a short text, hidden text, a text box, a field whose result differs: it is where
                # the block before it is
                block.page = current
                continue
        corpus = listed if entry else whole
        block.page, block.page_exact, block.found = page, True, True
        block.layout_idx = _owner(corpus.starts.get(page, ()), where)
        # a text as short as «Паспорт» or «Числовой» is met on many pages: it takes the search
        # at most one page ahead
        current = page if len(key) >= FAR_KEY or block.idx in places else min(page, current + 1)
        last[entry].remember(page, where if current == page else -1)
        if not entry and where == corpus.head_at.get(page) and page not in opened:
            opens.add(block.idx)
            opened.add(page)
        if number < len(kept) and kept[number] == block.idx:
            number += 1
    for block in doc.blocks:
        block.starts_page = True if block.idx in opens else None
        # the page of a block that was not found is that of the block before it — still a real page
        block.page_exact = block.page is not None
        if block.page is not None and block.page > layout.pages:
            block.page = layout.pages
        if not block.found and block.images:
            # a picture alone on its line has no text to look for; its caption tells the page
            nxt = next((b for b in doc.blocks[block.idx + 1:] if b.visible), None)
            head = CAPTION_HEAD.match(nxt.rtext) if nxt is not None and nxt.found else None
            if head is not None and head["word"].upper().startswith("РИС"):
                block.page = nxt.page
    doc.facts["layout"] = layout
    doc.pdf = layout.pdf
    doc.pages, doc.pages_exact = layout.pages, True
    return sum(1 for b in doc.blocks if b.found)
