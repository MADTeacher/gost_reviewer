"""The requirements the rules are parameterised with (references/spec.json): the margins and the
font, the kinds of the work and what each of them demands."""
from __future__ import annotations

import json
import re
from pathlib import Path

from .textutil import STRUCT_TITLES

SPEC_PATH = Path(__file__).resolve().parents[2] / "references" / "spec.json"
_CACHE: dict = {}


def load(path: str | Path | None = None) -> dict:
    """The parsed specification; read once per process."""
    target = Path(path) if path else SPEC_PATH
    key = str(target)
    if key not in _CACHE:
        try:
            _CACHE[key] = json.loads(target.read_text(encoding="utf-8"))
        except (OSError, ValueError) as exc:
            raise RuntimeError(f"не удалось прочитать спецификацию {target}: {exc}") from exc
    return _CACHE[key]


def kind_spec(spec: dict, kind: str | None) -> dict:
    return spec["kinds"].get(kind or "", {})


def placeholders(spec: dict) -> list[tuple[re.Pattern, str]]:
    return [(re.compile(pattern), comment) for pattern, comment in spec["placeholders"]]


KIND_LABELS = (("thesis", "ВКР"), ("course", "Курсовая работа (ПЗ)"),
               ("practice", "Практическая работа"), ("lab", "Лабораторная работа"))


def kinds_markdown(spec: dict) -> str:
    """How the same rules differ by the kind of the work; every cell is read from ``spec``."""
    kinds = spec["kinds"]
    order = [name for name, _ in KIND_LABELS if name in kinds]
    long_from = spec.get("toc_min_pages")

    def severity(value, major="грубое", minor="мелкое") -> str:
        return minor if value == "minor" else major

    def toc(kind: dict) -> str:
        if kind.get("toc") == "always":
            return "обязательно; отсутствие — грубое"
        return f"нужно от {long_from} страниц; отсутствие — {severity(kind.get('toc_missing'))}"

    def parts(kind: dict) -> str:
        names = [STRUCT_TITLES.get(name, name.lower()) for name in kind.get("required_parts", [])]
        return ", ".join(names) if names else "не установлены"

    def new_page(kind: dict) -> str:
        rule = kind.get("new_page")
        if not rule:
            return "грубое"
        return severity(rule.get("sev")) + (
            f"; не проверяется, если в работе меньше {rule.get('min_pages')} страниц")

    rows = (
        ("ST-01. Обязательные части работы", parts),
        ("Задание к ВКР на листах после титульного",
         lambda k: "нужно" if k.get("assignment") else "не требуется"),
        ("ST-03. Отсутствует содержание", toc),
        ("ST-02. Нет списка использованных источников", lambda k: severity(k.get("sources"))),
        ("ST-05. Основная часть не разделена на разделы",
         lambda k: "грубое" if k.get("required_parts") else "мелкое (в работе от 4 страниц без заголовков)"),
        ("HD-01, HD-02, HD-03. Вид заголовков частей работы (прописные, по центру, полужирный)",
         lambda k: severity(k.get("struct_style"))),
        ("HD-11. Часть работы или раздел начат не с новой страницы", new_page),
    )
    out = ["## Отличия по видам работ", "",
           "Серьёзность в таблицах ниже — базовая, для курсовой работы и ВКР. Для остальных видов меняется немногое:", ""]
    out.append("| Правило | " + " | ".join(dict(KIND_LABELS)[name] for name in order) + " |")
    out.append("|---|" + "---|" * len(order))
    for title, cell in rows:
        out.append(f"| {title} | " + " | ".join(cell(kinds[name]) for name in order) + " |")
    out += ["", "Вид работы называет тот, кто проверяет, — по титульному листу и первым листам работы; "
                "он же записывает его в журнал проверки строкой «вид работы:» (команде `extract` вид "
                "можно назвать параметром `--kind`). Если вид не определён, вид заголовков частей работы "
                "и их начало не с нового листа — мелкое замечание, остальное — по базовым правилам.", ""]
    return "\n".join(out)
