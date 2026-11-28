"""Extract text from a PDF page by page, with explicit page markers.

Usage: pdf_to_text.py <in.pdf> <out.txt>

Prefers PyMuPDF (better column/order handling), falls back to pypdf.
Read-only on the input; meant for untrusted PDFs, so run it with `python -I`.
"""
import sys
from pathlib import Path


def extract_pymupdf(src: Path) -> list[str]:
    import fitz  # PyMuPDF

    doc = fitz.open(src)
    return [page.get_text("text") for page in doc]


def extract_pypdf(src: Path) -> list[str]:
    from pypdf import PdfReader

    reader = PdfReader(src)
    return [page.extract_text() or "" for page in reader.pages]


def main() -> int:
    if len(sys.argv) != 3:
        print("usage: pdf_to_text.py <in.pdf> <out.txt>", file=sys.stderr)
        return 2
    src, dst = Path(sys.argv[1]), Path(sys.argv[2])

    engine = "pymupdf"
    try:
        pages = extract_pymupdf(src)
    except ImportError:
        engine = "pypdf"
        pages = extract_pypdf(src)

    parts = []
    for number, text in enumerate(pages, 1):
        parts.append(f"\n\n===== PAGE {number} =====\n{text}")
    dst.parent.mkdir(parents=True, exist_ok=True)
    dst.write_text("".join(parts), encoding="utf-8")

    empty = [i for i, t in enumerate(pages, 1) if len(t.strip()) < 20]
    total = sum(len(t) for t in pages)
    print(f"{src.name}: engine={engine} pages={len(pages)} chars={total} "
          f"near_empty_pages={empty}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
