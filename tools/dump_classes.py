"""Dev helper: run the skill reader + classifier and print how every block was classified.

Usage: python dump_classes.py <skill scripts dir> <file.docx> [--max N] [--kinds a,b] [--body]
"""
import sys
from collections import Counter

sys.stdout.reconfigure(encoding="utf-8", errors="backslashreplace")
sys.path.insert(0, sys.argv[1])
from gostreview.docx_model import DocxReader  # noqa: E402
from gostreview.classify import classify  # noqa: E402

args = sys.argv[2:]


def opt(name, default=None, cast=str):
    if name in args:
        i = args.index(name)
        value = cast(args[i + 1])
        del args[i:i + 2]
        return value
    return default


limit = opt("--max", 500, int)
kinds = opt("--kinds")
only_body = "--body" in args
args.remove("--body") if "--body" in args else None

doc = classify(DocxReader(args[0]).read())
print(f"blocks={len(doc.blocks)} pages~{doc.pages} kind={doc.kind} ({doc.kind_source}) "
      f"detected={doc.kind_detected} label={doc.kind_label!r} titles={doc.title_pages} "
      f"guap={doc.title_guap} assignment={doc.assignment}")
print("kinds:", dict(Counter(b.kind for b in doc.blocks)))
want = set(kinds.split(",")) if kinds else None
for b in doc.blocks[:limit]:
    if only_body and b.kind != "body":
        continue
    if want and b.kind not in want:
        continue
    extra = " ".join(str(x) for x in (
        f"struct={b.struct}" if b.struct else None,
        f"lvl={b.level}" if b.level is not None else None,
        f"how={b.how}" if b.how else None,
        f"num={b.number}" if b.number else None,
        f"cap={b.caption}" if b.caption else None,
        f"sep={b.sep!r}" if b.sep else None,
        f"app={b.app}" if b.app else None,
        f"typed" if b.list_typed else None,
        f"title={b.title[:38]!r}" if b.title and b.kind in ("toc", "heading", "caption", "appendix") else None,
    ) if x)
    flags = "".join(x for x, y in (("T", b.in_toc), ("K", b.in_table), ("S", b.starts_page),
                                   ("B", b.break_after)) if y)
    print(f"{b.idx:4d} p{b.page or 0:<3} {flags:<4} {b.kind:<10} {str(b.style)[:22]:<22} "
          f"{str(b.align or '-')[:6]:<6} {extra} | {b.visible[:60]}")
