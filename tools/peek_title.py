"""Dev helper: print page groups of the leading blocks as the title detector sees them."""
import sys

sys.stdout.reconfigure(encoding="utf-8", errors="backslashreplace")
sys.path.insert(0, sys.argv[1])
from gostreview.docx_model import DocxReader  # noqa: E402
from gostreview.classify import shown, struct_name, _is_title_sheet  # noqa: E402
from gostreview.textutil import flat  # noqa: E402

doc = DocxReader(sys.argv[2]).read()
groups, current = [], []
for b in doc.blocks:
    if current and (b.starts_page or current[-1].break_after):
        groups.append(current)
        current = []
    if struct_name(b):
        break
    current.append(b)
if current:
    groups.append(current)
for n, g in enumerate(groups):
    text = flat(" ".join(shown(b) for b in g))
    print(f"group {n}: blocks {g[0].idx}..{g[-1].idx} len={len(text)} guap={_is_title_sheet(g)}")
    print("   ", text[:900])
