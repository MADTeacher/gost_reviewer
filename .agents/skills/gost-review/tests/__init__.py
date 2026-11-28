"""Tests of the skill: `python -m unittest discover -s tests -t .` from the folder of the skill.

Importing the package puts ``scripts/`` on ``sys.path``, so the tests import the package of the
skill as ``gostreview`` wherever the tests are started from.
"""
import sys
from pathlib import Path

SCRIPTS = Path(__file__).resolve().parent.parent / "scripts"
if str(SCRIPTS) not in sys.path:
    sys.path.insert(0, str(SCRIPTS))
