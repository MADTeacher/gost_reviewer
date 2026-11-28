"""Dev helper: print segments, marker and numbering of chosen blocks.

Usage: python peek_blocks.py <skill scripts dir> <file.docx> <idx,idx,...> 
"""
import sys

sys.stdout.reconfigure(encoding="utf-8", errors="backslashreplace")
sys.path.insert(0, sys.argv[1])
from gostreview.docx_model import DocxReader  # noqa: E402

reader = DocxReader(sys.argv[2])
doc = reader.read()
for n in (int(x) for x in sys.argv[3].split(",")):
    b = doc.blocks[n]
    print(f"#{n} p{b.page} style={b.style!r} outline={b.outline} marker={b.marker!r}/{b.marker_kind} "
          f"in_table={b.in_table} fields={b.fields}")
    for s in b.segs:
        print(f"     seg font={s.font!r} size={s.size} b={s.bold} i={s.italic} u={s.underline} "
              f"caps={s.caps} color={s.color} field={s.field} text={s.text[:60]!r}")
