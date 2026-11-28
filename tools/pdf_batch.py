"""Dev helper: run the PDF pipeline over many files and print an aggregate by rule.

Usage: python pdf_batch.py <skill scripts dir> <root dir> [--ext pdf|docx] [--limit N]
                          [--rule ID[,ID...]] [--show] [--kind lab|practice|course|thesis]
Student works are personal data: keep the output to aggregates when reporting it.
"""
import os
import sys
import time
import traceback
from collections import Counter

sys.stdout.reconfigure(encoding="utf-8", errors="backslashreplace")
sys.path.insert(0, sys.argv[1])
from gostreview.pdf_model import PdfReader  # noqa: E402
from gostreview.docx_model import DocxReader  # noqa: E402
from gostreview.classify import classify  # noqa: E402
from gostreview.spec import load  # noqa: E402
from gostreview import checks  # noqa: E402
from gostreview.rules_meta import RULES  # noqa: E402

args = sys.argv[2:]


def opt(name, default=None, cast=str):
    if name in args:
        i = args.index(name)
        value = cast(args[i + 1])
        del args[i:i + 2]
        return value
    return default


def flag(name):
    if name in args:
        args.remove(name)
        return True
    return False


ext = opt("--ext", "pdf")
limit = opt("--limit", 0, int)
rules = opt("--rule")
kind = opt("--kind")
show = flag("--show")
quiet = flag("--quiet")
wanted = set(rules.split(",")) if rules else None
root = args[0]

files = sorted(p for p in (os.path.join(base, name) for base, _dirs, names in os.walk(root) for name in names)
               if p.lower().endswith("." + ext))
if limit:
    files = files[:limit]
spec = load()
total, docs_with, majors, minors = Counter(), Counter(), Counter(), Counter()
errors, kinds = Counter(), Counter()
print(f"files: {len(files)}")
for path in files:
    started = time.time()
    try:
        reader = PdfReader(path) if ext == "pdf" else DocxReader(path)
        doc = classify(reader.read())
        if kind:
            doc.kind, doc.kind_source = kind, "argument"
        ctx = checks.run_all(doc, spec)
    except Exception as exc:  # noqa: BLE001
        errors[type(exc).__name__ + ": " + str(exc)[:60]] += 1
        print(f"ERR {os.path.basename(path)[:30]:30} {type(exc).__name__}: {str(exc)[:80]}")
        if show:
            traceback.print_exc()
        continue
    items = ctx.find.unique()
    by = Counter(i.rule for i in items)
    major = sum(1 for i in items if i.severity == "major")
    minor = len(items) - major
    for rule, n in by.items():
        total[rule] += n
        docs_with[rule] += 1
    kinds[doc.kind or "?"] += 1
    if not quiet and not wanted:
        top = ", ".join(f"{r}x{n}" for r, n in by.most_common(6))
        print(f"{os.path.basename(path)[:28]:28} p{str(doc.pages):>3}{'~' if not doc.pages_exact else ' '} "
              f"{(doc.kind or '-')[:6]:6} blk{len(doc.blocks):>4} M{major:>2} m{minor:>3} "
              f"{time.time() - started:4.1f}s {top}")
    for item in items:
        sev = "M" if item.severity == "major" else "m"
        if item.severity == "major":
            majors[item.rule] += 1
        else:
            minors[item.rule] += 1
        if wanted and (item.rule in wanted or "ALL" in wanted):
            print(f"{sev} {item.rule:<7} p{item.page or 0:<4} [{item.where[:28]:<28}] {item.message[:230]}")
print("kinds", dict(kinds))
print("errors", dict(errors))
print("--- rule: findings / documents  (actual severity: major / minor)")
for rule, n in total.most_common():
    print(f"{rule:<7} {n:>4} / {docs_with[rule]:>3}   {majors[rule]:>3} / {minors[rule]:<3} "
          f"{RULES[rule]['title'][:60]}")
