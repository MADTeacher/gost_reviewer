"""The installation self-check: the command prints a line per check and the verdict
follows the facts. The facts are faked — what machine the tests run on must not matter."""
import contextlib
import io
import sys
import unittest
from dataclasses import replace
from unittest import mock

import tests  # noqa: F401  (puts scripts/ on sys.path)
from gostreview import cli, doctor, render
from gostreview.doctor import Facts

GOOD = Facts(python=(3, 12, 1), pymupdf="1.26.0", uv="C:/tools/uv.exe",
             word=True, libreoffice=None, no_powershell=False)


def command(*argv: str) -> tuple[int, str, str]:
    """(exit code, what was printed, what was printed to stderr) of one command."""
    out, err = io.StringIO(), io.StringIO()
    with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
        try:
            code = cli.main(list(argv))
        except SystemExit as stop:
            code = stop.code
    return code, out.getvalue(), err.getvalue()


class Doctor(unittest.TestCase):

    def test_python_min_version(self):
        self.assertFalse(doctor.python_ok((3, 10, 11)))
        self.assertTrue(doctor.python_ok((3, 11, 0)))
        self.assertTrue(doctor.python_ok((3, 12, 4)))

    def test_the_verdict_follows_the_facts(self):
        self.assertIn("всё на месте", doctor.summary(GOOD))
        no_render = replace(GOOD, word=False, libreoffice=None)
        self.assertIn("попросите работы в PDF", doctor.summary(no_render))
        self.assertIn("PDF при этом проверяется полностью", doctor.summary(no_render))
        self.assertIn("и PDF не читается без PyMuPDF", doctor.summary(replace(no_render, pymupdf=None)))
        self.assertIn("без PyMuPDF листы не прочитать", doctor.summary(replace(GOOD, pymupdf=None)))
        self.assertIn("сначала Python 3.11+", doctor.summary(replace(GOOD, python=(3, 10, 3))))

    def test_libreoffice_takes_the_rendering_when_word_is_away(self):
        lines = doctor.items(replace(GOOD, word=False, libreoffice=r"C:\LibreOffice\soffice.exe"))
        word_line = next(one for one in lines if one.line.startswith("Microsoft Word"))
        self.assertTrue(word_line.good)
        self.assertIn("отрендерит LibreOffice", word_line.line)

    def test_a_broken_powershell_is_reported_only_when_word_is_installed(self):
        self.assertTrue(any("PowerShell" in one.line for one in doctor.items(replace(GOOD, no_powershell=True))))
        self.assertFalse(any("PowerShell" in one.line for one in doctor.items(GOOD)))

    def test_measure_reads_the_detectors(self):
        with mock.patch.object(render, "word_installed", return_value=True), \
             mock.patch.object(render, "libreoffice", return_value=None), \
             mock.patch.object(doctor, "uv_path", return_value="C:/uv/uv.exe"), \
             mock.patch.object(doctor, "_pymupdf_version", return_value="1.26.0"), \
             mock.patch.object(doctor, "_powershell_ok", return_value=True):
            facts = doctor.measure()
        self.assertEqual(facts.python, tuple(sys.version_info[:3]))
        self.assertEqual((facts.pymupdf, facts.uv), ("1.26.0", "C:/uv/uv.exe"))
        self.assertEqual((facts.word, facts.libreoffice, facts.no_powershell), (True, None, False))

    def test_the_command_runs_on_this_machine(self):
        code, out, err = command("doctor")
        self.assertEqual((code, err), (0, ""))
        for name in ("Python ", "PyMuPDF", "uv — ", "Microsoft Word — ", "LibreOffice — ", "Итог: "):
            self.assertIn(name, out)

    def test_the_command_prints_what_the_facts_say(self):
        with mock.patch.object(doctor, "measure", return_value=GOOD):
            code, out, err = command("doctor")
        self.assertEqual((code, err), (0, ""))
        self.assertEqual(out, "Python 3.12.1 — годится (нужно 3.11+)\n"
                              "PyMuPDF 1.26.0 — есть: PDF читается, изображения листов строятся\n"
                              "uv — есть: при первом запуске сам поставит Python 3.11+ и PyMuPDF "
                              "(сеть нужна один раз)\n"
                              "Microsoft Word — есть: листы .docx рендерит Word (эталон для измерений)\n"
                              "LibreOffice — нет: не обязателен; запасной рендер .docx, если нет Word\n"
                              "Итог: всё на месте: .docx и .pdf проверяются полностью.\n")

    def test_the_command_tells_what_to_do_when_the_machine_is_bare(self):
        bare = Facts(python=(3, 12, 1), pymupdf=None, uv=None, word=False,
                     libreoffice=None, no_powershell=False)
        with mock.patch.object(doctor, "measure", return_value=bare):
            code, out, err = command("doctor")
        self.assertEqual((code, err), (0, ""))
        self.assertIn("Замечание: PyMuPDF — нет", out)
        self.assertIn("python -m pip install pymupdf", out)
        self.assertIn("winget install astral-sh.uv", out)
        self.assertIn("проверка .docx возможна только по PDF", out)
        self.assertIn("Итог: листы .docx отрендерить нечем", out)
        self.assertIn("но и PDF не читается без PyMuPDF", out)

    def test_usage_of_the_command(self):
        self.assertIn("gost_review.py doctor", cli.USAGE)
        code, out, err = command("doctor", "--help")
        self.assertEqual((code, err), (0, ""))
        self.assertIn("Ничего не меняет, в интернет не ходит", out)
        code, out, err = command("doctor", "лишнее")
        self.assertEqual(code, 2)
        self.assertTrue(err)


if __name__ == "__main__":
    unittest.main()
