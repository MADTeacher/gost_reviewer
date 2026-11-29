"""The journal as data: the files it is made of (``JOURNAL``, ``WORK``, ``PROBLEMS``), the
weights of the words about a rule and how a line may name them; the ``Finding`` and the
``Journal`` they gather into — and the vocabulary of the journal: ``short`` for a list of
rules, ``sections`` for the checklist sections of a page, ``format_line`` for the line of
the format at the top of a file.
"""
from __future__ import annotations

from dataclasses import dataclass, field

from ..rules_meta import places, trace_rule


JOURNAL = "journal"
WORK = "work.md"
PROBLEMS = "problems.txt"
SHOWN = 30                    # how many problems of a journal are printed; the rest are in the file
BATCH = 8                     # pages in one file: one batch for one who checks them
WHOLE = "вся работа"
OK, DOUBT, NA, UNVERIFIED, FINDING = "ok", "doubt", "na", "unverified", "finding"
RANK = {None: 0, OK: 1, DOUBT: 2, NA: 3, UNVERIFIED: 3, FINDING: 4}   # of two words about one rule the heavier stays
SAID = {OK: "в порядке", DOUBT: "под вопросом", NA: "неприменимо", UNVERIFIED: "не проверено"}     # as a line names it


SECTIONS = {                  # a place on a page → the sections of the checklist that tell of it
    "page": ("Каждый лист",), "blank": ("Каждый лист",), "number": ("Каждый лист",), "nonumber": ("Каждый лист",),
    "text": ("Каждый лист", "Текст листа"), "struct": ("Заголовки и части работы",),
    "layout": ("Каждый лист",),
    "heading": ("Заголовки и части работы",), "part": ("Заголовки и части работы",), "toc": ("Содержание",),
    "figure": ("Рисунки",), "figcap": ("Рисунки",), "table": ("Таблицы",), "formula": ("Формулы",),
    "appendix": ("Приложения",), "sources": ("Список использованных источников",),
    "listing": ("Перечисления, примечания, листинги, перечни",), "list": ("Перечисления, примечания, листинги, перечни",),
    "note": ("Перечисления, примечания, листинги, перечни",), "terms": ("Перечисления, примечания, листинги, перечни",),
    "code": ("Перечисления, примечания, листинги, перечни", "Приложения"),
    "title": ("Титульный лист (с. 1)",), "front": ("Другие листы до первой части работы",),
}
TRACES_SECTION = "Признаки набора — найдены поиском, решить на листе"
FORMAT = ("Формат: под заголовком листа — по строке на решение: «картинка: смотрел» или «картинка: не смотрел — "
          "причина»; «в порядке: ID, ID (— чем подтверждено)»; «замечание: ID | где (стр. N, ¶N) | что не так | «цитата»»; "
          "«под вопросом: ID — что смущает» (смотрели, но не уверены — решает преподаватель); "
          "«неприменимо: ID — причина»; «не проверено: ID — причина»; «заметка: …» (наблюдение вне правил). "
          "Каждое правило из строки «Правила:» должно быть названо хоть раз.")
NO_PICTURES = "«картинка: смотрел» или «картинка: не смотрел — причина»; "     # what the format says of a picture


def format_line(pictures: bool = True) -> str:
    """The line of the format at the top of a journal file — without the picture, when none was built."""
    return FORMAT if pictures else FORMAT.replace(NO_PICTURES, "")


@dataclass
class Finding:
    rule: str
    where: str                 # as written: «стр. 4–9», «с. 5», «вся работа»
    what: str
    quote: str | None
    page: int | None           # None — said of the whole work
    at: str                    # journal/<file>:<line>


@dataclass
class Journal:
    """The journals of one work as they were read. ``marks``: (page, rule) → how the rule stands
    on the page — ``ok``, ``na``, ``unverified`` or ``finding``; page ``None`` is the whole work.
    ``problems`` is empty when the journal is complete and does not contradict itself."""
    pages: list[int]
    rendered: bool
    kind: str | None = None
    kind_source: str = ""
    looked: dict[int, bool] = field(default_factory=dict)                    # page → its picture was looked at
    why_not: dict[int, str] = field(default_factory=dict)                    # page → why it was not
    marks: dict[tuple[int | None, str], str] = field(default_factory=dict)
    reasons: dict[tuple[int | None, str], str] = field(default_factory=dict)  # of na, unverified and doubt — and
    #                                                                    of ok, when the one who checked wrote what confirms it
    doubts: list[tuple[int | None, str, str, str]] = field(default_factory=list)   # (page, rule, what is doubted, where written)
    findings: list[Finding] = field(default_factory=list)
    notes: list[tuple[int | None, str, str]] = field(default_factory=list)     # (page, text, where written)
    problems: list[str] = field(default_factory=list)

    def mark(self, page: int | None, rule: str, status: str, reason: str = "") -> None:
        """Writes down how ``rule`` stands on ``page``; of two words about one rule the heavier stays."""
        if RANK[status] >= RANK.get(self.marks.get((page, rule)), 0):
            self.marks[(page, rule)] = status
        if reason:
            self.reasons[(page, rule)] = reason

    def status(self, page: int | None, rule: str) -> str | None:
        return self.marks.get((page, rule))

    def with_status(self, status: str) -> dict[str, list[int | None]]:
        """{rule: [pages where it stands so]} — the whole work (``None``) included."""
        out: dict[str, list[int | None]] = {}
        for (page, rule), value in self.marks.items():
            if value == status:
                out.setdefault(rule, []).append(page)
        return out


def short(rules) -> str:
    """``PG-01, PG-02, PG-04–PG-08``: the rules of one group that follow each other go as a range
    (three and more; two are named)."""
    groups: dict[str, list[int]] = {}
    for rule in rules:
        group, number = rule.split("-")
        groups.setdefault(group, []).append(int(number))
    out = []
    for group, numbers in groups.items():
        numbers = sorted(set(numbers))
        start = previous = numbers[0]
        for number in numbers[1:] + [None]:
            if number is not None and number == previous + 1:
                previous = number
                continue
            if previous - start >= 2:
                out.append(f"{group}-{start:02d}–{group}-{previous:02d}")
            else:
                out += [f"{group}-{n:02d}" for n in range(start, previous + 1)]
            if number is not None:
                start = previous = number
    return ", ".join(out)


def sections(profile: dict) -> list[str]:
    """The sections of the checklist that tell of this page."""
    names = []
    for place in places(profile):
        for name in SECTIONS[place]:
            if name not in names:
                names.append(name)
    if any(trace_rule(name) for name in profile.get("traces") or {}):
        names.append(TRACES_SECTION)
    return names
