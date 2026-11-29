"""TTL — the title sheet; ST — the parts of the work and their order.
"""
from __future__ import annotations

from collections import Counter

from ..context import Context
from ...indexes import HEAD
from ..lines import DOUBT, FINDING, KIND_WORD, Line, NA, OK
from ...textutil import flat, pages_word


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
