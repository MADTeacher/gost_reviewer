"""All checks over one document model.

Text-level checks are written once and run on any model (DOCX or PDF). The
layer-specific modules run only when that layer exists; otherwise they report
their rules as not checked.
"""
from __future__ import annotations

from . import checks_format, checks_objects, checks_text
from .findings import Ctx
from .model import Document

TEXT_CHECKS = (
    checks_text.check_title,
    checks_text.check_structure,
    checks_text.check_headings,
    checks_text.check_toc,
    checks_objects.check_figures,
    checks_objects.check_tables,
    checks_objects.check_formulas,
    checks_objects.check_appendices,
    checks_objects.check_sources,
    checks_objects.check_lists,
    checks_format.check_formatting,
)


def new_ctx(doc: Document, spec: dict, strict: bool = False, typography: bool = True) -> Ctx:
    return Ctx(doc, spec, strict, typography)


def run_text(ctx: Ctx) -> None:
    for check in TEXT_CHECKS:
        check(ctx)
    if ctx.typography:
        checks_format.check_typography(ctx)
    if not ctx.strict and ctx.doc.has_docx:
        ctx.find.skip("HD-16", "официальный шаблон ГУАП отделяет номер заголовка обычным пробелом — "
                               "проверяется только с --strict")
    if ctx.uncertain_pages:
        ctx.find.notes.append(
            "Начало частей работы с новой страницы проверено только там, где разрыв виден в DOCX; "
            "перед пустым абзацем разрыв страницы в DOCX не отражается. Точная проверка — по PDF.")


def run_all(doc: Document, spec: dict, strict: bool = False, typography: bool = True) -> Ctx:
    """Run every check the document model allows and return the context with the findings."""
    ctx = new_ctx(doc, spec, strict, typography)
    run_text(ctx)
    from . import checks_docx, checks_pdf
    if doc.has_docx:
        checks_docx.run(ctx)
    else:
        checks_docx.mark_unchecked(ctx)
    if doc.has_layout:
        # a DOCX rendered to PDF carries the model of its pages in facts["layout"]
        layout = doc.facts.get("layout")
        checks_pdf.run(ctx, new_ctx(layout, spec, strict, typography) if layout is not None else None)
    else:
        checks_pdf.mark_unchecked(ctx)
    return ctx
