"""Dev helper: print the sample texts of the official templates (for CLN-04 leftovers)."""
import sys

sys.stdout.reconfigure(encoding="utf-8", errors="backslashreplace")
sys.path.insert(0, sys.argv[1])
from gostreview.docx_model import DocxReader  # noqa: E402
from gostreview.classify import classify, shown  # noqa: E402
from gostreview.textutil import squash  # noqa: E402

for path in sys.argv[2:]:
    doc = classify(DocxReader(path).read())
    print("#####", path)
    for b in doc.blocks:
        if b.kind in ("title", "toc", "cell", "empty", "struct", "appendix", "app_title"):
            continue
        text = squash(shown(b))[:110]
        if b.kind == "source":
            text = text[:45]
        print(f"{b.kind:<8} {text}")
