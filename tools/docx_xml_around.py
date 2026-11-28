"""Dev helper: print raw XML of word/document.xml around a text.

Usage: python docx_xml_around.py <file.docx> <needle> <before> <after> [part]
"""
import re
import sys
import zipfile

sys.stdout.reconfigure(encoding="utf-8", errors="backslashreplace")
path, needle, before, after = sys.argv[1], sys.argv[2], int(sys.argv[3]), int(sys.argv[4])
part = sys.argv[5] if len(sys.argv) > 5 else "word/document.xml"
with zipfile.ZipFile(path) as z:
    xml = z.read(part).decode("utf-8")
flat = re.sub(r"<[^>]+>", "", xml)
pos = xml.find(needle)
if pos < 0:
    # text may be split across runs: search in the tag-stripped text and map back approximately
    print("needle not found literally; text index:", flat.find(needle))
    sys.exit(1)
chunk = xml[max(0, pos - before):pos + after]
print(re.sub(r">(<(?!/w:t[ >])|<w:t[ >])", ">\n\1", chunk))
