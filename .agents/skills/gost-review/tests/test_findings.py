"""Findings: how a finding remembers its place, what is a listing and not a table, helpers of the report."""
import unittest

import tests  # noqa: F401  (puts scripts/ on sys.path)
from gostreview.findings import (Findings, _is_listing, effective_indent, line_multiple, listing, num, plural)
from gostreview.model import Block, Seg
from gostreview.textutil import is_mono

CODE = ("def push(self, value):", "    self._data[self._size] = value", "    self._size += 1",
        "if self._size == 0:", "    raise IndexError('stack is empty')", "return self._data[self._size - 1]")
WORDS = ("Параметр", "Значение", "Скорость", "10", "Ускорение", "20", "Путь", "30", "Время", "5")


def boxed(lines, font=None, rows=None, cols=1, filled=None):
    """A table record with one text line per row, as the DOCX reader describes a bordered box."""
    blocks = [Block(n, line, [Seg(line, font=font)], in_table=True, kind="cell") for n, line in enumerate(lines)]
    record = {"first_block": 0, "last_block": len(blocks) - 1, "rows": rows or len(blocks), "cols": cols,
              "filled": filled}
    return blocks, record


class IsListing(unittest.TestCase):
    def test_box_of_program_text_in_a_monospaced_face(self):
        blocks, record = boxed(CODE, font="Consolas")
        self.assertTrue(_is_listing(blocks, None, record))

    def test_box_of_program_text_in_an_ordinary_face(self):
        blocks, record = boxed(CODE)
        self.assertTrue(_is_listing(blocks, None, record))

    def test_table_with_numbers_and_words(self):
        blocks, record = boxed(WORDS, cols=2, filled=10)
        self.assertFalse(_is_listing(blocks, None, record))

    def test_table_of_russian_prose(self):
        blocks, record = boxed([("Модель опирается на понятие состояния объекта и переходов между ними. " * 3)] * 5,
                               cols=1, filled=5)
        self.assertFalse(_is_listing(blocks, None, record))

    def test_box_under_the_word_listing(self):
        blocks, record = boxed(WORDS, cols=2, filled=10)
        head = Block(50, "Листинг 1 — Текст программы")
        self.assertTrue(_is_listing(blocks, head, record))

    def test_nothing_inside(self):
        self.assertFalse(_is_listing([], None, {"rows": 0, "cols": 0}))


class Helpers(unittest.TestCase):
    def test_listing_joins_and_counts_the_rest(self):
        self.assertEqual(listing([1, 2, 3]), "1, 2, 3")
        self.assertEqual(listing(range(1, 9)), "1, 2, 3, 4, 5, 6 и ещё 2")
        self.assertEqual(listing([3, 1, 2], fmt=lambda n: f"№{n}"), "№3, №1, №2")

    def test_plural(self):
        word = lambda n: plural(n, "страница", "страницы", "страниц")  # noqa: E731
        self.assertEqual([word(n) for n in (1, 2, 5, 11, 21, 22, 25)], ["страница", "страницы", "страниц",
                                                                      "страниц", "страница", "страницы", "страниц"])

    def test_num_prints_a_decimal_comma(self):
        self.assertEqual(num(1.5), "1,5")
        self.assertEqual(num(2.0), "2")
        self.assertEqual(num(0.5, 1), "0,5")

    def test_indent_and_spacing_of_a_block(self):
        block = Block(0, "текст")
        block.first_cm, block.left_cm = -1.25, 2.5          # a hanging indent
        self.assertEqual(effective_indent(block), 1.25)
        self.assertIsNone(line_multiple(block))
        block.line = 1.5
        self.assertEqual(line_multiple(block), 1.5)

    def test_mono_faces(self):
        self.assertTrue(is_mono("Courier New"))
        self.assertTrue(is_mono("Consolas"))
        self.assertFalse(is_mono("Times New Roman"))


class Findings_(unittest.TestCase):
    def block(self, idx=0, page=3, path=None, exact=False):
        block = Block(idx, "Цель работы — построение модели объекта.", page=page)
        block.path, block.page_exact = path, exact
        return block

    def test_finding_takes_its_place_from_the_block(self):
        find = Findings()
        item = find.add("FT-01", "Основной текст набран шрифтом Arial.", block=self.block(path="введение"))
        self.assertEqual((item.where, item.page, item.page_exact, item.quote),
                         ("с. 3, введение", 3, False, "Цель работы — построение модели объекта."))

    def test_page_of_a_block_is_marked_exact_only_when_it_is(self):
        find = Findings()
        self.assertTrue(find.add("FT-01", "текст", block=self.block(exact=True)).page_exact)
        self.assertFalse(find.add("FT-01", "текст", block=self.block(exact=False)).page_exact)

    def test_a_document_whose_pages_are_all_real(self):
        find = Findings(exact_pages=True)
        self.assertTrue(find.add("PG-05", "Пустые страницы.", page=7).page_exact)
        self.assertFalse(Findings().add("PG-05", "Пустые страницы.", page=7).page_exact)

    def test_weight_of_the_rule_unless_the_check_says_otherwise(self):
        from gostreview.rules_meta import RULES
        find = Findings()
        self.assertEqual(find.add("FT-01", "текст").severity, RULES["FT-01"]["sev"])
        self.assertEqual(RULES["FT-01"]["sev"], "major")
        self.assertEqual(find.add("FT-01", "текст", sev="minor").severity, "minor")

    def test_repeats_are_dropped(self):
        find = Findings()
        block = self.block()
        find.add("TYP-01", "Двойные пробелы.", block=block)
        find.add("TYP-01", "Двойные пробелы.", block=block)
        find.add("TYP-02", "Пробел перед запятой.", block=block)
        self.assertEqual(len(find.items), 3)
        self.assertEqual(len(find.unique()), 2)
        self.assertEqual(sorted(find.by_rule()), ["TYP-01", "TYP-02"])

    def test_two_remarks_about_one_place_are_both_kept(self):
        """The title sheet and the assignment sheet begin with the same lines: the remark about
        the assignment is not a repeat of the remark about the title sheet."""
        find = Findings()
        block = self.block()
        find.add("TTL-02", "На титульном листе нет строк бланка: ДОПУСТИТЬ К ЗАЩИТЕ.", block=block)
        find.add("TTL-02", "В задании нет строк бланка: УТВЕРЖДАЮ.", block=block)
        self.assertEqual([item.message for item in find.unique()],
                         ["На титульном листе нет строк бланка: ДОПУСТИТЬ К ЗАЩИТЕ.",
                          "В задании нет строк бланка: УТВЕРЖДАЮ."])

    def test_what_was_not_checked(self):
        find = Findings()
        find.skip("HD-16", "только с --strict")
        find.skip("HD-16", "другая причина")
        self.assertEqual(find.unchecked, {"HD-16": "только с --strict"})


if __name__ == "__main__":
    unittest.main()
