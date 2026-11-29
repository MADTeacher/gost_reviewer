"""The line of the page as the passport shows it: the constants of the format (``TEXT``,
``ALIGN``, ``CELL``, the ``MARK`` a listing's key begins with…), how a row is measured and
named (``num``, ``shown``, ``colour``, ``style_code``, ``declared``…) and where a table or a
caption lies (``lying``, ``laid``).
"""
from __future__ import annotations

import re
import unicodedata
from collections import Counter

from ..model import Block, IMG
from ..textutil import is_mono


LINE = {"times": 1.15, "courier": 1.133, "consolas": 1.17, "calibri": 1.22, "cambria": 1.17,
        "arial": 1.15, "tahoma": 1.21, "verdana": 1.16}   # the height of a single-spaced line, in sizes
TEXT = 150            # characters of a row shown in the passport
SIGNS = {IMG: "▫", "\t": "⇥", "\u00ad": "¬"}     # an inline picture, a tabulation, a soft hyphen
SUFFIX = {"tab": "табуляция", "space": "пробел", "nothing": "ничего"}
ALIGN = {"both": "по ширине", "center": "по центру", "left": "по левому краю", "right": "по правому краю"}
BLACK = ("000000", "AUTO")
INSERTED = re.compile(r"[\ue000-\uf8ff]")         # characters of a symbol font («Symbol» dashes)
LEADING = re.compile(r"^[ \t\u00a0]+")
LEADER = re.compile(r"[.…·]{6,}")                  # the leaders of an entry of the contents
CELL = " │ "                                      # separates the cells of one table row
EDGE = 0.3            # cm: a line this close to an edge of the text area reaches it
MARK = "\x00"         # begins the key of a listing, where every sign counts
PATIENCE = 12         # blocks a paragraph of the file may wait for its own on the page
DIRECT = {"p:spacing": "интервал", "p:indent": "отступы", "p:align": "выравнивание",
          "rFonts": "шрифт", "sz": "кегль", "b": "полужирный", "u": "подчёркивание", "color": "цвет"}


def line_height(font: str | None) -> float:
    """The height of a single-spaced line of a face, in sizes of its type."""
    name = (font or "").lower()
    return next((k for key, k in LINE.items() if key in name), 1.15)


def _share(share: float) -> float:
    """A line step in shares of a single line, to the precision a sheet allows: Word lays lines
    out in whole twips, so a step within 0.02 of a multiple of 0.05 is that multiple (1,49 and
    1,51 are the one and a half); anything else keeps its hundredths."""
    near = round(share * 20) / 20
    return near if abs(near - share) <= 0.02 else round(share, 2)


def tighten(text: str) -> str:
    """The text without its spaces and invisible characters, in capitals: the key of a
    listing, where «}» and «},» are different lines."""
    return "".join(ch for ch in unicodedata.normalize("NFKC", text).upper()
                   if not ch.isspace() and ch != "\xad" and unicodedata.category(ch) not in ("Cf", "Cc"))


def monospaced(block: Block) -> bool:
    """The block is set in a monospaced face: a listing, where every sign counts and the
    spaces at the start of a line are its indentation."""
    total = kept = 0
    for seg in block.segs:
        n = len(seg.text.strip())
        if n and seg.text != IMG:
            total += n
            kept += n * (seg.mono or is_mono(seg.font))
    return total > 0 and kept * 2 >= total


def same_start(one: str, two: str) -> int:
    """How many characters the two texts share from the start."""
    n = 0
    for a, b in zip(one, two):
        if a != b:
            break
        n += 1
    return n


def same_end(one: str, two: str) -> int:
    """How many characters the two texts share at the end."""
    return same_start(one[::-1], two[::-1])


def num(value: float | None, digits: int = 2) -> str:
    """«1,25»: a number as it is written in Russian texts; «—» when there is none."""
    if value is None:
        return "—"
    if abs(value) < 0.5 * 10 ** -digits:
        value = 0.0
    return f"{value:.{digits}f}".replace(".", ",")


def shown(text: str, limit: int = TEXT) -> str:
    """The text of a row as the agent reads it: a picture, a tabulation and a soft hyphen are
    made visible, the leaders of the contents are shortened, and a long line is cut with «…»."""
    out = "".join(SIGNS.get(ch, ch if ch.isprintable() or ch == " " else " ") for ch in text).strip()
    out = LEADER.sub("……", out)
    return out if len(out) <= limit else out[:limit - 1].rstrip() + "…"


NAMED = {"YELLOW": "жёлтая", "GREEN": "зелёная", "CYAN": "голубая", "MAGENTA": "пурпурная",
         "BLUE": "синяя", "RED": "красная", "DARKBLUE": "тёмно-синяя", "DARKCYAN": "тёмно-голубая",
         "DARKGREEN": "тёмно-зелёная", "DARKMAGENTA": "тёмно-пурпурная", "DARKRED": "тёмно-красная",
         "DARKYELLOW": "тёмно-жёлтая", "DARKGRAY": "тёмно-серая", "LIGHTGRAY": "светло-серая",
         "BLACK": "чёрная", "WHITE": "белая"}      # the highlighting of Word, as the file names it


def colour(code: str | None) -> str | None:
    """«#0563C1 (синий)»: a colour as the file has it and as it is called; None for black.
    A highlighting of Word is called as Word calls it: «жёлтая»."""
    if not code or code.upper() in BLACK:
        return None
    code = code.upper()
    if code in NAMED:
        return NAMED[code]
    try:
        r, g, b = (int(code[i:i + 2], 16) for i in (0, 2, 4))
    except ValueError:
        return f"#{code}"
    high, low = max(r, g, b), min(r, g, b)

    def near(a, b_):
        return abs(a - b_) <= 40

    if high < 60:
        name = "чёрный"
    elif low > 215:
        name = "белый"
    elif high - low < 32:
        name = "серый"
    elif near(r, g) and min(r, g) > b:
        name = "жёлтый"
    elif near(r, b) and min(r, b) > g:
        name = "пурпурный"
    elif near(g, b) and min(g, b) > r:
        name = "голубой"
    else:
        name = {r: "красный", g: "зелёный", b: "синий"}[high]
    return f"#{code} ({name})"


def _flags(row) -> dict:
    """How a line is set, by the share of its characters: weights, faces, colours — and the words in
    italics: a short italic word («UML и BPMN») is a tenth of the line and is not seen in the share."""
    total = sum(len(s.text.strip()) for s in row.segs if s.text != IMG) or 1
    colours: Counter = Counter()
    faces: Counter = Counter()
    italic = under = 0
    for seg in row.segs:
        n = len(seg.text.strip())
        if not n or seg.text == IMG:
            continue
        italic += n if seg.italic else 0
        under += n if seg.underline else 0
        faces[seg.font or "?"] += n
        if seg.color and seg.color.upper() not in BLACK:
            colours[seg.color.upper()] += n
    words = " ".join(s.text.strip() for s in row.segs if s.italic and s.text.strip() and s.text != IMG)
    return {"bold": round(row.bold, 2), "italic": round(italic / total, 2),
            "underline": round(under / total, 2),
            "colour": colours.most_common(1)[0][0] if colours else None,
            "faces": dict(faces),
            "italic_words": words[:80] + ("…" if len(words) > 80 else "")}


def style_code(info: dict, main: dict) -> str:
    """What a line has that the main text has not: «Consolas 10, полужирный, цвет #0563C1 (синий)»."""
    out = []
    if (info["font"] or None) != (main["font"] or None):
        out.append(info["font"] or "неизвестный шрифт")
    if info["size"] != main["size"]:
        out.append(num(info["size"], 1))
    faces = info.get("faces") or {}
    whole = sum(faces.values()) or 1
    out += [f"часть строки {face}" for face in faces if face != info["font"] and faces[face] < whole / 2]
    for flag, word in (("bold", "полужирный"), ("italic", "курсив"), ("underline", "подчёркнут")):
        if info[flag] >= 0.5:
            out.append(word)
        elif info[flag] >= 0.2:
            out.append("часть строки " + word)
    if 0 < info["italic"] < 0.2 and info.get("italic_words"):
        out.append("курсивом: " + info["italic_words"])
    if info["colour"]:
        out.append("цвет " + colour(info["colour"]))
    return ", ".join(out)


def declared(block: Block) -> str:
    """The paragraph format the file declares for a paragraph: «по ширине, интервал 1,5,
    отступ первой строки 1,25 см» — what is known of it."""
    bits = []
    if block.align in ALIGN:
        bits.append(ALIGN[block.align])
    if block.line is not None:
        bits.append(f"интервал {num(block.line)}")
    if block.line_exact_pt is not None:
        bits.append(f"интервал {num(block.line_exact_pt, 1)} пт")
    if block.first_cm is not None:
        bits.append(f"отступ первой строки {num(block.first_cm)} см" if block.first_cm >= 0
                    else f"выступ {num(-block.first_cm)} см")
    if block.left_cm:
        bits.append(f"слева {num(block.left_cm)} см")
    if block.before_pt:
        bits.append(f"до абзаца {num(block.before_pt, 1)} пт")
    if block.after_pt:
        bits.append(f"после абзаца {num(block.after_pt, 1)} пт")
    return ", ".join(bits)


def para_notes(block: Block) -> tuple[list[str], list[str]]:
    """What the file says about a paragraph beyond its style — facts, in words — and the names
    of what was set on it directly."""
    notes: list[str] = []
    if not block.visible and not block.images:
        notes.append("пустой абзац")
    if block.marker:
        if block.marker_kind == "bullet":
            notes.append(f"маркер списка «{block.marker}»")
        else:
            notes.append(f"автонумерация «{block.marker}», после номера "
                         f"{SUFFIX.get(block.marker_suff, block.marker_suff)}")
    if block.in_toc and not block.style:
        notes.append("запись содержания (поле TOC)")
    if block.page_break_before:
        notes.append("с новой страницы")
    if block.keep_next:
        notes.append("не отрывать от следующего")
    if block.break_after:
        notes.append("после абзаца разрыв страницы или раздела")
    direct = set(block.direct)
    # what was set on the paragraph itself — named, not valued: the values are on the sheet,
    # in the rows of the paragraph
    names = [word for key, word in DIRECT.items() if key in direct]
    if block.fills:
        notes.append("заливка или выделение " + ", ".join("#" + c for c in block.fills))
    if block.fields and not block.in_toc:
        notes.append("поля: " + ", ".join(block.fields))
    if block.formulas:
        notes.append(f"формул: {block.formulas}")
    if block.images:
        notes.append("рисунки: " + ", ".join(
            f"{num(i.width_cm, 1)} × {num(i.height_cm, 1)} см" if i.width_cm and i.height_cm else "без размера"
            for i in block.images))
    if block.comments:
        notes.append(f"примечаний: {block.comments}")
    if block.hidden:
        notes.append(f"скрытый текст: {sum(len(t) for t in block.hidden)} знаков")
    if block.revisions:
        notes.append("записанные исправления: " + ", ".join(f"{k} × {v}" for k, v in sorted(block.revisions.items())))
    inserted = INSERTED.findall(block.visible)
    if inserted:
        notes.append(f"вставленные символы шрифта Symbol: {len(inserted)} — на листе они выглядят "
                     f"иначе и делают строку выше, смотрите строку")
    # spaces at the start of a line of code are its indentation, not a typed indent
    lead = LEADING.match(block.text)
    if lead and block.visible and not monospaced(block):
        notes.append(f"начинается с {'табуляции' if chr(9) in lead.group() else 'пробелов'} "
                     f"({len(lead.group())})")
    return notes, names


def lying(infos: list[dict], declared: str | None = None, goes_before: bool = False) -> dict | None:
    """How a paragraph lies on the sheet, judged by its rows — the facts ``laid`` puts in words:
    ``kind`` («по ширине», «по центру»…), ``first`` — the indent of its first line in cm against
    the lines after it (None for one line and for a paragraph set to the right edge), ``own`` —
    how far the lines after the first stand from the left edge of the text area, ``text`` — the
    words of ``laid``."""
    if not infos:
        return None
    one = len(infos) == 1
    centred = all(abs(i["left"] - i["right"]) <= (0.15 if one else 0.25) for i in infos) \
        and any(i["left"] > EDGE for i in infos) and declared not in ("both", "left", "right")
    if centred:
        return {"kind": "по центру", "first": None, "own": None,
                "text": "одна строка, по центру" if one else "по центру"}
    # to the right edge: every line ends there and they begin in different places (one line
    # alone says nothing — it may just as well be a full line of text)
    right = not one and all(i["right"] <= EDGE for i in infos) \
        and len({round(i["left"], 1) for i in infos[1:]}) > 1
    full = any(i["right"] <= EDGE for i in infos)
    kind = ("по правому краю" if right else "по ширине" if full and not one else
            "по левому краю" if not one else "одна строка")
    if one or goes_before:
        return {"kind": kind, "first": None, "own": None, "text": kind}
    bits = [kind]
    own = min(i["left"] for i in infos[1:])
    first = infos[0]["left"] - own
    if kind != "по правому краю":
        if abs(first) >= 0.1:
            bits.append(f"отступ 1-й строки {num(first)} см" if first > 0 else f"выступ {num(-first)} см")
        else:
            bits.append("без отступа")
        if own > EDGE:
            bits.append(f"слева {num(own)} см")
    return {"kind": kind, "first": first if kind != "по правому краю" else None,
            "own": own if kind != "по правому краю" else None, "text": ", ".join(bits)}


def laid(infos: list[dict], declared: str | None = None, goes_before: bool = False) -> str | None:
    """How a paragraph lies on the sheet, in words: «по ширине, отступ 1-й строки 1,25 см»,
    «по центру», «одна строка, выступ 0,64 см, слева 0,64 см». The left and right values of a
    row are its distances from the edges of the text area.

    ``declared``: the alignment the file gives the paragraph. One line says nothing about
    alignment by itself, so the word of the file decides whether it is centred.
    ``goes_before``: the paragraph began on another page — only its continuation is here, and
    the indent of its first line is not on this page.
    """
    how = lying(infos, declared, goes_before)
    return how["text"] if how else None
