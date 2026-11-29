"""The passport as the one who checks reads it: ``markdown`` writes
``passport/page-NN.md`` — the table of the page's rows, its paragraphs, its pictures.
"""
from __future__ import annotations

from .lines import num, style_code
from ..pdf_model import A4


def markdown(sheet: dict, context: dict | None = None) -> str:
    """The passport as the agent reads it.

    ``context`` is what the whole work says of this page (``indexes.for_page``): ``tags`` — words
    added to the lines of its paragraphs («похоже на заголовок», «в содержании: с. 6»), ``tail`` —
    lines about the place of the page in the work.
    """
    context = context or {}
    tags = context.get("tags") or {}
    page = sheet["page"]
    out = [f"# Страница {page}" + (f" из {sheet['of']}" if sheet.get("of") else ""), ""]
    if context.get("has"):
        out += ["Что есть на листе: " + "; ".join(context["has"]) + ".", ""]
    if not sheet.get("rendered"):
        out += ["Страницы не отрендерены: есть только то, что объявлено в файле, — без строк, "
                "полей и номеров страниц (номера страниц приблизительные).", ""]
        out += _paras(sheet, plain=True, tags=tags)
        if context.get("tail"):
            out += ["", "## Место страницы в работе"] + context["tail"]
        return "\n".join(out).rstrip() + "\n"
    main = sheet.get("main") or {}
    size = sheet.get("size") or []
    if size:
        portrait = size[0] <= size[1]
        kind = "A4" if abs(size[0] - A4[0]) <= 0.4 and abs(size[1] - A4[1]) <= 0.4 else (
            "A4 альбомная" if abs(size[0] - A4[1]) <= 0.4 and abs(size[1] - A4[0]) <= 0.4 else "не A4")
        out.append(f"Лист {num(size[0], 1)} × {num(size[1], 1)} см — {kind}.")
    number = sheet.get("number")
    if number:
        deco = "" if number["text"] == str(number["value"]) else f", напечатан как «{number['text']}»"
        face = ", ".join(x for x in (number.get("font"), num(number.get("size"), 1)) if x)
        out.append(f"Номер страницы: «{number['text']}» {number['place']} {number['align']}"
                   + (f" ({face})" if face else "") + deco + ".")
    else:
        out.append("Номер страницы на листе не найден.")
    edges = sheet.get("edges")
    if edges:
        out.append(f"Края текста на листе (от краёв листа до текста): слева {num(edges['left'], 1)}, "
                   f"справа {num(edges['right'], 1)}, сверху {num(edges['top'], 1)}, "
                   f"снизу {num(edges['bottom'], 1)} см.")
    ref = sheet.get("ref") or [None, None]
    out.append(f"Графы «слева» и «справа» — расстояния в см от краёв текста работы: "
               f"слева {num(ref[0])} см и справа {num(ref[1])} см от левого края листа.")
    fonts = [(k, v) for k, v in (sheet.get("fonts") or {}).items() if v]
    if fonts:
        whole = sum(v for _k, v in fonts) or 1
        head, rest = fonts[0], fonts[1:4]
        line = f"Шрифты на странице: {head[0]} — {round(100 * head[1] / whole)} % знаков"
        if rest:
            line += "; ещё " + "; ".join(f"{k} — {round(100 * v / whole)} %" for k, v in rest)
        out.append(line + ".")
    steps = [(k, v) for k, v in (sheet.get("steps") or {}).items() if v]
    if steps:
        line = "Шаг строк (в долях одинарного интервала; 1,50 — полуторный): " + \
               ", ".join(f"{k} ({v})" for k, v in steps[:5])
        gaps = sheet.get("gaps") or []
        if gaps:
            line += ". Пустоты между строками: " + ", ".join(
                f"перед стр. {n} — {num(g, 1)} см" for n, g in gaps)
        out.append(line + ".")
    cell_steps = [(k, v) for k, v in (sheet.get("cell_steps") or {}).items() if v]
    for table in sheet.get("tables") or []:
        box = table["box"]
        out.append(f"Таблица {table['id']} ({'с линиями' if table['borders'] == 'lines' else 'без линий'}), "
                   f"{table['rows']} × {table['cols']}: сверху с {num(box[1], 1)} до {num(box[3], 1)} см, "
                   f"слева с {num(box[0], 1)} до {num(box[2], 1)} см"
                   + ("; продолжение таблицы с предыдущей страницы" if table.get("continues") else "")
                   + "; границы граф от левого края листа: "
                   + " · ".join(num(x, 1) for x in list(table["columns"]) + [table["box"][2]])
                   + (". Шаг строк в таблице: " + ", ".join(f"{k} ({v})" for k, v in cell_steps[:3]) if cell_steps else "")
                   + ".")
    pictures = [r for r in sheet.get("items", []) if r["kind"] == "picture"]
    for pic in pictures:
        dpi = f", {pic['dpi']} dpi" if pic.get("dpi") else ""
        out.append(f"Стр. {pic['n']}: {pic['text'][1:-1]}{dpi}, сверху с {num(pic['top'], 1)} "
                   f"до {num(pic['bottom'], 1)} см, слева с {num(pic['x0'], 1)} до {num(pic['x1'], 1)} см.")
    running = [r for r in sheet.get("items", []) if r.get("tag") == "running"]
    for row in running:
        out.append(f"Повторяющийся текст (колонтитул), стр. {row['n']}: «{row['text']}».")
    out += ["", "| № | сверху, см | слева | справа | шрифт | интервал | абз. | текст |",
            "|---|---|---|---|---|---|---|---|"]
    for info in sheet.get("items", []):
        n = info["n"]
        if info["kind"] == "picture":
            labels = info.get("paras") or []
            out.append(f"| {n} | {num(info['top'], 1)} | {num(info['left'])} | {num(info['right'])} "
                       f"| | | {('¶' + str(labels[0])) if labels else ''} | {info['text']} |")
            continue
        code = style_code(info, main)
        if info.get("cells"):
            codes = []
            for cell in info["cells"]:
                word = style_code(cell, main)
                if word and word not in codes:
                    codes.append(word)
            code = " / ".join(codes)
        if info["step"] is None:
            step = "—"
        elif info["step"] == 0:
            step = "та же строка"
        else:
            step = num(info["space"]) + (f" + пусто {num(info['gap'], 1)} см" if info.get("gap") else "")
        labels = info.get("paras") or []
        if info.get("table") or not labels:
            mark = ""
        else:
            mark = f"¶{labels[0]}" if info.get("first") else "″"
        text = info["text"].replace("|", "¦")
        if info.get("tag") == "number":
            text = f"номер страницы: «{text}»"
        elif info.get("tag") == "running":
            text = f"колонтитул: {text}"
        out.append(f"| {n} | {num(info['y'], 1)} | {num(info['left'])} | {num(info['right'])} "
                   f"| {code} | {step} | {mark} | {text} |")
    out.append("")
    out += _paras(sheet, tags=tags)
    if context.get("tail"):
        out += ["", "## Место страницы в работе"] + context["tail"]
    return "\n".join(out).rstrip() + "\n"


# ---- the paragraphs of the page, one line each ----------------------------------------------

def _alike(one: dict, two: dict) -> bool:
    """Whether two empty paragraphs in a row are described the same way (they take one line)."""
    return bool(one.get("empty") and two.get("empty") and one.get("style") == two.get("style")
                and one.get("notes") == two.get("notes") and one.get("direct") == two.get("direct")
                and (one.get("docx") is not None) == (two.get("docx") is not None))


def _paras(sheet: dict, plain: bool = False, tags: dict | None = None) -> list[str]:
    """The paragraphs of the page, one line each. ``tags``: {№ of a paragraph: [words said of it
    by the indexes of the work]}."""
    tags = tags or {}
    paras = sheet.get("paras") or []
    if not paras:
        return []
    out = ["Абзацы файла (стиль; как задано в файле; особые признаки; текст):" if plain else
           "Абзацы файла на странице (№ — графа «абз.» таблицы; стиль файла; как легло на лист; "
           "особые признаки):"]
    if not plain and sheet.get("direct"):
        out.append("Напрямую задано не меньше чем в пяти абзацах страницы (дальше не повторяется): "
                   + ", ".join(f"{name} — {n}" for name, n in sheet["direct"]) + ".")
    rows: list[list[dict]] = []      # consecutive empty paragraphs described alike take one line
    for para in paras:
        if rows and _alike(rows[-1][-1], para):
            rows[-1].append(para)
        else:
            rows.append([para])
    cells = [tuple(row[0].get("cell") or ()) for row in rows]
    for k, row in enumerate(rows):
        para, cell = row[0], cells[k]
        first = k == 0 or cells[k - 1] != cell
        last = k == len(rows) - 1 or cells[k + 1] != cell
        if cell and not plain:
            if first and not last:
                # the paragraphs of one cell of a table are listed under the name of the cell
                end = k
                while end + 1 < len(cells) and cells[end + 1] == cell:
                    end += 1
                out.append(f"- Таблица {cell[0]} файла, строка {cell[1]} — ¶{row[0]['id']}–¶{rows[end][-1]['id']}:")
        if para.get("style"):
            bits = [f"¶{para['id']} — «{para['style']}»"]
        elif plain or para.get("docx") is not None:
            bits = [f"¶{para['id']} (без стиля)"]
        else:
            bits = [f"¶{para['id']}"]
        bits += tags.get(para["id"], [])
        if len(row) > 1:
            bits[0] += f"–¶{row[-1]['id']}"
        if plain:
            if para.get("declared"):
                bits.append(para["declared"])
        elif para.get("rows"):
            bits.append("на листе: " + ", ".join(
                x for x in (para.get("laid"), f"шаг {num(para['pitch_pt'], 1)} пт" if para.get("pitch_pt") else None)
                if x))
            if para.get("declared"):
                bits.append("в файле: " + para["declared"])
        if para.get("direct"):
            bits.append("напрямую: " + ", ".join(para["direct"]))
        if cell and first and last and not plain:
            bits.append(f"таблица {cell[0]} файла, строка {cell[1]}")
        bits += para.get("notes") or []
        line = "; ".join(bits)
        if para.get("text"):
            line += f" — «{para['text']}»"
        out.append(("  - " if cell and not plain and not (first and last) else "- ") + line)
    return out
