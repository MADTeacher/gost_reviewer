"""FIG — the figures and their captions; TAB — the tables; EQ — the formulas.
"""
from __future__ import annotations

from .common import _centred, _in_appendix
from ..context import Context
from ..lines import DOUBT, FINDING, Line, NA, OK
from ...pagesheet import num
from ...textutil import squash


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
