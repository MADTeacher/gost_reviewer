"""Dev helper: run the skill checks on a document (DOCX or PDF) and print findings per rule.

Usage: python dump_findings.py <skill scripts dir> <file.docx|file.pdf> [--kind X] [--strict]
       [--no-typography] [--text] [--word] [--pdf <rendered.pdf>] [--brief]
"""
import sys

sys.stdout.reconfigure(encoding="utf-8", errors="backslashreplace")
sys.path.insert(0, sys.argv[1])
from gostreview.docx_model import DocxReader  # noqa: E402
from gostreview.pdf_model import PdfReader  # noqa: E402
from gostreview.classify import classify  # noqa: E402
from gostreview.spec import load  # noqa: E402
from gostreview import checks, checks_docx, checks_pdf  # noqa: E402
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


kind = opt("--kind")
rendered = opt("--pdf")
only_text = flag("--text")
show_word = flag("--word")
brief = flag("--brief")

if args[0].lower().endswith(".pdf"):
    doc = classify(PdfReader(args[0]).read())
else:
    doc = classify(DocxReader(args[0]).read())
    if rendered:
        doc.pdf = None
if kind:
    doc.kind = kind
    doc.kind_source = "argument"
ctx = checks.new_ctx(doc, load(), "--strict" in args, "--no-typography" not in args)
checks.run_text(ctx)
if not only_text:
    if doc.has_docx:
        checks_docx.run(ctx)
        if rendered:
            from gostreview import stitch
            stitch.attach(doc, rendered)
            checks_pdf.run(ctx, checks.new_ctx(doc.facts["layout"], ctx.spec, ctx.strict, ctx.typography))
    else:
        checks_docx.mark_unchecked(ctx)
        checks_pdf.run(ctx)
if show_word and doc.has_docx:
    from gostreview.word_usage import word_usage
    for row in word_usage(ctx):
        print(f"  {row['id']} {row['verdict']:<8} {row['title']}: {row['comment']}")
items = ctx.find.unique()
print(f"blocks={len(doc.blocks)} pages={doc.pages}{'~' if not doc.pages_exact else ''} kind={doc.kind} "
      f"({doc.kind_source}) titles={doc.title_pages} guap={doc.title_guap} assignment={doc.assignment} "
      f"findings={len(items)}")
for sev in ("major", "minor"):
    print(f"=== {sev}")
    for item in items:
        if item.severity != sev:
            continue
        meta = RULES[item.rule]
        print(f"{item.rule:<7} p{item.page or 0:<4} [{item.where[:40]:<40}] {meta['title']}: {item.message}")
        if item.quote and not brief:
            print(f"          > {item.quote[:100]}")
if not brief:
    for rule, why in ctx.find.unchecked.items():
        print(f"?? {rule}: {why}")
    for note in ctx.find.notes:
        print("note:", note)
    for note in doc.notes:
        print("doc note:", note)
