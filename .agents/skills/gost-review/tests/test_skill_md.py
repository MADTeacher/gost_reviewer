"""The YAML frontmatter of the two SKILL.md files of this repository. The catalog of DeepSeek
Harness parses it with a real YAML parser and drops a skill whose frontmatter does not parse —
the warning goes to the host log only, so the model catalog shows silence and nothing else. That
is how the main skill disappeared once: "Код только извлекает: измеряет …" was read as a nested
mapping, and only the express copy stayed in the catalog. These checks hold the frontmatter to
the narrow shape a description needs: the name of the folder and one line of plain text."""
import re
import unittest
from pathlib import Path

SKILLS = Path(__file__).resolve().parents[1].parent           # .agents/skills
KEYS = ("name", "description")
NAME = re.compile(r"[a-z0-9]+(?:-[a-z0-9]+)*\Z")             # kebab-case, as the catalog wants
LEADING = "-?:,[]{}#&*!|>'\"%@`"                             # a plain scalar cannot start with these


def skill_files() -> list[Path]:
    """The SKILL.md of every skill next to this one, in name order."""
    return sorted(SKILLS.glob("*/SKILL.md"))


def frontmatter(path: Path) -> dict[str, str]:
    """The top-level ``key: value`` lines of the YAML frontmatter of one SKILL.md."""
    lines = path.read_text(encoding="utf-8").splitlines()
    if not lines or lines[0] != "---":
        raise AssertionError(f"{path}: первая строка должна быть ---")
    try:
        end = next(number for number, line in enumerate(lines[1:], 1) if line == "---")
    except StopIteration:
        raise AssertionError(f"{path}: нет закрывающей строки ---") from None
    data: dict[str, str] = {}
    for number, line in enumerate(lines[1:end], 2):
        key, colon, value = line.partition(":")
        if not colon:
            raise AssertionError(f"{path}:{number}: строка не в виде «ключ: значение»: {line!r}")
        data[key.strip()] = value.strip()
    return data


def plain_problem(value: str) -> str | None:
    """Why a YAML parser would not read the value as one line of plain text, or None."""
    if not value:
        return "пустое описание"
    if value[0] in LEADING:
        return f"описание начинается с {value[0]!r}: YAML прочитает это как разметку, а не текст"
    if ": " in value or value.endswith(":"):
        return ("двоеточие с пробелом (или в конце строки) превращает описание во вложенный "
                "маппинг — YAML не разберётся, и навык выпадет из каталога")
    if " #" in value:
        return "« #» начинает комментарий: YAML обрежет описание на этом месте"
    if "\t" in value:
        return "в описании табуляция"
    return None


class SkillFrontmatter(unittest.TestCase):

    def test_both_skills_are_here(self):
        self.assertEqual([path.parent.name for path in skill_files()],
                         ["gost-review", "gost-review-express"],
                         f"в {SKILLS} ожидались два навыка с SKILL.md")

    def test_the_frontmatter_names_the_folder(self):
        for path in skill_files():
            with self.subTest(skill=path.parent.name):
                data = frontmatter(path)
                self.assertEqual(tuple(data), KEYS, f"{path}: нужны только name и description")
                self.assertEqual(data["name"], path.parent.name,
                                 f"{path}: name должно совпадать с именем папки")
                self.assertIsNotNone(NAME.match(data["name"]),
                                     f"{path}: name — kebab-case из строчных латинских букв, цифр и дефисов")

    def test_the_description_is_one_line_of_plain_text(self):
        for path in skill_files():
            with self.subTest(skill=path.parent.name):
                problem = plain_problem(frontmatter(path)["description"])
                self.assertIsNone(problem, f"{path}: {problem}")
