"""Extraction: one student work -> a work directory with all the one who checks it needs.

The code measures and searches. Whether a page is set right is decided by the agent — page
by page, looking at the picture of the page and reading its passport. What is written here:

    render.pdf               the pages as Word shows them (for a Word document) — kept for ``zoom``
    pages/page-NN.png        the pages as pictures; in a gutter to the left — the numbers of the
                             rows of the passport of the page
    passport/page-NN.md      what is measured on the page: margins, rows, fonts, intervals, tables
    document.md              what is true of the whole work: the file, the pages, the contents,
                             the headings, the captions, the references
    work.json                the same as data — for ``find`` and ``zoom``

Without ``--work-dir`` a check gets a directory of its own — ``RUNS/<date and time> <name of
the work>/`` under the current folder — so one check never overwrites the results of another.

Nothing here is called a fault. A line of a passport is a measurement; a word of the index is
«похоже на …» with the place where it was found.
"""
from __future__ import annotations

import json
import re
import shutil
from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path

from . import docxfacts, render, stitch
from .docx_model import DocxReader
from .indexes import Index
from .ooxml import PackageError
from .pagesheet import Passports, from_docx, markdown
from .pdf_model import BadPdf, CM, PdfReader
from .spec import kind_spec, load
from .textutil import edge, plural

KINDS = ("lab", "practice", "course", "thesis")
OOXML = (".docx", ".dotx", ".docm", ".dotm")       # zip containers the DOCX reader understands
INPUTS = OOXML + render.WORD_INPUTS + (".pdf",)
RUNS = "gost-review"      # where the checks live without ``--work-dir``: one folder per check
RUN_STAMP = "%Y-%m-%d %H-%M-%S"
MAX_NAME = 60             # the name of the work in the folder of a check is kept within this
WORK = "work.json"
DOCUMENT = "document.md"
PASSPORTS = "passport"
PAGES = "pages"
ZOOMS = "zoom"
PAD_CM = 0.25             # what a zoomed picture adds above and below the rows asked for
SIDE_CM = 0.4             # … and to the left and to the right of the text area
AROUND = 40               # the signs ``find`` shows around what it found
MAX_PX = 1800             # the width of a zoomed picture is kept within this, whatever the dpi


class InputError(RuntimeError):
    """The file cannot be read at all."""


class WorkError(RuntimeError):
    """The work directory or what is asked of it is wrong."""


@dataclass
class Work:
    """What was extracted from one file, and where it lies."""
    path: Path
    work_dir: Path
    doc: object
    sheets: dict
    index: object
    facts: dict | None
    pdf: Path | None                  # the pages as a PDF — for ``zoom``; None when not rendered
    dpi: int
    images: list = field(default_factory=list)
    notes: list = field(default_factory=list)

    @property
    def pages(self) -> int:
        """The sheets the work was divided into: measured ones, or — without a rendering —
        those estimated by the file itself."""
        return self.doc.pages or len(self.sheets)

    @property
    def rendered(self) -> bool:
        return self.pdf is not None

    def to_dict(self) -> dict:
        return {"file": self.path.name, "work_dir": str(self.work_dir), "kind": self.doc.kind,
                "pages": self.pages, "rendered": self.rendered, "dpi": self.dpi,
                "images": len(self.images), "document": str(self.work_dir / DOCUMENT),
                "passports": str(self.work_dir / PASSPORTS) if self.sheets else None,
                "pages_dir": str(self.work_dir / PAGES) if self.images else None,
                "notes": list(self.notes)}


def marks(sheet: dict) -> list[tuple[float, str]]:
    """What stands in the gutter of the picture of a page: the number of every row of its
    passport, at the height of the row (points from the top of the sheet)."""
    return [(item["y"] * CM, str(item["n"])) for item in sheet.get("items", []) if item.get("y") is not None]


def places(sheet: dict) -> list[list]:
    """Where the rows of a page lie on the sheet: ``[n, kind, top, bottom, x0, x1]`` in
    centimetres from the edges of the sheet — for ``zoom``."""
    left, right = sheet.get("ref") or (0.0, 0.0)
    out = []
    for item in sheet.get("items", []):
        x0, x1 = (item["x0"], item["x1"]) if item["kind"] == "picture" else (
            left + item["left"], right - item["right"])
        out.append([item["n"], item["kind"], item["top"], item["bottom"], round(x0, 2), round(x1, 2)])
    return out


def rows(sheets: dict) -> dict:
    """The text of every row of every page — for ``find``. Of a page that was not rendered
    there are only the paragraphs of the file: their numbers are those of the «¶» column."""
    out: dict = {}
    for page, sheet in sheets.items():
        if sheet.get("rendered"):
            out[page] = [[i["n"], i.get("full") or i["text"]] for i in sheet["items"] if i["kind"] == "row"]
        else:
            out[page] = [[p["id"], p["text"]] for p in sheet.get("paras") or []]
    return out


def run_dir(path: Path, when: datetime | None = None, root: Path | None = None) -> Path:
    """The directory one check owns: ``RUNS/<date and time> <name of the work>/`` under the
    current folder (or under ``root``). One per check, so the results of earlier checks stay
    where they were; a name already taken gets « (2)», « (3)», … ``when`` and ``root`` are
    there for the tests."""
    stamp = (when or datetime.now()).strftime(RUN_STAMP)
    stem = re.sub(r"\s+", " ", re.sub(r"[<>:\"/\\|?*\x00-\x1f]", "_", path.stem)).strip(" .")
    name = f"{stamp} {stem[:MAX_NAME].rstrip()}" if stem else stamp
    base = (root or Path.cwd() / RUNS) / name
    n = 2
    while base.exists():
        base = (root or Path.cwd() / RUNS) / f"{name} ({n})"
        n += 1
    return base


def extract(path, kind: str | None = None, work_dir=None, png: bool = True, layout: bool = True,
            dpi: int = render.PNG_DPI) -> Work:
    """Reads one file and writes its work directory. ``layout`` renders a Word document through
    Word to measure its pages; ``png`` also writes the pages as pictures for the one who looks.
    Without ``work_dir`` the check gets a directory of its own (``run_dir``)."""
    path = Path(path)
    if not path.is_file():
        raise InputError(f"файл не найден: {path}")
    ext = path.suffix.lower()
    if ext not in INPUTS:
        raise InputError(f"«{path.name}»: поддерживаются файлы .docx, .doc, .rtf и .pdf")
    if kind is not None and kind not in KINDS:
        raise InputError(f"--kind: одно из {', '.join(KINDS)}")
    work_dir = Path(work_dir) if work_dir else run_dir(path)
    work_dir.mkdir(parents=True, exist_ok=True)
    notes: list[str] = []
    if (work_dir / WORK).exists():
        notes.append(f"Каталог «{work_dir}» уже содержит результаты проверки — они перезаписываются. "
                     "Каждой проверке — свой каталог: запустите команду без --work-dir.")
    reader: PdfReader | None = None
    pdf: Path | None = None
    doc = layer = None
    styles = None
    copy = work_dir / (render.COPY + ext)     # the work is read from its copy, never from the file
    try:
        if ext == ".pdf":
            try:
                reader = PdfReader(str(path))
                doc = reader.read()
            except BadPdf as exc:
                raise InputError(f"«{path.name}»: {exc}") from exc
            if not doc.pages:
                raise InputError(f"«{path.name}»: в файле нет ни одной страницы — он пуст или повреждён. "
                                 f"Попросите прислать работу заново.")
            pdf = path
            layer = doc
        else:
            # the copy stands in the work directory: the teacher's file is neither held open nor
            # opened by Word, and the copy itself is deleted when the work is done
            try:
                shutil.copyfile(path, copy)
            except OSError as exc:
                raise InputError(f"«{path.name}»: не удалось скопировать файл ({exc})") from exc
            if ext in render.REFUSED:
                notes.append("Документ с макросами в Word не открывается: листы не отрендерены. Попросите "
                             "студента сохранить копию в формате .docx.")
            elif ext in render.WORD_INPUTS:
                if not layout:
                    notes.append("Страницы не отрендерены (--no-render): листы не измерены, "
                                 "номера страниц приблизительные — по разрывам файла.")
                elif not render.pymupdf_available():
                    notes.append("Страницы не отрендерены: чтобы прочитать их, нужен пакет PyMuPDF — "
                                 "запустите через uv (он поставит его сам) или выполните "
                                 "python -m pip install pymupdf.")
                else:
                    try:
                        pdf = Path(render.to_pdf(copy, work_dir, copied=True))
                    except render.NoRenderer:
                        raise                      # the user must make a PDF by hand: the review stops
                    except render.RenderError as exc:
                        notes.append(str(exc))
            if ext in OOXML:
                try:
                    styles = DocxReader(str(copy))
                    doc = styles.read()
                except PackageError as exc:
                    raise InputError(f"«{path.name}»: файл не читается как документ Word ({exc}). Файл "
                                     f"повреждён или сохранён в другом формате — попросите прислать "
                                     f"работу заново в .docx или PDF.") from exc
                if pdf is not None:
                    try:
                        reader = PdfReader(str(pdf))
                        layer = reader.read()
                        stitch.attach(doc, layer)
                    except BadPdf as exc:
                        notes.append(f"Страницы, отрендеренные через Word, не прочитаны: {exc}")
                        reader, pdf, layer = None, None, None
            else:
                # the binary formats are not read directly: the pages Word shows are all there is
                if pdf is None:
                    raise InputError(f"«{path.name}» прочитать не удалось: для формата {ext} нужен "
                                     f"установленный Microsoft Word (или сохраните файл как .docx)")
                try:
                    reader = PdfReader(str(pdf))
                    doc = layer = reader.read()
                except BadPdf as exc:
                    raise InputError(f"«{path.name}»: Word отрендерил файл, но он не читается ({exc})") from exc
                notes.append("Внутреннее состояние файла (стили, поля, колонтитулы) для этого формата "
                             "недоступно: попросите студента сохранить работу как .docx.")
        if kind is not None:
            doc.kind, doc.kind_source = kind, "argument"
        is_file = ext in OOXML
        if reader is not None:
            sheets = Passports(reader, layer, doc if is_file else None).all()
        else:
            sheets = from_docx(doc)
        index = Index(sheets, doc if is_file else None).build()
        facts = docxfacts.build(doc, sheets, styles.styles) if is_file else None
    finally:
        # the copy of the work was a means, not a result
        if reader is not None:
            reader.close()
        if styles is not None:
            styles.close()
        copy.unlink(missing_ok=True)

    images: list[str] = []
    if png:
        if pdf is not None:
            images = render.to_png(pdf, work_dir / PAGES, dpi=dpi,
                                   marks={page: marks(sheet) for page, sheet in sheets.items()})
        else:
            notes.append("Изображения страниц не построены: нет отрендеренных страниц.")
    parts = ["\n".join(_head(path, doc, ext, pdf, notes, sheets))]
    if facts:
        parts.append(docxfacts.markdown(facts, len(sheets)))
    parts.append(index.markdown())
    (work_dir / DOCUMENT).write_text("\n".join(part.rstrip() + "\n" for part in parts), encoding="utf-8")
    data = {"source": path.name, "kind": doc.kind, "pages": doc.pages or len(sheets), "rendered": pdf is not None,
            "pdf": str(pdf) if pdf else None, "dpi": dpi, "images": len(images), "notes": notes,
            "file": facts, "index": index.as_dict(), "rows": rows(sheets),
            "profile": {page: index.profile(page) for page in sheets},
            "sheets": {page: {"size": sheet.get("size"), "ref": sheet.get("ref"),
                              "items": places(sheet)} for page, sheet in sheets.items()}}
    (work_dir / WORK).write_text(json.dumps(data, ensure_ascii=False, indent=1, default=str),
                                 encoding="utf-8")
    (work_dir / PASSPORTS).mkdir(parents=True, exist_ok=True)
    for page, sheet in sheets.items():
        (work_dir / PASSPORTS / f"page-{page:02d}.md").write_text(
            markdown(sheet, index.for_page(page)), encoding="utf-8")
    _drop_old(work_dir, set(sheets))
    return Work(path, work_dir, doc, sheets, index, facts, pdf, dpi, images, notes)


def _head(path: Path, doc, ext: str, pdf: Path | None, notes: list, sheets: dict) -> list[str]:
    """The first lines of ``document.md``: what the file is and what was made of it."""
    n = doc.pages or len(sheets)
    out = [f"# Работа: {path.name}", ""]
    pages = f"{n} {plural(n, 'страница', 'страницы', 'страниц')}"
    if pdf is not None:
        how = "PDF прочитан как есть" if ext == ".pdf" else "отрендерены через Word"
        out.append(f"- {pages.capitalize()} — {how}.")
    else:
        out.append(f"- {pages.capitalize() or 'Число страниц неизвестно'} — приблизительно, по разрывам файла: "
                   "листы не отрендерены и не измерены.")
    if ext not in OOXML and ext != ".pdf":
        out.append("- Внутреннее состояние файла (стили, поля, колонтитулы) недоступно: только страницы.")
    if doc.kind:
        label = kind_spec(load(), doc.kind).get("label") or doc.kind
        out.append(f"- Вид работы задан при запуске: {label}.")
    else:
        out.append("- Вид работы не задан: о нём говорят признаки в разделе «Начало работы» ниже.")
    if notes:
        out += ["- Что не удалось:"] + [f"  - {note}" for note in notes]
    return out + [""]


def _drop_old(work_dir: Path, pages: set) -> None:
    """A work directory used for another work before keeps no page that this one has not."""
    for folder, suffix in ((PASSPORTS, ".md"), (PAGES, ".png")):
        for old in (work_dir / folder).glob(f"page-*{suffix}"):
            name = old.stem.split("-")[-1]
            if name.isdigit() and int(name) not in pages:
                old.unlink()


def read_work(work_dir) -> dict:
    """What ``extract`` wrote of a work (``work.json``)."""
    target = Path(work_dir) / WORK
    if not target.is_file():
        raise WorkError(f"«{work_dir}» — не каталог работы: в нём нет {WORK} (его пишет команда extract)")
    try:
        return json.loads(target.read_text(encoding="utf-8"))
    except (OSError, ValueError) as exc:
        raise WorkError(f"{target} не читается: {exc}") from exc


def around(text: str, start: int, end: int) -> tuple[str, str]:
    """What stands in ``text`` before ``text[start:end]`` and after it: up to AROUND characters
    each, whole words, with «…» where the row goes on."""
    head, tail = text[:start], text[end:]
    before, after = edge(head, AROUND, "right"), edge(tail, AROUND, "left")
    return ("…" if len(before) < len(head) else "") + before, after + ("…" if len(after) < len(tail) else "")


def find(work_dir, pattern: str, limit: int = 60) -> list[dict]:
    """Where a text (a regular expression, case-insensitive) stands in the rows of the pages.
    Every place: the page, the row, what stands around it. The search is over the text as the
    passport shows it — the agent looks at the page and decides what it is."""
    data = read_work(work_dir)
    try:
        rx = re.compile(pattern, re.I)
    except re.error as exc:
        raise WorkError(f"неверное выражение поиска: {exc}") from exc
    out: list[dict] = []
    for page in sorted(data.get("rows") or {}, key=int):
        for n, text in data["rows"][page]:
            for m in rx.finditer(text or ""):
                before, after = around(text, m.start(), m.end())
                out.append({"page": int(page), "row": n, "before": before, "match": m.group(0),
                            "after": after})
                if len(out) >= limit:
                    return out
    return out


def zoom(work_dir, page: int, rows=None, box=None, dpi: int = render.ZOOM_DPI) -> dict:
    """A part of a page as a picture at ``dpi`` — to make out a glyph. ``rows`` = (first, last):
    the rows of the passport of the page, with the whole width of the text area; ``box`` =
    (x0, y0, x1, y1) in centimetres from the top-left corner of the sheet.
    Returns ``{path, page, rows, box}``."""
    data = read_work(work_dir)
    pdf = data.get("pdf")
    if not pdf:
        raise WorkError("страницы работы не отрендерены — увеличить нечего")
    sheet = (data.get("sheets") or {}).get(str(page))
    if sheet is None:
        raise WorkError(f"в работе нет листа {page}")
    if rows is not None:
        first, last = rows
        have = [i[0] for i in sheet["items"]]
        chosen = [i for i in sheet["items"] if first <= i[0] <= last]
        # the rows are named as the passport numbers them: a number it has not got is a slip of
        # the one who asks, and the passport's own range sets it right
        if not chosen or not have[0] <= first <= last <= have[-1]:
            raise WorkError(f"на листе {page} нет строк {first}–{last}"
                            + (f" (есть {have[0]}–{have[-1]})" if have else " (на нём нет строк)"))
        top, bottom = min(i[2] for i in chosen) - PAD_CM, max(i[3] for i in chosen) + PAD_CM
        left, right = sheet.get("ref") or (min(i[4] for i in chosen), max(i[5] for i in chosen))
        x0, x1 = left - SIDE_CM, right + SIDE_CM
        name = f"page-{page:02d}-rows-{first}.png" if first == last else f"page-{page:02d}-rows-{first}-{last}.png"
        asked = {"rows": [first, last]}
    else:
        try:
            x0, y0, x1, y1 = (float(v) for v in box)
        except (TypeError, ValueError):
            raise WorkError("--box: четыре числа в сантиметрах от левого верхнего угла листа: "
                            "X0,Y0,X1,Y1") from None
        if not (x0 < x1 and y0 < y1):
            raise WorkError(f"--box: левый верхний угол должен быть левее и выше правого нижнего: {box}")
        top, bottom = y0, y1
        name = "-".join([f"page-{page:02d}", "box"] + [f"{v:g}".replace(".", "_") for v in (x0, y0, x1, y1)])
        name += ".png"
        asked = {"box": [x0, y0, x1, y1]}
    if not Path(pdf).is_file():
        raise WorkError(f"отрендеренные страницы не найдены: {pdf} (извлеките работу заново)")
    # a strip as wide as the text area is cut down by the model that looks at it: its width
    # in pixels is kept, not the resolution
    dpi = max(150, min(dpi, int(MAX_PX * 2.54 / max(x1 - x0, 0.1))))
    target = Path(work_dir) / ZOOMS / name
    render.crop(pdf, page, [max(0.0, x0), max(0.0, top), x1, bottom], target, dpi)
    return {"path": str(target), "page": page, "dpi": dpi, **asked}
