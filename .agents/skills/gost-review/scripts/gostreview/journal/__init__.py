"""The journal of the one who checked: what was looked at on every page and what was seen there.

The code measures and searches; the agent looks at every page — its passport and its picture — and
writes the journal; the code reads the journal back, sees that no page and no rule is left without
a word of it, and ``build_report`` assembles the report of the work from what is written there.

The journal lies in ``<work directory>/journal/``: one file per batch of pages and ``work.md`` for
the whole work. A file is Markdown written by hand:

    ## с. 9
    картинка: смотрел
    в порядке: PG-01, PG-02, PG-04–PG-08 — лист 21,0 × 29,7 см, поля 3 / 1,5 / 2 / 2
    замечание: FT-05 | стр. 3–12 | шаг строк 1,15 вместо 1,50
    под вопросом: FT-07 — у двух абзацев отступ 1,20, у остальных 1,25
    неприменимо: PG-08 — лист заполнен целиком
    не проверено: HD-14 — строки заголовка не разобрать
    заметка: перед заголовком две пустые строки

    ## вся работа
    вид работы: thesis
    замечание: TOC-03 | с. 4 | номера страниц отстают на два | «1.4 … 12»

A line that begins with ``#`` and is neither ``## с. N`` nor ``## вся работа`` is ignored (a title,
a note to oneself). The keys are known whatever their case; numbers of one group go as ranges
(``PG-04–PG-08``, ``PG-04..08``). The lines the skeleton writes — «Паспорт: …», «Что на листе: …»,
«Правила: …», «Смотреть: …», «Формат: …» — are remarks and are skipped; any other line without a
key is a mistake: a finding written without «замечание:» would be lost. What stands after the
list — «в порядке: PG-01 — лист 21 × 29,7 см» — is a word about the decision, not a number of
a rule: it is kept with the mark and lets the one who reads the journal check the «в порядке».

What is demanded of the journal (``load``): a block for every page of the work and one for the
whole work; for every page a word about its picture; every rule that is looked at on the page
spoken of — «в порядке», «замечание», «под вопросом», «неприменимо» or «не проверено». «Под
вопросом» is a word too: the one who checked looked and is not sure whether it is a violation —
the teacher decides; «заметка» is a remark outside the rules and speaks of no rule. What cannot be
checked in this work at all — the file is a PDF, the pages were not rendered, the picture was not
looked at — is not demanded: it goes to the report as «не проверено» with its reason.

A finding of a rule of the pages may be written once, in the block of the whole work — then its
place names the pages («стр. 9–12») or says «вся работа», and it counts on those pages. A finding
of a rule of the whole work may be written in the block of a page: it counts for the whole work.

The package: the journal as data — ``model.py``; the lines of a file are read by ``parse.py``;
the files the journal begins with are written by ``files.py``; the journals of a work directory
are weighed by ``load.py``.
"""
from __future__ import annotations

from .files import drop_problems, skeleton, write_problems, write_skeleton
from .load import load
from .model import (BATCH, DOUBT, FINDING, FORMAT, JOURNAL, NA, NO_PICTURES, OK, PROBLEMS, RANK,
                    SAID, SECTIONS, SHOWN, TRACES_SECTION, UNVERIFIED, WHOLE, WORK, Finding,
                    Journal, format_line, sections, short)
from .parse import (ALIKE, BARE_FINDING, CUT, DASH, EVERYWHERE, IDS, KEY_WORDS, KEYS,
                    LOOKED_WORDS, NEXT_DECISION, NEXT_FINDING, NEXT_RULE, PAGE_HEAD, REMARKS,
                    RULE, RULES_FIRST, SAID_PAGES, WORK_HEAD, because, parse, rules_in,
                    said_pages)
