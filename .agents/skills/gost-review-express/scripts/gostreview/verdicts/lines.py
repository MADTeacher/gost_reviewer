"""The decision and its container: one ``Line`` is one decision as the journal keeps it —
with its status, its words and the place it speaks of; ``Verdicts`` gathers what the code
decided, what it left to the one who looks, and what it could not.
"""
from __future__ import annotations

import re
from dataclasses import dataclass, field


OK, DOUBT, NA, UNVERIFIED, FINDING = "ok", "doubt", "na", "unverified", "finding"


SAID = {OK: "в порядке", DOUBT: "под вопросом", NA: "неприменимо", UNVERIFIED: "не проверено"}


KIND_WORD = {"thesis": "ВКР", "course": "курсовая", "practice": "практическая", "lab": "лабораторная"}


def clean(text: str) -> str:
    """A word of a journal line: no bars (they part a finding) and no line breaks."""
    return (text or "").replace("|", "¦").replace("\n", " ").strip()


@dataclass
class Line:
    """One decision as the journal keeps it. ``page`` None — of the whole work; the ``where`` of
    a finding is its place: «стр. 12» — a row — in the block of a page, «с. 3–7» — pages — or
    «вся работа» in the block of the whole work."""
    page: int | None
    rule: str
    status: str
    words: str
    where: str = ""
    quote: str | None = None

    def text(self) -> str:
        if self.status == FINDING:
            parts = [self.rule, clean(self.where) or ("вся работа" if self.page is None
                                                      else f"стр. {self.page}"), clean(self.words)]
            if self.quote:
                parts.append(f"«{clean(self.quote)}»")
            return "замечание: " + " | ".join(parts)
        words = clean(self.words) or "экспресс"
        if not re.match(r"[А-ЯЁа-яёA-Za-z(«]", words):
            words = "лист " + words       # a decision never begins with a number: the journal
        return f"{SAID[self.status]}: {self.rule} — {words}"    # would read it as a rule number


@dataclass
class Verdicts:
    """What the code decided, what it left to the one who looks, and what it could not."""
    kind: str | None
    kind_how: str
    lines: list[Line] = field(default_factory=list)
    agent_pages: dict[int, list[str]] = field(default_factory=dict)   # page → the rules the eye decides
    agent_whole: list[str] = field(default_factory=list)              # the same, of the whole work
    warnings: list[str] = field(default_factory=list)                 # of the code itself, not of the work

    def of_page(self, page: int) -> list[Line]:
        return [one for one in self.lines if one.page == page]

    @property
    def whole(self) -> list[Line]:
        return [one for one in self.lines if one.page is None]

    @property
    def doubts(self) -> list[Line]:
        return [one for one in self.lines if one.status == DOUBT]
