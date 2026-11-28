"""Dev helper: raw spans of the text lines of one page inside a vertical band.

Usage: python pdf_spans.py <in.pdf> <page> [<y_from> <y_to>]
"""
import sys

sys.stdout.reconfigure(encoding="utf-8", errors="backslashreplace")
import pymupdf  # noqa: E402

doc = pymupdf.open(sys.argv[1])
page = doc[int(sys.argv[2]) - 1]
lo = float(sys.argv[3]) if len(sys.argv) > 3 else 0
hi = float(sys.argv[4]) if len(sys.argv) > 4 else 10 ** 6
for block in page.get_text("dict")["blocks"]:
    if block["type"] != 0:
        continue
    for line in block["lines"]:
        y = line["bbox"][1]
        if not lo <= y <= hi:
            continue
        print("line", [round(v, 1) for v in line["bbox"]], "dir", line.get("dir"))
        for s in line["spans"]:
            print("   ", round(s["bbox"][0], 1), round(s["origin"][1], 1), round(s["size"], 1), s["flags"],
                  s["font"], repr(s["text"][:70]))
