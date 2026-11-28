"""Dev helper: debug caption/heading parsing and numbering of chosen blocks."""
import sys

sys.stdout.reconfigure(encoding="utf-8", errors="backslashreplace")
sys.path.insert(0, sys.argv[1])
from gostreview.docx_model import DocxReader  # noqa: E402
from gostreview.classify import shown, typed_number, _captions, _structure, _base, _title  # noqa: E402
from gostreview.textutil import CAPTION_HEAD, squash  # noqa: E402
from gostreview.ooxml import kids, kid, cval, attr, local  # noqa: E402

reader = DocxReader(sys.argv[2])
doc = reader.read()
for n in (int(x) for x in sys.argv[3].split(",")):
    b = doc.blocks[n]
    t = squash(shown(b))
    print(f"#{n} kind={b.kind} text={t!r}")
    print("   head:", CAPTION_HEAD.match(t))
    print("   typed:", typed_number(b))
# numbering of paragraphs
body = kid(reader.root, "body")
idx = 0
for p in body.iter():
    if local(p.tag) == "p":
        ppr = kid(p, "pPr")
        num = kid(ppr, "numPr")
        if num is not None and int(sys.argv[4]) <= idx <= int(sys.argv[5]):
            nid, ilvl = cval(num, "numId"), cval(num, "ilvl")
            abs_id, overrides = reader.numbering.nums.get(nid, (None, None))
            lvl = reader.numbering.level(nid, int(ilvl or 0))
            print(f"p#{idx} numId={nid} ilvl={ilvl} abstract={abs_id} overrides={overrides} "
                  f"fmt={lvl['fmt'] if lvl else None} text={lvl['text'] if lvl else None} "
                  f"start={lvl['start'] if lvl else None} pstyle={lvl['pstyle'] if lvl else None}")
        idx += 1
