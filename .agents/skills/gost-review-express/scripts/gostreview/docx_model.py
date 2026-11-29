"""Builds a :class:`Document` from a .docx / .dotx package.

The reader walks the body in order, resolves the formatting of every run
through the style chain (document defaults, paragraph style, table style,
character style, direct formatting), follows complex and simple fields across
paragraphs, and renders list markers. Page numbers are an estimate from the
page markers Word writes when it saves; they are exact only when the document
is also rendered to PDF.
"""
from __future__ import annotations

import re
from collections import Counter

from .model import Block, DocxInfo, Document, Image, IMG, Seg, Section
from .ooxml import (Package, Fonts, Numbering, PackageError, StyleBook, attr, cval, find,
                    find_all, flag, image_pixels, kid, kids, local, parse_ppr, twips_cm)

EMU_PER_CM = 360000
STYLE_SIZE = re.compile(r"(width|height)\s*:\s*([\d.]+)\s*(pt|in|cm|mm|px)", re.I)
FIELD_ERRORS = ("Ошибка!", "Error!", "не найден", "not found", "No table of contents",
                "не содержит записей", "Reference source")
REVISION_TAGS = {"ins", "del", "moveFrom", "moveTo", "moveFromRangeStart", "moveToRangeStart",
                 "rPrChange", "pPrChange", "tblPrChange", "trPrChange", "tcPrChange",
                 "sectPrChange", "numberingChange", "tblGridChange", "cellIns", "cellDel",
                 "cellMerge"}
# run properties that show formatting was applied by hand rather than through a style
DIRECT_RUNS = ("rFonts", "sz", "b", "u", "color", "highlight")
# paragraph properties that show the same when set on the paragraph itself
DIRECT_PARAGRAPH = {"line": "spacing", "line_pt": "spacing", "first_cm": "indent", "left_cm": "indent",
                    "align": "align", "before_pt": "spacing", "after_pt": "spacing"}


def keyword(instr: str) -> str:
    """First word of a field instruction: TOC, PAGE, SEQ, PAGEREF…"""
    return (instr.strip().split(" ", 1)[0] or "").upper()


class ParaState:
    __slots__ = ("segs", "hidden", "images", "formulas", "fields", "comments", "in_toc",
                 "has_visible", "notes", "link_depth", "break_after", "direct", "fills")

    def __init__(self):
        self.segs: list[Seg] = []
        self.hidden: list[str] = []
        self.images: list[Image] = []
        self.formulas = 0
        self.fields: list[str] = []
        self.comments = 0
        self.in_toc = False
        self.has_visible = False
        self.notes = 0
        self.link_depth = 0
        self.break_after = False
        self.direct: Counter = Counter()      # run properties set directly, by characters
        self.fills: Counter = Counter()       # highlight or shading, colour -> characters

    def add_direct(self, names, weight: int) -> None:
        for name in names:
            self.direct[name] += weight


class DocxReader:
    def __init__(self, path, name: str | None = None):
        self.pkg = Package(path)
        try:
            self.fonts = Fonts(self.pkg.xml("word/theme/theme1.xml"))
            self.styles = StyleBook(self.pkg, self.fonts)
            self.numbering = Numbering(self.pkg, self.fonts)
        except BaseException:
            self.pkg.close()                   # nobody else holds the package: its file must not stay locked
            raise
        self.info = DocxInfo()
        self.doc = Document(name or self.pkg.path.name, docx=self.info)
        self.stack: list[dict] = []          # open complex fields, possibly across paragraphs
        self.page = 1
        self.new_page_pending = True         # the next block with content opens its page
        self.saw_marker = False
        self.pending_break: int | None = None   # index of the paragraph holding a page/section
        #                                            break that Word has not confirmed with a marker
        self.toc_gallery = 0                  # inside a TOC content control
        self.tables: list[tuple] = []         # (table id, row, table style run props)
        self.cur: ParaState | None = None
        self.comment_texts: dict = {}
        self.seen_comments: set = set()
        self.sec_start = 0
        self.root = None

    # ---- entry point -----------------------------------------------------
    def read(self) -> Document:
        self.root = self.pkg.xml("word/document.xml")
        body = kid(self.root, "body") if self.root is not None else None
        if body is None:
            raise PackageError("в пакете нет части word/document.xml")
        self.read_meta()
        self.walk(body)
        final = kid(body, "sectPr")
        if final is not None:
            self.add_section(final, len(self.blocks_all()))
        self.finish()
        return self.doc

    def close(self) -> None:
        """Closes the file it read — the teacher's file is not held after the work is done."""
        self.pkg.close()

    def blocks_all(self) -> list:
        return self.doc.blocks

    # ---- metadata ----------------------------------------------------------
    def read_meta(self) -> None:
        app = self.pkg.xml("docProps/app.xml")
        if app is not None:
            for el in app:
                if local(el.tag) == "Application":
                    self.info.application = (el.text or "").strip()
                elif local(el.tag) == "Pages" and (el.text or "").strip().isdigit():
                    self.info.cached_pages = int(el.text)
        settings = self.pkg.xml("word/settings.xml")
        if settings is not None:
            self.info.auto_hyphenation = flag(kid(settings, "autoHyphenation"))
            self.info.track_revisions = flag(kid(settings, "trackRevisions"))
            self.info.even_odd_headers = flag(kid(settings, "evenAndOddHeaders"))
        comments = self.pkg.xml("word/comments.xml")
        for c in kids(comments, "comment"):
            self.comment_texts[attr(c, "id")] = (
                attr(c, "author") or "",
                " ".join(t.text or "" for t in find_all(c, "t")).strip())

    # ---- body walk -----------------------------------------------------------
    def walk(self, container) -> None:
        for el in container:
            n = local(el.tag)
            if n == "p":
                self.paragraph(el)
            elif n == "tbl":
                self.table(el)
            elif n == "sdt":
                gallery = attr(find(kid(el, "sdtPr"), "docPartGallery"), "val") or ""
                is_toc = "table of contents" in gallery.lower() or "оглавлен" in gallery.lower()
                if is_toc:
                    self.info.toc_sdt = True
                    self.toc_gallery += 1
                content = kid(el, "sdtContent")
                if content is not None:
                    self.walk(content)
                if is_toc:
                    self.toc_gallery -= 1
            elif n in ("customXml", "smartTag", "fldSimple"):
                self.walk(el)
            elif n in ("ins", "moveTo"):
                self.walk(el)
            # deleted content (del, moveFrom) is not part of the visible text
            elif n == "altChunk":
                self.info.alt_chunks += 1

    def table(self, tbl) -> None:
        tid = len(self.info.tables) + 1
        tbl_pr = kid(tbl, "tblPr")
        style = self.styles.styles.get(cval(tbl_pr, "tblStyle") or "")
        record = {"id": tid, "rows": 0, "cols": 0, "header_repeat": False,
                  "first_block": len(self.doc.blocks), "last_block": None, "first_row": [],
                  "style": style.name if style else None}
        borders = kid(tbl_pr, "tblBorders")
        if borders is not None and len(borders) and \
                all(attr(b, "val") in ("nil", "none") for b in borders):
            record["borders"] = "none"
        for r_no, row in enumerate(kids(tbl, "tr")):
            tr_pr = kid(row, "trPr")
            if r_no == 0 and tr_pr is not None and flag(kid(tr_pr, "tblHeader")):
                record["header_repeat"] = True
            start = len(self.doc.blocks)
            span_total = 0
            for tc in kids(row, "tc"):
                tc_pr = kid(tc, "tcPr")
                span_total += int(attr(kid(tc_pr, "gridSpan"), "val") or 1)
                self.tables.append((tid, r_no, dict(style.chain_r) if style is not None else None))
                self.walk(tc)
                self.tables.pop()
            record["rows"] += 1
            record["cols"] = max(record["cols"], span_total)
            if r_no == 0:
                record["first_row"] = [b.visible for b in self.doc.blocks[start:]
                                       if b.row == r_no and b.visible]
        record["last_block"] = max(len(self.doc.blocks) - 1, record["first_block"])
        self.info.tables.append(record)

    # ---- pages -------------------------------------------------------------
    def page_marker(self) -> None:
        """A rendered page boundary written by Word."""
        self.saw_marker = True
        self.page += 1
        self.pending_break = None            # the marker confirms an explicit break, if any
        # text emitted before the marker belongs to the previous page
        self.new_page_pending = not (self.cur and self.cur.has_visible)

    def explicit_break(self) -> None:
        if self.cur is not None:
            self.cur.break_after = True
        self.pending_break = len(self.doc.blocks)

    # ---- paragraphs -----------------------------------------------------------
    def paragraph(self, p) -> None:
        ppr = kid(p, "pPr")
        sid = cval(ppr, "pStyle")
        base_r, base_p = self.styles.para_fmt(sid)
        direct = parse_ppr(ppr, base_r.get("size") or 12)
        props = dict(base_p)
        num_id = direct.get("numId", base_p.get("numId"))
        ilvl = int(direct.get("ilvl", base_p.get("ilvl") or 0))
        marker = marker_kind = None
        if num_id not in (None, "", "0"):
            lvl = self.numbering.level(num_id, ilvl)
            if lvl:
                # what the list level sets stands over the style, but under what the paragraph
                # sets itself: an indent typed on the paragraph is the one Word shows
                props.update({k: v for k, v in lvl["ppr"].items() if k not in direct})
                got = self.numbering.next_marker(num_id, ilvl)
                if got:
                    marker, marker_kind = got
        props.update(direct)

        ctx = ParaState()
        self.cur = ctx
        self.runs(p, ctx, sid)
        self.cur = None

        idx = len(self.doc.blocks)
        table_id, row, _ = self.tables[-1] if self.tables else (None, None, None)
        chars = sum(len(s.text) for s in ctx.segs if s.text.strip() and s.text != IMG)
        run_direct = sorted(k for k, n in ctx.direct.items() if n >= 0.3 * max(1, chars))
        para_direct = sorted("p:" + DIRECT_PARAGRAPH[k] for k in DIRECT_PARAGRAPH if k in direct)
        level = self.numbering.level(num_id, ilvl) if marker else None
        block = Block(idx, "".join(s.text for s in ctx.segs), ctx.segs, self.page,
                      style=self.styles.styles[sid].name if sid in self.styles.styles else None,
                      align=props.get("align"), line=props.get("line"),
                      line_exact_pt=props.get("line_pt"), first_cm=props.get("first_cm"),
                      left_cm=props.get("left_cm"), outline=props.get("outline"),
                      page_break_before=bool(props.get("pageBreakBefore")),
                      in_table=table_id is not None, table_id=table_id, row=row,
                      images=ctx.images, formulas=ctx.formulas, fields=ctx.fields,
                      marker=marker, marker_kind=marker_kind, in_toc=ctx.in_toc,
                      comments=ctx.comments, hidden=ctx.hidden,
                      break_after=ctx.break_after, direct=run_direct + para_direct,
                      no_hyphenation=bool(props.get("suppressAutoHyphens")),
                      before_pt=props.get("before_pt"), after_pt=props.get("after_pt"),
                      keep_next=bool(props.get("keepNext")),
                      marker_suff=level.get("suff") if level else None,
                      revisions=dict(Counter(local(el.tag) for el in p.iter()
                                             if local(el.tag) in REVISION_TAGS)),
                      fills=dict(ctx.fills))
        self.doc.blocks.append(block)

        sect = kid(ppr, "sectPr")
        if sect is not None:
            self.add_section(sect, idx)
            if (cval(sect, "type") or "nextPage") != "continuous":
                block.break_after = True
                self.pending_break = idx
        if self.pending_break is not None and self.pending_break < idx:
            # an explicit break in a document Word never paginated: the page turns here
            self.page += 1
            self.pending_break = None
            self.new_page_pending = True
        if props.get("pageBreakBefore") and not self.new_page_pending:
            # Word writes no rendered break for «page break before»: the page turns here
            self.page += 1
            block.page = self.page
            block.starts_page = True
        if self.new_page_pending and (block.visible or block.images):
            block.starts_page = True
            self.new_page_pending = False

    def field_keyword(self) -> str | None:
        for frame in reversed(self.stack):
            if frame["phase"] == "result":
                return frame["kw"]
        return None

    def emit(self, text: str, fmt: dict, ctx: ParaState) -> None:
        if not text:
            return
        if fmt.get("vanish"):
            ctx.hidden.append(text)
            return
        fill = fmt.get("highlight") or fmt.get("shade")
        if fill and text.strip():
            ctx.fills[str(fill).upper()] += len(text.strip())
        field = self.field_keyword()
        if field == "TOC":
            ctx.in_toc = True
        last = ctx.segs[-1] if ctx.segs else None
        if last is not None and last.field == field and last.link == (ctx.link_depth > 0) and \
                (last.font, last.size, last.bold, last.italic, last.underline, last.caps,
                 last.color) == (fmt.get("font"), fmt.get("size"), bool(fmt.get("b")),
                                 bool(fmt.get("i")), bool(fmt.get("u")),
                                 bool(fmt.get("caps") or fmt.get("smallCaps")), fmt.get("color")):
            last.text += text
        else:
            ctx.segs.append(Seg(text, fmt.get("font"), fmt.get("size"), bool(fmt.get("b")),
                                bool(fmt.get("i")), bool(fmt.get("u")),
                                bool(fmt.get("caps") or fmt.get("smallCaps")), fmt.get("color"),
                                field, ctx.link_depth > 0))
        if text.strip():
            ctx.has_visible = True

    def runs(self, el, ctx: ParaState, sid) -> None:
        for c in el:
            n = local(c.tag)
            if n == "r":
                self.run(c, ctx, sid)
            elif n == "hyperlink":
                ctx.link_depth += 1
                self.runs(c, ctx, sid)
                ctx.link_depth -= 1
            elif n in ("smartTag", "customXml", "dir", "bdo", "sdt", "sdtContent"):
                self.runs(c, ctx, sid)
            elif n in ("ins", "moveTo"):
                self.runs(c, ctx, sid)
            elif n == "fldSimple":
                instr = attr(c, "instr") or ""
                self.stack.append({"instr": instr, "phase": "result", "kw": keyword(instr)})
                self.note_field(keyword(instr), instr, ctx)
                self.runs(c, ctx, sid)
                self.stack.pop()
            elif n == "AlternateContent":
                choice, fallback = kid(c, "Choice"), kid(c, "Fallback")
                self.runs(choice if choice is not None and len(choice) else fallback, ctx, sid)
            elif n in ("oMathPara", "oMath"):
                ctx.formulas += 1
                self.info.math_objects += 1
                ctx.images.append(Image(kind="formula"))
                self.emit(IMG, {}, ctx)
            elif n == "lastRenderedPageBreak":
                self.page_marker()
            elif n in ("commentRangeStart", "commentReference"):
                cid = attr(c, "id")
                if cid in self.comment_texts and cid not in self.seen_comments:
                    self.seen_comments.add(cid)
                    author, text = self.comment_texts[cid]
                    self.info.comments.append((len(self.doc.blocks), author, text))
                    ctx.comments += 1

    def note_field(self, kw: str, instr: str, ctx: ParaState) -> None:
        self.info.fields.append((kw, instr.strip()))
        self.info.field_sites.append((kw, instr.strip(), len(self.doc.blocks)))
        if kw not in ctx.fields:
            ctx.fields.append(kw)

    def run(self, r, ctx: ParaState, sid) -> None:
        rpr = kid(r, "rPr")
        table_fmt = self.tables[-1][2] if self.tables else None
        fmt = self.styles.run_fmt(sid, cval(rpr, "rStyle"), rpr, table_fmt)
        if rpr is not None:
            length = sum(len(t.text or "") for t in kids(r, "t"))
            ctx.add_direct((local(c.tag) for c in rpr if local(c.tag) in DIRECT_RUNS), length)
        for c in r:
            n = local(c.tag)
            if n == "t":
                self.emit(c.text or "", fmt, ctx)
            elif n == "tab":
                self.emit("\t", fmt, ctx)
            elif n in ("br", "cr"):
                if attr(c, "type") == "page":
                    self.explicit_break()
                else:
                    self.emit("\n", fmt, ctx)
            elif n == "lastRenderedPageBreak":
                self.page_marker()
            elif n == "noBreakHyphen":
                self.emit("\u2011", fmt, ctx)
            elif n == "softHyphen":
                self.emit("\u00ad", fmt, ctx)
            elif n == "sym":
                code = attr(c, "char") or "20"
                self.emit(chr(int(code, 16)), {**fmt, "font": attr(c, "font")}, ctx)
            elif n in ("drawing", "pict", "object"):
                self.image(c, ctx, "ole" if n == "object" else "image")
            elif n == "fldChar":
                kind = attr(c, "fldCharType")
                if kind == "begin":
                    self.stack.append({"instr": "", "phase": "instr", "kw": ""})
                elif kind == "separate" and self.stack:
                    frame = self.stack[-1]
                    frame["phase"], frame["kw"] = "result", keyword(frame["instr"])
                    self.note_field(frame["kw"], frame["instr"], ctx)
                elif kind == "end" and self.stack:
                    self.stack.pop()
            elif n == "instrText":
                if self.stack and self.stack[-1]["phase"] == "instr":
                    self.stack[-1]["instr"] += c.text or ""
            elif n in ("footnoteReference", "endnoteReference"):
                ctx.notes += 1

    def image(self, el, ctx: ParaState, kind: str) -> None:
        img = Image(kind=kind)
        ole = find(el, "OLEObject")
        if ole is not None:
            img.progid = attr(ole, "ProgID")
        extent = find(el, "extent")
        if extent is not None and attr(extent, "cx"):
            img.width_cm = int(attr(extent, "cx")) / EMU_PER_CM
            img.height_cm = int(attr(extent, "cy")) / EMU_PER_CM
        shape = find(el, "shape")
        style = (attr(shape, "style") or "") if shape is not None else ""
        for name, value, unit in STYLE_SIZE.findall(style):
            size = float(value) * {"pt": 0.03528, "in": 2.54, "cm": 1, "mm": 0.1,
                                   "px": 0.02646}[unit]
            if name.lower() == "width" and img.width_cm is None:
                img.width_cm = round(size, 2)
            elif name.lower() == "height" and img.height_cm is None:
                img.height_cm = round(size, 2)
        img.floating = find(el, "anchor") is not None or "position:absolute" in style.lower()
        # a childless element is falsy in ElementTree up to 3.13: «or» would skip the picture
        data_el = find(el, "blip")
        if data_el is None:
            data_el = find(el, "imagedata")
        target = self.pkg.resolve("word/document.xml",
                                  attr(data_el, "embed") or attr(data_el, "id")) \
            if data_el is not None else None
        if target:
            img.px = image_pixels(self.pkg.raw(target))
        ctx.images.append(img)
        self.emit(IMG, {}, ctx)

    # ---- sections, headers and footers -----------------------------------
    def part_paragraph(self, p) -> tuple[str, list[tuple[str, str]], str | None, list]:
        """(text, fields, alignment, runs) of a paragraph of a header or a footer; a run is
        (text, its formatting), so a white or a hidden page number is seen for what it is."""
        text, fields, stack, runs = [], [], [], []
        for el in p.iter():
            n = local(el.tag)
            if n == "r":
                run = "".join(t.text or "" for t in kids(el, "t"))
                if run:
                    rpr = kid(el, "rPr")
                    runs.append((run, self.styles.run_fmt(cval(kid(p, "pPr"), "pStyle"),
                                                          cval(rpr, "rStyle"), rpr, None)))
            elif n == "fldChar":
                kind = attr(el, "fldCharType")
                if kind == "begin":
                    stack.append({"instr": "", "phase": "instr"})
                elif kind == "separate" and stack:
                    stack[-1]["phase"] = "result"
                    fields.append((keyword(stack[-1]["instr"]), stack[-1]["instr"].strip()))
                elif kind == "end" and stack:
                    stack.pop()
            elif n == "instrText" and stack:
                stack[-1]["instr"] += el.text or ""
            elif n == "fldSimple":
                instr = attr(el, "instr") or ""
                fields.append((keyword(instr), instr.strip()))
            elif n == "tab":
                text.append("\t")          # a tab before the number places it at a tab stop
            elif n == "t" and not any(f["phase"] == "instr" for f in stack):
                text.append(el.text or "")
        ppr = kid(p, "pPr")
        _, pfmt = self.styles.para_fmt(cval(ppr, "pStyle"))
        jc = kid(ppr, "jc")
        return "".join(text), fields, attr(jc, "val") if jc is not None else pfmt.get("align"), runs

    def header_footer(self, part: str | None):
        root = self.pkg.xml(part) if part else None
        if root is None:
            return None, [], None, []
        texts, fields, align, runs = [], [], None, []
        for p in find_all(root, "p"):
            text, pfields, palign, pruns = self.part_paragraph(p)
            runs += pruns
            lead = len(text) - len(text.lstrip("\t"))
            if pfields and align is None and any(k == "PAGE" for k, _ in pfields):
                # the classic footer has no alignment: one tab centres the number, two push it right
                if lead and palign in (None, "left", "start", "both"):
                    palign = "center" if lead == 1 else "right"
                align = {"center": "center", "left": "left", "start": "left", "right": "right",
                         "end": "right", "both": "left", "distribute": "left"}.get(palign, None)
            fields.extend(pfields)
            if text.strip():
                texts.append(text.strip())
        return " ".join(texts), fields, align, runs

    def add_section(self, sect, end_block: int) -> None:
        sec = Section(first_block=self.sec_start, last_block=end_block)
        size, mar = kid(sect, "pgSz"), kid(sect, "pgMar")
        if size is not None and attr(size, "w"):
            sec.width_cm, sec.height_cm = twips_cm(attr(size, "w")), twips_cm(attr(size, "h"))
            sec.landscape = attr(size, "orient") == "landscape" or \
                (sec.width_cm or 0) > (sec.height_cm or 0)
        if mar is not None:
            sec.top = twips_cm(attr(mar, "top") or "1134")
            sec.right = twips_cm(attr(mar, "right") or "850")
            sec.bottom = twips_cm(attr(mar, "bottom") or "1134")
            sec.left = twips_cm(attr(mar, "left") or "1701")
        sec.title_page_special = flag(kid(sect, "titlePg"))
        pn = kid(sect, "pgNumType")
        # «<w:pgNumType w:start="2" w:fmt="lowerRoman"/>»: the number and the format are attributes
        start = attr(pn, "start")
        sec.page_start = int(start) if start is not None and start.isdigit() else None
        sec.page_format = attr(pn, "fmt") if pn is not None else None
        sec.footer_own = False
        for ref in kids(sect, "footerReference", "headerReference"):
            rtype = attr(ref, "type") or "default"
            kind = "header" if local(ref.tag) == "headerReference" else "footer"
            text, fields, align, runs = self.header_footer(
                self.pkg.resolve("word/document.xml", attr(ref, "id")))
            # every header and footer of the section is kept, used or not: an «even» one is printed
            # only when even and odd pages differ (settings), a «first» one — under «titlePg»
            self.info.parts.append({"section": len(self.info.sections) + 1, "kind": kind,
                                    "type": rtype, "text": text, "fields": fields,
                                    "align": align, "runs": runs})
            if kind == "footer":
                if rtype == "default":
                    sec.footer_text, sec.footer_align = text, align
                    sec.footer_page_field = any(k == "PAGE" for k, _ in fields)
                    sec.page_field_format = next((i for k, i in fields if k == "PAGE"), None)
                    sec.footer_own = True
                elif rtype == "first":
                    sec.first_footer_text = text
                    sec.first_footer_page_field = any(k == "PAGE" for k, _ in fields)
            elif rtype == "default":
                sec.header_page_field = any(k == "PAGE" for k, _ in fields)
                sec.header_text = text
        self.info.sections.append(sec)
        self.sec_start = end_block + 1

    # ---- summaries -------------------------------------------------------------
    def finish(self) -> None:
        info, blocks = self.info, self.doc.blocks
        counts = Counter(local(el.tag) for el in self.root.iter() if local(el.tag) in REVISION_TAGS)
        for name, count in counts.items():
            info.revisions[name] = info.revisions.get(name, 0) + count
        info.textboxes = sum(1 for el in self.root.iter() if local(el.tag) == "txbxContent")
        for block in blocks:
            if block.style:
                info.styles_used[block.style] = info.styles_used.get(block.style, 0) + 1
        used = {k.lower() for k in info.styles_used}
        info.template_styles = sorted(s.name for s in self.styles.styles.values()
                                      if s.template and s.key in used)
        info.heading_styles = {s.name: s.level for s in self.styles.styles.values()
                               if s.type == "paragraph" and s.level and s.role in (None, "heading")}
        info.role_styles = {s.name: s.role for s in self.styles.styles.values() if s.role}
        kws = [kw for kw, _ in info.fields]
        info.toc_field = "TOC" in kws
        info.manual_breaks = sum(1 for b in blocks if b.break_after)
        info.empty_paragraphs = sum(1 for b in blocks if not b.visible and not b.images
                                    and not b.in_table)
        # a section without its own footer inherits the previous section's
        for prev, sec in zip(info.sections, info.sections[1:]):
            if not getattr(sec, "footer_own", False) and not getattr(
                    sec, "first_footer_text", None):
                sec.footer_text = prev.footer_text
                sec.footer_page_field = prev.footer_page_field
                sec.footer_align = prev.footer_align
                sec.page_field_format = prev.page_field_format
        if self.saw_marker:
            self.doc.pages, self.doc.pages_exact = self.page, False
        else:
            self.doc.pages = info.cached_pages
        if not self.doc.pages_exact:
            # what stands before the first break is the top of the first page, whatever happens after
            opened = False
            for block in blocks:
                if block.page != 1 or (block.starts_page and opened):
                    break
                opened = opened or bool(block.starts_page)
                block.page_exact = True
