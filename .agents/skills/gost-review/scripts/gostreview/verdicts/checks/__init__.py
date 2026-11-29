"""The checks of the express run, one module per family of rule groups: every check takes
the ``Context`` of the work and returns the lines it decided. ``CHECKERS`` is the order the
checks run in — the order of the rule base."""
from __future__ import annotations

from .front import check_st, check_ttl
from .headings import check_hd, check_toc
from .objects import check_eq, check_fig, check_tab
from .sheet import check_num, check_pg
from .sources import check_app, check_lst, check_src
from .type import check_ft, check_typ_cln


CHECKERS = (check_ttl, check_st, check_pg, check_ft, check_hd, check_toc, check_num,
            check_fig, check_tab, check_eq, check_app, check_src, check_lst, check_typ_cln)
