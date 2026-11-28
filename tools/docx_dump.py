"""Dump the formatting structure of a .docx / .dotx (standard library only).

Usage: docx_dump.py <file.docx|file.dotx> [--max-paras N] [--skip-styles]

Prints: page setup of every section, style definitions (with effective
formatting), then the document body in order (paragraph style, text, direct
formatting that differs from the style, images, tables, page breaks), plus
headers/footers, numbering, fields, comments and revision marks.

Read-only. Built for untrusted documents: run it as `python -I docx_dump.py`.
"""
from __future__ import annotations

import sys
import zipfile
import xml.etree.ElementTree as ET
from collections import Counter
from pathlib import Path

W = "http://schemas.openxmlformats.org/wordprocessingml/2006/main"
NS = {"w": W}
TWIPS_PER_CM = 566.929
TOGGLES = ("b", "i", "caps", "smallCaps", "strike", "vanish", "u")


def w(tag: str) -> str:
    return f"{{{W}}}{tag}"


def local(el) -> str:
    return el.tag.rsplit("}", 1)[-1]


def val_of(el, tag: str):
    """`w:val` of the child <w:tag>, or None when the child is absent."""
    child = el.find(f"w:{tag}", NS) if el is not None else None
    return child.get(w("val")) if child is not None else None


def on(el) -> bool:
    """OOXML toggle element: present without val, or val not in (0, false, off)."""
    return el is not None and el.get(w("val")) not in ("0", "false", "off")


def cm(twips: str) -> float:
    return round(int(twips) / TWIPS_PER_CM, 2)


def pt(halfpoints: str) -> float:
    return int(halfpoints) / 2


def line_rule(spacing) -> str:
    """Human-readable `w:spacing/@w:line`: multiple, exact or at-least."""
    line = spacing.get(w("line"))
    if line is None:
        return None
    rule = spacing.get(w("lineRule"), "auto")
    return f"{int(line) / 240:.3g}" if rule == "auto" else f"{pt(line)}pt {rule}"


class Docx:
    def __init__(self, path: Path):
        self.path = path
        self.zip = zipfile.ZipFile(path)
        self.names = set(self.zip.namelist())
        self.rels = self._rels("word/_rels/document.xml.rels")

    def has(self, part: str) -> bool:
        return part in self.names

    def raw(self, part: str) -> bytes | None:
        return self.zip.read(part) if part in self.names else None

    def xml(self, part: str):
        data = self.raw(part)
        if data is None:
            return None
        # Entity declarations have no place in OOXML; refuse to expand them.
        if b"<!ENTITY" in data:
            raise ValueError(f"{part}: XML entity declarations are not allowed")
        return ET.fromstring(data)

    def _rels(self, part: str) -> dict[str, str]:
        root = self.xml(part)
        if root is None:
            return {}
        return {r.get("Id"): r.get("Target") for r in root
                if r.get("TargetMode") != "External"}


def rpr_dict(rPr) -> dict:
    d = {}
    if rPr is None:
        return d
    for el in rPr:
        t = local(el)
        if t == "rFonts":
            d["font"] = (el.get(w("ascii")), el.get(w("hAnsi")), el.get(w("cs")),
                         el.get(w("eastAsia")), el.get(w("asciiTheme")))
        elif t in ("sz",):
            d["size"] = pt(el.get(w("val")))
        elif t in TOGGLES:
            d[t] = on(el)
            if t == "u" and on(el) and el.get(w("val")) not in (None, "single"):
                d["u"] = el.get(w("val"))
        elif t == "color":
            d["color"] = el.get(w("val"))
        elif t == "spacing":
            d["char_spacing"] = el.get(w("val"))
        elif t == "highlight":
            d["highlight"] = el.get(w("val"))
        elif t == "shd":
            d["shd_fill"] = el.get(w("fill"))
    return d


def merge_style_rpr(base: dict, rPr) -> dict:
    """Merge a style level on top of its base (toggle properties XOR)."""
    d = dict(base)
    for k, v in rpr_dict(rPr).items():
        d[k] = (not base.get(k, False)) if k in TOGGLES and k in base else v
    return d


def ppr_dict(pPr) -> dict:
    d = {}
    if pPr is None:
        return d
    jc = pPr.find("w:jc", NS)
    if jc is not None:
        d["align"] = jc.get(w("val"))
    sp = pPr.find("w:spacing", NS)
    if sp is not None:
        for k in ("before", "after"):
            if sp.get(w(k)) is not None:
                d[k + "_pt"] = pt(sp.get(w(k)))
        if line_rule(sp):
            d["line"] = line_rule(sp)
    ind = pPr.find("w:ind", NS)
    if ind is not None:
        for k in ("left", "right", "firstLine", "hanging", "start", "end"):
            if ind.get(w(k)) is not None:
                d[f"{k}_cm"] = cm(ind.get(w(k)))
    ol = pPr.find("w:outlineLvl", NS)
    if ol is not None:
        d["outline"] = int(ol.get(w("val")))
    num = pPr.find("w:numPr", NS)
    if num is not None:
        d["numId"] = num.findtext("w:numId", None, NS)
        d["ilvl"] = num.findtext("w:ilvl", "0", NS)
    for k in ("pageBreakBefore", "keepNext", "keepLines", "widowControl"):
        el = pPr.find(f"w:{k}", NS)
        if el is not None:
            d[k] = on(el)
    tabs = pPr.find("w:tabs", NS)
    if tabs is not None:
        d["tabs"] = [(t.get(w("val")) or "left", t.get(w("pos"))) for t in tabs]
    return d


def merge(base: dict, extra: dict) -> dict:
    return {**base, **extra} if extra else base


def load_styles(doc: Docx) -> tuple[dict, dict, dict]:
    root = doc.xml("word/styles.xml")
    defaults_r, defaults_p, styles = {}, {}, {}
    if root is None:
        return defaults_r, defaults_p, styles
    dd = root.find("w:docDefaults", NS)
    if dd is not None:
        defaults_r = rpr_dict(dd.find("w:rPrDefault/w:rPr", NS))
        defaults_p = ppr_dict(dd.find("w:pPrDefault/w:pPr", NS))
    for st in root.findall("w:style", NS):
        name_el = st.find("w:name", NS)
        sid = st.get(w("styleId"))
        styles[sid] = {
            "id": sid,
            "type": st.get(w("type")),
            "default": st.get(w("default")) in ("1", "true"),
            "name": name_el.get(w("val")) if name_el is not None else sid,
            "basedOn": val_of(st, "basedOn"),
            "next": val_of(st, "next"),
            "qformat": st.find("w:qFormat", NS) is not None,
            "rPr": st.find("w:rPr", NS),
            "pPr": st.find("w:pPr", NS),
        }
    # Effective formatting: docDefaults -> basedOn chain -> the style itself.
    for st in styles.values():
        chain, seen, cur = [], set(), st
        while cur is not None and cur["id"] not in seen:
            seen.add(cur["id"])
            chain.append(cur)
            cur = styles.get(cur["basedOn"])
        r, p = dict(defaults_r), dict(defaults_p)
        for level in reversed(chain):
            r = merge_style_rpr(r, level["rPr"])
            p = merge(p, ppr_dict(level["pPr"]))
        st["eff_r"], st["eff_p"] = r, p
    return defaults_r, defaults_p, styles


def paragraph_text(p) -> tuple[str, list[str]]:
    """Visible text with placeholders, plus the list of field instructions."""
    text, fields, stack = [], [], []
    for el in p.iter():
        t = local(el)
        if t == "fldSimple":
            instr = (el.get(w("instr")) or "").strip()
            fields.append(instr)
            text.append(f"<<FLD {instr}>>")
        elif t == "fldChar":
            kind = el.get(w("fldCharType"))
            if kind == "begin":
                stack.append({"instr": [], "phase": "instr"})
            elif kind == "separate" and stack:
                stack[-1]["phase"] = "result"
                instr = "".join(stack[-1]["instr"]).strip()
                fields.append(instr)
                text.append(f"<<FLD {instr}>>")
            elif kind == "end" and stack:
                stack.pop()
        elif t == "instrText":
            if stack and stack[-1]["phase"] == "instr":
                stack[-1]["instr"].append(el.text or "")
        elif any(s["phase"] == "instr" for s in stack):
            continue
        elif t == "t":
            text.append(el.text or "")
        elif t == "tab":
            text.append("\\t")
        elif t == "br":
            text.append("<<PAGE-BREAK>>" if el.get(w("type")) == "page" else "\\n")
        elif t == "cr":
            text.append("\\n")
        elif t == "lastRenderedPageBreak":
            text.append("<<rendered page break>>")
        elif t in ("drawing", "object", "pict"):
            text.append(f"<<{t.upper()}>>")
        elif t == "oMath":
            text.append("<<OMATH>>")
        elif t in ("footnoteReference", "endnoteReference"):
            text.append(f"<<{t}>>")
    return "".join(text), fields


def run_formatting(p, styles, base_r: dict) -> Counter:
    """Effective (font, size, bold, italic) over runs that carry text."""
    tally = Counter()
    for r in p.iter(w("r")):
        content = "".join(t.text or "" for t in r.iter(w("t")))
        if not content.strip():
            continue
        eff = dict(base_r)
        eff.update(rpr_dict(r.find("w:rPr", NS)))
        font = eff.get("font") or (None, None, None, None, None)
        tally[(font[0] or font[4] or "?", eff.get("size", "?"),
               bool(eff.get("b")), bool(eff.get("i")))] += len(content.strip())
    return tally


def describe_run_format(fmt) -> str:
    font, size, bold, italic = fmt
    flags = "".join(x for x, y in (("B", bold), ("I", italic)) if y) or "-"
    return f"{font} {size}pt {flags}"


def section_info(sectPr) -> dict:
    d = {}
    sz = sectPr.find("w:pgSz", NS)
    if sz is not None:
        d["page_cm"] = (cm(sz.get(w("w"))), cm(sz.get(w("h"))))
        d["orient"] = sz.get(w("orient"), "portrait")
    mar = sectPr.find("w:pgMar", NS)
    if mar is not None:
        d["margins_cm"] = {k: cm(mar.get(w(k))) for k in
                           ("top", "right", "bottom", "left") if mar.get(w(k))}
        d["header_footer_cm"] = (cm(mar.get(w("header"))), cm(mar.get(w("footer"))))
    d["titlePg"] = sectPr.find("w:titlePg", NS) is not None
    cols = sectPr.find("w:cols", NS)
    if cols is not None and cols.get(w("num")) not in (None, "1"):
        d["columns"] = cols.get(w("num"))
    d["refs"] = [(local(el), el.get(w("type")), el.get(f"{{{W}}}id") or el.get(
        "{http://schemas.openxmlformats.org/officeDocument/2006/relationships}id"))
        for el in sectPr if local(el) in ("headerReference", "footerReference")]
    return d


def header_footer(doc: Docx, part: str) -> str:
    root = doc.xml(part)
    if root is None:
        return "(missing)"
    chunks = []
    for p in root.iter(w("p")):
        text, fields = paragraph_text(p)
        if text.strip() or fields:
            chunks.append(f"{text.strip()}" + (f"  fields={fields}" if fields else ""))
    return " | ".join(chunks) or "(empty)"


def numbering(doc: Docx) -> dict:
    root = doc.xml("word/numbering.xml")
    if root is None:
        return {}
    abstract = {}
    for an in root.findall("w:abstractNum", NS):
        lvls = {}
        for lvl in an.findall("w:lvl", NS):
            ilvl = int(lvl.get(w("ilvl"), 0))
            lvls[ilvl] = {
                "fmt": val_of(lvl, "numFmt"),
                "text": val_of(lvl, "lvlText"),
                "pStyle": val_of(lvl, "pStyle"),
                "start": val_of(lvl, "start"),
            }
        abstract[an.get(w("abstractNumId"))] = lvls
    nums = {}
    for num in root.findall("w:num", NS):
        nums[num.get(w("numId"))] = val_of(num, "abstractNumId")
    return {"abstract": abstract, "num": nums}


def meta(doc: Docx) -> dict:
    d = {}
    app = doc.xml("docProps/app.xml")
    if app is not None:
        for el in app:
            if local(el) in ("Application", "AppVersion", "TotalTime", "Pages", "Words"):
                d[local(el)] = el.text
    core = doc.xml("docProps/core.xml")
    if core is not None:
        for el in core:
            if local(el) in ("creator", "lastModifiedBy", "revision", "created",
                             "modified", "title"):
                d["core_" + local(el)] = el.text
    settings = doc.xml("word/settings.xml")
    if settings is not None:
        for el in settings:
            t = local(el)
            if t in ("autoHyphenation", "trackRevisions", "evenAndOddHeaders",
                     "documentProtection", "doNotHyphenateCaps"):
                d["set_" + t] = el.get(w("val")) or "on"
    return d


def dump(path: Path, max_paras: int, skip_styles: bool, print_tables: bool = False) -> None:
    doc = Docx(path)
    defaults_r, defaults_p, styles = load_styles(doc)
    root = doc.xml("word/document.xml")
    body = root.find("w:body", NS)

    print(f"##### {path.name}")
    print("## meta:", meta(doc))
    print("## docDefaults:", {"r": rpr_dict_xml(defaults_r), "p": defaults_p})

    print("## styles")
    if skip_styles:
        print("(skipped)")
    for st in sorted(styles.values(), key=lambda s: (s["type"] or "", s["id"])):
        if skip_styles and not (st["default"] or st["qformat"] or st["type"] == "paragraph"):
            continue
        print(f"  [{st['type']}] {st['id']!r} name={st['name']!r}"
              f"{' DEFAULT' if st['default'] else ''}{' quick' if st['qformat'] else ''}"
              f" based={st['basedOn']} next={st['next']}")
        print(f"      r: {st['eff_r']}")
        if st["eff_p"]:
            print(f"      p: {st['eff_p']}")

    print("## numbering")
    nm = numbering(doc)
    for nid, aid in nm.get("num", {}).items():
        lv = nm["abstract"].get(aid, {})
        print(f"  numId={nid} -> abstract={aid}: " + "; ".join(
            f"lvl{i}: {v['fmt']} '{v['text']}'"
            + (f" style={v['pStyle']}" if v["pStyle"] else "") for i, v in sorted(lv.items())))

    print("## body")
    by_name = {s["name"].lower(): s for s in styles.values()}
    shown = 0
    for i, child in enumerate(body):
        tag = local(child)
        if tag == "p":
            pPr = child.find("w:pPr", NS)
            sid = val_of(pPr, "pStyle")
            st = styles.get(sid) or next(
                (s for s in styles.values() if s["type"] == "paragraph" and s["default"]), None)
            text, fields = paragraph_text(child)
            extras = []
            direct_p = ppr_dict(pPr) if pPr is not None else {}
            if direct_p:
                extras.append(f"p-direct={direct_p}")
            tally = run_formatting(child, styles, (st or {}).get("eff_r", defaults_r))
            if tally:
                fmts = sorted(tally.items(), key=lambda kv: -kv[1])
                extras.append("runs=" + ", ".join(
                    f"{describe_run_format(f)}×{n}" for f, n in fmts[:4])
                    + (f" (+{len(fmts) - 4} more)" if len(fmts) > 4 else ""))
            if fields:
                extras.append(f"fields={fields}")
            sect = pPr.find("w:sectPr", NS) if pPr is not None else None
            if sect is not None:
                extras.append("SECTION-BREAK " + str(section_info(sect)))
            if not text.strip() and not fields and not extras:
                continue
            if shown >= max_paras:
                continue
            shown += 1
            style_label = (st["name"] if st else sid) or "Normal(default)"
            print(f"  #{i:04d} [{style_label}] {text.strip()[:160]!r}")
            for e in extras:
                print(f"         {e}")
        elif tag == "tbl":
            rows = child.findall("w:tr", NS)
            ncols = max((len(r.findall("w:tc", NS)) for r in rows), default=0)
            tbl_pr = child.find("w:tblPr", NS)
            tstyle = val_of(tbl_pr, "tblStyle")
            first = " / ".join("".join(t.text or "" for t in tc.iter(w("t"))).strip()
                               for tc in rows[0].findall("w:tc", NS)) if rows else ""
            print(f"  #{i:04d} [TABLE {len(rows)}x{ncols} style={tstyle}] first row: {first[:120]!r}")
            if print_tables:
                for r_no, row in enumerate(rows, 1):
                    cells = [" ".join("".join(t.text or "" for t in p.iter(w("t"))).strip()
                                      for p in tc.iter(w("p"))).strip()
                             for tc in row.findall("w:tc", NS)]
                    print(f"         r{r_no}: " + " | ".join(c[:230] for c in cells))
        elif tag == "sectPr":
            print("  [FINAL SECTION]", section_info(child))

    print("## headers/footers")
    for name in sorted(n for n in doc.names if n.startswith(("word/header", "word/footer"))
                       and n.endswith(".xml")):
        print(f"  {name}: {header_footer(doc, name)}")
    for extra, label in (("word/comments.xml", "comments"), ("word/footnotes.xml", "footnotes")):
        x = doc.xml(extra)
        if x is not None:
            kind = "comment" if label == "comments" else "footnote"
            items = [el for el in x if local(el) == kind and el.get(w("type")) is None]
            print(f"## {label}: {len(items)}")
            for el in items[:20]:
                print("   ", repr("".join(t.text or "" for t in el.iter(w("t"))).strip()[:140]))
    counts = Counter(local(el) for el in root.iter()
                     if local(el) in ("ins", "del", "moveFrom", "moveTo", "rPrChange",
                                      "pPrChange", "tblPrChange", "sectPrChange",
                                      "drawing", "pict", "object", "OLEObject", "oMath",
                                      "oMathPara", "hyperlink", "bookmarkStart",
                                      "lastRenderedPageBreak", "commentReference"))
    print("## element counts:", dict(counts))


def rpr_dict_xml(d: dict) -> dict:
    return d


def main() -> int:
    # Windows consoles and redirected pipes default to cp866/cp1251; documents
    # carry Symbol/Wingdings characters outside them.
    sys.stdout.reconfigure(encoding="utf-8", errors="backslashreplace")
    sys.stderr.reconfigure(encoding="utf-8", errors="backslashreplace")
    args = sys.argv[1:]
    max_paras, skip_styles, print_tables = 500, False, False
    paths = []
    it = iter(args)
    for a in it:
        if a == "--max-paras":
            max_paras = int(next(it))
        elif a == "--skip-styles":
            skip_styles = True
        elif a == "--tables":
            print_tables = True
        else:
            paths.append(Path(a))
    if not paths:
        print(__doc__, file=sys.stderr)
        return 2
    for p in paths:
        dump(p, max_paras, skip_styles, print_tables)
        print()
    return 0


if __name__ == "__main__":
    sys.exit(main())
