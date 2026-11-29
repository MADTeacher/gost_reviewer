"""Joining the paragraphs of the file with the blocks of the page (``couple``): two streams
of text walked together — a paragraph may run over several blocks, and several paragraphs
may stand in one block (the lines of a listing the page shows without borders). The hardest
algorithm of the package, kept apart from the passports so it can be tested alone.
"""
from __future__ import annotations

from collections import defaultdict
from typing import TYPE_CHECKING

from ..model import Block
from .lines import MARK, PATIENCE, same_end, same_start, tighten

if TYPE_CHECKING:
    from .passports import Passports


def couple(pp: Passports, page: int, owner: dict[int, list[int]], made: dict[int, dict]
        ) -> list[tuple[Block | None, list[int], bool]]:
    """For every paragraph of the file on the page — the rows of the page it takes, as
    (paragraph, rows, whether the paragraph began on the page before), in the order of the
    file; the rows the file does not know come as (None, rows, False) where they stand.

    The texts of the file and of the page are read as two streams and walked together:
    while they read the same, the paragraph and the block of the page that are being read
    share the rows — a paragraph may run over several blocks, and several paragraphs may
    stand in one block (the lines of a listing the page shows without borders). Where the
    streams diverge, the block that fits is looked for a few blocks ahead on either side
    (the cells of a row come in another order than the file has them). What finds no pair
    is said so: a paragraph of the file with no row is hidden or drawn elsewhere, rows
    with no paragraph belong to a header, a text box or a footnote.
    """
    def fits(short: str, other: str) -> bool:
        """``short`` is ``other`` or the beginning of it. Three letters at least, or every
        second word would fit every first one; two signs are enough in a listing and for
        a number («20» may begin «2025»)."""
        least = 3 if short.startswith(MARK) else 2 if short.isdigit() else 3
        return short == other or len(short) >= least and other.startswith(short)

    def ahead(keys: list[str], order: list[int], other: str) -> int | None:
        """How far ahead in ``order`` the next block lies whose text fits ``other``."""
        for test in (lambda key: key == other, lambda key: fits(key, other) or fits(other, key)):
            for k in range(1, 8):
                if k >= len(order):
                    break
                if test(keys[order[k]]):
                    return k
        return None

    def body(key: str) -> str:
        """The key without its mark: texts are joined and cut by their bodies."""
        return key.removeprefix(MARK)

    def mark(key: str) -> str:
        """The mark of a key: a text cut out of it keeps the kind of its text."""
        return MARK if key.startswith(MARK) else ""

    own = [b for b in pp.docx_by_page.get(page, ()) if b.visible]
    pairs = [(b, owner[b.idx]) for b in pp.layout_by_page.get(page, ()) if owner.get(b.idx)]
    # the end of a paragraph that began on the page before: its lines are part of the block
    # of that page, and they are the first thing this page shows
    pairs[:0] = sorted([(pp.layout.blocks[idx], rows) for idx, rows in owner.items()
                        if rows and pp.layout.blocks[idx].page < page], key=lambda p: min(p[1]))
    seen = [pp._page_key(block, page) for block, _rows in pairs]
    # what the page before left without an end. The paragraph whose text goes on begins
    # the page; the paragraphs that found no rows there follow it — they stand at the top
    # of this page, the file only could not tell the pages apart
    opening = "".join(body(key) for key in seen[:3])
    last = pp.walked.get(page - 1, ())
    open_: list[tuple[Block, str, bool]] = [
        (block, left, part) for block, _key, left, part in last if left is not None]
    cut = next((n for n in range(len(open_) - 1, -1, -1) if open_[n][2]), None)
    if cut is not None:
        tail = open_[cut:]             # the paragraph that goes on and what follows it in the file
    else:
        tail = []
        for block, _key, left, part in reversed(last):   # the last paragraphs of the page before
            if left is None:
                break
            tail.append((block, left, part))
        tail.reverse()

    def leads(*rest: str) -> bool:
        """The texts, one after another, begin the page."""
        text = "".join(body(part) for part in rest)
        return bool(opening) and len(text) >= 12 and (opening.startswith(text) or text.startswith(opening))

    head: list[tuple[Block, str, bool]] = []
    for start in range(len(tail)):
        end = start
        while end + 1 < len(tail) and leads(*(rest for _b, rest, _p in tail[start:end + 2])):
            end += 1
        if leads(*(rest for _b, rest, _p in tail[start:end + 1])):
            head = tail[start:end + 1]
            head[0] = (head[0][0], head[0][1], start == 0 and head[0][2])
            break
    docx = [block for block, _rest, _part in head] + own
    mine = [rest for _block, rest, _part in head] + [pp._keys(block) for block in own]
    goes = [part for _block, _rest, part in head] + [False] * len(own)
    di = list(range(len(docx)))
    lj = list(range(len(pairs)))
    read: dict[int, int] = defaultdict(int)                 # characters of a paragraph read on the page
    inside: dict[int, list[int]] = defaultdict(list)        # the paragraphs standing in a block
    share: dict[tuple[int, int], int] = defaultdict(int)    # characters a paragraph has in a block
    age: dict[int, int] = defaultdict(int)                  # how long a head has waited for its pair

    def took(i: int, j: int, n: int) -> None:
        read[i] += n
        share[i, j] += n
        if not inside[j] or inside[j][-1] != i:
            inside[j].append(i)

    while di and lj:
        i, j = di[0], lj[0]
        at_i = at_j = 0                  # how far the paragraph and the block are read
        while True:
            text, here = body(mine[i])[at_i:], body(seen[j])[at_j:]
            same = len(text) if text == here else 0
            if not same and text.startswith(here):
                same = len(here)
            elif not same and here.startswith(text):
                same = len(text)
            if not same:
                break                   # the texts diverge
            took(i, j, same)
            at_i += same
            at_j += same
            if same == len(here) and lj:
                lj.pop(0)
                at_j, j = 0, lj[0] if lj else j
            if same == len(text) and di:
                di.pop(0)
                at_i, i = 0, di[0] if di else i
            if not (di and lj):
                break
        if not (di and lj):
            break
        # the texts diverge: the block that fits is looked for a few blocks ahead and
        # brought here — the paragraph of the file waits for its own block (the cells of
        # a row come in another order than the file has them)
        text, here = body(mine[i])[at_i:], body(seen[j])[at_j:]
        step, skip = ahead(mine, di, mark(seen[j]) + here), ahead(seen, lj, mark(mine[i]) + text)
        same = same_start(text, here)
        if step is not None and (skip is None or step <= skip):
            di.insert(0, di.pop(step))
            age[i] += 1
        elif skip is not None:
            lj.insert(0, lj.pop(skip))
            age[j] += 1
        elif same >= (4 if mine[i].startswith(MARK) else 8) \
                and min(len(text), len(here)) == same + same_end(text, here) \
                and abs(len(text) - len(here)) <= 12:
            # the same text, but the page does not give back a sign of it (a character of
            # a font it cannot read)
            read[i] = max(read[i], len(text))
            took(i, j, len(here))
            di.pop(0)
            lj.pop(0)
        else:
            # no pair near: the one that has waited longest or is shorter is left alone —
            # a paragraph of the file that the page does not show here, or rows that the
            # file does not know
            if age[i] >= PATIENCE or (age[j] < PATIENCE and len(text) <= len(here)):
                di.pop(0)
            else:
                lj.pop(0)
    state = []
    for k in range(len(docx)):
        rest = body(mine[k])[read[k]:]
        state.append((docx[k], mine[k], None if read[k] and not rest else mark(mine[k]) + rest,
                      bool(read[k] and rest)))
    pp.walked[page] = state
    rows: dict[int, list[int]] = defaultdict(list)
    for j, who in sorted(inside.items()):
        whole = pairs[j][1]
        if len(who) == 1:
            rows[who[0]].extend(whole)
            continue
        # the rows of the block are divided among its paragraphs by the length of the texts
        tight = seen[j].startswith(MARK)
        marks, upto = [], 0
        for n in whole:
            upto += len(tighten(made[n]["text"]) if tight else pp._key(made[n]["text"]))
            marks.append(upto)
        scale = sum(share[i, j] for i in who) / max(upto, 1)
        marks = [round(n * scale) for n in marks]
        want, upto, at = [], 0, 0
        for i in who:
            upto += share[i, j]
            want.append(upto)
        ends = []
        for stop in want:
            while at + 1 < len(whole) and marks[at] < stop:
                at += 1
            ends.append(at)
        begin = 0
        for i, end in zip(who, ends):
            if end < begin:
                rows[i].append(whole[begin - 1])        # its text ends in the row taken before
                continue
            rows[i].extend(whole[begin:end + 1])
            begin = end + 1
        rows[who[-1]].extend(whole[begin:])
    out: list[tuple[Block | None, list[int], bool]] = [
        (docx[k], sorted(rows[k]), goes[k]) for k in range(len(head)) if rows[k]]
    place = {block.idx: len(head) + k for k, block in enumerate(own)}
    out += [(block, sorted(rows[place[block.idx]]), False) if block.idx in place else (block, [], False)
            for block in pp.docx_by_page.get(page, ())]
    for j in (j for j in range(len(pairs)) if j not in inside):
        here = pairs[j][1]
        at = next((n for n, pair in enumerate(out) if pair[1] and min(pair[1]) > min(here)), len(out))
        out.insert(at, (None, here, False))
    return out
