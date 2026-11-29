"""The decisions of every check, gathered: what the code decided of the work, with the rules
it left to the one who looks.
"""
from __future__ import annotations

from .checks import CHECKERS
from .context import Context
from ..extract import Work
from .lines import Line, UNVERIFIED, Verdicts
from ..rules_meta import RULES, WORK as WORK_RULES


def compute(work: Work) -> Verdicts:
    """Everything the code decided of the work, with the rules it left to the one who looks."""
    ctx = Context(work)
    verdicts = Verdicts(ctx.kind, ctx.kind_how)
    lines: list[Line] = []
    for checker in CHECKERS:
        lines += checker(ctx)

    # a rule is spoken of where it is looked at — nowhere else
    kept: list[Line] = []
    for one in lines:
        if one.page is not None and one.rule in WORK_RULES:
            verdicts.warnings.append(f"с. {one.page}: {one.rule} — правило всей работы, "
                                     "перенесено в блок «вся работа»")
            kept.append(Line(None, one.rule, one.status, one.words,
                             one.where or f"с. {one.page}", one.quote))
            continue
        if one.page is not None and one.rule not in ctx.looked[one.page]:
            verdicts.warnings.append(f"с. {one.page}: {one.rule} на этом листе не смотрят — "
                                     "строка не записана")
            continue
        if one.page is None and one.rule not in ctx.work_rules:
            verdicts.warnings.append(f"{one.rule}: в этой работе не проверяется — строка не записана")
            continue
        kept.append(one)
    verdicts.lines = kept

    # what is left to the one who looks: the rules of the picture and of the reading of the text
    for page in ctx.pages:
        for rule in ctx.looked[page]:
            if RULES[rule]["express"] != "auto":
                verdicts.agent_pages.setdefault(page, []).append(rule)
    for rule in ctx.work_rules:
        if RULES[rule]["express"] != "auto":
            verdicts.agent_whole.append(rule)

    # every rule that can be decided must be spoken of — honestly, when the code has no logic for it
    have = {(one.page, one.rule) for one in verdicts.lines}
    for page in ctx.pages:
        for rule in ctx.looked[page]:
            if (page, rule) in have or RULES[rule]["express"] != "auto":
                continue
            verdicts.lines.append(Line(page, rule, UNVERIFIED,
                                       "экспресс: у автоматики нет проверки для этого правила"))
    for rule in ctx.work_rules:
        if (None, rule) in have or RULES[rule]["express"] != "auto":
            continue
        verdicts.lines.append(Line(None, rule, UNVERIFIED,
                                   "экспресс: у автоматики нет проверки для этого правила"))
    return verdicts
