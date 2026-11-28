"""Dev helper: print the shapes of PyMuPDF objects for chosen pages.

Usage: python pdf_api.py <in.pdf> <page> [<page> ...]
"""
import sys

sys.stdout.reconfigure(encoding="utf-8", errors="backslashreplace")
import pymupdf  # noqa: E402

print("pymupdf", pymupdf.__version__)
doc = pymupdf.open(sys.argv[1])
for n in (int(x) for x in sys.argv[2:]):
    page = doc[n - 1]
    print(f"=== page {n} rect={page.rect} rotation={page.rotation}")
    d = page.get_text("dict")
    print("keys", sorted(d.keys()), "blocks", len(d["blocks"]))
    shown = 0
    for b in d["blocks"]:
        if b["type"] != 0:
            print("  image block", {k: v for k, v in b.items() if k not in ("image", "ext")})
            continue
        for line in b["lines"][:2]:
            if shown >= 4:
                break
            print("  line keys", sorted(line.keys()), "bbox", [round(v, 1) for v in line["bbox"]], "dir", line.get("dir"), "wmode", line.get("wmode"))
            for s in line["spans"][:2]:
                print("     span", {k: (round(v, 2) if isinstance(v, float) else v) for k, v in s.items()})
            shown += 1
    infos = page.get_image_info()
    for i in infos[:3]:
        print("  image_info", {k: v for k, v in i.items()})
    try:
        tf = page.find_tables()
        print("  tables", len(tf.tables))
        for t in tf.tables[:2]:
            print("   table bbox", [round(v, 1) for v in t.bbox], "rows", t.row_count, "cols", t.col_count,
                  "header", getattr(t.header, "names", None), "cells", [[round(v, 1) for v in c] if c else None for c in t.cells[:4]])
            print("   extract first", t.extract()[:2])
    except Exception as exc:  # noqa: BLE001
        print("  find_tables failed", exc)
    dr = page.get_drawings()
    print("  drawings", len(dr))
    for x in dr[:3]:
        print("   ", {k: v for k, v in x.items() if k != "items"}, "items", len(x["items"]))
