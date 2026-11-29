"""The vocabulary of the index: the marks of the heads and of the references (``HEAD``,
``REFERENCES``…), the patterns that recognize a structural element, an appendix, a number
in a text — and the ``Unit``, a paragraph on a page as the indexes hold it.
"""
from __future__ import annotations

import re
import unicodedata
from collections import Counter
from dataclasses import dataclass, field

from ..model import Block, IMG
from ..pagesheet import monospaced
from ..spec import load
from ..textutil import (CAPTION_SEPS, FIG_REF, NUM, SECTION_PREFIXED, STRUCTS, TAB_REF,
                        code_shape, flat, is_mono, strip_end_dots)


NUMBERED = re.compile(r"^(?P<num>\d+(?:\.\d+)*)(?P<dot>\.)?\s+(?P<rest>\S.*)$", re.S)
CAPS = re.compile(r"^[^a-zа-яё]*[A-ZА-ЯЁ]{3,}")                     # begins with capital letters and nothing small
FORMULA_NUMBER = re.compile(r"^\s*\((?P<num>\d+(?:\.\d+)*)\)\s*$")
FORMULA_REF = re.compile(r"(?:формул\w*|уравнен\w*|выражени\w*|зависимост\w*|соотношени\w*)\s*\(?\s*("
                         + NUM + r")\)?", re.I)
# «приложении А», «приложение 2»: a capital letter or a number on its own — not the first letter
# of the next word, not the prepositions «в», «с», «к», «и»
APPENDIX_REF = re.compile(r"приложени\w*\s+(?:к\s+)?\(?\s*((?-i:[А-ЯЁA-Z])(?![а-яёa-zА-ЯЁA-Z])|\d+(?!\d))", re.I)
APPENDIX_HEAD = re.compile(r"^(?:ПРИЛОЖЕНИЕ|Приложение)\s+([А-ЯЁA-Z]|\d+)(?=[\s(.:]+|$)(.*)$", re.S)
AUTO_NUMBER = re.compile(r"\d+(?:\.\d+)*[.)]?")
# a sheet of the blank — the title sheet, a review, an assignment — begins with the head of the blank
FORM_HEAD = re.compile(r"^(?:МИНИСТЕРСТВО|ФЕДЕРАЛЬНОЕ (?:ГОСУДАРСТВЕННОЕ|АГЕНТСТВО|МИНИСТЕРСТВО)|АДМИНИСТРАЦИЯ|ПРАВИТЕЛЬСТВО)\b")
WORD = re.compile(r"[^\W_]+", re.UNICODE)
AFTER_NUMBER = re.compile(r"^\s*[А-ЯЁA-Z]?\d+(?:\.\d+)*\.?(?P<gap>[\u00a0\t ]+)")
LEADER_DOTS = re.compile(r"[.…·]{2,}")
# how a reference in the text names what it refers to
REFERENCES = (("рисунок", FIG_REF), ("таблица", TAB_REF), ("приложение", APPENDIX_REF), ("формула", FORMULA_REF))
# what follows a reference and names more: «рисунках 10-13», «рис. 11, 12», «таблицах 5, 6 и 7»
MORE_NUMBERS = re.compile(r"\s*(?:[–—-]\s*(" + NUM + r")|[,;]\s*(" + NUM + r")(?:\s*(?:и|или)\s*(" + NUM + r"))?)")
GROUPED = ("рисунок", "таблица")
SHORT_WORD = ("рис", "табл")
HEAD = ("struct", "appendix", "heading")            # what opens a part of the work
TERMS = ("термины и определения", "перечень сокращений и обозначений")   # the lists that go alphabetically
NAMED = ("caption", "cont", "formula", "source")    # what carries a number of its own
OBJECT_WORD = {"рисунок": "рисунок", "таблица": "таблицу", "приложение": "приложение",
               "формула": "формулу", "источник": "источник"}


def _led(text: str) -> bool:
    """Whether an entry of the contents read whole still has a leader in its title: it is two
    entries glued into one line."""
    return bool(LEADER_DOTS.search(text) or "\t" in text)


def numbers_after(tail: str, first: str) -> list[tuple[str, int]]:
    """The numbers a reference goes on with — a range («10-13»: all of them) or a list («11, 12,
    13») — as ``[(number, how much of the text it takes)]``; nothing when the reference stands
    alone. ``tail`` is the text after it, ``first`` the number it names itself."""
    out: list[tuple[str, int]] = []
    at, before = 0, first
    while True:
        got = MORE_NUMBERS.match(tail, at)
        if not got:
            return out
        if got.group(1) and not (before.isdigit() and got.group(1).isdigit()):
            return out                      # «5 - сравнение»: a dash, not a range
        at = got.end()
        if got.group(1):
            out += [(str(n), at) for n in range(int(before) + 1, int(got.group(1)) + 1)]
            before = got.group(1)
        else:
            before = got.group(2)
            out.append((before, at))
            if got.group(3):
                before = got.group(3)
                out.append((before, at))


def key(text: str) -> str:
    """Text reduced to letters and digits: what the contents says and what the page shows
    compare equal whatever their spaces and dashes."""
    return "".join(k.upper() for k in WORD.findall(unicodedata.normalize("NFKC", text)))


def cell(text: str) -> str:
    return text.replace("|", "¦")


def kinds() -> list[tuple[str, tuple[str, ...], str]]:
    """(kind, how the title sheet names the work, what it is called) of every kind the rules
    know — read from the specification."""
    return [(kind, tuple(info.get("detect") or ()), info.get("label") or kind)
            for kind, info in load()["kinds"].items() if info.get("detect")]


def struct_name(text: str) -> tuple[str, str | None, str | None] | None:
    """(name GOST gives the part, the alias typed instead of it — «ОГЛАВЛЕНИЕ», «ВЫВОДЫ» —,
    the number somebody put on the part) of a structural element — «СОДЕРЖАНИЕ»,
    «ВВЕДЕНИЕ»… — or None."""
    bare = flat(strip_end_dots(text))
    if len(bare) > 80:
        return None
    number = None
    m = NUMBERED.match(bare)
    if m:
        bare, number = m["rest"], m["num"]
    for canonical, pattern, _proper in STRUCTS:
        if pattern.match(bare):
            return canonical, bare if bare != canonical else None, number
    return None


def appendix(text: str) -> dict | None:
    """{letter, status, title} of «ПРИЛОЖЕНИЕ А (обязательное). Заголовок», or None."""
    if len(text) > 200:
        return None
    m = APPENDIX_HEAD.match(text)
    if not m:
        return None
    rest = m.group(2).strip()
    status = None
    st = re.match(r"^\(([^)]{1,30})\)\s*", rest)
    if st:
        status, rest = st.group(1), rest[st.end():]
    return {"letter": m.group(1).upper(), "status": status,
            "title": rest.lstrip(CAPTION_SEPS).strip(" .") or None}


def number_in(text: str) -> tuple[str, str, bool] | None:
    """(number, rest, whether a dot closes the number) of «2.1 Название», «2.1. Название»,
    «А.2 Название»; else None."""
    m = NUMBERED.match(text)
    if m and not (m["dot"] and text.endswith(".")):
        return m["num"], m["rest"].strip(), bool(m["dot"])
    m = SECTION_PREFIXED.match(text)
    if m and not text.endswith("."):
        return m.group(1), m.group(2).strip(), False
    return None


@dataclass
class Unit:
    """A paragraph on a page: of the file when the work has one, else as the page layer shows it."""
    page: int
    para: int                   # its number in the passport of the page (¶)
    rows: list[int]
    lines: list[str]            # the text of its rows, whole
    info: dict                  # its rows as the passport of the page describes them
    text: str                   # as it reads
    typed: str                  # the text of the file with its spaces as typed; "" for a PDF alone
    block: Block | None
    docx: int | None
    empty: bool
    cell: list | None
    opens: bool                 # its first row is the first text row of the page
    sheet: dict                 # the paragraph as the passport of the page keeps it
    doc_is_file: bool = False   # ``block`` is a paragraph of a Word file
    marks: dict = field(default_factory=dict)
    words: list[str] = field(default_factory=list)     # what the indexes say of it
    path: str = ""

    @property
    def top(self) -> int | None:
        return min(self.rows) if self.rows else None

    @property
    def in_table(self) -> bool:
        """Its rows lie in a table. The page decides: when it shows a table here, the file may
        only agree; when it shows none, the file's «table» is a frame of one cell (students set
        listings in such frames) — on the sheet that is running text."""
        shown = [i.get("table") for i in self.info.values()]
        if shown:
            return any(shown)
        return bool(self.cell)

    @property
    def bottom(self) -> float:
        return max((self.info[n]["bottom"] for n in self.rows), default=0.0)

    def bold(self) -> float:
        """Share of its characters printed in bold."""
        if self.info:
            whole = sum(len(i["text"]) for i in self.info.values()) or 1
            return sum(i["bold"] * len(i["text"]) for i in self.info.values()) / whole
        if self.block is None:
            return 0.0
        whole = count = 0
        for seg in self.block.segs:
            n = len(seg.text.strip())
            if n and seg.text != IMG and not seg.field:
                whole += n
                count += n if seg.bold else 0
        return count / whole if whole else 0.0

    def face(self) -> str | None:
        """The face most of its characters are set in."""
        faces: Counter = Counter()
        for i in self.info.values():
            if i.get("font"):
                faces[i["font"]] += len(i["text"])
        if not faces and self.block is not None:
            for seg in self.block.segs:
                if seg.font and seg.text.strip() and seg.text != IMG:
                    faces[seg.font] += len(seg.text.strip())
        return faces.most_common(1)[0][0] if faces else None

    def size(self) -> float | None:
        """The size most of its characters are set in, in points."""
        sizes: Counter = Counter()
        for i in self.info.values():
            if i.get("size"):
                sizes[i["size"]] += len(i["text"])
        if not sizes and self.block is not None:
            for seg in self.block.segs:
                if seg.size and seg.text.strip() and seg.text != IMG:
                    sizes[seg.size] += len(seg.text.strip())
        return sizes.most_common(1)[0][0] if sizes else None

    def listing(self) -> bool:
        """Set in a monospaced face, or shaped like a line of a program."""
        face = self.face()
        if face and is_mono(face) or self.info and any(i.get("mono") for i in self.info.values()):
            return True
        if self.doc_is_file and self.block is not None and self.block.segs and monospaced(self.block):
            return True
        return len(self.text) <= 400 and bool(code_shape(self.text))
