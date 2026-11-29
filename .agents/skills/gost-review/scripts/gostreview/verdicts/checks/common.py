"""Predicates the checks share: whether a line is centred, whether an object stands in an
appendix.
"""
from __future__ import annotations

from ..context import Context


def _centred(u) -> bool:
    return u.sheet.get("kind") == "по центру" or "по центру" in (u.sheet.get("laid") or "")


def _in_appendix(ctx: Context, u) -> bool:
    """Whether a paragraph — or a page number, for a table — stands in an appendix."""
    page = u if isinstance(u, int) else u.page
    return (ctx.index.where.get(page) or "").startswith("приложение")
