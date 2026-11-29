"""The smoke run of the express pass: a fixture work with faults planted in it must come out with
a journal, crops, a digest and an audit — and the verdicts must find what was planted.

    uv run --no-project --with pymupdf python -I tests/smoke_express.py
"""
import sys
import tempfile
from collections import Counter
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "scripts"))
from gostreview import express, extract, journal, verdicts          # noqa: E402
from gostreview.verdicts import FINDING, UNVERIFIED                 # noqa: E402
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from tests import pdfmk                                            # noqa: E402


def broken(work) -> None:
    """Plants measurable faults into the sheets of an extracted work — the verdicts must find
    each of them."""
    for page, sheet in work.sheets.items():
        if edges := sheet.get("edges"):
            if page > 2:
                edges["left"], edges["top"] = 2.0, 1.0          # PG-02: fields too narrow
        if page == 4 and sheet.get("steps"):
            sheet["steps"] = {"1,15": 20}                        # FT-05: the step of the lines
        if number := sheet.get("number"):
            if page == 4:
                number["place"], number["align"] = "вверху", "справа"   # NUM-02


def main() -> int:
    with tempfile.TemporaryDirectory() as tmp:
        tmp = Path(tmp)
        pdf = tmp / "work.pdf"
        pdfmk.work_pdf(pdf, "course")
        work = extract.extract(pdf, "course", tmp / "w")
        broken(work)                       # the same work, measured with faults planted in it
        v = verdicts.compute(work)
        summary = express.prepare(work, audit_n=1, seed=7)
        problems = journal.load(tmp / "w").problems
        print(f"вид работы: {v.kind} ({v.kind_how}); листов: {len(work.sheets)}")
        statuses = Counter(one.status for one in v.lines)
        print("статусы:", dict(statuses))
        for w in v.warnings:
            print("КОД:", w)
        for p in problems:
            print("ЖУРНАЛ:", p)
        for one in v.lines:
            if one.status == FINDING:
                print("ЗАМЕЧАНИЕ:", one.text())
        hist = Counter(one.rule for one in v.lines if one.status == UNVERIFIED)
        print("не проверено по правилам:", dict(hist))
        print("кропы:", summary["crops"], "аудит:", summary["audit"], "зерно:", summary["seed"])
        crops = sorted((tmp / "w" / "express").glob("crop-*.png"))
        print("файлы кропов:", [c.name for c in crops])
        print("--- дайджест ---")
        print((tmp / "w" / "express" / "eye-digest.md").read_text(encoding="utf-8"))
        want = {"PG-02", "FT-05", "NUM-02"}
        seen = {one.rule for one in v.lines if one.status == FINDING}
        print("ищет ли находки:", sorted(seen))
        print("ИТОГ:", "находки найдены" if want <= seen else f"нет находок {sorted(want - seen)}")
        return 0


if __name__ == "__main__":
    main()
