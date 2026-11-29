"""Reader for WordprocessingML packages (.docx, .dotx) — standard library only.

Elements and attributes are matched by local name, so both the Transitional
and the Strict flavour of OOXML are understood. Documents are untrusted input:
entity declarations are refused, oversized parts are not parsed, and nothing is
ever written back to the package.
"""
from __future__ import annotations

import posixpath
import re
import struct
import xml.etree.ElementTree as ET
import zipfile
from dataclasses import dataclass, field
from pathlib import Path

MAX_PART = 64 << 20           # one XML part
MAX_PACKAGE = 400 << 20       # whole package, unpacked
TWIPS_PER_CM = 566.929
TOGGLES = ("b", "i", "caps", "smallCaps", "strike", "vanish")
HEADING_STYLE_LEVELS = {f"{word} {i}": i for i in range(1, 10)
                        for word in ("heading", "заголовок")}
# Style names of the official GUAP template and what they mean.
TEMPLATE_ROLES = {
    "заголовок раздела": (1, "heading"),
    "заголовок подраздела": (2, "heading"),
    "заголовок пункта": (3, "heading"),
    "структурный элемент (содержание)": (0, "struct"),
    "структурный элемент (без содержания)": (0, "struct"),
    "заголовок приложения": (0, "appendix"),
    "заголовок раздела приложения": (1, "appendix"),
    "заголовок подраздела приложения": (2, "appendix"),
}
TEMPLATE_STYLE_NAMES = set(TEMPLATE_ROLES) | {
    "основной текст", "список нумерованный", "список маркированный",
    "список нумерованный со скобкой", "примечание", "название объекта, таблицы",
    "таблица", "рисунок", "подрисуночный текст", "титул - шапка 1", "титул - шапка 2",
    "титул - название кафедры", "титул - заголовок", "титул - название работы",
    "титул - название дисциплины", "титул - дата", "титул - текст",
}
RUSSIAN_LOWER = "абвгдежзиклмнпрстуфхцчшщэюя"       # Word's russianLower: no ё, й, о, ъ, ы, ь
BULLET_GLYPHS = {"\uf0b7": "•", "\uf0a7": "▪", "\uf06c": "❑", "\uf0d8": "➢", "\uf0fc": "✓",
                 "\uf076": "➢", "\uf0b2": "➢", "\uf0a8": "■", "\uf02d": "➢", "\uf0e0": "➢",
                 "\uf0d9": "◦", "\uf0a1": "■", "\uf06e": "■", "\uf0b3": "▶"}
# What Word prints for the character of a bullet depends on the font of the level: the same code
# is a dash in Symbol and an arrow in Wingdings; «o» in Courier New is a dot. The font named in
# the level decides; the table above is for when it is not named.
FONT_GLYPHS = {"Symbol": {"\uf0b7": "•", "\uf02d": "−"}, "Wingdings": {"\uf0a7": "▪"},
               "Courier New": {"o": "●"}}


class PackageError(Exception):
    """The file is not a readable WordprocessingML package."""


def local(tag) -> str:
    return tag.rsplit("}", 1)[-1] if isinstance(tag, str) else ""


def kids(el, *names):
    if el is None:
        return []
    return [c for c in el if local(c.tag) in names]


def kid(el, *names):
    for c in el if el is not None else ():
        if local(c.tag) in names:
            return c
    return None


def find(el, *names):
    """First descendant with one of the local names."""
    if el is None:
        return None
    for d in el.iter():
        if local(d.tag) in names:
            return d
    return None


def find_all(el, *names):
    if el is None:
        return []
    return [d for d in el.iter() if local(d.tag) in names]


def attr(el, name):
    if el is None:
        return None
    for k, v in el.attrib.items():
        if local(k) == name:
            return v
    return None


def cval(el, name):
    """`w:val` of the child <w:name>."""
    return attr(kid(el, name), "val")


def flag(el) -> bool:
    """OOXML on/off element: present without val, or val not in (0, false, off)."""
    return el is not None and attr(el, "val") not in ("0", "false", "off")


def twips_cm(v) -> float | None:
    return int(v) / TWIPS_PER_CM if v is not None else None


def half_points_pt(v) -> float | None:
    return int(v) / 2 if v is not None else None


class Package:
    """A zip container of XML parts addressed by name."""

    def __init__(self, path: str | Path):
        self.path = Path(path)
        try:
            with open(self.path, "rb") as fh:
                magic = fh.read(8)
        except OSError as exc:
            raise PackageError(f"не удалось открыть файл: {exc}") from exc
        if magic[:2] != b"PK":
            raise PackageError("это не документ Word — файл не начинается с заголовка архива")
        try:
            self.zip = zipfile.ZipFile(self.path)
            infos = self.zip.infolist()
        except (zipfile.BadZipFile, OSError) as exc:
            raise PackageError(f"архив повреждён: {exc}") from exc
        if sum(i.file_size for i in infos) > MAX_PACKAGE:
            self.zip.close()
            raise PackageError("пакет слишком велик")
        self.names = {i.filename for i in infos}
        self._xml: dict[str, ET.Element | None] = {}
        self._rels: dict[str, dict] = {}

    def has(self, part: str) -> bool:
        return part in self.names

    def close(self) -> None:
        """Lets the file go: what was read stays (the XML parts are kept in memory)."""
        self.zip.close()

    def raw(self, part: str) -> bytes | None:
        if part not in self.names:
            return None
        return self.zip.read(part)

    def xml(self, part: str) -> ET.Element | None:
        if part in self._xml:
            return self._xml[part]
        root = None
        data = self.raw(part)
        if data is not None:
            if len(data) > MAX_PART:
                raise PackageError(f"часть {part} слишком велика")
            if b"<!ENTITY" in data:
                raise PackageError(f"часть {part} содержит объявления сущностей")
            try:
                root = ET.fromstring(data)
            except ET.ParseError as exc:
                raise PackageError(f"часть {part} не разбирается как XML: {exc}") from exc
        self._xml[part] = root
        return root

    def rels(self, part: str) -> dict[str, tuple[str, str, str]]:
        """Relationships of a part: id -> (type, target, mode)."""
        if part in self._rels:
            return self._rels[part]
        folder, _, fname = part.rpartition("/")
        name = f"{folder}/_rels/{fname}.rels" if folder else f"_rels/{fname}.rels"
        out: dict[str, tuple[str, str, str]] = {}
        root = self.xml(name)
        for rel in kids(root, "Relationship"):
            out[attr(rel, "Id")] = (attr(rel, "Type") or "", attr(rel, "Target") or "",
                                    attr(rel, "TargetMode") or "")
        self._rels[part] = out
        return out

    def related(self, part: str, suffix: str) -> list[str]:
        """Targets of relationships whose type ends with ``/suffix`` (internal only)."""
        folder, _, _ = part.rpartition("/")
        out = []
        for rtype, target, mode in self.rels(part).values():
            if mode.lower() == "external" or not rtype.endswith("/" + suffix):
                continue
            if target.startswith("/"):
                out.append(target.lstrip("/"))
            else:
                out.append(posixpath.normpath(posixpath.join(folder, target)))
        return out

    def resolve(self, part: str, rid: str | None) -> str | None:
        if not rid:
            return None
        entry = self.rels(part).get(rid)
        if entry is None or entry[2].lower() == "external":
            return None
        target = entry[1]
        folder, _, _ = part.rpartition("/")
        return target.lstrip("/") if target.startswith("/") else \
            posixpath.normpath(posixpath.join(folder, target))


class Fonts:
    """Font names, with theme fonts (major/minor) resolved through theme1.xml."""

    def __init__(self, theme_xml):
        self.theme: dict[str, str | None] = {"major": None, "minor": None}
        for scheme_el in find_all(theme_xml, "majorFont", "minorFont"):
            latin = kid(scheme_el, "latin")
            face = attr(latin, "typeface") if latin is not None else None
            self.theme["major" if local(scheme_el.tag) == "majorFont" else "minor"] = face or None

    def _theme(self, val: str | None) -> str | None:
        return self.theme.get((val or "")[:5].lower())

    def resolve(self, rfonts) -> tuple[str | None, str | None]:
        """(ascii, hAnsi) faces; Cyrillic text is set in the hAnsi face."""
        ascii_ = attr(rfonts, "ascii") or self._theme(attr(rfonts, "asciiTheme"))
        hansi = attr(rfonts, "hAnsi") or self._theme(attr(rfonts, "hAnsiTheme")) or ascii_
        return ascii_ or None, hansi or None


def parse_rpr(rpr, fonts: Fonts) -> dict:
    """Run properties as a flat dict."""
    d: dict = {}
    if rpr is None:
        return d
    for el in rpr:
        n = local(el.tag)
        if n == "rFonts":
            d["font_ascii"], d["font"] = fonts.resolve(el)
        elif n == "sz":
            d["size"] = half_points_pt(attr(el, "val"))
        elif n in TOGGLES:
            d[n] = flag(el)
        elif n == "u":
            d["u"] = (attr(el, "val") or "single") != "none"
        elif n == "color":
            d["color"] = None if attr(el, "val") in (None, "auto") else attr(el, "val").upper()
        elif n == "highlight":
            d["highlight"] = None if attr(el, "val") in (None, "none") else attr(el, "val")
        elif n == "shd":
            fill = attr(el, "fill")
            if fill not in (None, "auto", "FFFFFF"):
                d["shade"] = fill
        elif n == "bdr":
            d["bdr"] = True
        elif n == "vertAlign":
            d["vertAlign"] = attr(el, "val")
        elif n == "lang":
            d["lang"] = attr(el, "val")
    return d


def merge_style(base: dict, layer: dict) -> dict:
    """A style level on top of its base: toggles flip, the rest overrides."""
    out = dict(base)
    for k, v in layer.items():
        out[k] = (not base[k]) if (k in TOGGLES and k in base and v is True) else v
    return out


def parse_ppr(ppr, size_pt: float | None = None) -> dict:
    """Paragraph properties as a flat dict."""
    d: dict = {}
    if ppr is None:
        return d
    jc = kid(ppr, "jc")
    if jc is not None:
        d["align"] = {"start": "left", "end": "right", "distribute": "both"}.get(
            attr(jc, "val"), attr(jc, "val"))
    sp = kid(ppr, "spacing")
    if sp is not None:
        if attr(sp, "before") is not None:
            d["before_pt"] = int(attr(sp, "before")) / 20
        if attr(sp, "after") is not None:
            d["after_pt"] = int(attr(sp, "after")) / 20
        line = attr(sp, "line")
        if line is not None:
            if attr(sp, "lineRule") in ("exact", "atLeast"):
                d["line_pt"] = half_points_pt(line)
            else:
                d["line"] = int(line) / 240
    ind = kid(ppr, "ind")
    if ind is not None:
        em = (size_pt or 12) * 0.03528           # one character, in cm
        for out, names in (("left_cm", ("left", "start", "leftChars")),
                           ("right_cm", ("right", "end", "rightChars"))):
            for name in names:
                v = attr(ind, name)
                if v is not None:
                    d[out] = int(v) / 100 * em if name.endswith("Chars") else twips_cm(v)
                    break
        if attr(ind, "hanging") is not None:
            d["first_cm"] = -twips_cm(attr(ind, "hanging"))
        elif attr(ind, "hangingChars") is not None:
            d["first_cm"] = -int(attr(ind, "hangingChars")) / 100 * em
        elif attr(ind, "firstLine") is not None:
            d["first_cm"] = twips_cm(attr(ind, "firstLine"))
        elif attr(ind, "firstLineChars") is not None:
            d["first_cm"] = int(attr(ind, "firstLineChars")) / 100 * em
    ol = kid(ppr, "outlineLvl")
    if ol is not None and attr(ol, "val") not in (None, "9"):
        d["outline"] = int(attr(ol, "val"))
    num = kid(ppr, "numPr")
    if num is not None:
        d["numId"] = cval(num, "numId")
        d["ilvl"] = int(cval(num, "ilvl") or 0)
    for name in ("pageBreakBefore", "keepNext", "keepLines", "suppressAutoHyphens"):
        if kid(ppr, name) is not None:
            d[name] = flag(kid(ppr, name))
    if kid(ppr, "widowControl") is not None and not flag(kid(ppr, "widowControl")):
        d["widow"] = False
    tabs = kid(ppr, "tabs")
    if tabs is not None:
        d["tabs"] = [(attr(t, "val") or "left", int(attr(t, "pos") or 0), attr(t, "leader"))
                     for t in kids(tabs, "tab")]
    return d


def format_number(value: int, fmt: str | None) -> str:
    roman = [(1000, "M"), (900, "CM"), (500, "D"), (400, "CD"), (100, "C"), (90, "XC"),
             (50, "L"), (40, "XL"), (10, "X"), (9, "IX"), (5, "V"), (4, "IV"), (1, "I")]
    if fmt in ("decimal", None, ""):
        return str(value)
    if fmt in ("lowerLetter", "upperLetter"):
        out, n = "", max(value, 1)
        while n:
            n, r = divmod(n - 1, 26)
            out = chr(97 + r) + out
        return out.upper() if fmt == "upperLetter" else out
    if fmt in ("lowerRoman", "upperRoman"):
        out, n = "", max(value, 1)
        for amount, glyph in roman:
            while n >= amount:
                out += glyph
                n -= amount
        return out.lower() if fmt == "lowerRoman" else out
    if fmt in ("russianLower", "russianUpper"):
        letter = RUSSIAN_LOWER[(value - 1) % len(RUSSIAN_LOWER)]
        return letter.upper() if fmt == "russianUpper" else letter
    return str(value)


@dataclass
class Style:
    sid: str
    type: str
    name: str
    key: str
    default: bool = False
    based_on: str | None = None
    rpr: dict = field(default_factory=dict)
    ppr: dict = field(default_factory=dict)
    chain_r: dict = field(default_factory=dict)
    chain_p: dict = field(default_factory=dict)
    level: int | None = None        # 1..9, or 0 for structural/appendix styles of the template
    role: str | None = None         # "struct" | "appendix" when set
    template: bool = False


class StyleBook:
    def __init__(self, pkg: Package, fonts: Fonts):
        self.fonts = fonts
        self.styles: dict[str, Style] = {}
        self.default_para: Style | None = None
        self.doc_r: dict = {}
        self.doc_p: dict = {}
        root = pkg.xml("word/styles.xml")
        if root is None:
            return
        defaults = kid(root, "docDefaults")
        self.doc_r = parse_rpr(kid(kid(defaults, "rPrDefault"), "rPr"), fonts)
        self.doc_p = parse_ppr(kid(kid(defaults, "pPrDefault"), "pPr"))
        for st in kids(root, "style"):
            name_el = kid(st, "name")
            name = attr(name_el, "val") or attr(st, "styleId")
            style = Style(attr(st, "styleId"), attr(st, "type") or "paragraph", name,
                          name.strip().lower(), flag_value(st), cval(st, "basedOn"),
                          parse_rpr(kid(st, "rPr"), fonts), parse_ppr(kid(st, "pPr")))
            self.styles[style.sid] = style
            if style.type == "paragraph" and style.default and self.default_para is None:
                self.default_para = style
        for style in self.styles.values():
            chain, seen = [], set()
            cur = style
            while cur is not None and cur.sid not in seen:
                seen.add(cur.sid)
                chain.append(cur)
                cur = self.styles.get(cur.based_on or "")
            r, p = dict(self.doc_r), dict(self.doc_p)
            for level in reversed(chain):
                r = merge_style(r, level.rpr)
                p.update(level.ppr)
            style.chain_r, style.chain_p = r, p
            if style.type != "paragraph":
                continue
            role = TEMPLATE_ROLES.get(style.key)
            if role:
                style.level, style.role = role
                style.template = True
            elif style.key in HEADING_STYLE_LEVELS:
                style.level = HEADING_STYLE_LEVELS[style.key]
            elif "outline" in style.chain_p and style.chain_p["outline"] <= 8:
                style.level = style.chain_p["outline"] + 1
            if style.key in TEMPLATE_STYLE_NAMES:
                style.template = True

    def para_fmt(self, sid: str | None) -> tuple[dict, dict]:
        style = self.styles.get(sid or "") or self.default_para
        if style is None:
            return dict(self.doc_r), dict(self.doc_p)
        return dict(style.chain_r), dict(style.chain_p)

    def run_fmt(self, sid: str | None, rstyle: str | None, rpr, table_r: dict | None) -> dict:
        """Effective run formatting: paragraph style, table style, character style, direct."""
        r, _ = self.para_fmt(sid)
        if table_r:
            r = merge_style(r, table_r)
        cs = self.styles.get(rstyle or "")
        if cs is not None and cs.type == "character":
            chain, seen = [], set()
            while cs is not None and cs.sid not in seen:
                seen.add(cs.sid)
                chain.append(cs)
                cs = self.styles.get(cs.based_on or "")
            for level in reversed(chain):
                r = merge_style(r, level.rpr)
        return {**r, **parse_rpr(rpr, self.fonts)}


def flag_value(st) -> bool:
    return attr(st, "default") in ("1", "true", "on")


class Numbering:
    """List numbering definitions plus a simple counter to render markers."""

    def __init__(self, pkg: Package, fonts: Fonts):
        self.abstract: dict[str, dict[int, dict]] = {}
        self.nums: dict[str, tuple[str | None, dict]] = {}
        self.counters: dict[tuple[str, int], int] = {}
        self.restarted: set[tuple[str, int]] = set()
        root = None
        for part in pkg.related("word/document.xml", "numbering") or ["word/numbering.xml"]:
            root = pkg.xml(part)
            if root is not None:
                break
        for an in kids(root, "abstractNum"):
            levels = {}
            for lvl in kids(an, "lvl"):
                ilvl = int(attr(lvl, "ilvl") or 0)
                levels[ilvl] = {
                    "fmt": cval(lvl, "numFmt"), "text": cval(lvl, "lvlText") or "",
                    "start": int(cval(lvl, "start") or 1), "pstyle": cval(lvl, "pStyle"),
                    "suff": cval(lvl, "suff") or "tab",     # what stands after the number
                    "ppr": parse_ppr(kid(lvl, "pPr")), "rpr": parse_rpr(kid(lvl, "rPr"), fonts),
                }
            self.abstract[attr(an, "abstractNumId")] = levels
        for num in kids(root, "num"):
            overrides = {}
            for ov in kids(num, "lvlOverride"):
                if kid(ov, "startOverride") is not None:
                    overrides[int(attr(ov, "ilvl") or 0)] = int(cval(ov, "startOverride"))
            self.nums[attr(num, "numId")] = (cval(num, "abstractNumId"), overrides)

    def level(self, num_id: str | None, ilvl: int) -> dict | None:
        if num_id in (None, "", "0"):
            return None
        aid, overrides = self.nums.get(str(num_id), (None, {}))
        lvl = self.abstract.get(aid or "", {}).get(ilvl)
        return {**lvl, "start": overrides.get(ilvl, lvl["start"])} if lvl else None

    def next_marker(self, num_id: str | None, ilvl: int) -> tuple[str | None, str | None] | None:
        """Advance the counters and return (marker text, numbering format).

        Counters belong to the abstract list: a second ``w:num`` on the same
        abstractNum continues the numbering unless it carries ``startOverride``,
        which restarts the list the first time that ``w:num`` is used.
        """
        lvl = self.level(num_id, ilvl)
        if lvl is None:
            return None
        aid, overrides = self.nums.get(str(num_id), (None, {}))
        base = aid or str(num_id)
        for key in [k for k in self.counters if k[0] == base and k[1] > ilvl]:
            del self.counters[key]
        current = self.counters.get((base, ilvl))
        value = lvl["start"] if current is None else current + 1
        if ilvl in overrides and (str(num_id), ilvl) not in self.restarted:
            value = overrides[ilvl]
            self.restarted.add((str(num_id), ilvl))
        self.counters[(base, ilvl)] = value
        if lvl["fmt"] == "bullet":
            text = lvl["text"]
            rpr = lvl.get("rpr") or {}
            glyph = FONT_GLYPHS.get(rpr.get("font_ascii") or rpr.get("font") or "", {}).get(text) \
                or BULLET_GLYPHS.get(text, text)
            return (glyph if glyph.isprintable() else f"?{ord(glyph):04x}"), "bullet"
        # «%1» in the text of a level is the counter of the first level, «%2» of the second one, and
        # so on; each is written in the format of its own level. A higher level that has not been
        # numbered yet counts from its start: «1.1» comes before the heading «2».
        values = {}
        for i in range(ilvl):
            other = self.level(num_id, i)
            if (base, i) not in self.counters and other:
                self.counters[(base, i)] = other["start"]

        def shown(match) -> str:
            i = int(match.group(1)) - 1
            other = self.level(num_id, i) if i >= 0 else None
            value = self.counters.get((base, i), other["start"] if other else 1)
            return format_number(value, other["fmt"] if other else "decimal")

        return re.sub(r"%(\d)", shown, lvl["text"]), lvl["fmt"]


def image_pixels(data: bytes | None) -> tuple[int, int] | None:
    """Pixel size of a PNG, JPEG, GIF or BMP header."""
    if not data or len(data) < 26:
        return None
    try:
        if data[:8] == b"\x89PNG\r\n\x1a\n":
            width, height = struct.unpack(">II", data[16:24])
            return width or None, height or None
        if data[:3] == b"GIF":
            width, height = struct.unpack("<HH", data[6:10])
            return width or None, height or None
        if data[:2] == b"BM":
            width, height = struct.unpack("<ii", data[18:26])
            return abs(width) or None, abs(height) or None
        if data[:2] == b"\xff\xd8":
            pos = 2
            while pos + 9 < len(data):
                if data[pos] != 0xFF:
                    pos += 1
                    continue
                marker = data[pos + 1]
                if marker in (0xC0, 0xC1, 0xC2, 0xC3, 0xC5, 0xC6, 0xC7, 0xC9, 0xCA, 0xCB,
                              0xCD, 0xCE, 0xCF):
                    height, width = struct.unpack(">HH", data[pos + 5:pos + 9])
                    return width or None, height or None
                if marker in (0xD8, 0x01) or 0xD0 <= marker <= 0xD7:
                    pos += 2
                    continue
                pos += 2 + struct.unpack(">H", data[pos + 2:pos + 4])[0]
    except struct.error:
        return None
    return None
