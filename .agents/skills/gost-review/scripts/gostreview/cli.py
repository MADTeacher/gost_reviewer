"""One command: read one student work, run every check, write the report."""
from __future__ import annotations

import argparse
import json
import shutil
import sys
import tempfile
from dataclasses import dataclass, field
from pathlib import Path

from . import checks, render, stitch
from .classify import classify
from .docx_model import DocxReader
from .ooxml import PackageError
from .pdf_model import BadPdf, NeedPyMuPDF, PdfReader
from .report import build_report
from .rules_meta import RULES, rules_markdown
from .spec import kind_spec, load
from .word_usage import word_usage

OOXML = (".docx", ".dotx", ".docm", ".dotm")     # zip containers the DOCX reader understands
KINDS = ("lab", "practice", "course", "thesis")
NO_KIND = "вид работы не определён — проверка по общим правилам"
REPORT_NAME = "report.md"                        # in the work directory unless --out says otherwise


class InputError(RuntimeError):
    """The file cannot be read at all."""


@dataclass
class Review:
    path: Path
    doc: object
    ctx: object
    report: str
    images: list = field(default_factory=list)
    work_dir: Path | None = None
    notes: list = field(default_factory=list)      # what had to be left out and why

    def to_dict(self) -> dict:
        items = [{
            "rule": item.rule, "severity": item.severity, "title": RULES[item.rule]["title"],
            "message": item.message, "page": item.page, "page_exact": item.page_exact,
            "where": item.where, "quote": item.quote,
        } for item in self.ctx.find.unique()]
        return {
            "file": str(self.path), "kind": self.doc.kind, "pages": self.doc.pages,
            "pages_exact": self.doc.pages_exact,
            "major": sum(1 for item in items if item["severity"] == "major"),
            "minor": sum(1 for item in items if item["severity"] != "major"),
            "findings": items, "unchecked": dict(self.ctx.find.unchecked),
            "word_usage": word_usage(self.ctx) if self.doc.has_docx else [],
            "notes": list(self.notes) + list(self.ctx.find.notes),
            "images": list(self.images),
        }


def _pages_text(doc) -> str:
    if not doc.pages:
        return "число страниц не известно"
    n = doc.pages
    word = "страница" if n % 10 == 1 and n % 100 != 11 else (
        "страницы" if 2 <= n % 10 <= 4 and not 12 <= n % 100 <= 14 else "страниц")
    return f"{n} {word}" + ("" if doc.pages_exact else " — оценка по разрывам файла")


def _read(path: Path, kind: str | None):
    """The document without its kind-specific checks: read, told its kind, classified.
    A damaged file is reported as ``InputError``: the reader's own errors speak of archives
    and XML parts, the teacher needs to know that the file must be sent again."""
    ext = path.suffix.lower()
    if ext == ".pdf":
        try:
            doc = PdfReader(str(path)).read()
        except BadPdf as exc:
            raise InputError(f"«{path.name}»: {exc}") from exc
        if not doc.pages:
            raise InputError(f"«{path.name}»: в файле нет ни одной страницы — он пуст или повреждён. "
                             f"Попросите прислать работу заново.")
    else:
        try:
            doc = DocxReader(str(path)).read()
        except PackageError as exc:
            raise InputError(f"«{path.name}»: файл не читается как документ Word ({exc}). Файл "
                             f"повреждён или сохранён в другом формате — попросите прислать работу "
                             f"заново в .docx или PDF.") from exc
    if kind is not None:
        doc.kind, doc.kind_source = kind, "argument"
    return classify(doc)


def _guard_text(doc, name: str) -> None:
    """A scan or a set of photographs has no text to check: say so, do not report a missing title sheet."""
    chars = sum(len(block.visible.strip()) for block in doc.blocks if not block.in_table)
    pictures = sum(len(block.images) for block in doc.blocks)
    if pictures and chars < 30 * max(1, doc.pages or 1):
        raise InputError(f"«{name}»: в файле нет текста — только изображения страниц (скан или "
                         f"фотографии). Проверить оформление по такому файлу нельзя: попросите "
                         f"файл .docx или PDF, сохранённый из текстового редактора.")


def review(path, kind: str | None = None, strict: bool = False, typography: bool = True,
           layout: bool = True, png: bool = False, work_dir=None) -> Review:
    """Checks one file. ``layout`` renders a Word document through Word to learn its pages;
    ``png`` also writes the pages as images for an agent that can look at them."""
    path = Path(path)
    if not path.is_file():
        raise InputError(f"файл не найден: {path}")
    ext = path.suffix.lower()
    if ext not in OOXML + render.WORD_INPUTS + (".pdf",):
        raise InputError(f"«{path.name}»: поддерживаются файлы .docx, .doc и .pdf")
    if kind is not None and kind not in KINDS:
        raise InputError(f"--kind: одно из {', '.join(KINDS)}")
    spec = load()
    notes: list[str] = []
    images: list = []
    through_word = layout and ext in render.WORD_INPUTS and render.pymupdf_available()
    if layout and ext in render.WORD_INPUTS and not render.pymupdf_available():
        notes.append("Страницы не отрендерены: чтобы прочитать их, нужен пакет PyMuPDF — запустите "
                     "проверку через uv или выполните python -m pip install pymupdf.")
    temp = Path(work_dir) if work_dir else (
        Path(tempfile.mkdtemp(prefix="gost-review-")) if png or through_word else None)
    rendered = None
    try:
        if ext == ".pdf":
            doc = _read(path, kind)
            fmt = f"PDF — текст и то, как легли страницы ({_pages_text(doc)})"
        else:
            if through_word:
                try:
                    rendered = render.to_pdf(path, temp)
                except render.RenderError as exc:
                    notes.append(str(exc))
            if ext in OOXML:
                doc = _read(path, kind)
                fmt = "DOCX — внутреннее состояние файла"
                if ext in render.REFUSED:
                    notes.append("Документ с макросами в Word не открывается: страницы не проверены. "
                                 "Попросите студента сохранить копию в формате .docx.")
                if rendered:
                    try:
                        stitch.attach(doc, _read(Path(rendered), None))
                        fmt += f" + страницы, отрендеренные через Word ({_pages_text(doc)})"
                    except NeedPyMuPDF as exc:
                        rendered = None
                        fmt += f" (страницы не сопоставлены с файлом; {_pages_text(doc)})"
                        notes.append(str(exc))
                else:
                    fmt += f" (страницы не отрендерены; {_pages_text(doc)})"
            else:
                # the binary formats are not read directly: the pages Word shows are all there is
                if not rendered:
                    raise InputError(f"«{path.name}» прочитать не удалось: для формата {ext} нужен "
                                     f"установленный Microsoft Word (или сохраните файл как .docx)")
                doc = _read(Path(rendered), None)
                fmt = f"{ext[1:].upper()} (старый формат) — только страницы, отрендеренные через " \
                      f"Word ({_pages_text(doc)})"
                notes.append("Внутреннее состояние файла (стили, поля, колонтитулы) для этого формата "
                             "недоступно: попросите студента сохранить работу как .docx.")
        if png:
            source = rendered or (str(path) if ext == ".pdf" else None)
            if source:
                images = render.to_png(source, temp / "pages")
            else:
                notes.append("Изображения страниц не построены: нет отрендеренных страниц.")
        _guard_text(doc, path.name)
        ctx = checks.run_all(doc, spec, strict=strict, typography=typography)
    finally:
        if temp is not None:
            # the copy of the work and its rendering were means, not results
            for leftover in (render.COPY + ext, render.PDF_NAME):
                (temp / leftover).unlink(missing_ok=True)
            if work_dir is None and not png:
                shutil.rmtree(temp, ignore_errors=True)
    label = kind_spec(spec, doc.kind).get("label") or NO_KIND
    meta = {"name": path.name, "kind": doc.kind, "kind_label": label,
            "kind_source": doc.kind_source or "",
            "fmt": fmt, "pages": _pages_text(doc), "strict": strict, "typography": typography,
            "images": str(temp / "pages") if images else None,
            "images_temp": work_dir is None, "notes": notes + list(doc.notes)}
    return Review(path, doc, ctx, build_report(ctx, meta), images, temp, notes + list(doc.notes))


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(
        prog="gost_review.py",
        description="Проверка оформления студенческой работы (титульный лист, шрифты, заголовки, "
                    "рисунки, таблицы, источники) по ГОСТам и правилам ГУАП. Содержание работы "
                    "не оценивается.")
    parser.add_argument("file", nargs="?", help="файл работы: .docx, .doc или .pdf")
    parser.add_argument("--kind", choices=KINDS, help="вид работы, если титульный лист его не выдаёт")
    parser.add_argument("--strict", action="store_true", help="строгий режим: меньшие допуски")
    parser.add_argument("--no-typography", action="store_true",
                        help="не проверять тире, пробелы и знаки без значения (мелочи набора)")
    parser.add_argument("--no-render", action="store_true",
                        help="не рендерить DOCX через Word (страницы и разрывы проверяются неточно)")
    parser.add_argument("--png", action="store_true",
                        help="записать изображения страниц (page-NN.png) для визуальной проверки")
    parser.add_argument("--work-dir", metavar="DIR",
                        help="каталог результатов: отчёт report.md и изображения pages/page-NN.png "
                             "(без него отчёт печатается на экран, изображения — во временный каталог)")
    parser.add_argument("--out", metavar="FILE",
                        help="записать отчёт (Markdown) в этот файл вместо report.md в --work-dir "
                             "или вывода на экран")
    parser.add_argument("--json", action="store_true", help="вывести результат в JSON вместо отчёта")
    parser.add_argument("--rules", action="store_true", help="вывести таблицу правил и выйти")
    args = parser.parse_args(argv)
    for stream in (sys.stdout, sys.stderr):
        if hasattr(stream, "reconfigure"):
            stream.reconfigure(encoding="utf-8", errors="replace")
    if args.rules:
        print(rules_markdown())
        return 0
    if not args.file:
        parser.error("укажите файл работы (или --rules)")
    try:
        result = review(args.file, args.kind, args.strict, not args.no_typography,
                        not args.no_render, args.png, args.work_dir)
    except InputError as exc:
        print(f"ОШИБКА: {exc}", file=sys.stderr)
        return 2
    except NeedPyMuPDF as exc:
        print(f"ОШИБКА: {exc}", file=sys.stderr)
        return 3
    except Exception as exc:  # noqa: BLE001 — the agent gets one readable line, not a traceback
        print(f"ОШИБКА: не удалось проверить файл ({type(exc).__name__}: {str(exc)[:200]})",
              file=sys.stderr)
        return 1
    if args.json:
        print(json.dumps(result.to_dict(), ensure_ascii=False, indent=1))
        return 0
    if args.out or args.work_dir:
        target = Path(args.out) if args.out else Path(args.work_dir) / REPORT_NAME
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(result.report, encoding="utf-8")
        items = result.ctx.find.unique()
        major = sum(1 for item in items if item.severity == "major")
        print(f"Отчёт: {target} — грубых {major}, мелких {len(items) - major}")
        if result.images:
            print(f"Изображения страниц: {Path(result.images[0]).parent}")
    else:
        print(result.report, end="")
    return 0
