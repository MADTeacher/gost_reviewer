"""Signs typed in the text, found by search — and not judged.

Most rules about the text itself are about signs: a double space, a space before a comma,
a hyphen where a dash belongs, a Latin letter inside a Russian word, «№» without a number,
the leftovers of the template, the words Word prints for a broken field. In a work of fifty
pages the eye misses them, so every place is looked up here with its quote. Whether a place
is a fault — and of what rule — is for the agent to decide: the same « - » is a mistyped dash
in a sentence and the marker of a list someone typed by hand.

The text that is searched is the text of the file, where every space is as it was typed; what
the page shows has no double spaces left (``across`` reads the lines of the page for the one
thing a file cannot tell: a unit of measure torn from its number by the end of a line).
"""
from __future__ import annotations

import re

from .pdf_model import NUMBER_END
from .spec import load
from .textutil import edge

SPACES = " \u00a0\u2007\u202f\u2009\u200a\u2002\u2003"       # every space Word can hold
INNER_SPACES = re.compile(r"\S([" + SPACES + r"]{2,})(?=\S)")
SPACE_BEFORE = re.compile(r"\S[" + SPACES + r"]+[,;:]")
HYPHEN_DASH = re.compile(r"\S[" + SPACES + r"]+-[" + SPACES + r"]+\S")
# a space before a minus with a number after it: «равно -5». After an operator or a bracket
# («x = -5», «f(-5)») the sign belongs to the number
MINUS = re.compile(r"(?<![=<>≤≥≈≠+\-−/\\(\[{,:;])[" + SPACES + r"]+[-−]\d")
TAB_INSIDE = re.compile(r"\S\t")
FIELD_ERROR = re.compile(r"Ошибка!|Error!|No table of contents|не содержит записей|Reference source")
FIELD_CODE = re.compile(r"\{\s*[A-Z]{2,}[^{}]{0,80}\}")
QUESTION_ROWS = re.compile(r"[?？]{3,}")
WORD = re.compile(r"[A-Za-zА-Яа-яЁё]+")
CYRILLIC, LATIN = re.compile(r"[А-Яа-яЁё]"), re.compile(r"[A-Za-z]")
QUOTES = "«»„“”\"'‘’‹›"
# a unit of measure at the start of a line, when the line before ends with its number
UNIT_WORD = re.compile(r"^(?:мм|см|дм|км|кг|мг|т|мс|мкс|нс|ч|мин|сут|%|°\s?[CС]|мВ|кВ|МВ|мА|кА|МА|Ом|"
                       r"Вт|кВт|МВт|Гц|кГц|МГц|ГГц|бит(?:ов)?|байт|Кбайт|Мбайт|Гбайт|Кб|Мб|Гб|"
                       r"пикселей|px|dpi|об/мин|руб|шт|экз|мл|дал|м/с|км/ч)(?![а-яёa-z])", re.I)
# a unit that is one letter. «м», «г», «т», «л» are no words of the language: they are taken
# wherever they stand; «с» and «в» are prepositions too — only at the end of the line
UNIT_LETTER = re.compile(r"^(?:м|г|т|л|В|А|К)(?=[" + SPACES + r"])|^(?:с|в)(?=["
                         + SPACES + r"]*[,.;)]|[" + SPACES + r"]*$)", re.I)

NAMES = {
    "space": "двойной пробел",
    "punct": "пробел перед знаком",
    "hyphen": "дефис между словами",
    "latin": "латинская буква в русском слове",
    "sign": "знак без значения",
    "minus": "знак минус перед числом",
    "tab": "табуляция внутри строки",
    "error": "надпись поля об ошибке",
    "code": "видимый код поля",
    "questions": "строка из знаков вопроса",
}
VISIBLE = {" ": "\u2423", "\u00a0": "·", "\t": "⇥"}     # a space shown in the quotes of some finds


def _quote(text: str, start: int, end: int, show: bool = False) -> str:
    """The place as typed, with ten characters around it; ``show`` makes its spaces visible."""
    out = text[max(0, start - 10):min(len(text), end + 10)].strip()
    if show:
        out = "".join(VISIBLE.get(ch, ch) for ch in out)
    return ("…" if start > 10 else "") + out + ("…" if end + 10 < len(text) else "")


def found(text: str) -> list[tuple[str, str]]:
    """[(what was found, the place as typed)] in the text of one paragraph, as they stand in it.

    ``text`` is the text of the file. A table of contents built by a field is not searched:
    its tabulations and leaders are how Word writes it.
    """
    out: list[tuple[int, str, str]] = []

    def add(pattern: re.Pattern, name: str, show: bool = False) -> None:
        for m in pattern.finditer(text):
            out.append((m.start(), NAMES[name], _quote(text, m.start(), m.end(), show)))

    add(INNER_SPACES, "space", show=True)
    add(SPACE_BEFORE, "punct")
    add(HYPHEN_DASH, "hyphen")
    add(MINUS, "minus")
    add(TAB_INSIDE, "tab", show=True)
    add(FIELD_ERROR, "error")
    add(FIELD_CODE, "code")
    add(QUESTION_ROWS, "questions")
    for m in WORD.finditer(text):
        word = m.group()
        cyr, lat = len(CYRILLIC.findall(word)), len(LATIN.findall(word))
        # A mixed word is a Russian word with a stray Latin letter only when its Cyrillic
        # letters are not outnumbered: an English word, a product name or a term (mostly
        # Latin) is not a fault of «Latin letters inside a Russian word».
        if cyr and lat and cyr >= lat:
            out.append((m.start(), NAMES["latin"], word))
    # «№», «%» and the signs of comparison need what belongs to them; bracketed references
    # are not signs
    body = re.sub(r"\[[^\]]*\]", " ", text)

    def operand(before: str) -> bool:
        return bool(before) and (before[-1].isalnum() or before[-1] in ")]")

    for m in re.finditer("№", body):
        if not body[m.end():].lstrip(SPACES)[:1].isdigit():
            out.append((m.start(), NAMES["sign"], _quote(body, m.start(), m.end())))
    for m in re.finditer("%", body):
        if not operand(body[:m.start()].rstrip(SPACES)):
            out.append((m.start(), NAMES["sign"], _quote(body, m.start(), m.end())))
    for m in re.finditer(r"[<>≤≥=≠≈]", body):
        before = body[:m.start()].rstrip(SPACES)
        after = body[m.end():].lstrip(SPACES)
        named = bool(re.search(r"(?:знак\w*|символ\w*|оператор\w*)$", before, re.I))
        # the sign is spoken of («знак > означает…») or stands between its operands («a < b»):
        # the right operand may open with its sign («x = -5»)
        if not named and not (operand(before) and re.match(r"[\w([+\-−]", after)):
            out.append((m.start(), NAMES["sign"], _quote(body, m.start(), m.end())))
    # the words of the template that are meant to be replaced
    flat = text.replace("\ufffc", " ").upper().replace("Ё", "Е")
    for ch in QUOTES:
        flat = flat.replace(ch, "")
    flat = " ".join(flat.split())
    spec = load()
    for pattern, name in spec.get("placeholders", []):
        m = re.search(pattern, flat)
        if m:
            out.append((0, f"заглушка шаблона: {name}", m.group().lower()))
    for leftover in spec.get("template_leftovers", []):
        if leftover in flat:
            out.append((0, "текст шаблона", leftover.lower()))
    for caption in spec.get("template_caption_names", []):
        if flat.startswith(caption):
            out.append((0, "заглушка шаблона: название", caption.lower()))
    out.sort()
    return [(name, quote) for _at, name, quote in out]


def describe(places: list[tuple[str, str]], quotes: int = 2) -> str:
    """«двойной пробел (2): «и␣␣далее…», «в␣␣конце»; дефис между словами: «а - б»» — the finds
    of one paragraph in one line; an empty string when there are none."""
    if not places:
        return ""
    order: list[str] = []
    grouped: dict[str, list[str]] = {}
    for name, quote in places:
        grouped.setdefault(name, []).append(quote)
        if name not in order:
            order.append(name)
    bits = []
    for name in order:
        line = f"{name} ({len(grouped[name])})" if len(grouped[name]) > 1 else name
        bits.append(line + ": " + ", ".join(f"«{q}»" for q in list(dict.fromkeys(grouped[name]))[:quotes]))
    return "; ".join(bits)


def across(lines: list[str]) -> list[tuple[int, str, str]]:
    """[(n, end of the line, start of the next)] where ``lines[n]`` ends with a number and
    ``lines[n + 1]`` begins with its unit of measure: the two were torn apart by the end of
    the line."""
    out = []
    for n, (one, two) in enumerate(zip(lines, lines[1:])):
        head = two.strip()
        unit = UNIT_WORD.match(head) or UNIT_LETTER.match(head)
        tail = one.rstrip()
        if unit and NUMBER_END.search(tail):
            out.append((n, edge(tail, 16, "right"), edge(head, unit.end() + 12, "left")))
    return out
