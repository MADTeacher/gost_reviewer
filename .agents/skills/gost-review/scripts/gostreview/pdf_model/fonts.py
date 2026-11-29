"""The families behind the font names: what an embedded font program calls itself
(``_sfnt_family``, ``_cff_family``, read by ``_embedded_family``) and what a
PostScript-style name means (``font_family``, with ``FONT_TAIL`` and ``OPAQUE_FONT``). The
mathematical face (``MATH_FONT``) lives here too: ``font_family`` keeps it, ``lines.py`` reads
it back.
"""
from __future__ import annotations

import re
import struct

from ..textutil import MATH_FACE

MATH_FONT = MATH_FACE


def _embedded_family(content: bytes) -> str | None:
    """The family name stored inside an embedded font program (TrueType, OpenType or CFF)."""
    if len(content) < 12:
        return None
    try:
        return _sfnt_family(content) or _cff_family(content)
    except (struct.error, ValueError, IndexError):
        return None


def _sfnt_family(content: bytes) -> str | None:
    if content[:4] == b"ttcf":                             # a collection: the first font is enough
        content = content[struct.unpack(">I", content[8:12])[0]:]
    if content[:4] not in (b"\x00\x01\x00\x00", b"OTTO", b"true") or len(content) < 12:
        return None
    for index in range(struct.unpack(">H", content[4:6])[0]):
        tag, _checksum, offset, _length = struct.unpack(">4sIII", content[12 + 16 * index:28 + 16 * index])
        if tag != b"name" or offset + 6 > len(content):
            continue
        _fmt, count, strings = struct.unpack(">HHH", content[offset:offset + 6])
        found: dict[tuple, str] = {}
        for record in range(count):
            platform, _encoding, language, name_id, length, start = struct.unpack(
                ">6H", content[offset + 6 + 12 * record:offset + 18 + 12 * record])
            if name_id not in (1, 16, 4, 6) or offset + strings + start + length > len(content):
                continue                      # 1 and 16 are the family, 4 and 6 the full and PostScript names
            raw = content[offset + strings + start:offset + strings + start + length]
            rank = (name_id if name_id in (1, 16) else name_id + 10, 0 if platform == 3 else 1)
            found.setdefault(rank, raw.decode("utf-16-be" if platform in (0, 3) else "latin-1", "replace"))
        return found[min(found)].strip() if found else None
    return None


def _cff_family(content: bytes) -> str | None:
    """A bare CFF program: the Name INDEX follows the header."""
    header = content[2]
    count = int.from_bytes(content[header:header + 2], "big")
    width = content[header + 2]
    if not 0 < count < 4096 or width not in (1, 2, 3, 4):
        return None
    at = header + 3
    offsets = [int.from_bytes(content[at + n * width:at + (n + 1) * width], "big") for n in range(count + 1)]
    base = at + (count + 1) * width - 1
    return content[base + offsets[0]:base + offsets[1]].decode("latin-1").strip() or None


OPAQUE_FONT = re.compile(r"^(?:CIDFont\+)?[A-Za-z]{0,3}[._]?\d{0,3}$")   # «F1», «CIDFont+F2»: not a name
# what a PDF writer adds to the family name: «TimesNewRomanPS-BoldMT», «Arial-BoldItalicMT»
FONT_TAIL = re.compile(r"(?i:(?:PS|MT|BoldItalic|BoldOblique|Bold|Italic|Oblique|It|Regular|Reg|Cn|Cond|"
                        r"Condensed|Narrow|Bl|Light|Lt|Semi|Demi|Ext|Extnd|Display|W95|W99|CE|CYR|Greek|Tur))$")


def font_family(name: str) -> str:
    """The family without a subset prefix and face suffixes: «TimesNewRomanPS-BoldMT» → «Times New Roman»."""
    name = re.sub(r"[-_ ]+", "-", name.split("+", 1)[-1].split(",")[0].strip())
    if MATH_FONT.search(name):
        return "Cambria Math" if "cambria" in name.lower() else name.replace("-", " ")
    base = name
    while True:
        shorter = FONT_TAIL.sub("", base).rstrip("-")
        if shorter == base or not shorter:
            break
        base = shorter
    if "-" in base:
        return base.replace("-", " ")
    return re.sub(r"(?<=[a-z])(?=[A-Z])", " ", base)
