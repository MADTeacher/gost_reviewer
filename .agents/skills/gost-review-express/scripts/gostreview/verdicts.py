"""Express verdicts: what the code itself decides of the work, rule by rule.

The full run of the skill leaves every decision to the one who looks at the pages. The express
run inverts that: the code decides every rule it can — from the measured facts of the passports
and the indexes, against the numbers of ``spec.json`` — and writes its decisions into the journal
in the very lines the one who checks writes. What cannot be measured — the look of a picture, the
style of a bibliographic record — stays with the one who looks: those rules, the doubtful
measurements and the pages of the control audit go into one worksheet, ``journal/eye.md``, with
the places to look at named in ``express/eye-digest.md``.

Every decision carries its evidence: «в порядке: PG-01 — лист 21,0 × 29,7 см», «замечание: FT-05 |
стр. 12 | шаг строк 1,15 вместо 1,50». Where the facts do not suffice the rule is not guessed at:
what is measured but borderline goes «под вопросом», what is not measured at all — «не проверено»
with its reason. A rule is spoken of on the pages it is looked at (``looked_here``) and once for
the whole work (``WORK``), as the journal demands — never anywhere else.
"""
from __future__ import annotations

import re
from collections import Counter
from dataclasses import dataclass, field
from pathlib import Path

from .extract import PAGES, PASSPORTS, Work
from .indexes import HEAD, Index, key as text_key
from .journal import JOURNAL, WHOLE, format_line, sections as checklist, short
from .pagesheet import num
from .rules_meta import RULES, WORK as WORK_RULES, looked_here, trace_rule, without
from .spec import kind_spec, load
from .textutil import NOT_IN_TOC, flat, is_mono, pages_word, split_number, squash

OK, DOUBT, NA, UNVERIFIED, FINDING = "ok", "doubt", "na", "unverified", "finding"
SAID = {OK: "в порядке", DOUBT: "под вопросом", NA: "неприменимо", UNVERIFIED: "не проверено"}
KIND_WORD = {"thesis": "ВКР", "course": "курсовая", "practice": "практическая", "lab": "лабораторная"}
NO_PICTURE = "картинка: не смотрел — экспресс: зрительных правил на листе нет"
SIDE_WORD = {"left": "левое", "right": "правое", "top": "верхнее", "bottom": "нижнее"}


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


# ---- the work as the verdicts read it ------------------------------------------------------------

class Context:
    """The sheets, the index and the facts of the file — and what is derived of them once, before
    the rules speak: the kind of the work, the rules of every page, the rows of running text."""

    def __init__(self, work: Work):
        self.work = work
        self.sheets = work.sheets
        self.index: Index = work.index
        self.facts = work.facts
        self.spec = load()
        self.pages = sorted(work.sheets)
        self.docx = work.facts is not None
        self.rendered = any(sheet.get("rendered") for sheet in work.sheets.values())
        self.profiles = {page: work.index.profile(page) for page in self.pages}
        self.kind, self.kind_how = self._kind()
        self.main = next((sheet.get("main") for sheet in work.sheets.values()
                          if sheet.get("main")), None) or {}
        self.first_part = work.index.first_part
        self.looked = {page: {rule for rule in looked_here(self.profiles[page])
                              if not without(rule, self.docx, self.rendered)}
                       for page in self.pages}
        self.work_rules = [rule for rule in WORK_RULES if not without(rule, self.docx, self.rendered)]
        self.named = {page: self._named(page) for page in self.pages}
        self.body = {page: self._body(page) for page in self.pages}

    def _named(self, page: int) -> set[int]:
        """The rows of the page that are not plain text: headings, captions, entries of the
        contents, formulas, notes, sources, continuations, elements of lists, sheets of a blank."""
        names = HEAD + ("caption", "cont", "toc", "formula", "source", "note", "list", "form")
        return {n for u in self.index.by_page.get(page, ()) if any(name in u.marks for name in names)
                for n in u.rows}

    # ---- the kind of the work -------------------------------------------------------------------
    def _kind(self) -> tuple[str | None, str]:
        if self.work.doc.kind:
            return self.work.doc.kind, "задан при запуске (--kind)"
        votes: Counter = Counter(kind for kind, _said, _page, _row in self.index.start["hints"])
        if not votes:
            return None, "на первых листах не найдено названий вида работы"
        best = votes.most_common()
        if len(best) > 1 and best[0][1] == best[1][1]:
            return None, "первые листы называют разные виды работы: " + ", ".join(
                f"{kind} ({n})" for kind, n in best)
        said = next(said for kind, said, _p, _r in self.index.start["hints"] if kind == best[0][0])
        return best[0][0], f"по строкам первых листов («{said}»)"

    def kind_info(self) -> dict:
        return kind_spec(self.spec, self.kind)

    # ---- rows and paragraphs --------------------------------------------------------------------
    def _body(self, page: int) -> list:
        """The paragraphs of running text of the page: not a table, not a heading, a caption, an
        entry of the contents, a formula, a note, a source, a listing or an element of a list."""
        skip = ("heading", "caption", "toc", "formula", "note", "list", "form", "source", "cont",
                "struct", "appendix", "listing")
        return [u for u in self.index.by_page.get(page, ())
                if not u.in_table and u.text.strip() and not u.empty
                and not any(name in u.marks for name in skip)]

    def rows(self, page: int, plain: bool = False) -> list[dict]:
        """The rows of the page as the passport measured them; ``plain`` — only those of running
        text: not the number of the page, not a running head, not a table, not a listing, not a
        heading or another named line."""
        items = [i for i in self.sheets[page].get("items") or []
                 if i["kind"] == "row" and i.get("tag") is None and i["text"].strip()]
        if not plain:
            return items
        listed = {n for u in self.index.by_page.get(page, ()) if "listing" in u.marks
                  for n in u.rows}
        return [i for i in items if not i.get("table") and not i.get("mono")
                and i["n"] not in listed and i["n"] not in self.named[page]]

    def rows_of(self, u) -> list[dict]:
        """The rows of the page that carry the paragraph ``u``."""
        return [i for i in self.rows(u.page) if i["n"] in u.rows]

    def row_at(self, page: int, top: float) -> str:
        """«стр. N» — the first row of the page at or below ``top`` cm from its top edge."""
        for i in self.rows(page):
            if i["top"] >= top - 0.2:
                return f"стр. {i['n']}"
        return f"стр. 1"

    def front_text(self) -> str:
        return " ".join(flat(line) for page in self.index.start["front"]
                        for u in self.index.by_page[page] for line in u.lines)

    def step(self, key: str) -> float | None:
        try:
            return float(key.replace(",", "."))
        except ValueError:
            return None

    def face_ok(self, name: str | None) -> bool:
        """Whether a face is the one the rules ask for — or one they accept in its place."""
        if not name:
            return False
        low = name.lower()
        return any(face.lower() in low for face in [self.spec["font"]["family"]]
                   + self.spec["font"].get("compatible", []))

    def ordered_units(self) -> list:
        return sorted(self.index.units, key=lambda u: (u.page, u.top if u.top is not None else 0))

    @property
    def contents_pages(self) -> set[int]:
        """The pages the contents stands on: those of its heading and of its entries — what is
        written there is not a heading of the work, whatever the parser made of it."""
        pages = {u.page for u in self.index.units if u.marks.get("struct") == "СОДЕРЖАНИЕ"}
        pages |= {u.page for u in self.index.units if "toc" in u.marks}
        return pages

    def level1(self) -> list:
        """The sections of the main part: numbered headings of the first level, with the contents
        and the subsections that carry a number of their own («3. 1. Сортировка» — the dot of
        HD-08, not a section of its own) left out."""
        out = []
        for u in self.index.headings:
            m = u.marks
            n = m.get("number")
            if not n or not n[0].isdigit() or m.get("heading") != 1 or u.page in self.contents_pages:
                continue
            if re.match(r"\d", u.text[len(n):].lstrip(". ")):    # «1 1 Задание» — a subsection
                continue
            out.append((u.page, n, u))
        return out

    def codeish(self, u) -> bool:
        """Whether a paragraph looks like a line of code that was not set in a mono face: no
        first-line indent and pushed to the left edge — running text is not made that way."""
        return (u.sheet.get("indent") is None or u.sheet["indent"] < 0.35) \
            and u.sheet.get("kind") == "по левому краю"


def _centred(u) -> bool:
    return u.sheet.get("kind") == "по центру" or "по центру" in (u.sheet.get("laid") or "")


# ---- the checkers --------------------------------------------------------------------------------

def check_ttl(ctx: Context) -> list[Line]:
    """The title sheet: the blank of the kind of the work, its lines and their order."""
    out: list[Line] = []
    info = ctx.index.start["sheets"].get(ctx.kind) if ctx.kind else None
    title = (ctx.kind_info().get("title") or {}) if ctx.kind else {}
    lines = title.get("lines") or []
    if ctx.kind is None:
        out.append(Line(1, "TTL-01", DOUBT,
                        f"вид работы {ctx.kind_how} — сверьте титульный лист с бланком ГУАП сами"))
        out.append(Line(1, "TTL-02", DOUBT,
                        "какой бланк требовать — решите по виду работы на титуле"))
    else:
        found = info["found"] if info else []
        if not lines:
            out.append(Line(1, "TTL-01", OK, "вид работы известен, строк бланка в spec.json нет"))
        elif not found:
            out.append(Line(1, "TTL-01", FINDING,
                            "строк бланка на титуле не найдено — титул оформлен не на бланке ГУАП",
                            "стр. 1"))
        else:
            out.append(Line(1, "TTL-01", OK, "бланк ГУАП: «" + "», «".join(found[:3]) + "»"
                            + (" и другие" if len(found) > 3 else "") + " найдены"))
        missing = info["missing"] if info else [one[0] for one in lines]
        text = ctx.front_text()
        near = [one for one in title.get("not_in_distance_blank", []) if one in text]
        spared = set(title.get("not_in_distance_blank", [])) if not near else set()
        gone = [one for one in missing if one not in spared]
        if gone:
            out.append(Line(1, "TTL-02", FINDING,
                            "нет " + ", ".join(f"строки «{one}»" for one in gone[:4])
                            + (" и других" if len(gone) > 4 else ""), "стр. 1"))
        else:
            out.append(Line(1, "TTL-02", OK, "все строки бланка этого вида работы найдены"))
        if found:
            # the last occurrence: the city of «САНКТ-ПЕТЕРБУРГ» stands at the bottom, while the
            # same words begin the name of the university above
            places = [next((text.rfind(alt) for alt in one if alt in text), -1) for one in lines
                      if one[0] in found]
            places = [p for p in places if p >= 0]
            wrong = len(places) > 1 and places != sorted(places)
            out.append(Line(1, "TTL-05", FINDING if wrong else OK,
                            "строки бланка идут не в порядке бланка" if wrong
                            else "строки бланка идут в порядке бланка"))
        else:
            out.append(Line(1, "TTL-05", NA, "строк бланка на титуле нет — порядок не с чем сравнить"))
    placeholders = [(u.top, name.split(":", 1)[-1].strip(), quote)
                    for u in ctx.index.by_page.get(1, ())
                    for name, quote in u.marks.get("traces") or ()
                    if name.startswith("заглушка")]
    if placeholders:
        for top, name, quote in placeholders[:4]:
            out.append(Line(1, "TTL-03", FINDING, f"не заполнено поле «{name}»",
                            f"стр. {top}", quote))
    else:
        out.append(Line(1, "TTL-03", OK, "незаполненных полей бланка поиском не найдено"))
    twice = sorted(page for page in range(2, min(5, len(ctx.pages) + 1))
                   if any("form" in u.marks and u.opens for u in ctx.index.by_page.get(page, ())))
    if twice:
        out.append(Line(None, "TTL-04", FINDING,
                        "на " + pages_word(twice) + " снова шапка бланка — похоже на второй "
                        "титульный лист"))
    else:
        out.append(Line(None, "TTL-04", OK, "титульный лист один"))
    return out


def check_st(ctx: Context) -> list[Line]:
    """The parts of the work: what must be there, and in what order."""
    out: list[Line] = []
    parts = [u for u in ctx.index.units if "struct" in u.marks or "appendix" in u.marks]
    names = [u.marks["struct"] for u in parts if "struct" in u.marks]
    where = {u.marks["struct"]: u.page for u in parts if "struct" in u.marks}
    info = ctx.kind_info()
    whole = len(ctx.pages)

    def one(rule, status, words, **kw):
        out.append(Line(None, rule, status, words, **kw))

    required = info.get("required_parts") if ctx.kind else None
    if required is None:
        one("ST-01", DOUBT, f"вид работы {ctx.kind_how} — какие части обязательны, решите сами")
    elif not required:
        one("ST-01", NA, f"у {KIND_WORD.get(ctx.kind, 'этого вида работы')} нет списка обязательных "
                         "частей — смотрите, что требует задание")
    elif gone := [name for name in required if name not in names]:
        one("ST-01", FINDING, "отсутствует " + ", ".join(f"«{name}»" for name in gone))
    else:
        one("ST-01", OK, "все обязательные части на месте: "
            + ", ".join(f"«{n}» (с. {where[n]})" for n in required))
    if "СПИСОК ИСПОЛЬЗОВАННЫХ ИСТОЧНИКОВ" in names:
        one("ST-02", OK, "список использованных источников есть "
            f"(с. {where['СПИСОК ИСПОЛЬЗОВАННЫХ ИСТОЧНИКОВ']})")
    else:
        one("ST-02", FINDING, "списка использованных источников нет")
    if "СОДЕРЖАНИЕ" in names:
        one("ST-03", OK, f"содержание есть (с. {where['СОДЕРЖАНИЕ']})")
    elif info.get("toc") == "always":
        one("ST-03", FINDING, "содержания нет, а для этого вида работы оно обязательно")
    elif whole > ctx.spec.get("toc_min_pages", 10):
        one("ST-03", FINDING, f"работа на {whole} листах — содержание обязательно, а его нет")
    else:
        one("ST-03", NA, f"работа на {whole} листах — содержание не обязательно")
    order = [name for name in names if name in ("СОДЕРЖАНИЕ", "ВВЕДЕНИЕ", "ЗАКЛЮЧЕНИЕ",
                                                "СПИСОК ИСПОЛЬЗОВАННЫХ ИСТОЧНИКОВ")]
    right = [name for name in ("СОДЕРЖАНИЕ", "ВВЕДЕНИЕ", "ЗАКЛЮЧЕНИЕ",
                               "СПИСОК ИСПОЛЬЗОВАННЫХ ИСТОЧНИКОВ") if name in order]
    if order and order != right:
        one("ST-04", FINDING, "части идут в порядке " + " → ".join(order) + ", а должны "
            + " → ".join(right))
    elif order:
        one("ST-04", OK, "обязательные части идут в положенном порядке")
    else:
        one("ST-04", NA, "названных частей работы нет — порядок не с чем сравнить")
    sections = ctx.level1()
    if sections:
        one("ST-05", OK, "основная часть разделена на разделы: "
            + ", ".join(n for _p, n, _u in sections))
    else:
        one("ST-05", FINDING, "в основной части нет пронумерованных разделов")
    if twice := [name for name, n in Counter(names).items() if n > 1]:
        pages = {name: pages_word(sorted(u.page for u in parts if u.marks.get("struct") == name))
                 for name in twice}
        one("ST-06", FINDING, "часть повторяется: " + ", ".join(f"«{n}» ({pages[n]})" for n in twice))
    else:
        one("ST-06", OK, "каждая часть работы одна")
    ordered = ctx.ordered_units()
    empty = []
    for n, part in enumerate(ordered):
        if "struct" not in part.marks and "appendix" not in part.marks:
            continue
        following = ordered[n + 1:]
        cut = len(following)
        for m, u in enumerate(following):
            if any(name in u.marks for name in HEAD):
                cut = m
                break
        if not any(u.text.strip() and not u.empty for u in following[:cut]):
            name = part.marks.get("struct") or f"приложение {part.marks['appendix']['letter']}"
            empty.append((name, part.page))
    if empty:
        one("ST-07", FINDING, "часть пуста: " + ", ".join(f"«{name}» (с. {p})" for name, p in empty))
    else:
        one("ST-07", OK, "пустых частей нет")
    for page, profile in ctx.profiles.items():
        if not profile.get("terms"):
            continue
        rows = [u for u in ctx.index.by_page.get(page, ()) if u in ctx.body[page]]
        keys = [flat(u.text.split("—")[0] if "—" in u.text else u.text).lower() for u in rows]
        if len(keys) > 2 and keys != sorted(keys):
            out.append(Line(page, "ST-08", FINDING, "записи перечня идут не по алфавиту",
                            f"стр. {rows[0].top}", rows[0].text[:40]))
        else:
            out.append(Line(page, "ST-08", OK, "записи перечня упорядочены"))
        dotted = [u for u in rows if u.text.rstrip()[-1:] in ".,;"]
        if dotted:
            out.append(Line(page, "ST-09", FINDING, "в конце строк перечня стоят знаки препинания",
                            f"стр. {dotted[0].top}", dotted[0].text[:40]))
        else:
            out.append(Line(page, "ST-09", OK, "знаков препинания в конце строк перечня нет"))
    if forms := [u for u in ctx.index.units if u.marks.get("form")]:
        one("ST-10", FINDING, "после работы остались бланки: "
            + ", ".join(f"с. {u.page} «{u.text[:40]}»" for u in forms[:4]))
    else:
        one("ST-10", OK, "чужих бланков (отзыв, рецензия) не найдено")
    return out


def check_pg(ctx: Context) -> list[Line]:
    """The page and its fields, as the sheets measured them."""
    out: list[Line] = []
    spec, margins = ctx.spec["page"], ctx.spec["margins_cm"]
    tol = margins["tolerance_cm"] + 0.05
    for page in ctx.pages:
        sheet, profile, looked = ctx.sheets[page], ctx.profiles[page], ctx.looked[page]
        size = sheet.get("size")
        if "PG-01" in looked and size:
            wide = abs(size[0] - spec["width_cm"]) > spec["tolerance_cm"] + 0.2 \
                or abs(size[1] - spec["height_cm"]) > spec["tolerance_cm"] + 0.2
            out.append(Line(page, "PG-01", FINDING if wide else OK,
                            f"лист {num(size[0], 1)} × {num(size[1], 1)} см — не A4 (210 × 297 мм)"
                            if wide else f"лист {num(size[0], 1)} × {num(size[1], 1)} см — A4"))
        if "PG-04" in looked and size:
            landscape = size[0] > size[1]
            big = max(size) > spec["height_cm"] + 0.4 or min(size) > spec["width_cm"] + 0.4
            out.append(Line(page, "PG-04", FINDING if landscape or big else OK,
                            (f"страница {'альбомная' if landscape else 'больше A4'}: "
                             f"{num(size[0], 1)} × {num(size[1], 1)} см") if landscape or big
                            else "страница книжная, не больше A4"))
        if "PG-05" in looked and profile.get("blank"):
            out.append(Line(page, "PG-05", FINDING, "пустая страница"))
        rows = ctx.rows(page)
        if "PG-02" in looked:
            edges = sheet.get("edges")
            if profile.get("front"):
                out.append(Line(page, "PG-02", NA,
                                "титульный лист и листы бланков из проверки полей исключены — "
                                "форму задаёт вуз"))
            elif edges and len(rows) >= 3:
                wrong = []
                for side, want in (("left", margins["left"]), ("right", margins["right"]),
                                   ("top", margins["top"]), ("bottom", margins["bottom"])):
                    got = edges.get(side)
                    if got is None:
                        continue
                    # the bottom margin is «not less than»: a page may end high — that half-empty
                    # page is the business of PG-08, not of the margins
                    if side == "bottom":
                        fault = got < want - tol
                    else:
                        fault = not want - tol <= got <= want + tol
                    if fault:
                        wrong.append(f"{SIDE_WORD[side]} поле {num(got, 1)} см вместо {num(want, 1)}")
                out.append(Line(page, "PG-02", FINDING if wrong else OK,
                                "; ".join(wrong) if wrong else
                                f"края текста {num(edges.get('left'), 1)} / {num(edges.get('right'), 1)}"
                                f" / {num(edges.get('top'), 1)} / {num(edges.get('bottom'), 1)}"
                                " см — поля в норме"))
            else:
                out.append(Line(page, "PG-02", NA, "на листе мало строк — поля по нему не сравнить"))
        if "PG-06" in looked:
            beyond = [i for i in rows if (i.get("right") is not None and i["right"] < -0.15)
                      or (i.get("left") is not None and i["left"] < -0.15)]
            if beyond:
                out.append(Line(page, "PG-06", FINDING,
                                "строки уходят за края текстового поля: "
                                + ", ".join(f"стр. {i['n']}" for i in beyond[:4])
                                + (" и другие" if len(beyond) > 4 else ""),
                                f"стр. {beyond[0]['n']}", beyond[0]["text"][:60]))
            else:
                out.append(Line(page, "PG-06", OK, "строки остаются внутри текстового поля"))
        if "PG-07" in looked:
            running = [i for i in sheet.get("items") or []
                       if i.get("tag") == "running" and i["text"].strip()]
            if running:
                out.append(Line(page, "PG-07", FINDING,
                                "посторонняя надпись, повторяющаяся на листах: «"
                                + running[0]["text"][:60] + "»", f"стр. {running[0]['n']}",
                                running[0]["text"][:60]))
            else:
                out.append(Line(page, "PG-07", OK, "посторонних надписей над и под текстом нет"))
        if "PG-08" in looked:
            share = ctx.index.overview["shares"].get(page)
            if share is None:
                out.append(Line(page, "PG-08", NA, "заполненность листа не измерена"))
            elif share >= 0.5:
                out.append(Line(page, "PG-08", OK, f"лист заполнен на {round(share * 100)} %"))
            else:
                following = [u for u in ctx.index.reading.get(page + 1, ()) if not u.in_table]
                opens = bool(following) and any(name in following[0].marks for name in HEAD)
                only = not ctx.body[page] and bool(profile.get("pictures") or profile.get("tables"))
                last = page == ctx.pages[-1]
                if opens:
                    out.append(Line(page, "PG-08", NA,
                                    f"лист заполнен на {round(share * 100)} %, но на следующем "
                                    "листе начинается часть работы, которая идёт с новой страницы"))
                elif last:
                    out.append(Line(page, "PG-08", NA,
                                    f"лист заполнен на {round(share * 100)} % — последний лист "
                                    "работы"))
                elif only:
                    out.append(Line(page, "PG-08", NA,
                                    f"лист заполнен на {round(share * 100)} % — на нём только "
                                    "рисунок или таблица"))
                else:
                    out.append(Line(page, "PG-08", FINDING,
                                    f"лист заполнен на {round(share * 100)} % — меньше половины"))
    if "PG-03" in ctx.work_rules:
        sections = (ctx.facts.get("sections") or []) if ctx.facts else []
        narrow = [s for s in sections
                  if (s.get("margins") or {}).get("right") is not None
                  and s["margins"]["right"] < margins["right"] - 0.05
                  and any(p and p >= ctx.first_part for p in (s.get("pages") or []))]
        if not ctx.facts:
            out.append(Line(None, "PG-03", UNVERIFIED,
                            "файл Word не читался — правое поле раздела основной части не проверить"))
        elif narrow:
            out.append(Line(None, "PG-03", FINDING,
                            "правое поле раздела с основным текстом "
                            f"{num(narrow[0]['margins']['right'], 2)} см вместо "
                            f"{num(margins['right'], 2)} — как в бланке титульного листа"))
        elif sections:
            out.append(Line(None, "PG-03", OK, "правое поле разделов с текстом "
                          + ", ".join(f"{num(s['margins']['right'], 2)}" for s in sections
                                      if (s.get("margins") or {}).get("right") is not None)))
        else:
            out.append(Line(None, "PG-03", UNVERIFIED,
                            "в файле не найдено разделов с границами полей"))
    return out


def check_ft(ctx: Context) -> list[Line]:
    """The letters: the face, the size, the step of the lines, the indent, the alignment."""
    out: list[Line] = []
    font, sizes = ctx.spec["font"], ctx.spec["font"]["sizes_pt"]
    spacing, indent = ctx.spec["line_spacing"], ctx.spec["indent_cm"]
    for page in ctx.pages:
        looked, sheet = ctx.looked[page], ctx.sheets[page]
        if ctx.profiles[page].get("blank"):
            continue
        plain = ctx.rows(page, plain=True)
        code = [u for u in ctx.body[page] if ctx.codeish(u)]
        shaped = [u for u in ctx.body[page]
                  if u.sheet.get("kind") and u.sheet["kind"] != "одна строка"]
        pure_code = len(code) >= 3 and code == shaped
        if not plain:
            # a page of the contents, of the list of sources, of a listing: the rules of running
            # text have nothing to weigh there
            for rule in ("FT-02", "FT-03", "FT-04", "FT-07", "FT-08", "FT-09", "FT-10",
                         "FT-11", "FT-12", "FT-13", "FT-14"):
                if rule in looked:
                    out.append(Line(page, rule, NA, "обычного текста на листе нет"))
        fonts = sheet.get("fonts") or {}
        if "FT-01" in looked and fonts:
            main = ctx.main.get("font")
            if main and not ctx.face_ok(main):
                out.append(Line(page, "FT-01", FINDING,
                                f"основной шрифт работы — {main} вместо {font['family']}"))
            elif main:
                out.append(Line(page, "FT-01", OK, f"основной шрифт работы — {main}"))
            else:
                out.append(Line(page, "FT-01", DOUBT, "основной шрифт не измерен — решите по листу"))
        if "FT-02" in looked and fonts:
            whole = sum(fonts.values()) or 1
            others = {k: v for k, v in fonts.items()
                      if not ctx.face_ok(k.rsplit(" ", 1)[0]) and not is_mono(k.rsplit(" ", 1)[0])}
            share = 100 * sum(others.values()) / whole
            if others and share > 4 and plain:
                out.append(Line(page, "FT-02", FINDING, "посторонний шрифт: " + ", ".join(
                    f"{k} — {v} знаков" for k, v in list(others.items())[:3])))
            elif others and plain:
                out.append(Line(page, "FT-02", OK,
                                f"посторонних шрифтов меньше 5 % знаков ({round(share)} %)"))
            elif plain:
                out.append(Line(page, "FT-02", OK, "шрифт листа один"))
        if plain and ("FT-03" in looked or "FT-04" in looked):
            counts: Counter = Counter()
            for i in plain:
                if i.get("size"):
                    counts[i["size"]] += len(i["text"])
            if counts and "FT-03" in looked:
                here = counts.most_common(1)[0][0]
                fine = sizes[0] <= here <= sizes[-1]
                out.append(Line(page, "FT-03", OK if fine else FINDING,
                                f"кегль текста {num(here, 1)} пт" if fine
                                else f"кегль текста листа {num(here, 1)} пт — вне "
                                     f"{sizes[0]}–{sizes[-1]}"))
            if counts and "FT-04" in looked:
                here, main_size = counts.most_common(1)[0][0], ctx.main.get("size")
                whole = sum(counts.values()) or 1
                other = {k: v for k, v in counts.items() if abs(k - here) > 0.5}
                if main_size and abs(here - main_size) > 0.5:
                    out.append(Line(page, "FT-04", FINDING,
                                    f"кегль листа {num(here, 1)} пт отличается от основного "
                                    f"{num(main_size, 1)}"))
                elif other and 100 * sum(other.values()) / whole > 10:
                    out.append(Line(page, "FT-04", FINDING, "смешаны кегли: " + ", ".join(
                        f"{num(k, 1)} пт ({v} знаков)" for k, v in sorted(other.items())[:3])))
                else:
                    out.append(Line(page, "FT-04", OK,
                                    f"кегль строк листа одинаков ({num(here, 1)} пт)"))
        steps = sheet.get("steps") or {}
        best = max(((ctx.step(k) or 0.0, v) for k, v in steps.items()), default=None,
                   key=lambda kv: kv[1])
        if "FT-05" in looked and best and best[0]:
            step, n = best
            if abs(step - 2.0) <= 0.1:
                out.append(Line(page, "FT-05", FINDING, f"шаг строк {num(step)} — двойной интервал"))
            elif abs(step - spacing["value"]) > spacing["tolerance"]:
                out.append(Line(page, "FT-05", FINDING,
                                f"шаг строк {num(step)} вместо {num(spacing['value'], 2)} ({n} строк)"))
            else:
                rest = {k: v for k, v in steps.items() if (ctx.step(k) or 9) != step
                        and abs((ctx.step(k) or 9) - spacing["value"]) > spacing["tolerance"]}
                if rest and sum(rest.values()) >= 3 and plain and pure_code:
                    out.append(Line(page, "FT-05", OK,
                                    f"шаг строк {num(step)} ({n}); бо́льшие шаги ({', '.join(
                                        f'{k} ({v})' for k, v in list(rest.items())[:2])}) — "
                                    "пустоты между блоками кода"))
                elif rest and sum(rest.values()) >= 3 and plain:
                    out.append(Line(page, "FT-05", DOUBT,
                                    f"шаг строк {num(step)} ({n}), ещё " + ", ".join(
                                        f"{k} ({v})" for k, v in list(rest.items())[:3])
                                    + " — проверьте, что это не основной текст"))
                else:
                    out.append(Line(page, "FT-05", OK, f"шаг строк {num(step)} ({n} строк)"))
        if "FT-06" in looked:
            doubles = {k: v for k, v in steps.items() if abs((ctx.step(k) or 0) - 2.0) <= 0.1}
            if doubles and sum(doubles.values()) >= 3:
                out.append(Line(page, "FT-06", FINDING, "двойной интервал: " + ", ".join(
                    f"{k} ({v})" for k, v in doubles.items())))
            elif best and best[0]:
                out.append(Line(page, "FT-06", NA, f"шаг строк {num(best[0])} — не двойной"))
        paras = [u for u in ctx.body[page] if u.sheet.get("indent") is not None]
        if pure_code and any(r in looked for r in ("FT-07", "FT-08", "FT-09")):
            # a page of code that was not set in a mono face: the rules of running text have
            # nothing to weigh there — the font of a listing is LST-03's business
            for rule in ("FT-07", "FT-08", "FT-09"):
                if rule in looked:
                    out.append(Line(page, rule, NA,
                                    "лист занят кодом (листинг набран не моноширинным шрифтом)"))
        if "FT-07" in looked and not pure_code:
            if paras:
                values = [u.sheet["indent"] for u in paras]
                none = [u for u in paras if u.sheet["indent"] < 0.35]
                if none and all(ctx.codeish(u) for u in none):
                    out.append(Line(page, "FT-07", DOUBT, "абзацы без отступа, прижатые влево: "
                                    + ", ".join(f"¶{u.para}" for u in none[:4])
                                    + (" и другие" if len(none) > 4 else "")
                                    + " — похоже на листинг не моноширинным шрифтом; если это "
                                      "основной текст, отступа нет"))
                elif none:
                    out.append(Line(page, "FT-07", FINDING, "абзацный отступ отсутствует: "
                                    + ", ".join(f"¶{u.para}" for u in none[:4])
                                    + (" и другие" if len(none) > 4 else "")))
                else:
                    out.append(Line(page, "FT-07", OK,
                                    f"отступ первой строки {num(values[0], 2)} см "
                                    f"({len(values)} абзацев)"))
            elif code:
                out.append(Line(page, "FT-07", DOUBT,
                                "абзацев с отступом на листе нет, а есть прижатые влево без "
                                "отступа — похоже на листинг не моноширинным шрифтом; если это "
                                "основной текст, отступа нет"))
            else:
                out.append(Line(page, "FT-07", NA,
                                "абзацев из двух и более строк на листе нет — отступ не измеряется"))
        if "FT-08" in looked and not pure_code:
            if paras:
                off = [u for u in paras
                       if abs(u.sheet["indent"] - indent["value"]) > indent["tolerance"]]
                code_off = [u for u in off if ctx.codeish(u)]
                if off and len(code_off) == len(off):
                    out.append(Line(page, "FT-08", DOUBT,
                                    "отступ отличен от 1,25 см у абзацев, прижатых влево: "
                                    + ", ".join(f"¶{u.para}" for u in off[:4])
                                    + " — похоже на листинг не моноширинным шрифтом"))
                elif off:
                    out.append(Line(page, "FT-08", FINDING,
                                    f"абзацный отступ отличается от {num(indent['value'], 2)} см: "
                                    + ", ".join(f"¶{u.para} — {num(u.sheet['indent'], 2)} см"
                                                for u in off[:4])
                                    + (" и другие" if len(off) > 4 else "")))
                else:
                    out.append(Line(page, "FT-08", OK,
                                    f"отступ первой строки одинаков: "
                                    f"{num(paras[0].sheet['indent'], 2)} см"))
            else:
                out.append(Line(page, "FT-08", NA,
                                "абзацев из двух и более строк на листе нет — отступ не измеряется"))
        if "FT-09" in looked and not pure_code:
            kinds = Counter(u.sheet["kind"] for u in ctx.body[page]
                            if u.sheet.get("kind") and u.sheet["kind"] != "одна строка")
            if kinds:
                top = kinds.most_common(1)[0][0]
                left = [u for u in ctx.body[page] if u.sheet.get("kind") == top] \
                    if top != "по ширине" else []
                if top != "по ширине" and not all(ctx.codeish(u) for u in left):
                    out.append(Line(page, "FT-09", FINDING,
                                    "текст выровнен " + top.lower() + " вместо по ширине"))
                elif top != "по ширине":
                    out.append(Line(page, "FT-09", DOUBT,
                                    "абзацы без отступа, прижатые влево — похоже на листинг не "
                                    "моноширинным шрифтом; если это основной текст, он выровнен "
                                    + top.lower()))
                elif others := {k: v for k, v in kinds.items() if k != "по ширине"}:
                    out.append(Line(page, "FT-09", DOUBT,
                                    "часть абзацев выровнена не по ширине: " + ", ".join(
                                        f"{k} ({v})" for k, v in others.items())))
                else:
                    out.append(Line(page, "FT-09", OK,
                                    f"текст по ширине ({kinds.get('по ширине', 0)} абзацев)"))
            else:
                out.append(Line(page, "FT-09", NA,
                                "абзацев из двух и более строк на листе нет — выравнивание не "
                                "измеряется"))
        if plain:
            for rule, flag, share, what, fine in (
                    ("FT-10", "bold", 0.5, "полужирный текст вне заголовков",
                     "полужирного текста вне заголовков нет"),
                    ("FT-11", "underline", 0.2, "подчёркнутый текст", "подчёркнутого текста нет"),
                    ("FT-12", "colour", 0.05, "цветной шрифт", "текст чёрный")):
                if rule not in looked:
                    continue
                marked = [i for i in plain if (i.get(flag) or 0) >= share]
                if marked:
                    out.append(Line(page, rule, FINDING, what + ": "
                                    + ", ".join(f"стр. {i['n']}" for i in marked[:4]),
                                    f"стр. {marked[0]['n']}", marked[0]["text"][:60]))
                else:
                    out.append(Line(page, rule, OK, fine))
        if ctx.facts:
            text = ctx.facts.get("text") or {}
            leads = [e for e in text.get("leading") or [] if e[0] == page]
            if "FT-13" in looked:
                if leads:
                    out.append(Line(page, "FT-13", FINDING,
                                    "абзацный отступ сделан " + leads[0][2],
                                    f"¶{leads[0][1]}" if leads[0][1] else ""))
                elif plain:
                    out.append(Line(page, "FT-13", OK, "отступов пробелами и табуляцией нет"))
            if "FT-14" in looked:
                fills = text.get("fills") or {}
                if fills:
                    pages = sorted({int(p) for v in fills.values()
                                    for p in re.findall(r"\d+", str(v[1]))})
                    if page in pages:
                        out.append(Line(page, "FT-14", FINDING,
                                        "заливка или выделение маркером: " + ", ".join(
                                            f"{k} ({v[0]})" for k, v in fills.items())))
                    elif not pages:
                        out.append(Line(page, "FT-14", DOUBT,
                                        "в файле есть заливка текста — проверьте, на каких листах"))
                elif plain:
                    out.append(Line(page, "FT-14", OK, "заливки и выделения нет"))
        else:
            if "FT-14" in looked and plain:      # without plain rows the NA line has spoken already
                out.append(Line(page, "FT-14", UNVERIFIED,
                                "файл Word не читался — заливку текста в нём не найти"))
    return out


def check_hd(ctx: Context) -> list[Line]:
    """The headings: their look, their numbers, their place on the page."""
    out: list[Line] = []
    for u in [u for u in ctx.index.units if "struct" in u.marks]:
        page, text = u.page, squash(u.text)
        out.append(Line(page, "HD-01", FINDING if text != text.upper() else OK,
                        f"заголовок набран строчными: «{u.text[:50]}»" if text != text.upper()
                        else f"«{text[:40]}» прописными"))
        out.append(Line(page, "HD-02", FINDING if not _centred(u) else OK,
                        f"заголовок не в середине строки ({u.sheet.get('laid')})"
                        if not _centred(u) else "в середине строки"))
        out.append(Line(page, "HD-03", FINDING if u.bold() < 0.5 else OK,
                        f"полужирного шрифта нет ({round(u.bold() * 100)} % знаков)"
                        if u.bold() < 0.5 else "полужирный"))
        if u.marks.get("number"):
            out.append(Line(page, "HD-10", FINDING,
                            f"часть работы пронумерована ({u.marks['number']})",
                            f"стр. {u.top}", u.text[:40]))
        else:
            out.append(Line(page, "HD-10", OK, "у части работы номера нет"))
        under = any(i.get("underline", 0) >= 0.2 for i in ctx.rows_of(u))
        out.append(Line(page, "HD-04", FINDING if under else OK,
                        "заголовок подчёркнут" if under else "заголовок не подчёркнут",
                        f"стр. {u.top}", u.text[:40] if under else None))
        dot = u.text.rstrip().endswith(".")
        out.append(Line(page, "HD-05", FINDING if dot else OK,
                        "в конце заголовка точка" if dot else "точки в конце заголовка нет",
                        f"стр. {u.top}", u.text[:40] if dot else None))
    for u in ctx.index.headings:
        page, m = u.page, u.marks
        if "toc" in m or "struct" in m or "appendix" in m:
            continue
        looked = ctx.looked.get(page, ())
        dotted = bool(m.get("dotted"))
        if "HD-08" in looked:
            out.append(Line(page, "HD-08", FINDING if dotted else OK,
                            f"после номера точка: «{u.text[:40]}»" if dotted
                            else "после номера точки нет", f"стр. {u.top}",
                            u.text[:40] if dotted else None))
        if m.get("after") and "HD-16" in looked:
            spaced = m["after"] in ("пробел", "табуляция")
            out.append(Line(page, "HD-16", FINDING if spaced else OK,
                            f"номер отделён от названия {m['after']}" if spaced
                            else f"номер отделён от названия {m['after']}", f"стр. {u.top}",
                            u.text[:40] if spaced else None))
        if m.get("number") and not m["number"][0].isalpha():
            name = u.text[len(m["number"]):].strip(" .")
            bad_name = name[:1].islower() or (name and name == name.upper() and len(name) > 4)
            if "HD-09" in looked:
                out.append(Line(page, "HD-09", FINDING if bad_name else OK,
                                "название начинается со строчной буквы или набрано прописными: «"
                                + u.text[:40] + "»" if bad_name else
                                f"название {m['number']} с прописной буквы", f"стр. {u.top}",
                                u.text[:40] if bad_name else None))
            bold = u.bold() >= 0.5
            if "HD-06" in looked:
                out.append(Line(page, "HD-06", FINDING if not bold else OK,
                                f"заголовок {m['number']} не полужирный" if not bold
                                else f"заголовок {m['number']} полужирный", f"стр. {u.top}",
                                u.text[:40] if not bold else None))
            lefts = [i["left"] for i in ctx.rows_of(u) if i.get("left") is not None]
            if lefts and "HD-07" in looked:
                indented = min(lefts) >= 0.5
                out.append(Line(page, "HD-07", FINDING if not indented else OK,
                                f"заголовок {m['number']} без абзацного отступа" if not indented
                                else f"заголовок {m['number']} с абзацного отступа "
                                     f"({num(min(lefts), 2)} см)", f"стр. {u.top}",
                                u.text[:40] if not indented else None))
        dot = u.text.rstrip().endswith(".")
        if "HD-05" in looked:
            out.append(Line(page, "HD-05", FINDING if dot else OK,
                            "в конце заголовка точка" if dot else "точки в конце заголовка нет",
                            f"стр. {u.top}", u.text[:40] if dot else None))
        under = any(i.get("underline", 0) >= 0.2 for i in ctx.rows_of(u))
        if "HD-04" in looked:
            out.append(Line(page, "HD-04", FINDING if under else OK,
                            "заголовок подчёркнут" if under else "заголовок не подчёркнут",
                            f"стр. {u.top}", u.text[:40] if under else None))
        if len(u.lines) > 1 and (rows := ctx.rows_of(u)):
            first = next((r for r in rows if r["n"] == u.rows[0]), None)
            second = next((r for r in rows if r["n"] == u.rows[1]), None)
            indented = first is not None and second is not None \
                and second["left"] > first["left"] + 0.3
            if "HD-13" in looked:
                out.append(Line(page, "HD-13", FINDING if indented else OK,
                                "продолжение заголовка набрано с отступом" if indented
                                else "продолжение заголовка с начала строки", f"стр. {u.rows[1]}",
                                u.lines[1][:40] if indented else None))
            hyphen = any(line.rstrip().endswith("-") for line in u.lines[:-1])
            if "HD-14" in looked:
                out.append(Line(page, "HD-14", FINDING if hyphen else OK,
                                "в заголовке перенесено слово" if hyphen
                                else "слова в заголовке не перенесены", f"стр. {u.top}",
                                u.lines[0].strip()[-30:] if hyphen else None))
        elif "HD-13" in looked and "HD-14" in looked:
            out.append(Line(page, "HD-13", NA, "заголовок в одну строку"))
            out.append(Line(page, "HD-14", NA, "заголовок в одну строку"))
        if m.get("styled") and "HD-18" in looked:
            long_styled = len(u.text) > 120
            out.append(Line(page, "HD-18", FINDING if long_styled else OK,
                            "в абзаце заголовка больше текста, чем заголовок" if long_styled
                            else "заголовок — отдельный абзац", f"стр. {u.top}",
                            u.text[:60] if long_styled else None))
    for page in ctx.pages:
        if "HD-11" not in ctx.looked[page]:
            continue
        begins = [u for u in ctx.index.by_page.get(page, ())
                  if "toc" not in u.marks
                  and ("struct" in u.marks or "appendix" in u.marks
                       or any(u is sect for _p, _n, sect in ctx.level1()))]
        for u in begins:
            opens = u.opens or (u.block is not None and u.block.page_break_before)
            name = u.marks.get("struct") or u.text[:30]
            out.append(Line(page, "HD-11", OK if opens else FINDING,
                            "часть начинается с новой страницы" if opens
                            else f"часть «{name}» начата не с новой страницы"))
        if not begins:
            out.append(Line(page, "HD-11", OK,
                            "ни часть работы, ни раздел не начинаются на этом листе"))
    for page in ctx.pages:
        if "HD-19" not in ctx.looked[page]:
            continue
        reading = [u for u in ctx.index.reading.get(page, ()) if not u.in_table and u.text.strip()]
        last_is_head = bool(reading) and any(name in reading[-1].marks for name in HEAD)
        out.append(Line(page, "HD-19", FINDING if last_is_head else OK,
                        "заголовок — последняя строка листа: «" + reading[-1].text[:40] + "»"
                        if last_is_head else "заголовок не остаётся последней строкой листа",
                        f"стр. {reading[-1].top}" if reading else "",
                        reading[-1].text[:40] if last_is_head else None))
    numbers = [u.marks["number"] for u in ctx.index.headings
               if u.marks.get("number") and u.marks["number"][0].isdigit()]
    level1 = [int(split_number(n)[1][0]) for _p, n, _u in ctx.level1()
              if len(split_number(n)[1]) == 1]
    twice = [n for n, c in Counter(n for _p, n, _u in ctx.level1()).items() if c > 1]
    dotted = any(u.marks.get("after") == "точка" for u in ctx.index.headings if u.marks.get("number"))
    if level1 and sorted(level1) != list(range(1, len(level1) + 1)):
        # with the numbering itself broken by dots (HD-08 has said so) the counting of sections
        # is not to be trusted: the one who looks counts them on the pages
        out.append(Line(None, "HD-12", DOUBT if dotted else FINDING,
                        "разделы идут не по порядку: " + ", ".join(map(str, level1))
                        + (" — номера набраны с точками, пересчитайте разделы по листам"
                           if dotted else "")))
    elif twice:
        out.append(Line(None, "HD-12", DOUBT if dotted else FINDING,
                        "номера разделов повторяются: " + ", ".join(twice)
                        + (" — номера набраны с точками, пересчитайте разделы по листам"
                           if dotted else "")))
    elif numbers:
        out.append(Line(None, "HD-12", OK, "нумерация разделов и подразделов последовательная"))
    if ctx.facts is not None:
        auto = ctx.facts.get("auto_hyphenation")
        out.append(Line(None, "HD-15", FINDING if auto else OK,
                        "в файле включён автоматический перенос слов — проверьте заголовки"
                        if auto else "автоматический перенос слов в файле выключен"))
    alias = [(u.page, u.marks["struct"], u.marks.get("struct_alias"))
             for u in ctx.index.units if "struct" in u.marks and u.marks.get("struct_alias")]
    if alias:
        out.append(Line(None, "HD-17", FINDING, "часть названа не так, как в ГОСТ: " + ", ".join(
            f"«{a}» вместо «{s}» (с. {p})" for p, s, a in alias[:4])))
    elif any("struct" in u.marks for u in ctx.index.units):
        out.append(Line(None, "HD-17", OK, "структурные элементы названы как в ГОСТ"))
    return out


def check_toc(ctx: Context) -> list[Line]:
    """The contents: what it names, and whether the numbers of its pages are true."""
    out: list[Line] = []
    entries = ctx.index.toc_entries()
    if not entries:
        if "TOC-01" in ctx.work_rules or "TOC-02" in ctx.work_rules:
            if ctx.contents_pages:
                # the heading of the contents is there, but its entries did not parse — often
                # a contents typed by hand, without leaders: the one who looks reads it
                for rule in ("TOC-01", "TOC-02", "TOC-03", "TOC-04", "TOC-05", "TOC-06"):
                    if rule in ctx.work_rules:
                        out.append(Line(None, rule, DOUBT,
                                        "содержание не разобрано автоматикой (записи без "
                                        "отточия?) — сверьте записи и их номера страниц по "
                                        "листу содержания"))
            else:
                for rule in ("TOC-01", "TOC-02", "TOC-03", "TOC-04", "TOC-05", "TOC-06"):
                    if rule in ctx.work_rules:
                        out.append(Line(None, rule, NA,
                                        "содержания в работе нет — нечего сверять"))
        return out
    if "TOC-01" in ctx.work_rules:
        field = bool(ctx.facts and (ctx.facts.get("toc_field") or ctx.facts.get("toc_sdt"))) \
            or any(u.block is not None and u.block.in_toc for u, _t in entries)
        out.append(Line(None, "TOC-01", OK if field else FINDING,
                        "содержание собрано полем оглавления" if field
                        else "содержание набрано вручную — без поля оглавления"))
    if ctx.kind is None:
        out.append(Line(None, "TOC-02", DOUBT,
                        f"вид работы {ctx.kind_how} — обязательные записи содержания решите сами"))
    else:
        texts = [text_key(t["text"]) for _u, t in entries]
        # the contents does not name itself — nor the sheets the rules keep out of it
        need = [name for name in (ctx.kind_info().get("required_parts") or [])
                if name != "СОДЕРЖАНИЕ" and name not in NOT_IN_TOC]
        gone = [name for name in need
                if not any(t.startswith(text_key(name)) or text_key(name).startswith(t)
                           for t in texts)]
        if gone:
            out.append(Line(None, "TOC-02", FINDING,
                            "в содержании нет " + ", ".join(f"«{name}»" for name in gone)))
        else:
            out.append(Line(None, "TOC-02", OK, "обязательные части в содержании есть"))
    wrong = [(t["text"], t["page"], min(w)) for u, t in entries
             if t.get("where") and t["page"] is not None and min(t["where"]) != t["page"]]
    if wrong:
        out.append(Line(None, "TOC-03", FINDING,
                        "номера страниц в содержании не совпадают с фактическими: " + "; ".join(
                            f"«{text[:30]}» — {said}, фактически {fact}"
                            for text, said, fact in wrong[:5])
                        + (" и другие" if len(wrong) > 5 else "")))
    else:
        out.append(Line(None, "TOC-03", OK, "номера страниц в содержании совпадают с фактическими"))
    seq = [t["page"] for _u, t in entries if t["page"] is not None]
    broken = any(a > b for a, b in zip(seq, seq[1:]))
    out.append(Line(None, "TOC-04", FINDING if broken else OK,
                    "номера страниц в содержании идут не по возрастанию" if broken
                    else "номера страниц в содержании идут по возрастанию"))
    if ghost := [t["text"] for _u, t in entries if not t.get("where")]:
        out.append(Line(None, "TOC-05", FINDING, "в содержании записи, которых нет в тексте: "
                        + ", ".join(f"«{text[:40]}»" for text in ghost[:4])))
    else:
        out.append(Line(None, "TOC-05", OK, "все записи содержания найдены в тексте"))
    missing = []
    for u in ctx.index.headings:
        m = u.marks
        if "toc" in m or m.get("struct") in NOT_IN_TOC or m.get("struct") == "СОДЕРЖАНИЕ":
            continue
        if m.get("heading") is not None and m["heading"] > 2:
            continue
        if not any(text_key(t["text"]) == text_key(u.text) for _u, t in entries):
            missing.append((u.page, u.text))
    if missing:
        out.append(Line(None, "TOC-06", FINDING, "в содержании нет заголовков: " + ", ".join(
            f"«{text[:40]}» (с. {p})" for p, text in missing[:4])))
    else:
        out.append(Line(None, "TOC-06", OK, "все разделы и подразделы названы в содержании"))
    for page in sorted({u.page for u, _t in entries}):
        here = [(u, t) for u, t in entries if u.page == page]
        if "TOC-07" in ctx.looked.get(page, ()):
            plain = [t for _u, t in here if t.get("leader_kind") in ("ничего", "пробелы")
                     and t["page"] is not None]
            first = min((u.top or 1 for u, _t in here))
            out.append(Line(page, "TOC-07", FINDING if plain else OK,
                            "номера страниц не отделены отточием: «" + plain[0]["text"][:40] + "»"
                            if plain else "записи с отточием, номера у правого края",
                            f"стр. {first}", plain[0]["text"][:40] if plain else None))
        if "TOC-08" in ctx.looked.get(page, ()):
            secs = [t.get("indent") for _u, t in here
                    if re.match(r"^\d+(?!\.)", t["text"]) and t.get("indent") is not None]
            subs = [t.get("indent") for _u, t in here
                    if re.match(r"^\d+\.\d", t["text"]) and t.get("indent") is not None]
            if secs and subs and max(subs) <= max(secs) + 0.2:
                out.append(Line(page, "TOC-08", FINDING,
                                "обозначения подразделов не сдвинуты относительно разделов"))
            elif secs or subs:
                out.append(Line(page, "TOC-08", OK, "подразделы сдвинуты относительно разделов"))
            else:
                out.append(Line(page, "TOC-08", NA, "записей с отступами нет"))
    for u in [u for u in ctx.index.units if u.marks.get("struct") == "СОДЕРЖАНИЕ"]:
        out.append(Line(u.page, "TOC-09", FINDING if u.marks.get("struct_alias") else OK,
                        f"заголовок содержания набран «{u.marks.get('struct_alias')}»"
                        if u.marks.get("struct_alias") else "заголовок содержания — «СОДЕРЖАНИЕ»"))
    return out


def check_num(ctx: Context) -> list[Line]:
    """The numbers of the pages: where they stand and how they run."""
    out: list[Line] = []
    for page in ctx.pages:
        looked, sheet = ctx.looked[page], ctx.sheets[page]
        number = sheet.get("number")
        if "NUM-03" in looked:
            out.append(Line(page, "NUM-03", FINDING if number else OK,
                            f"на титульном листе проставлен номер «{number['text']}»" if number
                            else "номера на титульном листе нет"))
            continue
        if "NUM-01" in looked and ctx.profiles[page].get("rendered") and number is None:
            out.append(Line(page, "NUM-01", FINDING, "номер страницы не найден"))
            continue
        if "NUM-02" in looked and number:
            fine = number.get("place") == "внизу" and number.get("align") == "по центру"
            out.append(Line(page, "NUM-02", FINDING if not fine else OK,
                            f"номер «{number['text']}» — {number.get('place')} {number.get('align')}"
                            " вместо внизу по центру" if not fine
                            else f"номер «{number['text']}» внизу по центру"))
        if "NUM-06" in looked and number:
            decorated = number["text"] != str(number["value"])
            out.append(Line(page, "NUM-06", FINDING if decorated else OK,
                            f"номер набран как «{number['text']}»" if decorated
                            else f"номер «{number['text']}» — арабские цифры без точки"))
    if len(ctx.pages) > 1:
        second = ctx.sheets.get(2, {}).get("number")
        if second is not None:
            out.append(Line(None, "NUM-04", OK if second.get("value") == 2 else FINDING,
                            "титульный лист включён в нумерацию: на с. 2 стоит «2»"
                            if second.get("value") == 2
                            else f"на втором листе стоит номер «{second.get('value')}» — титульный "
                                 "лист не включён в общую нумерацию"))
        else:
            first = next((ctx.sheets[p].get("number") for p in ctx.pages if p > 1
                          and ctx.sheets[p].get("number")), None)
            out.append(Line(None, "NUM-04", OK if first and first.get("value") == 2 else FINDING,
                            f"первый видимый номер страниц — «{first.get('value') if first else '—'}»"
                            " (на втором листе должен стоять «2»)"))
    runs = ctx.index.numbers.get("runs") or []
    offsets = {run["state"][0] for run in runs if run["state"][0] is not None}
    if len(offsets) > 1:
        out.append(Line(None, "NUM-05", FINDING, "нумерация страниц не сквозная: " + "; ".join(
            f"с. {run['from']}–{run['to']} — номер листа "
            + ("совпадает с номером страницы" if run["state"][0] == 0
               else f"{'больше' if run['state'][0] > 0 else 'меньше'} на {abs(run['state'][0])}")
            for run in runs if run["state"][0] is not None)[:400]))
    elif offsets:
        out.append(Line(None, "NUM-05", OK, "нумерация страниц сквозная"))
    if ctx.facts:
        fields = [s for s in ctx.facts.get("sections") or []
                  if (s.get("footer") or {}).get("page_field")]
        if any(ctx.sheets[p].get("number") for p in ctx.pages):
            out.append(Line(None, "NUM-07", OK if fields else FINDING,
                            "номер страницы — поле в колонтитуле" if fields
                            else "номера есть на листах, а поля номера страницы в колонтитулах "
                                 "файла нет — похоже, номера набраны вручную"))
        elif fields:
            out.append(Line(None, "NUM-07", OK, "номер страницы — поле в колонтитуле"))
    return out


def check_fig(ctx: Context) -> list[Line]:
    """The pictures: their captions, their numbers, the references to them."""
    out: list[Line] = []
    figures = [u for u in ctx.index.units if u.marks.get("caption") == "fig"]
    for page in ctx.pages:
        looked = ctx.looked[page]
        pics = [p for p in ctx.index.pictures if p["page"] == page]
        caps = [u for u in figures if u.page == page]
        if "FIG-01" in looked and pics:
            bare = [p for p in pics if p["caption"] is None]
            if bare:
                out.append(Line(page, "FIG-01", FINDING, "рисунок без подписи: "
                                + ", ".join(f"стр. {p['n']}" for p in bare[:4])))
            else:
                out.append(Line(page, "FIG-01", OK,
                                f"у всех рисунков листа есть подпись ({len(pics)})"))
        for u in caps:
            m = u.marks
            if "FIG-02" in looked:
                bad = []
                if m.get("sep") not in ("—", "–"):
                    bad.append("без тире" if m.get("sep") is None else f"разделитель «{m['sep']}»")
                if m.get("dot"):
                    bad.append("точка в конце")
                if m.get("name") and m["name"][:1].islower():
                    bad.append("название со строчной буквы")
                out.append(Line(page, "FIG-02", FINDING if bad else OK,
                                (f"подпись «{u.text[:40]}» — " + ", ".join(bad)) if bad
                                else f"подпись «{u.text[:40]}» вида «Рисунок N — Название»",
                                f"стр. {u.top}", u.text[:50]))
            if "FIG-07" in looked:
                above = m.get("picture") or []
                if not above:
                    out.append(Line(page, "FIG-07", DOUBT,
                                    f"подпись «{u.text[:40]}» — рисунка перед ней не найдено: "
                                    "проверьте, под чем она стоит", f"стр. {u.top}", u.text[:40]))
                elif not _centred(u):
                    out.append(Line(page, "FIG-07", FINDING,
                                    f"подпись «{u.text[:40]}» не по центру", f"стр. {u.top}",
                                    u.text[:40]))
                else:
                    out.append(Line(page, "FIG-07", OK,
                                    f"подпись «{u.text[:40]}» под рисунком, по центру"))
            if "FIG-11" in looked and len(u.lines) > 1:
                spaces = [i.get("space") for i in ctx.rows_of(u) if i.get("space")]
                if spaces and max(spaces) > 1.25:
                    out.append(Line(page, "FIG-11", FINDING,
                                    "многострочная подпись набрана не через один интервал "
                                    f"(шаг {num(max(spaces))})", f"стр. {u.top}", u.text[:40]))
                elif spaces:
                    out.append(Line(page, "FIG-11", OK, f"шаг строк подписи {num(max(spaces))}"))
            if "FIG-18" in looked:
                if len(u.lines) > 1:
                    hyphen = next((line for line in u.lines[:-1]
                                   if line.rstrip().endswith("-")), None)
                    out.append(Line(page, "FIG-18", FINDING if hyphen else OK,
                                    "в наименовании рисунка перенесено слово" if hyphen
                                    else "слова в наименовании не переносились", f"стр. {u.top}",
                                    (hyphen.strip()[-30:] if hyphen else None)))
                else:
                    out.append(Line(page, "FIG-18", NA, "подпись в одну строку"))
        for p in pics:
            if "FIG-08" in looked:
                dpi = p.get("dpi")
                if dpi is None:
                    out.append(Line(page, "FIG-08", NA,
                                    "расчётное разрешение неизвестно (схема или вектор)"))
                elif dpi < 100:
                    out.append(Line(page, "FIG-08", FINDING,
                                    f"расчётное разрешение рисунка {dpi} dpi — размытый снимок"))
                else:
                    out.append(Line(page, "FIG-08", OK, f"расчётное разрешение {dpi} dpi"))
            if "FIG-09" in looked:
                beyond = (p.get("left") is not None and p["left"] < -0.1) or \
                         (p.get("right") is not None and p["right"] < -0.1)
                out.append(Line(page, "FIG-09", FINDING if beyond else OK,
                                f"рисунок (стр. {p['n']}) выходит за поля" if beyond
                                else f"рисунок (стр. {p['n']}) внутри полей"))
            if "FIG-12" in looked and p["caption"]:
                if p["caption"][0] != page:
                    out.append(Line(page, "FIG-12", FINDING,
                                    f"подпись рисунка (стр. {p['n']}) — на другом листе (с. "
                                    f"{p['caption'][0]})"))
                else:
                    out.append(Line(page, "FIG-12", OK,
                                    f"подпись рисунка (стр. {p['n']}) на том же листе"))
    main = [u for u in figures if not _in_appendix(ctx, u)]
    digits = sorted(int(n) for n in (u.marks["number"] for u in main) if n.isdigit())
    if digits and digits != list(range(1, len(digits) + 1)):
        out.append(Line(None, "FIG-03", FINDING,
                        "нумерация рисунков не последовательна: " + ", ".join(map(str, digits))))
    elif [u for u in main if u.marks.get("number")]:
        out.append(Line(None, "FIG-03", OK, "нумерация рисунков сквозная"))
    else:
        out.append(Line(None, "FIG-03", NA, "нумерованных рисунков в работе нет"))
    cited, objects = ctx.index.cited, ctx.index.objects
    if gone := [n for (kind, n) in objects if kind == "рисунок" and not cited.get((kind, n))]:
        out.append(Line(None, "FIG-04", FINDING,
                        "нет ссылки в тексте: " + ", ".join(f"рисунок {n}" for n in gone[:6])))
    elif objects:
        out.append(Line(None, "FIG-04", OK, "на все рисунки есть ссылки"))
    if broken := [r for r in ctx.index.refs if r["kind"] == "рисунок" and not r["where"]]:
        out.append(Line(None, "FIG-05", FINDING, "ссылки на несуществующие рисунки: " + ", ".join(
            f"«{r['said']}» (с. {r['page']})" for r in broken[:5])))
    elif [r for r in ctx.index.refs if r["kind"] == "рисунок"]:
        out.append(Line(None, "FIG-05", OK, "все ссылки ведут на имеющиеся рисунки"))
    else:
        out.append(Line(None, "FIG-05", NA, "ссылок на рисунки в тексте нет"))
    if short := [r for r in ctx.index.refs if r["kind"] == "рисунок" and r["short"] and r["where"]]:
        out.append(Line(None, "FIG-06", FINDING, "ссылки с сокращением: " + ", ".join(
            f"«{r['said']}» (с. {r['page']})" for r in short[:5])))
    elif [r for r in ctx.index.refs if r["kind"] == "рисунок"]:
        out.append(Line(None, "FIG-06", OK, "ссылки пишут слово «рисунок» полностью"))
    else:
        out.append(Line(None, "FIG-06", NA, "ссылок на рисунки в тексте нет"))
    in_app = [u for u in figures if _in_appendix(ctx, u)]
    plain_numbers = [u.marks["number"] for u in in_app
                     if u.marks.get("number") and "." not in u.marks["number"]]
    if plain_numbers:
        out.append(Line(None, "FIG-10", FINDING,
                        "рисунки в приложении пронумерованы без обозначения приложения: "
                        + ", ".join(plain_numbers[:5])
                        + (" и другие" if len(plain_numbers) > 5 else "")))
    elif in_app:
        out.append(Line(None, "FIG-10", OK, "рисунки приложений с обозначением"))
    else:
        out.append(Line(None, "FIG-10", NA, "рисунков в приложениях нет"))
    checked = 0
    for p in ctx.index.pictures:
        if not p["caption"]:
            continue
        number = next((u.marks.get("number") for u in figures
                       if u.page == p["caption"][0] and u.top == p["caption"][1]), None)
        if not number:
            continue
        checked += 1
        said = [r["page"] for r in cited.get(("рисунок", number), [])]
        if said and min(said) < p["page"] - 1:
            out.append(Line(None, "FIG-19", FINDING,
                            f"рисунок {number} стоит на с. {p['page']}, впервые упомянут на с. "
                            f"{min(said)} — дальше, чем на следующей странице", f"с. {p['page']}"))
    if checked and not any(one.rule == "FIG-19" and one.status == FINDING for one in out):
        out.append(Line(None, "FIG-19", OK,
                        "рисунки стоят не дальше следующей страницы после первого упоминания"))
    elif not checked:
        out.append(Line(None, "FIG-19", NA, "нумерованных рисунков с подписями нет"))
    return out


def _in_appendix(ctx: Context, u) -> bool:
    """Whether a paragraph — or a page number, for a table — stands in an appendix."""
    page = u if isinstance(u, int) else u.page
    return (ctx.index.where.get(page) or "").startswith("приложение")


def check_tab(ctx: Context) -> list[Line]:
    """The tables: their names, their numbers, the references, the carrying over."""
    out: list[Line] = []
    named = [u for u in ctx.index.units if u.marks.get("caption") == "tab"]
    groups = ctx.index.page_tables
    for page in ctx.pages:
        looked = ctx.looked[page]
        here = [g for g in groups if any(part["page"] == page for part in g["parts"])]
        caps = [u for u in named if u.page == page]
        if "TAB-01" in looked and here:
            unnamed = [g for g in here if g["parts"][0]["page"] == page
                       and (g["number"] is None or g["name"] is None)]
            if unnamed:
                out.append(Line(page, "TAB-01", FINDING, "таблица без номера или наименования: "
                                + ", ".join(ctx.row_at(page, g["parts"][0]["box"][1])
                                            for g in unnamed[:3])))
            elif any(g["parts"][0]["page"] == page for g in here):
                out.append(Line(page, "TAB-01", OK,
                                f"у таблиц листа есть номер и наименование ({len(here)})"))
            else:
                out.append(Line(page, "TAB-01", NA,
                                "таблицы листа продолжаются с предыдущего — наименование там"))
        elif "TAB-01" in looked:
            out.append(Line(page, "TAB-01", NA, "таблиц листа нет"))
        for u in caps:
            if "TAB-02" not in looked:
                continue
            m, bad = u.marks, []
            if m.get("sep") not in ("—", "–"):
                bad.append("не того вида")
            if m.get("dot"):
                bad.append("точка в конце")
            lefts = [i["left"] for i in ctx.rows_of(u) if i.get("left") is not None]
            if lefts and min(lefts) > 0.3:
                bad.append("с абзацным отступом")
            out.append(Line(page, "TAB-02", FINDING if bad else OK,
                            (f"наименование «{u.text[:40]}» — " + ", ".join(bad)) if bad
                            else f"наименование «{u.text[:40]}» над таблицей слева",
                            f"стр. {u.top}", u.text[:50]))
        if "TAB-02" in looked and here and not caps:
            out.append(Line(page, "TAB-02", NA,
                            "таблицы листа продолжаются — наименование стоит на листе, где "
                            "таблица начинается"))
        for g in here:
            for part in g["parts"]:
                if part["page"] != page:
                    continue
                if "TAB-06" in looked and part.get("continues"):
                    if part.get("cont"):
                        out.append(Line(page, "TAB-06", OK,
                                        f"над перенесённой частью — «{part['cont'][2][:40]}»"))
                    else:
                        out.append(Line(page, "TAB-06", FINDING,
                                        "таблица перенесена на лист без строки «Продолжение "
                                        "таблицы N»", ctx.row_at(page, part["box"][1])))
                if "TAB-07" in looked and any(p["page"] == page + 1 for p in g["parts"]):
                    out.append(Line(page, "TAB-07", DOUBT,
                                    f"таблица «{g['number']}» уходит на следующий лист — "
                                    "проверьте по фрагменту, повторяются ли заголовки граф и "
                                    "не разорвана ли строка"))
                if "TAB-10" in looked:
                    if g["parts"][0].get("name_other_page"):
                        out.append(Line(page, "TAB-10", FINDING,
                                        "наименование таблицы осталось на предыдущем листе"))
                    elif g["parts"][0]["page"] == page and g["name"]:
                        out.append(Line(page, "TAB-10", OK,
                                        "наименование над таблицей на том же листе"))
                    else:
                        out.append(Line(page, "TAB-10", NA,
                                        "таблица продолжается — наименование стоит на с. "
                                        f"{g['parts'][0]['page']}"))
        if "TAB-06" in looked and not any(
                part.get("continues") for g in here for part in g["parts"]
                if part["page"] == page):
            out.append(Line(page, "TAB-06", NA, "перенесённой части таблицы на листе нет"))
        if "TAB-07" in looked and not any(
                p["page"] == page + 1 for g in here for p in g["parts"]):
            out.append(Line(page, "TAB-07", NA, "таблицы листа не уходят на следующий лист"))
        if "TAB-10" in looked and not here:
            out.append(Line(page, "TAB-10", NA, "таблицы листа не разобраны (до основной части)"))
        if "TAB-09" in looked:
            spoke = False
            for table in ctx.sheets[page].get("tables") or []:
                cells = [c for c in (table.get("first_row") or []) if c and c.strip()]
                bad = [c for c in cells if c.rstrip().endswith(".")
                       or (c.strip()[:1].islower() and c.strip()[:1].isalpha())]
                if bad:
                    spoke = True
                    out.append(Line(page, "TAB-09", FINDING,
                                    "в заголовках граф точка или строчная буква: «" + bad[0][:30]
                                    + "»", quote=bad[0][:30]))
                elif cells:
                    spoke = True
                    out.append(Line(page, "TAB-09", OK,
                                    "заголовки граф с прописной буквы, без точки"))
            if not spoke and (ctx.sheets[page].get("tables") or []):
                out.append(Line(page, "TAB-09", NA, "заголовки граф таблиц листа не прочитаны"))
            elif not spoke and "TAB-09" in looked:
                out.append(Line(page, "TAB-09", NA, "таблиц листа нет"))
    main_groups = [g for g in groups if not _in_appendix(ctx, g["parts"][0]["page"])]
    digits = sorted(int(g["number"]) for g in main_groups if g["number"] and g["number"].isdigit())
    if digits and digits != list(range(1, len(digits) + 1)):
        out.append(Line(None, "TAB-03", FINDING,
                        "нумерация таблиц не последовательна: " + ", ".join(map(str, digits))))
    elif [g for g in main_groups if g["number"]]:
        out.append(Line(None, "TAB-03", OK, "нумерация таблиц сквозная"))
    cited, objects = ctx.index.cited, ctx.index.objects
    if gone := [n for (kind, n) in objects if kind == "таблица" and not cited.get((kind, n))]:
        out.append(Line(None, "TAB-04", FINDING,
                        "нет ссылки в тексте: " + ", ".join(f"таблица {n}" for n in gone[:6])))
    elif objects:
        out.append(Line(None, "TAB-04", OK, "на все таблицы есть ссылки"))
    if bad := [r for r in ctx.index.refs if r["kind"] == "таблица"
               and (not r["where"] or (r["short"] and r["where"]))]:
        out.append(Line(None, "TAB-05", FINDING, "ссылки на таблицы не те: " + ", ".join(
            f"«{r['said']}» (с. {r['page']})" for r in bad[:5])))
    elif [r for r in ctx.index.refs if r["kind"] == "таблица"]:
        out.append(Line(None, "TAB-05", OK,
                        "ссылки ведут на имеющиеся таблицы, слово «таблица» пишется полностью"))
    else:
        out.append(Line(None, "TAB-05", NA, "ссылок на таблицы в тексте нет"))
    plain_numbers = [g["number"] for g in groups if _in_appendix(ctx, g["parts"][0]["page"])
                     and g["number"] and "." not in g["number"]]
    if plain_numbers:
        out.append(Line(None, "TAB-08", FINDING,
                        "таблицы в приложении пронумерованы без обозначения приложения: "
                        + ", ".join(plain_numbers[:5])))
    elif [g for g in groups if _in_appendix(ctx, g["parts"][0]["page"])]:
        out.append(Line(None, "TAB-08", OK, "таблицы приложений с обозначением"))
    else:
        out.append(Line(None, "TAB-08", NA, "таблиц в приложениях нет"))
    checked = 0
    for g in groups:
        if not g["number"]:
            continue
        checked += 1
        said = [r["page"] for r in cited.get(("таблица", g["number"]), [])]
        start = g["parts"][0]["page"]
        if said and min(said) < start - 1:
            out.append(Line(None, "TAB-14", FINDING,
                            f"таблица {g['number']} стоит на с. {start}, впервые упомянута на с. "
                            f"{min(said)} — дальше, чем на следующей странице", f"с. {start}"))
    if checked and not any(one.rule == "TAB-14" and one.status == FINDING for one in out):
        out.append(Line(None, "TAB-14", OK,
                        "таблицы стоят не дальше следующей страницы после первого упоминания"))
    elif not checked:
        out.append(Line(None, "TAB-14", NA, "нумерованных таблиц нет"))
    return out


def check_eq(ctx: Context) -> list[Line]:
    """The formulas: their numbers and the word «где»."""
    out: list[Line] = []
    refs = [r for r in ctx.index.refs if r["kind"] == "формула"]
    for page in ctx.pages:
        for u in [u for u in ctx.index.formulas if u.page == page]:
            if "EQ-01" in ctx.looked[page]:
                number = u.marks["formula"]["number"]
                if refs and not number:
                    out.append(Line(page, "EQ-01", FINDING,
                                    "формула без номера, а ссылки на формулы в тексте есть",
                                    f"стр. {u.top}", u.text[:40]))
                elif not refs:
                    out.append(Line(page, "EQ-01", NA,
                                    "на формулы нет ссылок — номера не требуются"))
                else:
                    out.append(Line(page, "EQ-01", OK, f"формула с номером ({number})"))
            if "EQ-02" not in ctx.looked[page]:
                continue
            reading = [v for v in ctx.index.reading.get(page, ())
                       + ctx.index.reading.get(page + 1, ())
                       if not v.in_table and "formula" not in v.marks and v.text.strip()]
            after = next((v for v in reading if v.page > u.page
                          or (v.page == u.page and v.top is not None and v.top > u.top)), None)
            if after is None or len(after.text) > 120 or after.text[:1].isupper():
                out.append(Line(page, "EQ-02", NA, "пояснения символов рядом не найдено"))
            elif squash(after.text).lower().startswith("где"):
                colon = ":" in after.text[:4]
                out.append(Line(page, "EQ-02", FINDING if colon else OK,
                                "после «где» стоит двоеточие" if colon
                                else "пояснение символов начинается со слова «где»",
                                f"стр. {after.top}", after.text[:40]))
            else:
                out.append(Line(page, "EQ-02", DOUBT,
                                f"после формулы идёт «{after.text[:40]}» — если это пояснение "
                                "символов, оно должно начинаться со слова «где»",
                                f"стр. {after.top}", after.text[:40]))
    return out


def check_app(ctx: Context) -> list[Line]:
    """The appendices: their letters, their headings, the references to them."""
    out: list[Line] = []
    letters = ctx.spec.get("appendix_letters",
                           "АБВГДЕЖИКЛМНПРСТУФХЦШЩЭЮЯ")
    order = []
    for u in ctx.index.appendices:
        page, app = u.page, u.marks["appendix"]
        letter = app["letter"]
        order.append((letter, page))
        opens = u.opens or (u.block is not None and u.block.page_break_before)
        out.append(Line(page, "APP-01", OK if opens else FINDING,
                        "приложение начинается с новой страницы" if opens
                        else f"приложение {letter} начато не с новой страницы"))
        first = squash(u.text).split(" ")[0] if squash(u.text) else ""
        ok02 = first.isupper() and first.upper().startswith("ПРИЛОЖЕНИЕ") and _centred(u)
        out.append(Line(page, "APP-02", FINDING if not ok02 else OK,
                        f"«{u.text[:30]}» — не прописными или не по центру" if not ok02
                        else "«ПРИЛОЖЕНИЕ» прописными по центру вверху листа",
                        f"стр. {u.top}", u.text[:40]))
        bad = []
        if re.search(r"ПРИЛОЖЕНИЕ\s+[А-ЯЁA-Z]\.", squash(u.text).upper()):
            bad.append("точка после обозначения")
        title = app.get("title") or ""
        if title.endswith("."):
            bad.append("точка в конце заголовка")
        if title[:1].islower():
            bad.append("заголовок со строчной буквы")
        out.append(Line(page, "APP-03", FINDING if bad else OK,
                        "; ".join(bad) if bad else "обозначение и заголовок по правилам",
                        f"стр. {u.top}", u.text[:40]))
        if letter not in letters and not (len(letter) == 1 and letter.isalpha()
                                          and letter not in "IO"):
            out.append(Line(page, "APP-04", FINDING,
                            f"приложение обозначено «{letter}» — буквой, которой не обозначают",
                            f"стр. {u.top}", u.text[:40]))
    plain = [l for l, _p in order]
    expected = [letters[i] if i < len(letters) else "?" for i in range(len(plain))]
    if plain and plain != expected:
        out.append(Line(None, "APP-04", FINDING,
                        "приложения обозначены " + ", ".join(plain)
                        + ", а по порядку — " + ", ".join(expected)))
    cited = ctx.index.cited
    if gone := [u.marks["appendix"]["letter"] for u in ctx.index.appendices
                if not cited.get(("приложение", u.marks["appendix"]["letter"]))]:
        out.append(Line(None, "APP-05", FINDING,
                        "нет ссылки в тексте: " + ", ".join(f"приложение {l}" for l in gone)))
    elif ctx.index.appendices:
        out.append(Line(None, "APP-05", OK, "на все приложения есть ссылки"))
    else:
        out.append(Line(None, "APP-05", NA, "приложений в работе нет"))
    first_said = ctx.index.first_said
    if first_said and order:
        said_order = [l for l, _n in sorted(first_said.items(), key=lambda item: item[1])
                      if l in plain]
        if said_order and said_order != [l for l, _p in order if l in said_order]:
            out.append(Line(None, "APP-06", FINDING,
                            "приложения идут не в порядке ссылок на них: ссылки "
                            + " → ".join(said_order) + ", в работе " + " → ".join(plain)))
        elif said_order:
            out.append(Line(None, "APP-06", OK, "приложения идут в порядке ссылок"))
        else:
            out.append(Line(None, "APP-06", NA,
                            "ссылок на приложения в тексте нет — порядок не с чем сравнить"))
    elif order:
        out.append(Line(None, "APP-06", NA,
                        "ссылок на приложения в тексте нет — порядок не с чем сравнить"))
    else:
        out.append(Line(None, "APP-06", NA, "приложений в работе нет"))
    return out


def check_src(ctx: Context) -> list[Line]:
    """The list of sources: numbers, references, the order."""
    out: list[Line] = []
    for page in ctx.pages:
        here = [u for u in ctx.index.sources if u.page == page]
        if not here:
            continue
        looked = ctx.looked[page]
        if "SRC-01" in looked:
            unnumbered = [u for u in here if u.marks.get("source") is None]
            if unnumbered:
                out.append(Line(page, "SRC-01", FINDING,
                                "запись источника без номера: «" + unnumbered[0].text[:40] + "»",
                                f"стр. {unnumbered[0].top}", unnumbered[0].text[:40]))
            else:
                out.append(Line(page, "SRC-01", OK, "записи источников пронумерованы"))
        if "SRC-02" in looked:
            indents = [u.sheet.get("indent") for u in here if u.sheet.get("indent") is not None]
            numbers = [u.marks["source"] for u in here if u.marks.get("source") is not None]
            bad = []
            if indents and max(abs(v - 1.25) for v in indents) > 0.15:
                bad.append(f"абзацный отступ записей {num(indents[0], 2)} см вместо 1,25")
            if numbers and numbers != list(range(numbers[0], numbers[0] + len(numbers))):
                bad.append("нумерация записей сбита: " + ", ".join(map(str, numbers[:8])))
            out.append(Line(page, "SRC-02", FINDING if bad else OK,
                            "; ".join(bad) if bad
                            else "записи пронумерованы по порядку, отступ 1,25 см"))
        if "SRC-07" in looked:
            for u in here:
                text = u.text
                if "http" in text.lower() or "url" in text.lower():
                    if "дата обращения" not in text.lower():
                        out.append(Line(page, "SRC-07", FINDING,
                                        "электронный ресурс без даты обращения", f"стр. {u.top}",
                                        text[:60]))
                    elif "url:" not in text.lower() and "url " not in text.lower():
                        out.append(Line(page, "SRC-07", FINDING,
                                        "адрес ресурса приведён без «URL:»", f"стр. {u.top}",
                                        text[:60]))
                    else:
                        out.append(Line(page, "SRC-07", OK, "есть URL и дата обращения"))
                else:
                    out.append(Line(page, "SRC-07", NA, "не электронный ресурс"))
    objects, cited = ctx.index.objects, ctx.index.cited
    if gone := [n for (kind, n) in objects if kind == "источник" and not cited.get((kind, n))]:
        out.append(Line(None, "SRC-03", FINDING,
                        "источники, не упомянутые в тексте: " + ", ".join(gone[:8])))
    elif objects:
        out.append(Line(None, "SRC-03", OK, "все источники упомянуты в тексте"))
    if broken := [r for r in ctx.index.refs if r["kind"] == "источник" and not r["where"]]:
        out.append(Line(None, "SRC-04", FINDING,
                        "ссылки на источники, которых нет в списке: " + ", ".join(
                            f"[{r['number']}] (с. {r['page']})" for r in broken[:5])))
    elif ctx.index.refs:
        out.append(Line(None, "SRC-04", OK, "все ссылки ведут на источники списка"))
    listing = [u.marks["source"] for u in ctx.index.sources if u.marks.get("source") is not None]
    ordered = [n for n in dict.fromkeys(r["number"] for r in ctx.index.refs
                                        if r["kind"] == "источник") if n in listing]
    place = {n: i for i, n in enumerate(listing)}
    if ordered and [place[n] for n in ordered] != sorted(place[n] for n in ordered):
        out.append(Line(None, "SRC-05", FINDING,
                        "источники идут не в порядке появления ссылок: впервые упомянуты "
                        + ", ".join(ordered[:8]) + " (в списке: " + ", ".join(map(str, listing[:8]))
                        + ")"))
    elif ordered:
        out.append(Line(None, "SRC-05", OK, "источники в порядке появления ссылок"))
    else:
        out.append(Line(None, "SRC-05", NA,
                        "ссылок на источники в тексте нет — порядок не с чем сравнить"))
    return out


def check_lst(ctx: Context) -> list[Line]:
    """The lists, the notes, the listings."""
    out: list[Line] = []
    for page in ctx.pages:
        looked = ctx.looked[page]
        units = ctx.index.by_page.get(page, ())
        bad_marker = False
        for u in units:
            if "LST-01" in looked and "list" in u.marks:
                marker = u.marks["list"]["marker"].strip()
                fine = marker in ("—", "–", "-") or re.fullmatch(r"[а-яёa-z]\)", marker) \
                    or re.fullmatch(r"\d+\)", marker)
                if not fine:
                    bad_marker = True
                    out.append(Line(page, "LST-01", FINDING,
                                    f"элемент перечисления с маркером «{marker}»",
                                    f"стр. {u.top}", u.text[:40]))
            if "LST-02" in looked and "note" in u.marks:
                head = squash(u.text)[:20]
                if ":" in head.split("—")[0].split("–")[0]:
                    out.append(Line(page, "LST-02", FINDING,
                                    f"примечание оформлено с двоеточием: «{u.text[:40]}»",
                                    f"стр. {u.top}", u.text[:40]))
        if "LST-01" in looked and any("list" in u.marks for u in units) and not bad_marker:
            out.append(Line(page, "LST-01", OK, "перечисления с тире или со скобкой"))
        if "LST-02" in looked:
            notes = [u for u in units if "note" in u.marks]
            if notes and not any(":" in squash(u.text)[:20].split("—")[0].split("–")[0]
                                 for u in notes):
                out.append(Line(page, "LST-02", OK, "примечания оформлены по правилам"))
    # one listing is one decision — a page tells of all its blocks in one line
    runs: dict[int, list] = {}
    for run in ctx.index.listings:
        if not run:
            continue
        page = next((p for p in sorted({u.page for u in run})
                     if "LST-03" in ctx.looked.get(p, ())), None)
        if page is not None:
            runs.setdefault(page, []).append(run)
    for page, here in sorted(runs.items()):
        face = here[0][0].face()
        what = f"листинги листа ({len(here)} блоков кода)"
        if face and not is_mono(face):
            out.append(Line(page, "LST-03", FINDING,
                            f"{what} набраны шрифтом {face} — не моноширинным",
                            f"стр. {here[0][0].top}",
                            (here[0][0].lines[0][:40] if here[0][0].lines else "")))
        elif face:
            out.append(Line(page, "LST-03", OK, f"{what} набраны {face}"))
    for page in ctx.pages:
        if "LST-03" in ctx.looked[page] and page not in runs:
            out.append(Line(page, "LST-03", NA, "моноширинных листингов на листе не найдено"))
    return out


def check_typ_cln(ctx: Context) -> list[Line]:
    """The signs the search found — and what the file keeps that must not be there."""
    out: list[Line] = []
    for page in ctx.pages:
        found: dict[str, list] = {}
        for u in ctx.index.by_page.get(page, ()):
            for name, quote in u.marks.get("traces") or ():
                found.setdefault(name, []).append((u, quote))
            for a, b in u.marks.get("torn") or ():
                found.setdefault("единица оторвана от числа", []).append((u, f"{a} | {b}"))
        for name, places in found.items():
            rule = trace_rule(name)
            if rule is None or rule not in ctx.looked[page]:
                continue
            if name.startswith("заглушка"):
                if page == 1:
                    continue                              # the title sheet: TTL-03 has spoken
                if ctx.profiles[page].get("front"):
                    out.append(Line(page, rule, DOUBT,
                                    f"{name} на листе бланка (задание) — проверьте, заполнено ли "
                                    "поле", f"стр. {places[0][0].top}", places[0][1][:60]))
                    continue
            out.append(Line(page, rule, FINDING,
                            name + (f" — {len(places)} мест" if len(places) > 1 else ""),
                            f"стр. {places[0][0].top}", places[0][1][:60]))
        clean_words = {"CLN-08": "видимого кода поля поиском не найдено",
                       "CLN-09": "надписей поля об ошибке и строк из знаков вопроса нет"}
        for rule, words in clean_words.items():
            if rule in ctx.looked[page] and not any(trace_rule(name) == rule for name in found):
                out.append(Line(page, rule, OK, words))
    if ctx.facts:
        facts, text = ctx.facts, ctx.facts.get("text") or {}
        comments = facts.get("comments") or []
        out.append(Line(None, "CLN-01", FINDING if comments else OK,
                        ("примечания (комментарии): " + "; ".join(
                            f"{c['where']} — «{c['text'][:40]}»" for c in comments[:4]))
                        if comments else "примечаний (комментариев) в файле нет"))
        revisions, tracked = facts.get("revisions") or [], facts.get("track_revisions")
        out.append(Line(None, "CLN-02", FINDING if revisions or tracked else OK,
                        (("непринятые исправления: " + "; ".join(
                            f"{r['kind']} ×{r['n']} ({r['pages']})" for r in revisions[:3]))
                         + ("; режим записи исправлений включён" if tracked else ""))
                        if revisions or tracked else "непринятых исправлений нет"))
        errors = facts.get("errors") or []
        out.append(Line(None, "CLN-03", FINDING if errors else OK,
                        ("ошибки полей: " + "; ".join(f"{e['where']} — «{e['text'][:40]}»»"
                                                      for e in errors[:4])) if errors
                        else "ошибок полей в файле нет"))
        hidden = text.get("hidden") or []
        out.append(Line(None, "CLN-05", FINDING if hidden else OK,
                        ("скрытый текст: " + "; ".join(f"с. {p} «{t[:30]}»" for p, t in hidden[:4]))
                        if hidden else "скрытого текста нет"))
        small = text.get("small") or [0, ""]
        out.append(Line(None, "CLN-06", FINDING if small[0] else OK,
                        f"текста мельче 8 пт — {small[0]} знаков ({small[1]})" if small[0]
                        else "нечитаемо мелкого и белого текста нет"))
        empties = ctx.index.overview.get("empties") or []
        out.append(Line(None, "CLN-07", FINDING if empties else OK,
                        ("пустые абзацы подряд: " + "; ".join(
                            f"с. {p} ¶{a}" + (f"–¶{b}" if b != a else "") + f" ({n})"
                            for p, a, b, n in empties[:4])) if empties
                        else "интервалов пустыми абзацами нет"))
    return out


CHECKERS = (check_ttl, check_st, check_pg, check_ft, check_hd, check_toc, check_num,
            check_fig, check_tab, check_eq, check_app, check_src, check_lst, check_typ_cln)


# ---- putting the verdicts together ---------------------------------------------------------------

def compute(work: Work) -> Verdicts:
    """Everything the code decided of the work, with the rules it left to the one who looks."""
    ctx = Context(work)
    verdicts = Verdicts(ctx.kind, ctx.kind_how)
    lines: list[Line] = []
    for checker in CHECKERS:
        lines += checker(ctx)

    # a rule is spoken of where it is looked at — nowhere else
    kept: list[Line] = []
    for one in lines:
        if one.page is not None and one.rule in WORK_RULES:
            verdicts.warnings.append(f"с. {one.page}: {one.rule} — правило всей работы, "
                                     "перенесено в блок «вся работа»")
            kept.append(Line(None, one.rule, one.status, one.words,
                             one.where or f"с. {one.page}", one.quote))
            continue
        if one.page is not None and one.rule not in ctx.looked[one.page]:
            verdicts.warnings.append(f"с. {one.page}: {one.rule} на этом листе не смотрят — "
                                     "строка не записана")
            continue
        if one.page is None and one.rule not in ctx.work_rules:
            verdicts.warnings.append(f"{one.rule}: в этой работе не проверяется — строка не записана")
            continue
        kept.append(one)
    verdicts.lines = kept

    # what is left to the one who looks: the rules of the picture and of the reading of the text
    for page in ctx.pages:
        for rule in ctx.looked[page]:
            if RULES[rule]["express"] != "auto":
                verdicts.agent_pages.setdefault(page, []).append(rule)
    for rule in ctx.work_rules:
        if RULES[rule]["express"] != "auto":
            verdicts.agent_whole.append(rule)

    # every rule that can be decided must be spoken of — honestly, when the code has no logic for it
    have = {(one.page, one.rule) for one in verdicts.lines}
    for page in ctx.pages:
        for rule in ctx.looked[page]:
            if (page, rule) in have or RULES[rule]["express"] != "auto":
                continue
            verdicts.lines.append(Line(page, rule, UNVERIFIED,
                                       "экспресс: у автоматики нет проверки для этого правила"))
    for rule in ctx.work_rules:
        if (None, rule) in have or RULES[rule]["express"] != "auto":
            continue
        verdicts.lines.append(Line(None, rule, UNVERIFIED,
                                   "экспресс: у автоматики нет проверки для этого правила"))
    return verdicts


# ---- the journal of the express run ----------------------------------------------------------------

def write_journal(work: Work, verdicts: Verdicts, audit: list[int]) -> list[Path]:
    """Writes the journal of the express run: ``pages-auto.md`` with the pages the code decided,
    and ``eye.md`` with the whole work and the pages of the one who looks. Returns the files."""
    ctx = Context(work)
    folder = Path(work.work_dir) / JOURNAL
    folder.mkdir(parents=True, exist_ok=True)
    for stale in folder.glob("*.md"):
        stale.unlink()
    (folder / "problems.txt").unlink(missing_ok=True)
    pictures = bool(work.images)
    mine = set(verdicts.agent_pages) | {one.page for one in verdicts.doubts
                                        if one.page is not None} | set(audit)
    mine.discard(None)

    def header(page: int, agent_note: str = "") -> list[str]:
        profile = ctx.profiles[page]
        rules = sorted(ctx.looked[page])
        eye = [r for r in rules if RULES[r]["express"] != "auto"]
        picture = f" Картинка: {PAGES}/page-{page:02d}.png." if pictures else " Картинки листа нет."
        named = Index.describe(profile)
        seen = checklist(profile)
        return [f"## с. {page}",
                f"Паспорт: {PASSPORTS}/page-{page:02d}.md.{picture}",
                "Что на листе: " + ("; ".join(named) + "." if named else "ничего."),
                "Правила: " + (short(rules) + (f" — из них решает проверяющий: {short(eye)}" if eye
                                               else "") if rules
                               else "на этом листе не смотрят ни одного правила") + agent_note,
                "Смотреть: " + ("; ".join(seen) + "." if seen else "нечего.")]

    auto = ["# Журнал экспресс: листы, решённые кодом", "",
            "# Решения на этих листах писал код по измерениям паспорта; проверяющий их не правит — "
            "сомнительное решается в eye.md.", "", format_line(pictures), ""]
    eye = ["# Журнал экспресс: вся работа и листы проверяющего", "",
           "# Строки «в порядке» и «замечание» писал код по измерениям; проверяющий решает правила "
           "картинки, разбирает «под вопросом» и правит «вид работы», если код ошибся. Сомнительное "
           "не удаляют — строку заменяют решением.", "", format_line(pictures), ""]
    for page in ctx.pages:
        decisions = [one.text() for one in verdicts.of_page(page)]
        if page not in mine:
            auto += header(page) + [NO_PICTURE] + decisions + [""]
            continue
        block = header(page)
        if page in audit:
            block.append("# Аудит: проверьте лист целиком, и решения кода тоже; несогласие "
                         "запишите «заметкой» или «замечанием».")
        eyes = [r for r in verdicts.agent_pages.get(page, []) if RULES[r]["layers"] == "eye"]
        if pictures:
            if eyes or page in audit:
                block.append("картинка:")
            elif any(one.page == page for one in verdicts.doubts):
                block.append(NO_PICTURE + ", сомнительное видно по паспорту")
            else:
                block.append(NO_PICTURE)         # only the rules the one who reads the text holds
        block += decisions
        for rule in verdicts.agent_pages.get(page, []):
            if RULES[rule]["layers"] != "eye":
                block.append(f"под вопросом: {rule} — экспресс: решает проверяющий, замените "
                             f"строку решением ({RULES[rule]['title']})")
        eye += block + [""]
    whole = [f"## {WHOLE}",
             "вид работы: " + (KIND_WORD.get(verdicts.kind) or "неизвестен"),
             "# Если вид работы не верен — исправьте эту строку: «ВКР / курсовая / практическая / "
             "лабораторная».",
             "Правила: " + short(sorted(ctx.work_rules))
             + (f" — из них решает проверяющий: {short(verdicts.agent_whole)}"
                if verdicts.agent_whole else "")]
    whole += [one.text() for one in verdicts.whole]
    for rule in verdicts.agent_whole:
        whole.append(f"под вопросом: {rule} — экспресс: решает проверяющий, замените строку "
                     f"решением ({RULES[rule]['title'].lower()})")
    eye += whole + [""]
    out = []
    for name, text in (("pages-auto.md", "\n".join(auto).rstrip() + "\n"),
                       ("eye.md", "\n".join(eye).rstrip() + "\n")):
        target = folder / name
        target.write_text(text, encoding="utf-8")
        out.append(target)
    return out
