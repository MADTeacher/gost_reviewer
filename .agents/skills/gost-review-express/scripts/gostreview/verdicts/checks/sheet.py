"""PG — the sheet and its margins; NUM — the numbers of the pages.
"""
from __future__ import annotations

from ..context import Context
from ...indexes import HEAD
from ..lines import FINDING, Line, NA, OK, UNVERIFIED
from ...pagesheet import num


SIDE_WORD = {"left": "левое", "right": "правое", "top": "верхнее", "bottom": "нижнее"}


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
