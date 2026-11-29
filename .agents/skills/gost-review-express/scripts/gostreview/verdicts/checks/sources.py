"""APP — the appendices; SRC — the list of sources; LST — the listings, the lists and the notes.
"""
from __future__ import annotations

import re

from .common import _centred
from ..context import Context
from ..lines import FINDING, Line, NA, OK
from ...pagesheet import num
from ...textutil import is_mono, squash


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
