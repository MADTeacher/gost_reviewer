"""Probe a PDF for layout facts and optionally render pages to PNG.

Usage: pdf_probe.py <file.pdf> [--render DIR] [--dpi 110] [--pages 1,3,5-7]

Per page: size, fonts/sizes actually embedded, ink extents (margins), the
page-number line, images with effective DPI. Aggregated over the body pages:
margins, line pitch per font size, first-line indent, justification ratio.

Word-exported PDFs put every line in its own text block, so paragraphs are
not recovered from blocks: everything works on the page-wide sequence of
baselines. Read-only on the input; needs PyMuPDF.
"""
from __future__ import annotations

import re
import statistics
import sys
from collections import Counter, defaultdict
from pathlib import Path

import pymupdf

PT_PER_MM = 72 / 25.4
PAGE_NUMBER = re.compile(r"^\s*(\d{1,4})\s*$")


def mm(pt: float) -> float:
    return round(pt / PT_PER_MM, 1)


def parse_pages(spec: str | None, count: int) -> list[int]:
    if not spec:
        return list(range(1, count + 1))
    out: list[int] = []
    for part in spec.split(","):
        if "-" in part:
            a, b = part.split("-", 1)
            out.extend(range(int(a), int(b) + 1))
        else:
            out.append(int(part))
    return [n for n in out if 1 <= n <= count]


def page_facts(page: pymupdf.Page) -> dict:
    width, height = page.rect.width, page.rect.height
    all_lines = []
    for block in page.get_text("dict")["blocks"]:
        if block.get("type") != 0:
            continue
        for line in block["lines"]:
            spans = [s for s in line["spans"] if s["text"].strip()]
            if not spans:
                continue
            lead = max(spans, key=lambda s: len(s["text"]))
            all_lines.append({
                "text": "".join(s["text"] for s in line["spans"]).strip(),
                "x0": line["bbox"][0], "x1": line["bbox"][2],
                "y0": line["bbox"][1], "y1": line["bbox"][3],
                "baseline": lead["origin"][1],
                "font": lead["font"], "size": lead["size"], "flags": lead["flags"],
            })

    fonts: Counter = Counter()
    for ln in all_lines:
        fonts[(ln["font"], round(ln["size"], 1))] += len(ln["text"])

    images = []
    for info in page.get_image_info():
        box = info["bbox"]
        w_pt, h_pt = box[2] - box[0], box[3] - box[1]
        images.append({
            "bbox": box, "w_mm": mm(w_pt), "h_mm": mm(h_pt),
            "dpi_x": round(info["width"] / (w_pt / 72)) if w_pt else None,
            "dpi_y": round(info["height"] / (h_pt / 72)) if h_pt else None,
        })

    # Page number: a bare number near the bottom (or top) centre of the page.
    number, body = None, []
    for ln in all_lines:
        m = PAGE_NUMBER.match(ln["text"])
        centre = (ln["x0"] + ln["x1"]) / 2
        near_edge = ln["y0"] > height * 0.86 or ln["y1"] < height * 0.12
        if m and near_edge and abs(centre - width / 2) < 25:
            number = {"value": int(m.group(1)), "top": ln["y1"] < height * 0.12}
        else:
            body.append(ln)

    extents = None
    boxes = [(l["x0"], l["y0"], l["x1"], l["y1"]) for l in body] + \
            [tuple(i["bbox"]) for i in images]
    if boxes:
        extents = {
            "left": mm(min(b[0] for b in boxes)),
            "right": mm(width - max(b[2] for b in boxes)),
            "top": mm(min(b[1] for b in boxes)),
            "bottom": mm(height - max(b[3] for b in boxes)),
        }

    return {"width_mm": mm(width), "height_mm": mm(height), "number": number,
            "extents": extents, "fonts": fonts, "images": images, "lines": body}


def baseline_sequence(lines: list[dict]) -> list[dict]:
    """Reading order with same-baseline fragments (table cells) collapsed."""
    seq: list[dict] = []
    for ln in sorted(lines, key=lambda l: l["baseline"]):
        if not seq or abs(ln["baseline"] - seq[-1]["baseline"]) > 1:
            seq.append(ln)
    return seq


def main() -> int:
    sys.stdout.reconfigure(encoding="utf-8", errors="backslashreplace")
    opts = {"--render": None, "--dpi": "110", "--pages": None}
    paths = []
    it = iter(sys.argv[1:])
    for a in it:
        if a in opts:
            opts[a] = next(it)
        else:
            paths.append(Path(a))
    if not paths:
        print(__doc__, file=sys.stderr)
        return 2
    src = paths[0]
    doc = pymupdf.open(src)

    wanted = parse_pages(opts["--pages"], len(doc))
    facts = {n: page_facts(doc[n - 1]) for n in wanted}
    print(f"##### {src.name}: {len(doc)} pages")

    for n in wanted:
        f = facts[n]
        fonts = ", ".join(f"{name} {size}pt x{cnt}" for (name, size), cnt in
                          f["fonts"].most_common(4))
        num = f["number"]["value"] if f["number"] else "-"
        print(f"  p{n:>3} {f['width_mm']}x{f['height_mm']}mm  no={num:<4} ink={f['extents']}"
              f"  images={len(f['images'])}  fonts: {fonts}")

    body_pages = wanted[1:] or wanted          # the first page is the title sheet
    with_ink = [n for n in body_pages if facts[n]["extents"]]
    for side in ("left", "right", "top", "bottom"):
        vals = [facts[n]["extents"][side] for n in with_ink]
        if vals:
            print(f"  margin {side:<6}: min {min(vals)} mm, median {statistics.median(vals)}"
                  f"  (n={len(vals)})")

    pitch: dict[float, Counter] = defaultdict(Counter)
    indents: Counter = Counter()
    reach = Counter()
    for n in with_ink:
        seq = baseline_sequence(facts[n]["lines"])
        for a, b in zip(seq, seq[1:]):
            delta = b["baseline"] - a["baseline"]
            if 0.8 * a["size"] < delta < 3 * a["size"]:
                pitch[round(a["size"], 1)][round(delta * 2) / 2] += 1
        lines = facts[n]["lines"]
        if not lines:
            continue
        left = Counter(round(l["x0"]) for l in lines).most_common(1)[0][0]
        for a, b in zip(seq, seq[1:]):
            # An indented line followed by a flush-left one starts a paragraph.
            if 8 < a["x0"] - left < 80 and abs(b["x0"] - left) < 3:
                indents[round(a["x0"] - left)] += 1
        wide = [l for l in lines if l["x1"] - l["x0"] > 60]
        if wide:
            edge = max(l["x1"] for l in wide)
            reach["reaches"] += sum(1 for l in wide if l["x1"] > edge - 3)
            reach["total"] += len(wide)

    for size, buckets in sorted(pitch.items()):
        (mode, n), *_ = buckets.most_common(1)
        print(f"  line pitch @ {size}pt: mode {mode}pt = {mode / size:.2f} x size  (n={n})")
    if indents:
        (mode, n), *_ = indents.most_common(1)
        print(f"  first-line indent: mode {mode}pt = {mode / PT_PER_MM / 10:.2f} cm  (n={n})")
    if reach["total"]:
        print(f"  justification: {reach['reaches']}/{reach['total']} wide lines reach the right edge")

    if opts["--render"]:
        out_dir = Path(opts["--render"])
        out_dir.mkdir(parents=True, exist_ok=True)
        dpi = int(opts["--dpi"])
        for n in wanted:
            doc[n - 1].get_pixmap(dpi=dpi).save(out_dir / f"{src.stem}_p{n:03d}.png")
        print(f"  rendered {len(wanted)} pages at {dpi} dpi -> {out_dir}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
