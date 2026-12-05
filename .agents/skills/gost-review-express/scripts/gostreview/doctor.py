"""Installation self-check: what the skill needs is on this machine, and what that
means for a review. Measures only — installs nothing, goes nowhere; what to put
on the machine stays with the teacher (SKILL.md, section 1 tells the same)."""
from __future__ import annotations

import shutil
import sys
from dataclasses import dataclass

from . import render

MIN_PYTHON = (3, 11)                                 # requires-python of the entry script


@dataclass(frozen=True, slots=True)
class Facts:
    """What the checks saw. ``pymupdf`` is a version string ("" when it hides its
    version) or None when the package is not importable; ``uv`` and ``libreoffice``
    are paths or None; ``no_powershell`` matters only when Word is installed."""
    python: tuple[int, int, int]
    pymupdf: str | None
    uv: str | None
    word: bool
    libreoffice: str | None
    no_powershell: bool


@dataclass(frozen=True, slots=True)
class Item:
    """One printed line of the check: the sentence and whether it is a compliment
    (False — cli prints it with a ``Замечание:`` prefix)."""
    line: str
    good: bool


def uv_path() -> str | None:
    """Where the uv launcher answers on PATH, when it does (a wrapper: tests replace it)."""
    return shutil.which("uv")


def python_ok(version: tuple[int, ...] | None = None) -> bool:
    """Whether this interpreter fits the skill's requires-python (3.11+)."""
    return (version or sys.version_info[:3]) >= MIN_PYTHON


def measure() -> Facts:
    """Run every check once: imports, PATH, registry — no network, nothing written."""
    word = render.word_installed()
    return Facts(
        python=tuple(sys.version_info[:3]),
        pymupdf=_pymupdf_version(),
        uv=uv_path(),
        word=word,
        libreoffice=render.libreoffice(),
        no_powershell=word and not _powershell_ok(),
    )


def items(facts: Facts) -> list[Item]:
    """One line per check, in the printed order; PowerShell appears only when broken."""
    lines: list[Item] = [_python(facts), _pymupdf(facts), _uv(facts),
                         _word(facts), _libreoffice(facts)]
    if facts.no_powershell:
        lines.append(Item("PowerShell — нет: без него скрипт не запустит Word на рендер",
                          good=False))
    return lines


def summary(facts: Facts) -> str:
    """The verdict line («Итог: …»): what kind of a review this machine allows."""
    if not python_ok(facts.python):
        return ("сначала Python 3.11+ — свежий с python.org или запуск через uv "
                "(он поставит свой); остальное — после этого.")
    renderer = facts.word or facts.libreoffice
    if not renderer:
        tail = ("листы .docx отрендерить нечем — попросите работы в PDF или поставьте "
                "Microsoft Word (Windows) или LibreOffice")
        if facts.pymupdf is None:
            tail += "; но и PDF не читается без PyMuPDF — запускайте через uv " \
                    "или выполните python -m pip install pymupdf"
        else:
            tail += "; PDF при этом проверяется полностью"
        return tail + "."
    if facts.pymupdf is None:
        return ("рендер .docx есть, но без PyMuPDF листы не прочитать — запускайте через uv "
                "(поставит сам) или выполните python -m pip install pymupdf.")
    return "всё на месте: .docx и .pdf проверяются полностью."


def _python(facts: Facts) -> Item:
    version = ".".join(str(part) for part in facts.python)
    if python_ok(facts.python):
        return Item(f"Python {version} — годится (нужно 3.11+)", good=True)
    return Item(f"Python {version} — староват: навыку нужно 3.11+ (свежий Python с python.org "
                f"или запуск через uv — он поставит свой)", good=False)


def _pymupdf(facts: Facts) -> Item:
    if facts.pymupdf is None:
        return Item("PyMuPDF — нет: для чтения PDF нужен этот пакет — запускайте через uv "
                    "(поставит сам) или выполните python -m pip install pymupdf", good=False)
    version = f" {facts.pymupdf}" if facts.pymupdf else ""
    return Item(f"PyMuPDF{version} — есть: PDF читается, изображения листов строятся", good=True)


def _uv(facts: Facts) -> Item:
    if facts.uv:
        return Item("uv — есть: при первом запуске сам поставит Python 3.11+ и PyMuPDF "
                    "(сеть нужна один раз)", good=True)
    return Item("uv — нет: не обязателен; поставить можно так — winget install astral-sh.uv "
                "(тогда и Python, и PyMuPDF он возьмёт на себя)", good=False)


def _word(facts: Facts) -> Item:
    if facts.word:
        return Item("Microsoft Word — есть: листы .docx рендерит Word (эталон для измерений)",
                    good=True)
    if facts.libreoffice:
        return Item("Microsoft Word — нет: листы .docx отрендерит LibreOffice", good=True)
    return Item("Microsoft Word — нет: листы .docx отрендерить нечем — проверка .docx возможна "
                "только по PDF (поставьте Word или LibreOffice)", good=False)


def _libreoffice(facts: Facts) -> Item:
    if facts.libreoffice:
        return Item(f"LibreOffice — есть ({facts.libreoffice}): запасной рендер .docx, "
                    f"если Word недоступен", good=True)
    return Item("LibreOffice — нет: не обязателен; запасной рендер .docx, если нет Word",
                good=True)


def _pymupdf_version() -> str | None:
    """The PyMuPDF version, when the package imports (either of its two names); None — no."""
    for name in ("pymupdf", "fitz"):
        try:
            module = __import__(name)
        except ImportError:
            continue
        return getattr(module, "__version__", None) \
            or getattr(module, "VersionBind", "") or ""
    return None


def _powershell_ok() -> bool:
    """Whether Word can be launched at all (render._powershell knows where to look)."""
    try:
        render._powershell()
    except render.RenderError:
        return False
    return True
