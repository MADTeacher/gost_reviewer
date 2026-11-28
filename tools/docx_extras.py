"""Print every comment of a .docx/.dotx in full, plus raw header/footer XML.

Usage: docx_extras.py <file> [--footers-xml]

The official GUAP templates carry author's explanatory comments that cite
GOST clauses; they are the template author's intent and worth reading whole.
Read-only; run as `python -I docx_extras.py`.
"""
import sys
import zipfile
import xml.etree.ElementTree as ET
from pathlib import Path

W = "http://schemas.openxmlformats.org/wordprocessingml/2006/main"
NS = {"w": W}


def w(tag: str) -> str:
    return f"{{{W}}}{tag}"


def text_of(el) -> str:
    return "".join(t.text or "" for t in el.iter(w("t")))


def main() -> int:
    sys.stdout.reconfigure(encoding="utf-8", errors="backslashreplace")
    args = sys.argv[1:]
    want_xml = "--footers-xml" in args
    paths = [Path(a) for a in args if not a.startswith("--")]
    for path in paths:
        z = zipfile.ZipFile(path)
        names = z.namelist()
        print(f"##### {path.name}")
        if "word/comments.xml" in names:
            root = ET.fromstring(z.read("word/comments.xml"))
            comments = [c for c in root if c.tag == w("comment")]
            print(f"## {len(comments)} comments")
            for c in comments:
                print(f"  [{c.get(w('id'))}] {c.get(w('author'))} {c.get(w('date'))}: "
                      f"{text_of(c)!r}")
        if want_xml:
            for n in sorted(names):
                if n.startswith(("word/header", "word/footer")) and n.endswith(".xml"):
                    print(f"## {n}")
                    print(z.read(n).decode("utf-8"))
        print()
    return 0


if __name__ == "__main__":
    sys.exit(main())
