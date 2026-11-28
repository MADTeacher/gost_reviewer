"""Dev helper: how PyMuPDF describes one table.

Usage: python pdf_cells.py <in.pdf> <page>
"""
import sys

sys.stdout.reconfigure(encoding="utf-8", errors="backslashreplace")
import pymupdf  # noqa: E402

doc = pymupdf.open(sys.argv[1])
page = doc[int(sys.argv[2]) - 1]
for t in page.find_tables().tables:
    print("bbox", [round(v, 1) for v in t.bbox], "rows", t.row_count, "cols", t.col_count, "len(cells)", len(t.cells))
    print("rows bands", [(round(a, 1), round(b, 1)) for a, b in t.rows][:12])
    print("cells", [None if c is None else tuple(round(v, 1) for v in c) for c in t.cells])
    for row in t.extract():
        print("  ", row)
