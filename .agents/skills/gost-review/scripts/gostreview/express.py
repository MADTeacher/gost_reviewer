"""The eye pass of the express run: the crops, the control audit and the digest of what is left
to the one who looks.

The verdicts have decided everything measurable; the journal of the express run names the pages
and the rules the one who looks still holds. This module gathers what that one needs to see:
the fragments worth a picture — figures with their captions, tables with what stands above them,
formulas, listings — cut out of the rendered pages with a margin around; one or two pages taken
at random for the control audit of the code's own decisions; and one digest, ``express/eye-
digest.md``, that lists every task: what to open, what exactly to decide, what the code doubted.

The audit is seeded: the number is written into the digest and into ``work.json``, so the run can
be named and repeated. The report reads the same ``work.json`` and says the run was express.
"""
from __future__ import annotations

import json
import random
from dataclasses import dataclass, field
from pathlib import Path

from . import render
from .extract import MAX_PX, WORK, Work, read_work
from .rules_meta import RULES
from .verdicts import FINDING, Context, Verdicts, compute, write_journal

EXPRESS = "express"
DIGEST = "eye-digest.md"
CROP_DPI = 200                  # a fragment is small: it can afford more than the whole page
PAD_SIDE = 0.9                  # cm the crop adds around a fragment, to the left and to the right
PAD_ABOVE = 0.7                 # … above it
PAD_BELOW = 1.0                 # … below it (a caption of a figure stands there)
AUDIT_MAX = 2


@dataclass
class Region:
    """One fragment worth a picture: where it lies, how the crop is named, what to decide in it."""
    page: int
    box: list[float]                    # x0, y0, x1, y1 in cm from the top-left corner of the sheet
    name: str
    title: str
    checks: list[str] = field(default_factory=list)   # the rules decided by looking at the crop


# ---- the fragments worth a picture ----------------------------------------------------------------

def _figures(ctx: Context) -> list[Region]:
    """Every picture with its caption below it — the caption is a part of what is checked."""
    out: list[Region] = []
    for p in ctx.index.pictures:
        page = p["page"]
        looked = ctx.looked[page]
        checks = [r for r in ("FIG-13", "FIG-14", "FIG-15", "FIG-16") if r in looked]
        if not checks:
            continue
        left, right = ctx.sheets[page].get("ref") or (2.0, 19.0)
        x0, x1 = left + (p["left"] or 0.0), right + (p["right"] or 0.0)
        bottom = (p["bottom"] or 0.0)
        caption = p.get("caption")
        if caption and caption[0] == page and caption[1] is not None:
            bottom = max(bottom, caption[1] + 1.8)     # the caption below, with air to spare
        what = caption[2][:60] if caption else f"[{p.get('type') or 'рисунок'} " \
            + " × ".join(f"{v:g}" for v in (p.get("cm") or ())) + " см]"
        out.append(Region(page, [x0 - PAD_SIDE, (p["top"] or 0.0) - PAD_ABOVE, x1 + PAD_SIDE,
                                  bottom + PAD_BELOW],
                          f"crop-p{page:02d}-fig{p['n']}.png",
                          f"с. {page}, рисунок (стр. {p['n']} паспорта) — {what}", checks))
    return out


def _tables(ctx: Context) -> list[Region]:
    """Every part of every table, with the name above it — or the line that stands there instead."""
    out: list[Region] = []
    for n, group in enumerate(ctx.index.page_tables, 1):
        last = len(group["parts"]) - 1
        for m, part in enumerate(group["parts"]):
            page = part["page"]
            checks = [r for r in ("TAB-12", "TAB-13") if r in ctx.looked[page]
                      and not (r == "TAB-13" and m == 0 and last == 0)]
            if not checks:
                continue
            x0, y0, x1, y1 = part["box"]
            name = f"Таблица {group['number']}" if group["number"] else "таблица без номера"
            if len(group["parts"]) > 1:
                name += f", часть {m + 1} из {len(group['parts'])}"
            out.append(Region(page, [x0 - PAD_SIDE, y0 - 1.5, x1 + PAD_SIDE, y1 + 0.8],
                              f"crop-p{page:02d}-tab{group['number'] or n}.png", f"с. {page}, {name}",
                              checks))
    return out


def _rows_region(ctx: Context, u, name: str, title: str, checks: list[str]) -> Region | None:
    """A fragment that spans the rows of a paragraph: a formula, a listing."""
    rows = ctx.rows_of(u)
    if not rows or not checks:
        return None
    left, right = ctx.sheets[u.page].get("ref") or (2.0, 19.0)
    top, bottom = min(r["top"] for r in rows), max(r["bottom"] for r in rows)
    return Region(u.page, [left - PAD_SIDE, top - PAD_ABOVE, right + PAD_SIDE, bottom + PAD_BELOW],
                  name, title, checks)


def _formulas(ctx: Context) -> list[Region]:
    out: list[Region] = []
    for u in ctx.index.formulas:
        checks = [r for r in ("EQ-03",) if r in ctx.looked[u.page]]
        out.append(_rows_region(ctx, u, f"crop-p{u.page:02d}-eq{u.rows[0]}.png",
                                f"с. {u.page}, формула (стр. {u.rows[0]} паспорта)", checks))
    return [r for r in out if r]


def _listings(ctx: Context) -> list[Region]:
    out: list[Region] = []
    for u in ctx.index.units:
        if "listing" not in u.marks or u.marks["listing"][0] is not u:
            continue
        checks = [r for r in ("LST-04",) if r in ctx.looked[u.page]]
        if region := _rows_region(ctx, u, f"crop-p{u.page:02d}-lst{u.rows[0]}.png",
                                  f"с. {u.page}, листинг (стр. {u.rows[0]} паспорта)", checks):
            out.append(region)
    return out


def regions(ctx: Context) -> list[Region]:
    """Every fragment of the work the one who looks is asked to open, in the order of the pages."""
    found = _figures(ctx) + _tables(ctx) + _formulas(ctx) + _listings(ctx)
    return sorted(found, key=lambda r: (r.page, r.box[1], r.name))


# ---- the audit and the crops ----------------------------------------------------------------------

def pick_audit(ctx: Context, verdicts: Verdicts, n: int, seed: int | None) -> tuple[list[int], int]:
    """One or two pages for the control audit — of those the one who looks does not see anyway.
    Returns ``(pages, seed)``: the seed is named, so the choice can be repeated."""
    seed = random.randrange(1_000_000) if seed is None else seed
    mine = set(verdicts.agent_pages) | {one.page for one in verdicts.doubts
                                        if one.page is not None}
    candidates = [p for p in ctx.pages if p > 1 and p not in mine
                  and not ctx.profiles[p].get("blank")]
    if not candidates:
        return [], seed
    return sorted(random.Random(seed).sample(candidates, min(n, len(candidates)))), seed


def write_crops(work: Work, found: list[Region], dpi: int = CROP_DPI) -> list[dict]:
    """Cuts every region out of the rendered pages at ``dpi`` into ``express/``. Returns what was
    written: ``{name, page, dpi, checks}`` — the digest is built of it."""
    if work.pdf is None:
        return []
    folder = Path(work.work_dir) / EXPRESS
    folder.mkdir(parents=True, exist_ok=True)
    for stale in folder.glob("crop-*.png"):
        stale.unlink()
    made: list[dict] = []
    for region in found:
        wide, high = ctx_size(work, region.page)
        box = [max(0.0, region.box[0]), max(0.0, region.box[1]),
               min(wide, region.box[2]), min(high, region.box[3])]
        if not box[0] < box[2] or not box[1] < box[3]:
            continue
        # the width of the picture is kept within MAX_PX, whatever the dpi — as a zoom does
        dpi_here = max(150, min(dpi, int(MAX_PX * 2.54 / max(box[2] - box[0], 0.1))))
        try:
            render.crop(work.pdf, region.page, box, folder / region.name, dpi_here)
        except render.RenderError:
            continue                     # one fragment that would not cut does not stop the pass
        made.append({"name": region.name, "page": region.page, "dpi": dpi_here,
                     "checks": region.checks, "title": region.title})
    return made


def ctx_size(work: Work, page: int) -> tuple[float, float]:
    size = work.sheets.get(page, {}).get("size")
    return (size[0], size[1]) if size else (21.0, 29.7)


# ---- the digest -----------------------------------------------------------------------------------

def write_digest(work: Work, ctx: Context, verdicts: Verdicts, made: list[dict],
                 audit: list[int], seed: int) -> Path:
    """The single task list of the one who looks: ``express/eye-digest.md``."""
    lines = [f"# Дайджест зрительного прохода — {work.path.name}", "",
             f"Вид работы: {verdicts.kind or 'не определён'} ({ctx.kind_how}); листов: {len(ctx.pages)}.",
             f"Журнал проверяющего: journal/eye.md; кропы: {EXPRESS}/crop-*.png"
             + ("" if made else " — не построены (страницы не отрендерены)") + ".", ""]
    by_page: dict[int, list[dict]] = {}
    for crop in made:
        by_page.setdefault(crop["page"], []).append(crop)
    for page in sorted(by_page):
        lines.append(f"## Лист {page}")
        for crop in by_page[page]:
            lines += [f"### {crop['title']}", f"Картинка: {EXPRESS}/{crop['name']} ({crop['dpi']} dpi)."]
            lines += [f"- {rule} — {RULES[rule]['req']}" for rule in crop["checks"]]
            lines.append("")
    # the rules of the picture no crop was cut for — the title sheet above all: the whole page
    # picture is their crop
    cropped = {crop["page"]: set(crop["checks"]) for crop in made}
    for page in sorted(verdicts.agent_pages):
        bare = [r for r in verdicts.agent_pages[page]
                if RULES[r]["layers"] == "eye" and r not in cropped.get(page, ())]
        if not bare:
            continue
        lines += [f"## Лист {page} — правила картинки без кропа",
                  f"Картинка: pages/page-{page:02d}.png (весь лист)."]
        lines += [f"- {rule} — {RULES[rule]['req']}" for rule in bare]
        lines.append("")
    schemas = [p for p in ctx.index.pictures if p.get("type") and p["type"] != "image"]
    if len(schemas) > 1 and any("FIG-17" in ctx.looked[p] for p in ctx.pages):
        lines += ["## Схемы одного типа (FIG-17)", "",
                  f"- Схем в работе {len(schemas)}: сверьте по их кропам, что они выдержаны в одном "
                  "стиле — шрифт, толщина линий, цвета; надписи не перекрываются, линии входят в блоки.",
                  ""]
    if verdicts.doubts:
        lines += ["## Сомнительные случаи — замени строку «под вопросом» в eye.md решением", ""]
        for one in verdicts.doubts:
            at = "вся работа" if one.page is None else f"с. {one.page}"
            lines.append(f"- {at}, {one.rule} ({RULES[one.rule]['title']}): {one.words}")
        lines.append("")
    if verdicts.agent_whole or any(
            RULES[r]["express"] == "agent" and RULES[r]["layers"] != "eye"
            for rules in verdicts.agent_pages.values() for r in rules):
        lines += ["## Правила по тексту — реши, читая работу", ""]
        for rule in verdicts.agent_whole:
            lines.append(f"- {rule} (вся работа) — {RULES[rule]['title']}: {RULES[rule]['req']}")
        for page in sorted(verdicts.agent_pages):
            text_rules = [r for r in verdicts.agent_pages[page]
                          if RULES[r]["express"] == "agent" and RULES[r]["layers"] != "eye"]
            for rule in text_rules:
                lines.append(f"- {rule} (с. {page}) — {RULES[rule]['title']}: {RULES[rule]['req']}")
        sources = [u for u in ctx.index.sources]
        wants_src = bool({"SRC-06", "SRC-08"} & set(verdicts.agent_whole)) or any(
            {"SRC-06", "SRC-08"} & set(rules) for rules in verdicts.agent_pages.values())
        if sources and wants_src:
            lines += ["", "Записи источников (с. N, стр. N паспорта — «текст»):"]
            for u in sources:
                lines.append(f"- с. {u.page}, стр. {u.top} — «{u.text[:90]}»")
        lines.append("")
    lines += [f"## Аудит — контрольные листы (зерно {seed})"]
    if audit and work.images:
        for page in audit:
            lines += ["", f"### с. {page}",
                      f"Картинка: pages/page-{page:02d}.png; паспорт: passport/page-{page:02d}.md.",
                      "Проверьте лист целиком: правила картинки и решения кода — журнал "
                      f"journal/pages-auto.md, блок «## с. {page}». Сверьте числа паспорта с тем, "
                      "что видите; несогласие — «заметка» или «замечание» в journal/eye.md, "
                      "не правка pages-auto.md."]
    elif audit:
        for page in audit:
            lines += ["", f"### с. {page}",
                      f"Паспорт: passport/page-{page:02d}.md — картинки листа нет, решения кода "
                      "сверьте с паспортом и текстом работы (document.md)."]
    else:
        lines += ["", "- Листы аудита не выбраны: все листы и так смотрятся проверяющим."]
    lines.append("")
    target = Path(work.work_dir) / EXPRESS / DIGEST
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text("\n".join(lines).rstrip() + "\n", encoding="utf-8")
    return target


# ---- the whole eye pass at once -------------------------------------------------------------------

def prepare(work: Work, audit_n: int = 1, seed: int | None = None,
            dpi: int = CROP_DPI) -> dict:
    """Decides what the code can, writes the journal of the express run and gathers the eye pass:
    crops, audit, digest. Returns the summary the command prints."""
    ctx = Context(work)
    verdicts = compute(work)
    audit_n = max(0, min(AUDIT_MAX, audit_n))
    audit, seed = pick_audit(ctx, verdicts, audit_n, seed)
    files = write_journal(work, verdicts, audit)
    made = write_crops(work, regions(ctx), dpi)
    digest = write_digest(work, ctx, verdicts, made, audit, seed)
    counts = {"в порядке": sum(1 for one in verdicts.lines if one.status == "ok"),
              "неприменимо": sum(1 for one in verdicts.lines if one.status == "na"),
              "не проверено": sum(1 for one in verdicts.lines if one.status == "unverified"),
              "замечание": sum(1 for one in verdicts.lines if one.status == FINDING)}
    summary = {"work_dir": str(work.work_dir), "kind": verdicts.kind, "kind_how": ctx.kind_how,
               "pages": len(ctx.pages), "decided": counts,
               "doubts": len(verdicts.doubts), "agent_pages": sorted(verdicts.agent_pages),
               "agent_whole": list(verdicts.agent_whole), "crops": len(made), "audit": audit,
               "seed": seed, "journal": [str(one) for one in files], "digest": str(digest),
               "warnings": list(verdicts.warnings), "notes": list(work.notes)}
    data = read_work(work.work_dir) or {}
    data["express"] = {"audit": audit, "seed": seed, "crops": len(made),
                       "doubts": len(verdicts.doubts)}
    (Path(work.work_dir) / WORK).write_text(
        json.dumps(data, ensure_ascii=False, indent=1, default=str), encoding="utf-8")
    return summary
