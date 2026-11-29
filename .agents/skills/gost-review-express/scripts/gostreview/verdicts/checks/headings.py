"""HD — the headings of the parts and their numbering; TOC — the table of contents against
the parts.
"""
from __future__ import annotations

import re
from collections import Counter

from .common import _centred
from ..context import Context
from ...indexes import HEAD, key as text_key
from ..lines import DOUBT, FINDING, Line, NA, OK
from ...pagesheet import num
from ...textutil import NOT_IN_TOC, split_number, squash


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
                            "после номера точка" if dotted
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
    wrong = [(t["text"], t["page"], min(t["where"])) for u, t in entries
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
