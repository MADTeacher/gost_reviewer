"""A work directory as the tests of the journal and of the report need it: ``work.json`` with the
profiles of its pages, written by hand — no file of a work, no rendering — and a journal that
answers every line of the skeleton."""
import json
from pathlib import Path

import sys
sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "scripts"))
from gostreview import journal  # noqa: E402


def profile(page: int, **over) -> dict:
    """What ``extract`` writes of a page into work.json: a page of text with its number, unless
    ``over`` says otherwise (page 1 — the title sheet)."""
    base = {"page": page, "label": "начало работы" if page == 1 else "раздел 1", "front": page == 1,
            "terms": False, "rendered": True, "blank": False, "number": page != 1,
            "text": 25 if page > 1 else 0, "cells": 0, "listing": 0, "struct": [], "appendix": [],
            "headings": [], "part": False, "pictures": [], "fig_captions": 0, "tables": 0,
            "tab_captions": 0, "cont": 0, "toc": 0, "sources": 0, "formulas": 0, "lists": 0,
            "notes": 0, "traces": {}}
    base.update(over)
    return base


def small_work() -> list[dict]:
    """Six pages: the title sheet, the assignment sheet, the contents, a page with headings,
    a page with a picture and a table, an empty page."""
    return [
        profile(1),
        profile(2, label="Задание", front=True, text=0),
        profile(3, label="СОДЕРЖАНИЕ", struct=[["СОДЕРЖАНИЕ", 1]], toc=5),
        profile(4, label="раздел 1", text=30, headings=[["1", 1, 3], ["1.1", 2, 14]], part=True),
        profile(5, label="раздел 1.1", text=20, pictures=[1], fig_captions=1, tables=1, cells=3, tab_captions=1),
        profile(6, label="—", blank=True, text=0, number=False),
    ]


def make_work(folder: Path, profiles=None, file=None, kind=None, rendered=True, images=None,
              document: str = "") -> Path:
    """``folder/work`` with ``work.json`` of ``profiles``. ``file`` — the name of a Word file
    (None: the work is a PDF); ``images`` — how many pictures of pages there are (by default as
    many as pages; 0 — none); ``document`` — what ``document.md`` says."""
    profiles = small_work() if profiles is None else profiles
    work = folder / "work"
    (work / "passport").mkdir(parents=True, exist_ok=True)
    data = {"source": file or "work.pdf", "file": file, "kind": kind, "pages": len(profiles),
            "rendered": rendered, "images": len(profiles) if images is None else images,
            "profile": {str(one["page"]): one for one in profiles}}
    (work / "work.json").write_text(json.dumps(data, ensure_ascii=False), encoding="utf-8")
    if document:
        (work / "document.md").write_text(document, encoding="utf-8")
    return work


def filled(work_dir) -> dict[str, str]:
    """The skeleton of the journal with every line answered: the pictures looked at, every rule
    «в порядке», the kind of the work «курсовая» — a complete journal that found nothing."""
    out = {}
    for name, text in journal.skeleton(work_dir).items():
        rules = ""
        lines = []
        for line in text.splitlines():
            if line.startswith("Правила: ") and "ни одного правила" not in line:
                rules = line[len("Правила: "):].split(" — из них на картинке: ")[0]
            if line == "вид работы:":
                line = "вид работы: курсовая"
            if line == "картинка:":
                line = "картинка: смотрел"
            lines.append(line)
            if line.startswith("Смотреть:") and rules:
                lines.append("в порядке: " + rules)
                rules = ""
            elif name == journal.WORK and line.startswith("Правила: ") and rules:
                lines.append("в порядке: " + rules)
                rules = ""
        out[name] = "\n".join(lines) + "\n"
    return out


def write_journal(work_dir, texts: dict[str, str]) -> Path:
    """Writes ``{file name: text}`` into ``<work_dir>/journal/`` and returns the folder."""
    folder = Path(work_dir) / journal.JOURNAL
    folder.mkdir(parents=True, exist_ok=True)
    for name, text in texts.items():
        (folder / name).write_text(text, encoding="utf-8")
    return folder


def answered(work_dir, **changes) -> dict[str, str]:
    """The filled journal with some of its lines replaced: ``answered(work, **{"pages-01-06.md": [
    ("в порядке: FT-05", "замечание: FT-05 | стр. 3 | шаг 1,15")]})`` — each pair is
    (what to find, what to put instead)."""
    texts = filled(work_dir)
    for name, swaps in changes.items():
        for old, new in swaps:
            assert old in texts[name], (name, old)
            texts[name] = texts[name].replace(old, new, 1)
    return texts


def in_order(work_dir, page: int) -> str:
    """The «в порядке: …» line the filled journal of ``work_dir`` writes for ``page``."""
    texts = filled(work_dir)
    text = texts[next(name for name in texts if name.startswith("pages-"))]
    block = text.split(f"## с. {page}\n", 1)[1].split("\n## ", 1)[0]
    return [line for line in block.splitlines() if line.startswith("в порядке: ")][0]


def its_rules(line: str) -> list[str]:
    """The rules such a line names."""
    return journal.rules_in(line[len("в порядке: "):], "at", [])
