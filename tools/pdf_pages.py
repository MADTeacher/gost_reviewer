"""Dev helper: print text of chosen PDF pages with PyMuPDF.

Usage: python pdf_pages.py <in.pdf> <from> <to>
"""
import sys

sys.stdout.reconfigure(encoding="utf-8", errors="backslashreplace")
import fitz  # noqa: E402

doc = fitz.open(sys.argv[1])
for n in range(int(sys.argv[2]), int(sys.argv[3]) + 1):
    page = doc[n - 1]
    print(f"=== page {n} {page.rect.width / 72 * 2.54:.1f}x{page.rect.height / 72 * 2.54:.1f} cm")
    print(page.get_text("text")[:1500])
