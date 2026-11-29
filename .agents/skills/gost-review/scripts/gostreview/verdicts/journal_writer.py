"""The journal of the express run: ``pages-auto.md`` with the pages the code decided, and
``eye.md`` with the whole work and the pages of the one who looks.
"""
from __future__ import annotations

from pathlib import Path

from .context import Context
from ..extract import PAGES, PASSPORTS, Work
from ..indexes import Index
from ..journal import JOURNAL, WHOLE, format_line, sections as checklist, short
from .lines import KIND_WORD, Verdicts
from ..rules_meta import RULES


NO_PICTURE = "картинка: не смотрел — экспресс: зрительных правил на листе нет"


def write_journal(work: Work, verdicts: Verdicts, audit: list[int]) -> list[Path]:
    """Writes the journal of the express run: ``pages-auto.md`` with the pages the code decided,
    and ``eye.md`` with the whole work and the pages of the one who looks. Returns the files."""
    ctx = Context(work)
    folder = Path(work.work_dir) / JOURNAL
    folder.mkdir(parents=True, exist_ok=True)
    for stale in folder.glob("*.md"):
        stale.unlink()
    (folder / "problems.txt").unlink(missing_ok=True)
    pictures = bool(work.images)
    mine = set(verdicts.agent_pages) | {one.page for one in verdicts.doubts
                                        if one.page is not None} | set(audit)
    mine.discard(None)

    def header(page: int, agent_note: str = "") -> list[str]:
        profile = ctx.profiles[page]
        rules = sorted(ctx.looked[page])
        eye = [r for r in rules if RULES[r]["express"] != "auto"]
        picture = f" Картинка: {PAGES}/page-{page:02d}.png." if pictures else " Картинки листа нет."
        named = Index.describe(profile)
        seen = checklist(profile)
        return [f"## с. {page}",
                f"Паспорт: {PASSPORTS}/page-{page:02d}.md.{picture}",
                "Что на листе: " + ("; ".join(named) + "." if named else "ничего."),
                "Правила: " + (short(rules) + (f" — из них решает проверяющий: {short(eye)}" if eye
                                               else "") if rules
                               else "на этом листе не смотрят ни одного правила") + agent_note,
                "Смотреть: " + ("; ".join(seen) + "." if seen else "нечего.")]

    auto = ["# Журнал экспресс: листы, решённые кодом", "",
            "# Решения на этих листах писал код по измерениям паспорта; проверяющий их не правит — "
            "сомнительное решается в eye.md.", "", format_line(pictures), ""]
    eye = ["# Журнал экспресс: вся работа и листы проверяющего", "",
           "# Строки «в порядке» и «замечание» писал код по измерениям; проверяющий решает правила "
           "картинки, разбирает «под вопросом» и правит «вид работы», если код ошибся. Сомнительное "
           "не удаляют — строку заменяют решением.", "", format_line(pictures), ""]
    for page in ctx.pages:
        decisions = [one.text() for one in verdicts.of_page(page)]
        if page not in mine:
            auto += header(page) + [NO_PICTURE] + decisions + [""]
            continue
        block = header(page)
        if page in audit:
            block.append("# Аудит: проверьте лист целиком, и решения кода тоже; несогласие "
                         "запишите «заметкой» или «замечанием».")
        eyes = [r for r in verdicts.agent_pages.get(page, []) if RULES[r]["layers"] == "eye"]
        if pictures:
            if eyes or page in audit:
                block.append("картинка:")
            elif any(one.page == page for one in verdicts.doubts):
                block.append(NO_PICTURE + ", сомнительное видно по паспорту")
            else:
                block.append(NO_PICTURE)         # only the rules the one who reads the text holds
        block += decisions
        for rule in verdicts.agent_pages.get(page, []):
            if RULES[rule]["layers"] != "eye":
                block.append(f"под вопросом: {rule} — экспресс: решает проверяющий, замените "
                             f"строку решением ({RULES[rule]['title']})")
        eye += block + [""]
    whole = [f"## {WHOLE}",
             "вид работы: " + (KIND_WORD.get(verdicts.kind) or "неизвестен"),
             "# Если вид работы не верен — исправьте эту строку: «ВКР / курсовая / практическая / "
             "лабораторная».",
             "Правила: " + short(sorted(ctx.work_rules))
             + (f" — из них решает проверяющий: {short(verdicts.agent_whole)}"
                if verdicts.agent_whole else "")]
    whole += [one.text() for one in verdicts.whole]
    for rule in verdicts.agent_whole:
        whole.append(f"под вопросом: {rule} — экспресс: решает проверяющий, замените строку "
                     f"решением ({RULES[rule]['title'].lower()})")
    eye += whole + [""]
    out = []
    for name, text in (("pages-auto.md", "\n".join(auto).rstrip() + "\n"),
                       ("eye.md", "\n".join(eye).rstrip() + "\n")):
        target = folder / name
        target.write_text(text, encoding="utf-8")
        out.append(target)
    return out
