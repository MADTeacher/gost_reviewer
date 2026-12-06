"""Vendors the scripts of this skill into the express skill: the express skill must stand on its
own — the harness may forbid an activated skill the scripts of another skill. The copy is the
package of this skill as it is, plus the references the checker reads: ``spec.json`` (the
package reads it) and ``page_checklist.md``, ``rules.md``, ``passport.md`` (the checker looks
them up); the test ``tests/test_express.py::Sync`` fails the moment the two drift apart.

    python tests/sync_express.py           (from the folder of the gost-review skill)
"""
import shutil
import sys
from pathlib import Path

SKILL = Path(__file__).resolve().parents[1]
EXPRESS = SKILL.parent / "gost-review-express"
VENDORED_REFERENCES = ("spec.json", "page_checklist.md", "rules.md", "passport.md")


def sync() -> list[str]:
    """Copies ``scripts/`` and the vendored references into the express skill. Returns what was
    written, as paths relative to the express skill."""
    if not EXPRESS.is_dir():
        raise SystemExit(f"нет каталога экспресс-навыка: {EXPRESS}")
    written: list[str] = []
    target_scripts = EXPRESS / "scripts"
    if target_scripts.exists():
        shutil.rmtree(target_scripts)
    shutil.copytree(SKILL / "scripts", target_scripts,
                    ignore=shutil.ignore_patterns("__pycache__"))
    written += [p.relative_to(EXPRESS).as_posix() for p in target_scripts.rglob("*") if p.is_file()]
    (EXPRESS / "references").mkdir(exist_ok=True)
    for name in VENDORED_REFERENCES:
        shutil.copyfile(SKILL / "references" / name, EXPRESS / "references" / name)
        written.append(f"references/{name}")
    return sorted(written)


if __name__ == "__main__":
    for name in sync():
        print(name)
    print(f"Синхронизировано: {EXPRESS}", file=sys.stderr)
