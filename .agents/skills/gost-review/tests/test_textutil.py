"""Shared patterns and text normalisation: what counts as code, as a sign without a value, as a caption."""
import unittest

import tests  # noqa: F401  (puts scripts/ on sys.path)
from gostreview.textutil import (CAPTION_HEAD, SECTION_NUMBERED, TABLE_CONT, TOC_ENTRY, clip, code_shape,
                                 flat, norm, numbers_in, plausible, signs_without_value, squash)

CODE_CASES = (
    ("prev = node", True),
    ("sorted_head: Optional[_Node] = None", True),
    ("swapped = False", True),
    ("i, j = lo, hi", True),
    ("self.first = box", True),
    ("return all( self.items[i - 1].author <= x for i in range(1, len(self)) )", True),
    ('print("=== Бенчмарк двусвязного списка ===")', True),
    ("if n == 0:", True),
    ("N = n % f + 1", True),
    ("The algorithm uses a hash table to store the elements of the list.", False),
    ("The algorithm (see Fig. 1) uses a hash table to store the elements.", False),
    ("where n = 5 is the number of elements and k is the step", False),
    ("https://example.com/path/to/page.html", False),
    ("Цель работы: изучить структуры данных.", False),
    ("Пример: для 10 книг step = 3. После сортировки элемент находится по индексу 6.", False),
    ("Рисунок 1 - Схема алгоритма", False),
    ("e.g. (i.e. the first case)", False),
    ("Москва : Издательство, 2020. - 250 с.", False),
    ("Table 1. Results of the measurement", False),
)

SIGN_CASES = (
    ("знак №", ["№"]),
    ("число процентов: %", ["%"]),
    ("используется знак = для", ["="]),
    ("оператор < обозначает", ["<"]),
    ("Для варианта № 15 необходимо", []),
    ("Лабораторная работа № 2. Структуры", []),
    ("покрытие тестами 100 % строк", []),
    ("в формуле N = n % f + 1 = 21 % 20 + 1", []),
    ("если n ≥ 5, то", []),
    ("где n = len(a)", []),
    ("a < b и c > d", []),
    ("результат равен 5 %", []),
    ("ссылка [12] = 3", []),
    ("x ≈ 3", []),
)


class CodeShape(unittest.TestCase):
    def test_statements_and_prose(self):
        for text, want in CODE_CASES:
            with self.subTest(text=text):
                self.assertEqual(code_shape(text), want)

    def test_too_short_to_tell(self):
        self.assertFalse(code_shape("a ="))
        self.assertFalse(code_shape(""))


class SignsWithoutValue(unittest.TestCase):
    def test_signs_that_stand_alone_and_signs_in_place(self):
        for text, want in SIGN_CASES:
            with self.subTest(text=text):
                self.assertEqual(signs_without_value(text), want)


class Normalisation(unittest.TestCase):
    def test_norm_flattens_dashes_and_spaces(self):
        self.assertEqual(norm("а\u00a0б\tв\nг  д — е\u00adёк"), "а б в г д - еёк")

    def test_squash_keeps_the_dashes(self):
        self.assertEqual(squash("а\u00a0б\nв  г — е\u00adёк"), "а б в г — еёк")

    def test_flat_drops_quotes_and_jo(self):
        self.assertEqual(flat("«Ёжик», “Quotes” 2013–2014"), "ЕЖИК, QUOTES 2013-2014")

    def test_clip_cuts_at_a_word_and_marks_the_cut(self):
        self.assertEqual(clip("Короткий текст", 90), "Короткий текст")
        long = "Съешь же ещё этих мягких французских булок да выпей чаю"
        cut = clip(long, 30)
        self.assertTrue(cut.endswith("…"))
        self.assertLessEqual(len(cut), 31)
        self.assertTrue(long.startswith(cut[:-1]))
        self.assertEqual(clip("слово " * 3 + ",,,, х", 20), "слово слово слово…")

    def test_clip_of_text_without_spaces(self):
        self.assertEqual(clip("а" * 100, 10), "а" * 10 + "…")


class Patterns(unittest.TestCase):
    def caption(self, text):
        m = CAPTION_HEAD.match(text)
        return (m.group("word"), m.group("num"), m.group("rest")) if m else None

    def test_caption_head(self):
        self.assertEqual(self.caption("Рисунок 1 — Схема объекта"), ("Рисунок", "1", " — Схема объекта"))
        self.assertEqual(self.caption("Таблица А.1 — Значения"), ("Таблица", "А.1", " — Значения"))
        self.assertEqual(self.caption("Рис. 3: Схема"), ("Рис", "3", ": Схема"))
        self.assertEqual(self.caption("Рис.3 — Схема"), ("Рис", "3", " — Схема"))

    def test_caption_head_keeps_the_whole_number(self):
        # the dot that closes the number is a separator, «2.5.3» is one number
        self.assertEqual(self.caption("Таблица 2.5. Данные объекта"), ("Таблица", "2.5", ". Данные объекта"))
        self.assertEqual(self.caption("РИСУНОК 4. Блок-схема"), ("РИСУНОК", "4", ". Блок-схема"))
        self.assertEqual(self.caption("Таблица 2.5.3 Данные")[:2], ("Таблица", "2.5.3"))

    def test_caption_head_in_capitals(self):
        self.assertEqual(self.caption("РИСУНОК 1 — СХЕМА ОБЪЕКТА")[:2], ("РИСУНОК", "1"))
        self.assertEqual(self.caption("ТАБЛИЦА 3 – ДАННЫЕ")[:2], ("ТАБЛИЦА", "3"))

    def test_caption_head_ignores_ordinary_text(self):
        self.assertIsNone(CAPTION_HEAD.match("рисунке 1 показана схема"))
        self.assertIsNone(CAPTION_HEAD.match("Данные приведены в таблицу 1."))

    def test_toc_entry(self):
        m = TOC_ENTRY.match("1 Название раздела\t4")
        self.assertEqual((m.group("text"), m.group("leader"), m.group("page")),
                         ("1 Название раздела", "\t", "4"))
        m = TOC_ENTRY.match("Введение........ 12")
        self.assertEqual((m.group("text"), m.group("page")), ("Введение", "12"))
        self.assertIsNone(TOC_ENTRY.match("ВВЕДЕНИЕ"))

    def test_table_continuation(self):
        self.assertEqual(TABLE_CONT.match(flat("Продолжение таблицы 1")).groups(),
                         ("ПРОДОЛЖЕНИЕ", "ТАБЛИЦЫ", "1"))
        self.assertEqual(TABLE_CONT.match(flat("Окончание табл. 3")).group(3), "3")

    def test_section_number_is_plausible(self):
        self.assertEqual(SECTION_NUMBERED.match("1 Название раздела").groups(), ("1", "Название раздела"))
        self.assertTrue(plausible("2.1"))
        self.assertTrue(plausible("1.2.3"))
        self.assertFalse(plausible("2026"))          # a year
        self.assertFalse(plausible("101"))            # a number too large for a section
        self.assertFalse(plausible("01.2"))

    def test_numbers_in_a_reference(self):
        self.assertEqual(numbers_in("1, 3-5"), [1, 3, 4, 5])
        self.assertEqual(numbers_in("10-12, 15"), [10, 11, 12, 15])
        self.assertEqual(numbers_in("7"), [7])
        self.assertEqual(numbers_in("2,4"), [2, 4])


if __name__ == "__main__":
    unittest.main()
