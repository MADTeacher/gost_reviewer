"""Dev helper: print the full visible text of chosen blocks.

Usage: python peek_text.py <skill scripts dir> <file.docx> <idx,idx,...> [--raw]
"""
import sys

sys.stdout.reconfigure(encoding="utf-8", errors="backslashreplace")
sys.path.insert(0, sys.argv[1])
from gostreview.docx_model import DocxReader  # noqa: E402
from gostreview.classify import classify  # noqa: E402

raw = "--raw" in sys.argv
args = [a for a in sys.argv[2:] if a != "--raw"]
doc = classify(DocxReader(args[0]).read())
for n in (int(x) for x in args[1].split(",")):
    b = doc.blocks[n]
    text = repr(b.text) if raw else b.visible
    print(f"#{n} p{b.page} {b.kind} style={b.style!r} marker={b.marker!r} images={len(b.images)}\n    {text}")
