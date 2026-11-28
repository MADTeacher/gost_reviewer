"""Dev helper: dump the Document model built from a .docx/.dotx by the skill reader.

Usage: python dump_model.py <skill scripts dir> <file.docx> [--max N]
"""
import sys

sys.stdout.reconfigure(encoding="utf-8", errors="backslashreplace")
sys.path.insert(0, sys.argv[1])
from gostreview.docx_model import DocxReader  # noqa: E402

args = sys.argv[2:]
limit = 400
if "--max" in args:
    i = args.index("--max")
    limit = int(args[i + 1])
    del args[i:i + 2]

doc = DocxReader(args[0]).read()
info = doc.docx
print(f"blocks={len(doc.blocks)} pages~{doc.pages} kind={doc.kind}")
for b in doc.blocks[:limit]:
    d = b.dominant()
    fmt = f"{d.font} {d.size} {'B' if d.bold else ''}{'I' if d.italic else ''}{'U' if d.underline else ''}" if d else "-"
    ind = f"{b.first_cm:+.2f}" if b.first_cm is not None else "  -  "
    flags = "".join(x for x, y in (("T", b.in_toc), ("K", b.in_table), ("P", b.page_break_before),
                                   ("B", b.break_after), ("S", b.starts_page)) if y)
    print(f"{b.idx:4d} p{b.page or 0:<3} {flags:<5} {str(b.align or '-')[:6]:<6} {str(b.line or '-'):<4} {ind} "
          f"{str(b.style)[:26]:<26} {fmt:<34} m={b.marker!r:<6} f={b.fields} img={len(b.images)} eq={b.formulas} "
          f"| {b.visible[:70]}")
print("sections:", [(s.left, s.right, s.top, s.bottom, s.footer_text, s.footer_page_field, s.footer_align,
                      s.title_page_special, s.page_start) for s in info.sections])
print("fields:", sorted(set(k for k, _ in info.fields)), "| toc_field", info.toc_field, "toc_sdt", info.toc_sdt)
print("comments:", len(info.comments), "revisions:", info.revisions, "math:", info.math_objects)
print("template styles:", info.template_styles)
print("tables:", [(t["id"], t["rows"], t["cols"], t["header_repeat"], t["first_row"][:3]) for t in info.tables])
print("empty paras:", info.empty_paragraphs, "manual breaks:", info.manual_breaks,
      "app:", info.application, "hyph:", info.auto_hyphenation)
