"""Rendering: a DOCX to PDF through the installed Microsoft Word, and pages to PNG for the eye.

Word is the only renderer used: the pages of a document are what Word shows,
and LibreOffice is not assumed to exist on the target machine. The document is
copied into a work directory first, so Word never touches the student's file
(no lock file next to it, nothing in «recent files»); it is opened read-only
with macros disabled, and a macro-enabled ``.docm`` is refused altogether.

The pages are written as pictures for the one who checks them: a page in full,
in a gutter to its left the numbers of the rows of its passport (``marks``);
and a part of a page at a higher resolution, to make out a glyph (``crop``).
"""
from __future__ import annotations

import csv
import io
import os
import shutil
import subprocess
import sys
from pathlib import Path

SCRIPT = Path(__file__).resolve().with_name("docx_to_pdf.ps1")
WORD_INPUTS = (".docx", ".doc", ".dotx", ".rtf")     # what can be rendered through Word
REFUSED = (".docm", ".dotm")                          # documents with macros are not opened
COPY = "gost-review-copy"                             # + the extension of the source: what Word opens
PDF_NAME = "render.pdf"                                  # kept in the work directory: for zoom
PNG_DPI = 110
ZOOM_DPI = 300                                          # a part of a page, to make out a glyph
GUTTER_CM = 1.1                                         # the strip left of a page, for the numbers of its rows
LABEL_PT = 9.0                                          # the size of these numbers
TICK_PT = 14                                            # how far a number's line reaches into the margin
LABEL_COLOUR = (0.16, 0.22, 0.42)
RULE_COLOUR = (0.62, 0.68, 0.80)


class RenderError(RuntimeError):
    """The pages could not be rendered; the review goes on without them."""


def pymupdf_available() -> bool:
    """Whether the rendered pages can be read at all (PyMuPDF, the one third-party package)."""
    try:
        import pymupdf  # noqa: F401
        return True
    except ImportError:
        try:
            import fitz  # noqa: F401  (the old name of the same package)
            return True
        except ImportError:
            return False


def word_installed() -> bool:
    if not sys.platform.startswith("win"):
        return False
    try:
        import winreg
        with winreg.OpenKey(winreg.HKEY_CLASSES_ROOT, "Word.Application"):
            return True
    except OSError:
        return False


def _powershell() -> str:
    for name in ("powershell.exe", "powershell", "pwsh"):
        found = shutil.which(name)
        if found:
            return found
    guess = Path(os.environ.get("SystemRoot", r"C:\Windows")) / "System32" / "WindowsPowerShell" \
        / "v1.0" / "powershell.exe"
    if guess.is_file():
        return str(guess)
    raise RenderError("не найден PowerShell — страницы документа Word не отрендерить")


def _word_windows() -> dict[int, str]:
    """Running Word instances: PID -> window title (an automation instance started hidden has none)."""
    if not sys.platform.startswith("win"):
        return {}
    try:
        done = subprocess.run(["tasklist", "/NH", "/FI", "IMAGENAME eq WINWORD.EXE", "/FO", "CSV"],
                              capture_output=True, text=True, errors="replace", timeout=20)
    except (OSError, subprocess.SubprocessError):
        return {}
    out: dict[int, str] = {}
    for row in csv.reader(io.StringIO(done.stdout)):
        if len(row) >= 2 and row[0].lower() == "winword.exe" and row[1].isdigit():
            out[int(row[1])] = row[8] if len(row) > 8 else ""
    return out


def _drop_orphans(before: dict[int, str]) -> None:
    """After a timeout: the hidden Word instances this run started are closed, the user's are not."""
    for pid, title in _word_windows().items():
        if pid not in before and title.strip().lower() in ("", "n/a"):
            subprocess.run(["taskkill", "/PID", str(pid), "/F"], capture_output=True)


def to_pdf(src: str | os.PathLike, work_dir: str | os.PathLike, timeout: int = 240,
           copied: bool = False) -> str:
    """Renders a Word document to ``work_dir/render.pdf`` and returns the path. ``copied``: ``src``
    is already the copy standing in ``work_dir`` — it is not copied once more."""
    src, work_dir = Path(src), Path(work_dir)
    ext = src.suffix.lower()
    if ext in REFUSED:
        raise RenderError("документ с макросами не открывается: сохраните копию в формате .docx "
                          "и проверьте её")
    if ext not in WORD_INPUTS:
        raise RenderError(f"«{src.name}» — не документ Word")
    if not word_installed():
        raise RenderError("страницы не отрендерены: нужен установленный Microsoft Word "
                          "(проверка идёт только по содержимому файла)")
    _powershell()
    work_dir.mkdir(parents=True, exist_ok=True)
    copy = work_dir / (COPY + ext)
    if not copied:
        shutil.copyfile(src, copy)
    out = work_dir / PDF_NAME
    before = _word_windows()
    try:
        done = subprocess.run(
            [_powershell(), "-NoProfile", "-NonInteractive", "-ExecutionPolicy", "Bypass",
             "-File", str(SCRIPT), "-In", str(copy), "-Out", str(out)],
            capture_output=True, text=True, errors="replace", timeout=timeout)
    except subprocess.TimeoutExpired:
        _drop_orphans(before)
        raise RenderError(f"Word не обработал документ за {timeout} с — возможно, файл повреждён "
                          f"или защищён паролем") from None
    if done.returncode != 0 or not out.is_file():
        lines = [line.strip() for line in (done.stderr or "").splitlines() if line.strip()]
        raise RenderError("Word не смог открыть документ" + (f": {lines[-1][:160]}" if lines else ""))
    return str(out)


def _pymupdf():
    try:
        import pymupdf
    except ImportError:
        import fitz as pymupdf  # noqa: F401  (the old name of the same package)
    return pymupdf


def to_png(pdf_path: str | os.PathLike, out_dir: str | os.PathLike, dpi: int = PNG_DPI,
           pages=None, marks: dict | None = None) -> list[str]:
    """Writes ``page-NN.png`` for the pages (all by default) and returns their paths.

    ``marks`` — ``{page: [(y, text), …]}``, ``y`` in points from the top of the sheet: short
    labels that stand in a gutter added to the left of the page, level with what they name —
    the numbers of the rows of its passport, so that the picture and the table speak of one
    and the same line. Without ``marks`` the page is written as it is.
    """
    from .pdf_model import open_pdf
    out_dir = Path(out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    document = open_pdf(str(pdf_path))
    frame = _pymupdf().open() if marks else None
    try:
        wanted = set(pages) if pages else None
        made = []
        for number in range(1, document.page_count + 1):
            if wanted is not None and number not in wanted:
                continue
            target = out_dir / f"page-{number:02d}.png"
            if frame is not None:
                page = _framed(frame, document, number, marks.get(number) or ())
                page.get_pixmap(dpi=dpi).save(str(target))
                frame.delete_page(0)
            else:
                document[number - 1].get_pixmap(dpi=dpi).save(str(target))
            made.append(str(target))
        return made
    finally:
        document.close()
        if frame is not None:
            frame.close()


def _framed(frame, document, number: int, marks):
    """One page of ``document`` on a sheet of its own, wider by the gutter with the labels.
    Nothing is done to ``document``: it is shown, as a picture of it."""
    pymupdf = _pymupdf()
    source = document[number - 1]
    rect = source.rect
    gutter = GUTTER_CM * 72 / 2.54
    page = frame.new_page(width=rect.width + gutter, height=rect.height)
    page.show_pdf_page(pymupdf.Rect(gutter, 0, gutter + rect.width, rect.height), document, number - 1)
    for y, text in marks:
        y = min(max(y, LABEL_PT), rect.height - 2)
        width = pymupdf.get_text_length(text, fontname="helv", fontsize=LABEL_PT)
        page.insert_text((gutter - 6 - width, y), text, fontname="helv", fontsize=LABEL_PT, color=LABEL_COLOUR)
        page.draw_line(pymupdf.Point(gutter - 4, y), pymupdf.Point(gutter + TICK_PT, y),
                       color=RULE_COLOUR, width=0.4)
    page.draw_line(pymupdf.Point(gutter, 0), pymupdf.Point(gutter, rect.height),
                   color=RULE_COLOUR, width=0.6)
    return page


def crop(pdf_path: str | os.PathLike, page: int, box_cm, out_path: str | os.PathLike,
         dpi: int = ZOOM_DPI) -> str:
    """A part of one page at ``dpi``: ``box_cm`` = ``[x0, y0, x1, y1]`` in centimetres from the
    top-left corner of the sheet. What is asked beyond the sheet is cut off. Returns the path."""
    from .pdf_model import CM, open_pdf
    pymupdf = _pymupdf()
    document = open_pdf(str(pdf_path))
    try:
        if not 1 <= page <= document.page_count:
            raise RenderError(f"в отрендеренных страницах нет листа {page} (их {document.page_count})")
        source = document[page - 1]
        x0, y0, x1, y1 = box_cm
        clip = pymupdf.Rect(x0 * CM, y0 * CM, x1 * CM, y1 * CM) & source.rect
        if clip.is_empty:
            raise RenderError(f"указанная область не пересекается с листом {page}")
        out_path = Path(out_path)
        out_path.parent.mkdir(parents=True, exist_ok=True)
        source.get_pixmap(dpi=dpi, clip=clip).save(str(out_path))
    finally:
        document.close()
    return str(out_path)
