"""Text normalisation and the patterns every check shares."""
from __future__ import annotations

import re

SPACES = "\u00a0\u2007\u202f\u2009\u200a\u2002\u2003"
DASHES = "\u2010\u2011\u2012\u2013\u2014\u2015\u2212"
LONG_DASH = "\u2014"
QUOTES = "«»„“”\"'‘’‹›"
# separators that may stand between a number and the name in a caption («-» is reported as a hyphen)
CAPTION_SEPS = DASHES + ":.=-"
MONO_FONTS = ("consolas", "courier", "mono", "menlo", "monaco", "lucida console", "dejavu sans mono",
              "source code pro", "fira code", "jetbrains mono", "cascadia", "pt mono", "ubuntu mono")

# A number of a section, figure, table or formula: "4", "2.1", "А.3"
NUM = r"(?:[А-ЯЁA-Z]\.)?\d+(?:\.\d+)*"


def norm(text: str) -> str:
    """Whitespace collapsed, all dash and space look-alikes reduced to ASCII."""
    for ch in SPACES:
        text = text.replace(ch, " ")
    text = text.replace("\u00ad", "").replace("\t", " ").replace("\n", " ")
    for ch in DASHES:
        text = text.replace(ch, "-")
    return " ".join(text.split())


def squash(text: str) -> str:
    """Whitespace collapsed, dashes kept as typed (``norm`` flattens them to ``-``)."""
    for ch in SPACES:
        text = text.replace(ch, " ")
    text = text.replace("\u00ad", "").replace("\n", " ")
    return " ".join(text.split())


def flat(text: str) -> str:
    """For matching only: uppercase, no ё, no quotes."""
    t = norm(text).upper().replace("Ё", "Е")
    for ch in QUOTES:
        t = t.replace(ch, "")
    return t


def strip_end_dots(text: str) -> str:
    return text.rstrip(" .")


def clip(text: str, limit: int) -> str:
    """A quote or name as printed in a report: cut at a word boundary, «…» when something was cut."""
    if len(text) <= limit:
        return text
    cut = text[:limit + 1].rfind(" ")
    return (text[:cut] if cut > limit // 2 else text[:limit]).rstrip(" ,;:.-") + "…"


def edge(text: str, width: int, side: str) -> str:
    """``width`` characters of the end (``side`` «right») or of the beginning («left») of ``text``,
    whole words: the word the cut falls into is dropped — unless it is the first word there."""
    if len(text) <= width:
        return text
    part = text[-width:] if side == "right" else text[:width]
    if " " not in part:
        return part
    return part.split(" ", 1)[1] if side == "right" else part.rsplit(" ", 1)[0]


def split_number(number: str | None) -> tuple[str, list[int]]:
    """("А", [3]) for "А.3", ("", [2, 1]) for "2.1", ("", []) for None."""
    number = (number or "").strip()
    prefix = number[0] if number and not number[0].isdigit() else ""
    digits = number[len(prefix):].lstrip(".")
    return prefix.upper(), [int(x) for x in digits.split(".") if x.isdigit()]


def plausible(number: str) -> bool:
    """Could this be a section number, and not a year or an identifier?"""
    prefix, parts = split_number(number)
    if prefix or not parts or len(parts) > 4:
        return False
    return all(p <= 99 for p in parts) and not re.search(r"(^|\.)0\d", number)


def is_mono(font: str | None) -> bool:
    name = (font or "").lower()
    return any(token in name for token in MONO_FONTS)


MATH_FACE = re.compile(r"cambria.?math|mt.?extra|euclid|symbol|cmmi|cmsy|msam|msbm|rsfs", re.I)


def is_math(font: str | None) -> bool:
    return bool(font and MATH_FACE.search(font))


# punctuation that prose shares with no language but programs have in every line
CODE_OPERATORS = re.compile(r"==|!=|<=|>=|\+=|-=|\*=|/=|::|->|=>|\+\+|--|&&|\|\|")
CODE_CALL = re.compile(r"\w\s*\([^)]*\)|\b\w+\.\w+|\w_\w|\b_\w")
# «name = …», «x, y = …», «box: Type[...] = …»: an assignment or a typed declaration that opens the line
CODE_ASSIGN = re.compile(r"^(?:\*?\s*\w+(?:\.\w+|\([^)]*\)|\[[^\]]*\])*\s*,\s*)*\*?\w+(?:\.\w+|\([^)]*\])*"
                         r"(?:\[[^\]]*\])*\s*(?::\s*[\w\[\],. |]+)?(?::=|=(?!=)|\+=|-=|\*=|/=)")
# output statements are code whatever alphabet the text inside the brackets is in
CODE_OUTPUT = re.compile(r"^(?:print|println|printf|echo|cout|cin|puts|write|writeln|input|scan|read)\b\s*[\[(\"']"
                         r"|^(?:console|Console|System\.out|logging|fmt|Serial|Math|std)\s*\.\s*\w+\s*[\[(]", re.I)
# how a line of a listing begins in SQL, VBA, C, Python, JavaScript…; English prose can begin with the
# same words («On the other hand…»), so this counts only next to other lines of a program
CODE_HEAD = re.compile(
    r"^\s*(?:SELECT\b|FROM\b|WHERE\b|INSERT\b|UPDATE\b|DELETE\b|CREATE\b|ALTER\b|DROP\b|GROUP\s+BY\b|"
    r"ORDER\s+BY\b|HAVING\b|UNION\b|VALUES\b|INNER\b|LEFT\b|RIGHT\b|JOIN\b|SET\b|ON\b|Private\s+Sub\b|"
    r"Public\s+Sub\b|Private\s+Function\b|Public\s+Function\b|End\s+(?:Sub|Function|If|Class|While)\b|"
    r"Dim\b|Sub\s+\w+|Function\s+\w+|#include|import\b|from\s+\w+\s+import|def\s+\w+|class\s+\w+|const\b|"
    r"let\b|var\b|int\b|double\b|float\b|char\b|void\b|public\b|private\b|return\b|if\s*\(|for\s*\(|"
    r"while\s*\(|try\b|catch\b|else\b|print\w*\(|echo\b|\{|\})", re.I)


def code_shape(text: str) -> bool:
    """Whether a line is shaped like a statement of a program, whatever the font it is set in.

    Russian prose is never code; an English sentence needs two signs of a program at once
    (an assignment that opens the line, a semicolon or a bracket at the end, a call, a dotted
    or underscored name, an operator).
    """
    line = text.strip()
    if len(line) < 4:
        return False
    if CODE_OUTPUT.match(line):
        return True
    letters = [ch for ch in line if ch.isalpha()]
    if letters and sum(1 for ch in letters if ch.isascii()) / len(letters) < 0.9:
        return False
    score = 0
    if CODE_ASSIGN.match(line):
        score += 2
    if CODE_OPERATORS.search(line):
        score += 2
    if re.search(r"[;{}]\s*$|:\s*$", line):
        score += 1
    if CODE_CALL.search(line):
        score += 1
    return score >= 2


def mixed_words(text: str) -> list[str]:
    """Words that mix Cyrillic and Latin letters — usually look-alike typos.

    Only a word whose Cyrillic letters are not outnumbered by Latin ones is a Russian
    word with a stray Latin letter; an English word, a product name or a term (mostly
    Latin) is left alone.
    """
    out = []
    for m in re.finditer(r"[A-Za-zА-Яа-яЁё]+", text):
        word = m.group(0)
        cyr = len(re.findall(r"[А-Яа-яЁё]", word))
        lat = len(re.findall(r"[A-Za-z]", word))
        if cyr and lat and cyr >= lat:
            out.append(word)
    return out


def signs_without_value(text: str) -> list[str]:
    """«№», «%», «<», «>», «=» that stand in the text without what belongs to them (ГОСТ Р 2.105, 5.2.4).

    «№» must be followed by a number, «%» — preceded by a value, and a comparison or assignment
    sign must have operands on both sides; «знак =», «№ » and «100 %» are told apart by the
    characters next to the sign, not by look-arounds after optional spaces.
    """
    found = []
    body = re.sub(r"\[[^\]]*\]", " ", text)            # bracketed references are not signs
    for m in re.finditer("№", body):
        if not body[m.end():].lstrip()[:1].isdigit():
            found.append("№")
    for m in re.finditer("%", body):
        before = body[:m.start()].rstrip()
        if not (before and (before[-1].isalnum() or before[-1] in ")]")):
            found.append("%")
    for m in re.finditer(r"[<>≤≥=≠≈]", body):
        before, after = body[:m.start()].rstrip(), body[m.end():].lstrip()
        left = bool(before) and (before[-1].isalnum() or before[-1] in ")]")
        # the right operand may open with its sign («x = -5»)
        right = bool(re.match(r"[\w([+\-−]", after))
        named = bool(re.search(r"(?:знак\w*|символ\w*|оператор\w*)$", before, re.I))
        if named or not (left and right):
            found.append(m.group(0))
    return found


SECTION_NUMBERED = re.compile(r"^(\d+(?:\.\d+)*)\s+(\S.*)$", re.S)
SECTION_NUMBERED_DOT = re.compile(r"^(\d+(?:\.\d+)*)\.\s+(\S.*)$", re.S)
SECTION_PREFIXED = re.compile(r"^([А-ЯЁA-Z]\.\d+(?:\.\d+)*)\s+(\S.*)$", re.S)

# Structural elements: canonical name, pattern (matched against flat text),
# and the name GOST requires when a common alias was typed instead.
STRUCTS = [
    ("СОДЕРЖАНИЕ", re.compile(r"^(СОДЕРЖАНИЕ|ОГЛАВЛЕНИЕ)$"), "СОДЕРЖАНИЕ"),
    ("РЕФЕРАТ", re.compile(r"^(РЕФЕРАТ|ABSTRACT)$"), None),
    ("СПИСОК ИСПОЛНИТЕЛЕЙ", re.compile(r"^СПИСОК ИСПОЛНИТЕЛЕЙ$"), None),
    ("ТЕРМИНЫ И ОПРЕДЕЛЕНИЯ",
     re.compile(r"^(ТЕРМИНЫ И ОПРЕДЕЛЕНИЯ|ТЕРМИНЫ, ОПРЕДЕЛЕНИЯ И СОКРАЩЕНИЯ|ОПРЕДЕЛЕНИЯ И "
                r"СОКРАЩЕНИЯ|ТЕРМИНЫ И СОКРАЩЕНИЯ)$"), "ТЕРМИНЫ И ОПРЕДЕЛЕНИЯ"),
    ("ПЕРЕЧЕНЬ СОКРАЩЕНИЙ И ОБОЗНАЧЕНИЙ",
     re.compile(r"^(?:(?:ПЕРЕЧЕНЬ|СПИСОК) )?(СОКРАЩЕНИЙ И ОБОЗНАЧЕНИЙ|СОКРАЩЕНИЙ|УСЛОВНЫХ ОБОЗНАЧЕНИЙ|"
                r"ОБОЗНАЧЕНИЙ И СОКРАЩЕНИЙ|СОКРАЩЕНИЯ И ОБОЗНАЧЕНИЯ|УСЛОВНЫХ ОБОЗНАЧЕНИЙ И "
                r"СОКРАЩЕНИЙ)$"), "ПЕРЕЧЕНЬ СОКРАЩЕНИЙ И ОБОЗНАЧЕНИЙ"),
    ("ВВЕДЕНИЕ", re.compile(r"^ВВЕДЕНИЕ$"), None),
    ("ЗАКЛЮЧЕНИЕ", re.compile(r"^(ЗАКЛЮЧЕНИЕ|ЗАКЛЮЧИТЕЛЬНАЯ ЧАСТЬ|ВЫВОДЫ|ВЫВОДЫ И ПРЕДЛОЖЕНИЯ)$"),
     "ЗАКЛЮЧЕНИЕ"),
    ("СПИСОК ИСПОЛЬЗОВАННЫХ ИСТОЧНИКОВ",
     re.compile(r"^(СПИСОК (ИСПОЛЬЗОВАНН(ЫХ|ОЙ) )?(ИСТОЧНИКОВ|ЛИТЕРАТУРЫ)|СПИСОК ЛИТЕРАТУРЫ|"
                r"БИБЛИОГРАФИЧЕСКИЙ СПИСОК|БИБЛИОГРАФИЯ|ЛИТЕРАТУРА|РЕКОМЕНДУЕМАЯ ЛИТЕРАТУРА)$"),
     "СПИСОК ИСПОЛЬЗОВАННЫХ ИСТОЧНИКОВ"),
]
# the structural elements that stand on the sheets before the first part of the work and are not
# written into the contents: the contents does not name the abstract
NOT_IN_TOC = ("РЕФЕРАТ",)
STRUCT_TITLES = {"СОДЕРЖАНИЕ": "содержание", "РЕФЕРАТ": "реферат", "СПИСОК ИСПОЛНИТЕЛЕЙ": "список "
                  "исполнителей", "ТЕРМИНЫ И ОПРЕДЕЛЕНИЯ": "термины и определения",
                  "ПЕРЕЧЕНЬ СОКРАЩЕНИЙ И ОБОЗНАЧЕНИЙ": "перечень сокращений и обозначений",
                  "ВВЕДЕНИЕ": "введение", "ЗАКЛЮЧЕНИЕ": "заключение",
                  "СПИСОК ИСПОЛЬЗОВАННЫХ ИСТОЧНИКОВ": "список использованных источников"}
UNNUMBERED_STRUCTS = ("ВВЕДЕНИЕ", "ЗАКЛЮЧЕНИЕ", "СОДЕРЖАНИЕ", "СПИСОК ИСПОЛЬЗОВАННЫХ ИСТОЧНИКОВ",
                      "РЕФЕРАТ", "СПИСОК ИСПОЛНИТЕЛЕЙ", "ТЕРМИНЫ И ОПРЕДЕЛЕНИЯ",
                      "ПЕРЕЧЕНЬ СОКРАЩЕНИЙ И ОБОЗНАЧЕНИЙ")
APPENDIX = re.compile(r"^ПРИЛОЖЕНИЕ\s+([А-ЯЁA-Z]|\d+)(.*)$", re.I | re.S)
APPENDIX_FORBIDDEN = set("ЁЗЙОЧЪЫЬ") | {"I", "O"}
APPENDIX_LETTERS = "АБВГДЕЖИКЛМНПРСТУФХЦШЩЭЮЯ"       # Cyrillic letters allowed by GOST 7.32

# «Рисунок 1 — Название», «Таблица 2.5 — Название», «Таблица 2.5. Название» (a dot that closes the
# number is a separator too), «Рис. 3: Схема», «Рис.3 — Схема», «РИСУНОК 4. Блок-схема»: word, number, rest
CAPTION_HEAD = re.compile(r"^(?P<word>Рисунок|РИСУНОК|Рис|рис|РИС|Таблица|ТАБЛИЦА|Табл|табл|ТАБЛ)\.?\s*"
                          r"(?P<num>" + NUM + r")(?!\.?\d)(?P<rest>.*)$", re.S)
TABLE_CONT = re.compile(r"^(ПРОДОЛЖЕНИЕ|ОКОНЧАНИЕ)\s+(ТАБЛИЦЫ|ТАБЛ\.?)\s+(" + NUM + r")\s*\.?$")
LIST_MARKER = re.compile(r"^[-–—−•·▪■▫❑➢✓*◦○●◆◇►→]\s+|^[а-яёa-z]\)\s+|^\d{1,2}\)\s+")
TOC_LEADER = re.compile(r"^(?P<text>.*?)(?P<leader>[.…·]{4,})\s*$", re.S)   # a contents line whose page number is not visible
NOTE = re.compile(r"^(П\s?р\s?и\s?м\s?е\s?ч\s?а\s?н\s?и\s?е|П\s?р\s?и\s?м\s?е\s?ч\s?а\s?н\s?и\s?я)"
                  r"(?=\s|[:;.\-—–−]|\d|$)", re.I)
TOC_ENTRY = re.compile(r"^(?P<text>.*?)(?P<leader>\t+|[.\u2026·]{2,}[\t ]*|[\t ]{3,})?"
                       r"(?P<page>\d{1,3})\s*$", re.S)
CITY_YEAR = re.compile(r"САНКТ[\s-]*ПЕТЕРБУРГ|^(19|20)\d\d\s*Г?\.?$")

CITE = re.compile(r"\[(\d{1,3}(?:\s*[,;-]\s*\d{1,3})*)\]")
FIG_REF = re.compile(r"(?:рисун\w*|рис\.?)\s*\(?\s*(" + NUM + r")\)?", re.I)
TAB_REF = re.compile(r"таблиц\w*\s*\(?\s*(" + NUM + r")\)?|табл\.?\s*\(?\s*(" + NUM + r")\)?", re.I)
APP_REF = re.compile(r"приложени\w*\s*(?:к\s*)?\(?\s*([А-ЯЁA-Z]|\d+)\)?", re.I)
YEAR = re.compile(r"\b(1[89]\d{2}|20\d{2})\b")
ACCESS_DATE = re.compile(r"дата\s+обращения\s*:?\s*(\d{1,2}\.\d{1,2}\.\d{4})", re.I)
URL_LABEL = re.compile(r"URL\s*:", re.I)
URL_BARE = re.compile(r"https?://|www\.", re.I)
FIELD_ERROR = re.compile(r"Ошибка!|Error!|не найден|not found|No table of contents|"
                         r"не содержит записей|Reference source")
SPACE_BEFORE_PUNCT = re.compile(r"\s+[,;:](?=\s)")
DOUBLE_SPACE = re.compile(r"[^\s]  +\S")
DASH_HYPHEN = re.compile(r"\s+-\s+")
MINUS_NUMBER = re.compile(r"(?<![\w\]\)])\s[-−]\d")
SOURCE_NUMBER = re.compile(r"^(\d{1,3})[.)]?\s+(\S.*)$", re.S)


def numbers_in(value: str) -> list[int]:
    """Expand "1, 3-5" into [1, 3, 4, 5]."""
    out = []
    for part in re.split(r"\s*,\s*", value):
        m = re.match(r"^(\d+)\s*[-–—]\s*(\d+)$", part)
        if m:
            a, b = int(m.group(1)), int(m.group(2))
            out.extend(range(a, min(b, a + 50) + 1))
        elif part.isdigit():
            out.append(int(part))
    return out


def plural(n: int, one: str, few: str, many: str) -> str:
    """«1 строка, 2 строки, 5 строк, 21 строка»."""
    n10, n100 = n % 10, n % 100
    if n10 == 1 and n100 != 11:
        return one
    if 2 <= n10 <= 4 and not 12 <= n100 <= 14:
        return few
    return many


def span(pages) -> str:
    """«3, 5–9, 12»: pages in order, three and more in a row as a range. Pages that are not
    in a row are named one by one — «28, 30» is never shown as «28–30»."""
    out: list = []
    for page in sorted({p for p in pages if p is not None}):
        if out and isinstance(out[-1], list) and page == out[-1][-1] + 1:
            out[-1].append(page)
        else:
            if out and isinstance(out[-1], list):
                out[-1] = _run(out[-1])
            out.append([page])
    if out and isinstance(out[-1], list):
        out[-1] = _run(out[-1])
    return ", ".join(out)


def _run(pages: list) -> str:
    return ", ".join(str(p) for p in pages) if len(pages) < 3 else f"{pages[0]}–{pages[-1]}"


def pages_word(pages, word: str = "с.") -> str:
    """«с. 3, 5–9»; an empty string when there are none."""
    pages = sorted({p for p in pages if p is not None})
    return f"{word} {span(pages)}" if pages else ""
