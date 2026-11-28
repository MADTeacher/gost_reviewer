"""Dev helper: print declared paragraph formatting of chosen blocks.

Usage: python peek_fmt.py <skill scripts dir> <file.docx> <idx,idx,...> | --kinds a,b
"""
import sys

sys.stdout.reconfigure(encoding="utf-8", errors="backslashreplace")
sys.path.insert(0, sys.argv[1])
from gostreview.docx_model import DocxReader  # noqa: E402
from gostreview.classify import classify  # noqa: E402
from gostreview.findings import effective_indent, line_multiple  # noqa: E402

args = sys.argv[2:]
if args[1] == "--kinds":
    kinds = set(args[2].split(","))
    chosen = None
else:
    kinds, chosen = None, {int(x) for x in args[1].split(",")}
doc = classify(DocxReader(args[0]).read())
for b in doc.blocks:
    if (chosen is not None and b.idx not in chosen) or (kinds is not None and b.kind not in kinds):
        continue
    print(f"#{b.idx} {b.kind:<9} {str(b.style)[:26]:<26} align={str(b.align):<6} line={b.line} "
          f"exact={b.line_exact_pt} first={b.first_cm} left={b.left_cm} eff={effective_indent(b)} "
          f"mult={line_multiple(b)} before/after={getattr(b, 'before_pt', None)} direct={b.direct} "
          f"marker={b.marker!r} | {b.visible[:40]}")
