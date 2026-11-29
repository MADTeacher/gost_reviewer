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
"""
from __future__ import annotations

import re
from dataclasses import dataclass, field
from pathlib import Path

from .extract import PASSPORTS, PAGES, WorkError, read_work
from .indexes import Index
from .rules_meta import RULES, WORK as WORK_RULES, kind_of, looked_here, places, trace_rule, without
from .textutil import plural

JOURNAL = "journal"
WORK = "work.md"
PROBLEMS = "problems.txt"
SHOWN = 30                    # how many problems of a journal are printed; the rest are in the file
BATCH = 8                     # pages in one file: one batch for one who checks them
WHOLE = "вся работа"
OK, DOUBT, NA, UNVERIFIED, FINDING = "ok", "doubt", "na", "unverified", "finding"
RANK = {None: 0, OK: 1, DOUBT: 2, NA: 3, UNVERIFIED: 3, FINDING: 4}   # of two words about one rule the heavier stays
SAID = {OK: "в порядке", DOUBT: "под вопросом", NA: "неприменимо", UNVERIFIED: "не проверено"}     # as a line names it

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


# ---- the skeleton -------------------------------------------------------------------------------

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


def skeleton(work_dir, batch: int = BATCH) -> dict[str, str]:
    """The journal as it begins: ``{file name: text}`` — a file per batch of pages with a block
    for each, and ``work.md`` for the whole work. Every block names the passport and the picture
    of its page, what the page has, which rules are looked at on it and where to read of them."""
    data = read_work(work_dir)
    profiles = {int(page): profile for page, profile in (data.get("profile") or {}).items()}
    if not profiles:
        raise WorkError(f"в work.json каталога «{work_dir}» нет листов — извлеките работу заново")
    docx, rendered = data.get("file") is not None, bool(data.get("rendered"))
    pictures = bool(data.get("images"))
    pages = sorted(profiles)
    out: dict[str, str] = {}

    def looked(these) -> list[str]:
        """The rules of ``these`` that can be looked at in this work: what needs the Word file or
        the rendered pages is left out when there are none — and what is looked at on the picture
        of a page, when the pictures were not built."""
        return [rule for rule in these
                if not without(rule, docx, rendered) and (pictures or RULES[rule]["layers"] != "eye")]

    for start in range(0, len(pages), batch):
        group = pages[start:start + batch]
        title = f"с. {group[0]}" if len(group) == 1 else f"с. {group[0]}–{group[-1]}"
        lines = [f"# Журнал: {title}", "", format_line(pictures), ""]
        for page in group:
            profile = profiles[page]
            rules = looked(looked_here(profile))
            eye = [rule for rule in rules if RULES[rule]["layers"] == "eye"]
            picture = f" Картинка: {PAGES}/page-{page:02d}.png." if pictures else " Картинки листа нет."
            named = sections(profile)
            lines += [f"## с. {page}", f"Паспорт: {PASSPORTS}/page-{page:02d}.md.{picture}",
                      "Что на листе: " + "; ".join(Index.describe(profile)) + ".",
                      "Правила: " + (short(rules) + (f" — из них на картинке: {short(eye)}" if eye else "")
                                     if rules else "на этом листе не смотрят ни одного правила"),
                      "Смотреть: " + ("; ".join(named) + "." if named else "нечего.")]
            if pictures:
                lines.append("картинка:")            # nothing to say of a picture that was not built
            lines.append("")
        out[f"pages-{group[0]:02d}-{group[-1]:02d}.md"] = "\n".join(lines).rstrip() + "\n"
    work = looked(WORK_RULES)
    out[WORK] = "\n".join([
        "# Журнал: вся работа", "",
        "Формат: те же строки, что у листа (кроме «картинка»), и первая — «вид работы: ВКР / курсовая / "
        "практическая / лабораторная / неизвестен». Правила листов сюда не пишут.", "",
        f"## {WHOLE}", "вид работы:",
        "Правила: " + (short(work) if work else "по всей работе в этой работе не смотрят ни одного правила"), ""])
    return out


def write_skeleton(work_dir, batch: int = BATCH, force: bool = False) -> list[tuple[Path, bool]]:
    """Writes the skeleton into ``<work_dir>/journal/``; a file that is already there is left as it
    is (it may be filled) unless ``force``. The files of pages the skeleton does not have — of an
    earlier skeleton with another ``batch`` — are removed: two blocks for one page would be read as
    one work described twice. Returns ``[(file, whether it was written now)]``."""
    folder = Path(work_dir) / JOURNAL
    folder.mkdir(parents=True, exist_ok=True)
    skeleton_ = skeleton(work_dir, batch)
    for stale in folder.glob("pages-*.md"):
        if stale.name not in skeleton_:
            stale.unlink()
    done = []
    for name, text in skeleton_.items():
        target = folder / name
        anew = force or not target.exists()
        if anew:
            target.write_text(text, encoding="utf-8")
        done.append((target, anew))
    return done


def write_problems(work_dir, problems: list[str]) -> Path:
    """What is wrong with the journal, a line each, into ``<work_dir>/journal/problems.txt`` — not a
    journal file: no one reads it but the one who mends the journal."""
    target = Path(work_dir) / JOURNAL / PROBLEMS
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text("\n".join(problems) + "\n", encoding="utf-8")
    return target


def drop_problems(work_dir) -> None:
    """Removes ``problems.txt`` of a journal that is complete now."""
    (Path(work_dir) / JOURNAL / PROBLEMS).unlink(missing_ok=True)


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


def load(work_dir) -> Journal:
    """The journals of a work directory read and weighed: what is written there, and what is wrong
    with it (``problems``). Raises ``WorkError`` when there is no journal at all."""
    data = read_work(work_dir)
    profiles = {int(page): profile for page, profile in (data.get("profile") or {}).items()}
    pages = sorted(profiles)
    docx, rendered = data.get("file") is not None, bool(data.get("rendered"))
    pictures = bool(data.get("images"))
    journal = Journal(pages, rendered)
    problems = journal.problems
    folder = Path(work_dir) / JOURNAL
    files = sorted(folder.glob("*.md")) if folder.is_dir() else []
    if not files:
        raise WorkError(f"в «{work_dir}» нет журнала: каталог {JOURNAL}/ пуст или его нет. Его начинает команда "
                        f"journal, заполняет тот, кто проверяет листы.")
    entries: list[tuple[str, object, str, str]] = []
    for path in files:
        try:
            text = path.read_text(encoding="utf-8")
        except (OSError, ValueError) as exc:
            problems.append(f"{JOURNAL}/{path.name}: файл не читается ({exc})")
            continue
        got, wrong = parse(text, path.name)
        entries += got
        problems += wrong

    # ---- the blocks: one for every page, one for the whole work ---------------------------------
    blocks: dict[object, list[str]] = {}
    for at, block, key, _value in entries:
        if key == "block":
            blocks.setdefault(block, []).append(at)
    for block, where in blocks.items():
        if block != WHOLE and block not in profiles:
            problems.append(f"{where[0]}: в работе {len(pages)} {plural(len(pages), 'лист', 'листа', 'листов')} — "
                            f"листа {block} в ней нет")
        elif len(where) > 1:
            problems.append(f"{'вся работа' if block == WHOLE else 'с. ' + str(block)} описано дважды: "
                            + ", ".join(where))
    page_at = {page: where[0] for page, where in blocks.items() if page != WHOLE}
    whole_at = blocks.get(WHOLE, [None])[0]
    for page in pages:
        if page not in page_at:
            problems.append(f"нет блока «## с. {page}» — лист не описан (его начинает команда journal)")

    # ---- the lines --------------------------------------------------------------------------------
    kind_said: list[tuple[str, str]] = []
    lines: list[tuple[str, object, str, str]] = []            # of the pages and of the work, after the pictures
    for at, block, key, value in entries:
        if key == "block":
            continue
        if key == "kind":
            if block != WHOLE:
                problems.append(f"{at}: вид работы пишут в блоке «## вся работа»")
            kind_said.append((at, value))
        elif key == "picture":
            if block == WHOLE:
                problems.append(f"{at}: «картинка:» пишут в блоке листа, а не всей работы")
                continue
            reason = because(value)[1]
            if value.lower().startswith("не"):
                journal.looked[block], journal.why_not[block] = False, reason or "картинка не смотрелась"
            elif not pictures:
                problems.append(f"{at}: картинки листов не построены — смотреть было нечего; уберите строку")
            elif value.lower().startswith(LOOKED_WORDS):
                journal.looked[block] = True
            else:
                problems.append(f"{at}: «картинка:» — напишите «смотрел» или «не смотрел — причина» "
                                f"(а не «{value}»)")
        else:
            lines.append((at, block, key, value))
    for page in pages:
        if pictures and page not in journal.looked:
            problems.append(f"{page_at.get(page, f'нет блока «## с. {page}»')}: нет строки «картинка: смотрел» "
                            f"или «картинка: не смотрел — причина»")

    def uncheckable(page: int | None, rule: str) -> str | None:
        """Why the rule cannot be checked here — None when it can."""
        why = without(rule, docx, rendered)
        if why is None and RULES[rule]["layers"] == "eye":
            if not pictures:
                why = "картинки листов не построены"
            elif page is None or not journal.looked.get(page):
                why = "картинка листа не смотрелась — " + (
                    journal.why_not.get(page, "причина не названа") if page is not None else "")
        return why

    for at, block, key, value in lines:
        page = None if block == WHOLE else block
        if key == "note":
            journal.notes.append((page, value, at))
            continue
        if key == "finding":
            parts = [part.strip() for part in value.split("|")]
            if len(parts) < 3 or not all(parts[:3]):
                problems.append(f"{at}: замечание пишут так: ID | где | что не так (| «цитата») — а здесь "
                                f"{len(parts)} {plural(len(parts), 'часть', 'части', 'частей')}")
                continue
            quote = parts[3].strip(" «»„“”\"'") if len(parts) > 3 and parts[3] else None
            for rule in rules_in(parts[0], at, problems):
                if page is not None and rule in WORK_RULES:
                    # said on a page, a rule of the whole work: it is a word about the whole work
                    journal.findings.append(Finding(rule, parts[1], parts[2], quote, None, at))
                    journal.mark(None, rule, FINDING)
                    continue
                if page is None and rule in WORK_RULES:
                    # said of the whole work, a rule of the whole work: whatever its place names,
                    # the word is about the whole work
                    journal.findings.append(Finding(rule, parts[1], parts[2], quote, None, at))
                    journal.mark(None, rule, FINDING)
                    continue
                if page is None:
                    # said of the whole work, a rule of the pages is spoken of on the pages its place
                    # names — or on every page it is looked at, when the place is «вся работа»
                    named = said_pages(parts[1])
                    if named is None and parts[1].strip().lower() in EVERYWHERE:
                        named = [p for p in pages if rule in looked_here(profiles[p])]
                    if named is None:
                        problems.append(f"{at}: {rule} смотрят на листах — назовите листы в поле «где» "
                                        f"(«стр. 9–12», «листы 9, 12») или напишите «вся работа»")
                        continue
                    journal.findings.append(Finding(rule, parts[1], parts[2], quote, None, at))
                    for one in named:
                        if one not in profiles:
                            problems.append(f"{at}: листа {one} в работе нет (в ней {len(pages)})")
                            continue
                        journal.mark(one, rule, FINDING)
                    continue
                journal.findings.append(Finding(rule, parts[1], parts[2], quote, page, at))
                journal.mark(page, rule, FINDING)
            continue
        if key in (NA, UNVERIFIED, DOUBT):
            listed, reason = because(value)
            if not reason:
                problems.append(f"{at}: нужна причина — «{SAID[key]}: ID — потому что…»")
        else:
            # «в порядке: PG-01, PG-02 — лист 21,0 × 29,7 см»: what follows the list is what confirms
            # it — it is kept with the mark and is not read as numbers of rules
            listed, reason = because(value, colon=True)
        for rule in rules_in(listed, at, problems):
            if page is None and rule not in WORK_RULES:
                problems.append(f"{at}: {rule} смотрят на каждом листе — перенесите в блоки листов «## с. N»")
                continue
            if page is not None and rule in WORK_RULES:
                problems.append(f"{at}: {rule} смотрят по всей работе — перенесите в блок «## вся работа»")
                continue
            why = uncheckable(page, rule)
            if why and key in (OK, DOUBT):
                problems.append(f"{at}: {rule} отмечено «{SAID[key]}», а проверить его здесь нельзя: {why}")
                continue
            journal.mark(page, rule, key, reason)
            if key == DOUBT:
                journal.doubts.append((page, rule, reason, at))

    # ---- what was not spoken of, and what cannot be checked ---------------------------------------
    for page in pages:
        missing = []
        for rule in looked_here(profiles[page]):
            why = uncheckable(page, rule)
            if why:
                if journal.status(page, rule) in (OK, DOUBT):
                    problems.append(f"{page_at.get(page, '?')}: {rule} отмечено «{SAID[journal.status(page, rule)]}», "
                                    f"а проверить его нельзя: {why}")
                    journal.marks.pop((page, rule), None)
                journal.mark(page, rule, UNVERIFIED, why)
            elif journal.status(page, rule) is None:
                missing.append(rule)
        if missing:
            problems.append(f"{page_at.get(page, f'нет блока «## с. {page}»')}: на с. {page} не отмечено: "
                            f"{short(missing)}")
    missing = []
    for rule in WORK_RULES:
        why = uncheckable(None, rule)
        if why:
            if journal.status(None, rule) in (OK, DOUBT):
                problems.append(f"{whole_at or 'нет блока «## вся работа»'}: {rule} отмечено "
                                f"«{SAID[journal.status(None, rule)]}», а проверить его нельзя: {why}")
                journal.marks.pop((None, rule), None)
            journal.mark(None, rule, UNVERIFIED, why)
        elif journal.status(None, rule) is None:
            missing.append(rule)
    if missing:
        problems.append(f"{whole_at or 'нет блока «## вся работа»'}: для всей работы не отмечено: {short(missing)}")

    # ---- the kind of the work ---------------------------------------------------------------------
    if len(kind_said) > 1:
        problems.append("вид работы написан дважды: " + ", ".join(at for at, _value in kind_said))
    if kind_said:
        at, value = kind_said[0]
        try:
            journal.kind, journal.kind_source = kind_of(value), "записан в журнале"
        except ValueError as exc:
            problems.append(f"{at}: {exc}")
    elif data.get("kind"):
        journal.kind, journal.kind_source = data["kind"], "задан при запуске (--kind)"
    else:
        problems.append(f"{whole_at or 'нет блока «## вся работа»'}: не написан вид работы — напишите «вид "
                        f"работы: ВКР / курсовая / практическая / лабораторная / неизвестен»")
    return journal
