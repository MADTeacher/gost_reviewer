"""Dev helper: the PDF model of a file — page facts, blocks, tables.

Usage: python pdf_blocks.py <skill scripts dir> <in.pdf> [--page N] [--raw] [--kinds] [--rows]
"""
import sys

sys.stdout.reconfigure(encoding="utf-8", errors="backslashreplace")
sys.path.insert(0, sys.argv[1])
from gostreview.pdf_model import PdfReader  # noqa: E402
from gostreview.classify import classify  # noqa: E402

args = sys.argv[2:]
only_page = None
if "--page" in args:
    i = args.index("--page")
    only_page = int(args[i + 1])
    del args[i:i + 2]
raw = "--raw" in args
args.remove("--raw") if raw else None
rows = "--rows" in args
args.remove("--rows") if rows else None
kinds_only = "--kinds" in args
args.remove("--kinds") if kinds_only else None


def rtext(block):
    out = []
    for seg in block.segs:
        out.append(seg.text.upper() if seg.caps else seg.text)
    text = "".join(out)
    return (block.marker + " " + text) if block.marker else text


reader = PdfReader(args[0])
doc = reader.read()
if rows:
    for row in reader.rows:
        if only_page and row.page != only_page:
            continue
        flag = "U" if row.used else " "
        print(f"{flag} p{row.page} x{row.x0:6.1f}-{row.x1:6.1f} b{row.base:6.1f} s{row.size:4.1f} "
              f"w{row.bold:.1f} {'C' if row.center else ' '} f{len(row.pieces)} | {row.text[:90]!r}")
    sys.exit(0)
info = doc.pdf
print("pages", info.pages, "margins", info.margins, "scanned", info.scanned)
print("fonts", list(info.fonts.items())[:8])
print("sizes", info.sizes)
print("pitch", info.pitch, "indent", info.indent, "justified", info.justified_share)
print("numbers", info.page_numbers, "at", info.number_at)
print("page_sizes", info.page_sizes)
print("left/right edge", round(reader.left, 1), round(reader.right, 1), "pitch", reader.pitch,
      "short_gap", round(reader.short_gap / 2.54 * 72, 1))
print("pictures", [(p, im.kind, im.width_cm, im.height_cm) for p, _t, im in reader.pictures][:12])
print("tables", [(t["page"], t["rows"], t["cols"], t["borders"], t["record"]) for t in reader.tables])
print("parts", reader.parts, "running", reader.running)
print("facts", {k: (v if not isinstance(v, list) or len(v) < 12 else v[:12]) for k, v in doc.facts.items()})
if raw:
    classify(doc)
counts = {}
for block in doc.blocks:
    counts[block.kind] = counts.get(block.kind, 0) + 1
print("kinds", counts)
print("title", doc.title_blocks[:5], doc.title_pages, doc.title_guap, "assignment", doc.assignment,
      "kind", doc.kind, doc.kind_label)
for block in doc.blocks:
    if only_page and block.page != only_page:
        continue
    text = block.visible if not raw else " ".join(rtext(block).replace("\ufffc", "[IMG]").split())
    extra = ""
    if block.images:
        extra += " [img " + ",".join(f"{im.kind}{im.width_cm}x{im.height_cm}" for im in block.images) + "]"
    if raw:
        d = block.dominant()
        extra += (f" {d.font},{d.size},{'B' if d.bold else ''}" if d else "") + \
            f" L{block.line_exact_pt} F{block.first_cm} R{block.level}"
    print(f"{block.idx:4} p{block.page}{'*' if block.starts_page else ' '} "
          f"{(block.kind if raw else 'body')[:8]:8} {str(block.align or '')[:6]:6} n{block.lines} "
          f"x{block.x0!s:>5} y{block.y0!s:>5} | {text[:int(sys.argv[0] and 100)]!r}{extra}")
