"""The files of the journal as they begin: ``skeleton`` composes a block for every page and
one for the whole work; ``write_skeleton`` puts it into ``<work directory>/journal/``;
``write_problems`` and ``drop_problems`` mind ``problems.txt``.
"""
from __future__ import annotations

from pathlib import Path

from ..extract import PAGES, PASSPORTS, WorkError, read_work
from ..indexes import Index
from .model import BATCH, JOURNAL, PROBLEMS, WHOLE, WORK, format_line, sections, short
from ..rules_meta import RULES, WORK as WORK_RULES, looked_here, without


def skeleton(work_dir, batch: int = BATCH) -> dict[str, str]:
    """The journal as it begins: ``{file name: text}`` — a file per batch of pages with a block
    for each, and ``work.md`` for the whole work. Every block names the passport and the picture
    of its page, what the page has, which rules are looked at on it and where to read of them."""
    data = read_work(work_dir)
    profiles = {int(page): profile for page, profile in (data.get("profile") or {}).items()}
    if not profiles:
        raise WorkError(f"в work.json каталога «{work_dir}» нет листов — извлеките работу заново")
    docx, rendered = data.get("file") is not None, bool(data.get("rendered"))
    pictures = bool(data.get("images"))
    pages = sorted(profiles)
    out: dict[str, str] = {}

    def looked(these) -> list[str]:
        """The rules of ``these`` that can be looked at in this work: what needs the Word file or
        the rendered pages is left out when there are none — and what is looked at on the picture
        of a page, when the pictures were not built."""
        return [rule for rule in these
                if not without(rule, docx, rendered) and (pictures or RULES[rule]["layers"] != "eye")]

    for start in range(0, len(pages), batch):
        group = pages[start:start + batch]
        title = f"с. {group[0]}" if len(group) == 1 else f"с. {group[0]}–{group[-1]}"
        lines = [f"# Журнал: {title}", "", format_line(pictures), ""]
        for page in group:
            profile = profiles[page]
            rules = looked(looked_here(profile))
            eye = [rule for rule in rules if RULES[rule]["layers"] == "eye"]
            picture = f" Картинка: {PAGES}/page-{page:02d}.png." if pictures else " Картинки листа нет."
            named = sections(profile)
            lines += [f"## с. {page}", f"Паспорт: {PASSPORTS}/page-{page:02d}.md.{picture}",
                      "Что на листе: " + "; ".join(Index.describe(profile)) + ".",
                      "Правила: " + (short(rules) + (f" — из них на картинке: {short(eye)}" if eye else "")
                                     if rules else "на этом листе не смотрят ни одного правила"),
                      "Смотреть: " + ("; ".join(named) + "." if named else "нечего.")]
            if pictures:
                lines.append("картинка:")            # nothing to say of a picture that was not built
            lines.append("")
        out[f"pages-{group[0]:02d}-{group[-1]:02d}.md"] = "\n".join(lines).rstrip() + "\n"
    work = looked(WORK_RULES)
    out[WORK] = "\n".join([
        "# Журнал: вся работа", "",
        "Формат: те же строки, что у листа (кроме «картинка»), и первая — «вид работы: ВКР / курсовая / "
        "практическая / лабораторная / неизвестен». Правила листов сюда не пишут.", "",
        f"## {WHOLE}", "вид работы:",
        "Правила: " + (short(work) if work else "по всей работе в этой работе не смотрят ни одного правила"), ""])
    return out


def write_skeleton(work_dir, batch: int = BATCH, force: bool = False) -> list[tuple[Path, bool]]:
    """Writes the skeleton into ``<work_dir>/journal/``; a file that is already there is left as it
    is (it may be filled) unless ``force``. The files of pages the skeleton does not have — of an
    earlier skeleton with another ``batch`` — are removed: two blocks for one page would be read as
    one work described twice. Returns ``[(file, whether it was written now)]``."""
    folder = Path(work_dir) / JOURNAL
    folder.mkdir(parents=True, exist_ok=True)
    skeleton_ = skeleton(work_dir, batch)
    for stale in folder.glob("pages-*.md"):
        if stale.name not in skeleton_:
            stale.unlink()
    done = []
    for name, text in skeleton_.items():
        target = folder / name
        anew = force or not target.exists()
        if anew:
            target.write_text(text, encoding="utf-8")
        done.append((target, anew))
    return done


def write_problems(work_dir, problems: list[str]) -> Path:
    """What is wrong with the journal, a line each, into ``<work_dir>/journal/problems.txt`` — not a
    journal file: no one reads it but the one who mends the journal."""
    target = Path(work_dir) / JOURNAL / PROBLEMS
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text("\n".join(problems) + "\n", encoding="utf-8")
    return target


def drop_problems(work_dir) -> None:
    """Removes ``problems.txt`` of a journal that is complete now."""
    (Path(work_dir) / JOURNAL / PROBLEMS).unlink(missing_ok=True)
