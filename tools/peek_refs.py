"""Dev helper: print reference matches of a given kind in the prose.

Usage: python peek_refs.py <skill scripts dir> <file.docx> <fig|tab|cite|app>
"""
import re
import sys

sys.stdout.reconfigure(encoding="utf-8", errors="backslashreplace")
sys.path.insert(0, sys.argv[1])
from gostreview.docx_model import DocxReader  # noqa: E402
from gostreview.classify import classify, shown  # noqa: E402
from gostreview.textutil import APP_REF, CITE, FIG_REF, TAB_REF, squash  # noqa: E402
from gostreview import checks_text  # noqa: E402

doc = classify(DocxReader(sys.argv[2]).read())
kind = sys.argv[3]
pattern = {"fig": FIG_REF, "tab": TAB_REF, "cite": CITE, "app": APP_REF}[kind]
for b in doc.blocks:
    if b.kind not in ("body", "list", "note") or b.in_table:
        continue
    text = squash(shown(b))
    for m in pattern.finditer(text):
        a = max(0, m.start() - 30)
        print(f"#{b.idx} p{b.page} {m.group(0)!r:24} …{text[a:m.end() + 12]}…")
