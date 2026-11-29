"""Reading the lines of a journal file: the keys a line may begin with (``KEYS``), the heads
of the blocks and the marks of the rule lists (``PAGE_HEAD``, ``RULE``, ``RULES_FIRST``…).
``parse`` turns one file into entries; ``rules_in`` reads a list of rules; ``said_pages``
reads the pages a place names; ``because`` cuts the reason apart.
"""
from __future__ import annotations

import re

from .model import JOURNAL, WHOLE, short
from ..rules_meta import RULES


KEYS = {                      # how a key may be written → what it is
    "картинка": "picture", "смотрел": "picture", "смотрели": "picture",
    "в порядке": "ok", "порядке": "ok", "ok": "ok",
    "замечание": "finding", "замечания": "finding",
    "под вопросом": "doubt", "под вопрос": "doubt", "вопрос": "doubt", "сомнение": "doubt",
    "не уверен": "doubt", "не уверены": "doubt", "спорно": "doubt", "doubt": "doubt",
    "неприменимо": "na", "не применимо": "na", "na": "na",
    "не проверено": "unverified", "непроверено": "unverified", "не проверил": "unverified",
    "не проверила": "unverified", "не проверили": "unverified",
    "заметка": "note", "заметки": "note",
    "вид работы": "kind", "вид": "kind",
}
REMARKS = ("паспорт", "что на листе", "правила", "смотреть", "формат")     # of the skeleton; skipped
PAGE_HEAD = re.compile(r"^##\s*(?:с\.|стр\.|страница|лист)\s*(\d+)\s*$", re.I)
WORK_HEAD = re.compile(r"^##\s*(?:вся работа(?:\s+целиком)?|работа целиком|работа|вся)\s*$", re.I)
RULE = re.compile(r"^([A-Z]{2,3})[- ]?(\d{1,2})(?:\s*(?:–|—|-|\.\.)\s*(?:([A-Z]{2,3})[- ]?)?(\d{1,2}))?$")
# A rule or a list of them, as a line of the journal begins when the one who checks names the rules
# first: «PG-01, PG-02 — в порядке — формат A4» (a model weaker at following the format writes so)
IDS = r"[A-ZАВСЕНКМОРТХУ]{2,3}[-–]?\d{1,2}(?:\s*(?:,|;|–|—|-|\|)\s*(?:[A-ZАВСЕНКМОРТХУ]{2,3}[-–]?)?\d{1,2})*"
KEY_WORDS = r"в порядке|замечани[ея]|под вопросом|под вопрос|неприменимо|не проверено|не уверен[аи]?"
RULES_FIRST = re.compile(r"^(?P<ids>" + IDS + r")\s*(?:—|–|-|\|)\s*(?P<key>" + KEY_WORDS + r")\b"
                         r"(?:\s*[-—–:|]\s*(?P<rest>.*))?$", re.I)
# «в порядке: TTL-01 — бланк; TTL-02 — из document.md»: one line, several decisions
NEXT_DECISION = re.compile(r";\s*(?=[A-ZАВСЕНКМОРТХУ]{2,3}-\d{1,2}"
                           r"(?:\s*(?:,|–|-)\s*(?:[A-ZАВСЕНКМОРТХУ]{2,3}[-–])?\d{1,2})*\s*(?:—|–|\|))")
NEXT_FINDING = re.compile(r";\s*замечани[ея]\s*:")
# «TAB-06 | стр. 92 | строки «Продолжение таблицы» нет | «…»»: a finding whose key was left out — the
# rules, then the place, then what is wrong
BARE_FINDING = re.compile(r"^(?P<ids>" + IDS + r")\s*\|\s*(?=[^|]*\|)", re.I)
# Cyrillic letters typed instead of Latin ones look alike; the numbers of the rules are Latin
ALIKE = str.maketrans("АВСЕНКМОРТХУ", "ABCEHKMOPTXY")
LOOKED_WORDS = ("смотрел", "смотрели", "открыл", "открыли", "просмотрел", "просмотрели", "да", "ok", "ок")
EVERYWHERE = ("вся работа", "везде", "все листы", "все страницы", "вся", "всюду", "каждый лист", "каждая страница")
# «с. 9», «стр. 9–12», «листы 9, 12–14», «страница 9» in the place of a finding said of the whole work
SAID_PAGES = re.compile(r"(?<![\w.])(?:(?:с|стр|страниц[аы]|листы?|л)\.|страниц[аы]|листы?)"
                        r"\s*(\d+(?:\s*[–—-]\s*\d+)?(?:\s*,\s*\d+(?:\s*[–—-]\s*\d+)?)*)", re.I)


# ---- reading -----------------------------------------------------------------------------------

def parse(text: str, name: str) -> tuple[list[tuple[str, object, str, str]], list[str]]:
    """The lines of one journal file: ``[(where, block, key, value)]`` — ``block`` is the number of
    the page, ``WHOLE`` or None before the first heading; the opening of a block is an entry of its
    own with the key ``block`` — and the lines that cannot be read, as ``journal/<name>:<line>: …``."""
    out, problems = [], []
    block = None
    for number, raw in enumerate(text.splitlines(), 1):
        line = raw.strip().lstrip("-*•").strip()
        if not line:
            continue
        at = f"{JOURNAL}/{name}:{number}"
        head = PAGE_HEAD.match(line)
        if head:
            block = int(head.group(1))
            out.append((at, block, "block", ""))
            continue
        if WORK_HEAD.match(line):
            block = WHOLE
            out.append((at, block, "block", ""))
            continue
        if line.startswith(("#", ">")):
            continue
        turned = RULES_FIRST.match(line)
        if turned:                       # the rules named first — the line is turned as the format has it
            line = f"{turned.group('key')}: {turned.group('ids')} — {turned.group('rest') or ''}".rstrip(" —")
        elif BARE_FINDING.match(line):   # a finding without its key
            line = "замечание: " + line
        key, sep, value = line.partition(":")
        what = KEYS.get(" ".join(key.strip().lower().split()))
        if not sep or not what:
            if key.strip().lower() in REMARKS:
                continue
            problems.append(f"{at}: строка не понята — нет ключа (картинка, в порядке, замечание, под вопросом, "
                            f"неприменимо, не проверено, заметка, вид работы): «{line[:60]}»")
            continue
        if block is None:
            problems.append(f"{at}: строка вне блока — сначала «## с. N» или «## вся работа»")
            continue
        value = value.strip()
        if not value:
            continue                 # a key without a word — the line of the skeleton as it is — says nothing
        if what in ("ok", "na", "doubt", "unverified"):
            for piece in NEXT_DECISION.split(value):
                if piece.strip():
                    out.append((at, block, what, piece.strip()))
        elif what == "finding":
            for piece in NEXT_FINDING.split(value):
                if piece.strip():
                    out.append((at, block, what, piece.strip()))
        else:
            out.append((at, block, what, value))
    return out, problems


def rules_in(text: str, at: str, problems: list[str]) -> list[str]:
    """The rules a list names — with a word about every name that is not in the base. A number
    without its group («PG-01, 02») goes with the group named before it."""
    out: list[str] = []
    group_before = ""
    for piece in re.split(r"[,;]", text):
        written = piece.strip(" .")
        token = written.translate(ALIKE).upper()
        if not token:
            continue
        if token.isdigit() and group_before:
            token = f"{group_before}-{token}"
        m = RULE.match(token)
        if not m:
            problems.append(f"{at}: «{written}» — не номер правила (так: PG-02 или PG-04–PG-08)")
            continue
        group, first, group2, last = m.group(1), int(m.group(2)), m.group(3), m.group(4)
        if group2 and group2 != group:
            problems.append(f"{at}: «{written}» — диапазон внутри одной группы: PG-04–PG-08")
            continue
        group_before = group
        for number in range(first, int(last) + 1 if last else first + 1):
            rule = f"{group}-{number:02d}"
            if rule not in RULES:
                have = short([r for r in RULES if r.startswith(group + "-")]) or "нет"
                problems.append(f"{at}: правила {rule} нет в базе (группа {group}: {have})")
                continue
            out.append(rule)
    return out


def said_pages(where: str) -> list[int] | None:
    """The pages a place of a finding names («с. 9, 12–14»), in order; None when it names none."""
    found: list[int] = []
    for m in SAID_PAGES.finditer(where):
        for part in re.split(r"\s*,\s*", m.group(1)):
            numbers = [int(x) for x in re.split(r"\s*[–—-]\s*", part)]
            found += list(range(numbers[0], numbers[-1] + 1))
    return list(dict.fromkeys(found)) or None


NEXT_RULE = re.compile(r"^(?:[A-Z]{2,3}[-–— ]?\d|\d{1,2}(?:\s*[,;]|$))", re.I)   # a number of a rule; Latin
# letters only — a Russian word of three letters before a number («все 26 шагов 1,50») is a reason
DASH = re.compile(r"[—–-]")
CUT = " \t—–-:|"     # what may stand between a list and the words about it


def because(value: str, colon: bool = False) -> tuple[str, str]:
    """«ID, ID — потому что…» → (what stands before the dash, what after it). The first dash with a
    space beside it that is not followed by a number of a rule is the one — «PG-04 – PG-08 — всё
    верно» keeps its range. With ``colon`` a colon cuts too («PG-01, PG-02: чем подтверждено»)."""
    cuts = [m.start() for m in DASH.finditer(value)
            if (m.start() == 0 or value[m.start() - 1].isspace()
                or m.end() == len(value) or value[m.end()].isspace())
            and not NEXT_RULE.match(value[m.end():].lstrip())]
    if colon:
        cuts += [m.start() for m in re.finditer(":", value)]
    else:
        bar = value.find("|")          # «под вопросом: FT-03 | паспорт: …» — the reason behind a bar
        if bar != -1:
            cuts.append(bar)
    if not cuts:
        return value, ""
    cut = min(cuts)
    return value[:cut].strip(), value[cut:].lstrip(CUT).strip()
