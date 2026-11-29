"""Express verdicts: what the code itself decides of the work, rule by rule.

The full run of the skill leaves every decision to the one who looks at the pages. The express
run inverts that: the code decides every rule it can — from the measured facts of the passports
and the indexes, against the numbers of ``spec.json`` — and writes its decisions into the journal
in the very lines the one who checks writes. What cannot be measured — the look of a picture, the
style of a bibliographic record — stays with the one who looks: those rules, the doubtful
measurements and the pages of the control audit go into one worksheet, ``journal/eye.md``, with
the places to look at named in ``express/eye-digest.md``.

Every decision carries its evidence: «в порядке: PG-01 — лист 21,0 × 29,7 см», «замечание: FT-05 |
стр. 12 | шаг строк 1,15 вместо 1,50». Where the facts do not suffice the rule is not guessed at:
what is measured but borderline goes «под вопросом», what is not measured at all — «не проверено»
with its reason. A rule is spoken of on the pages it is looked at (``looked_here``) and once for
the whole work (``WORK``), as the journal demands — never anywhere else.

The package: the decision line and its container — ``lines.py``; the facts the decisions read —
``context.py``; the checks, rule group by rule group — ``checks/``; the decisions are gathered
in ``compute.py``; the journal of the express run is written by ``journal_writer.py``.
"""
from __future__ import annotations

from .checks import (CHECKERS, check_app, check_eq, check_fig, check_ft, check_hd, check_lst,
                     check_num, check_pg, check_src, check_st, check_tab, check_toc, check_ttl,
                     check_typ_cln)
from .compute import compute
from .context import Context
from .journal_writer import NO_PICTURE, write_journal
from .lines import (DOUBT, FINDING, KIND_WORD, NA, OK, SAID, UNVERIFIED, Line,
                    Verdicts, clean)
from .checks.sheet import SIDE_WORD
from ..rules_meta import RULES
