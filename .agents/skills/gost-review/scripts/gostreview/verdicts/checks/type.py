"""FT — the font, the leading, the indent and the alignment of the text; TYP and CLN — the
typography and the cleanliness that search finds.
"""
from __future__ import annotations

import re
from collections import Counter

from ..context import Context
from ..lines import DOUBT, FINDING, Line, NA, OK, UNVERIFIED
from ...pagesheet import num
from ...rules_meta import trace_rule
from ...textutil import is_mono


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


def check_typ_cln(ctx: Context) -> list[Line]:
    """The signs the search found — and what the file keeps that must not be there."""
    out: list[Line] = []
    for page in ctx.pages:
        found: dict[str, list] = {}
        for u in ctx.index.by_page.get(page, ()):
            for name, quote in u.marks.get("traces") or ():
                found.setdefault(name, []).append((u, quote))
            for _n, a, b in u.marks.get("torn") or ():   # (n, end of the line, start of the next)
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
