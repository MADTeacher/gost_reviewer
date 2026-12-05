"""Signs typed in the text: what the search finds, how it is said, and what it leaves alone.
Nothing here decides whether a place is a fault — only that it is found with its quote."""
import unittest

import tests  # noqa: F401  (puts scripts/ on sys.path)
from gostreview import traces
from gostreview.textutil import edge
from gostreview.traces import across, describe, found

DOUBLE = "В конце  строки  два пробела, а здесь один."


class Found(unittest.TestCase):
    def kinds(self, text: str) -> list[str]:
        return [name for name, _quote in found(text)]

    def test_clean_text_is_left_alone(self):
        for text in ("Цель работы — построение модели. Значение равно 10 мм, что меньше 20 %.",
                     "См. [12, с. 45] и № 7. Знак равенства: x = y + 2, если a < b и c ≥ d.",
                     "И. И. Иванов, А. Б. Сидоров. Значение x = -5 при y ≥ 3 и f(-5) = 0.",
                     "Величина 5 % больше 3 %. CPU и ГПУ работают вместе."):
            self.assertEqual(found(text), [], text)

    def test_double_space_and_its_quote_with_visible_spaces(self):
        places = found(DOUBLE)
        self.assertEqual(self.kinds(DOUBLE), ["двойной пробел", "двойной пробел"])
        self.assertEqual(places[0][1], "В␣конце␣␣строки␣␣дв…")
        self.assertEqual(places[1][1], "…нце␣␣строки␣␣два␣пробел…")
        self.assertNotIn("  ", "".join(q for _n, q in places))      # the spaces are shown as signs

    def test_space_before_a_sign_and_a_hyphen_between_words(self):
        self.assertEqual(self.kinds("Значение равно 10 ,что меньше"), ["пробел перед знаком"])
        self.assertEqual(self.kinds("Значение равно 10 , что меньше"), ["пробел перед знаком"])
        self.assertEqual(found("Значение равно 10 ,что меньше"),
                         [("пробел перед знаком", "…ие равно 10 ,что меньше")])
        self.assertEqual(self.kinds("Санкт - Петербург"), ["дефис между словами"])
        self.assertEqual(self.kinds("Санкт-Петербург и значение 10, что меньше"), [])

    def test_a_latin_letter_inside_a_russian_word(self):
        self.assertEqual(found("В слово Cо вставлена латинская буква"),
                         [("латинская буква в русском слове", "Cо")])
        self.assertEqual(found("CPU и ГПУ работают вместе"), [])      # two words, each of one alphabet
        self.assertEqual(found("Величина Xср равна пяти"),
                         [("латинская буква в русском слове", "Xср")])

    def test_an_english_word_or_a_product_name_is_not_a_russian_word(self):
        # «Оbsidian» begins with a Cyrillic О (U+041E) — mostly Latin, so it is left alone
        self.assertEqual(found("Заметки ведутся в Оbsidian"), [])
        self.assertEqual(found("Термины CPU, GPU и SaaS не переводят"), [])
        self.assertEqual(found("Слово machine learning оставили как есть"), [])

    def test_signs_without_what_belongs_to_them(self):
        self.assertEqual(self.kinds("Документ № без числа и 50 % текста"), ["знак без значения"])
        self.assertEqual(self.kinds("Сравнение a >"), ["знак без значения"])      # nothing on the right
        self.assertEqual(self.kinds("Сравнение a < b верно, а с > d тоже"), [])
        self.assertEqual(self.kinds("Знак > означает «больше»"), [])        # the sign is spoken of
        self.assertEqual(self.kinds("Ссылка [12] в квадратных скобках"), [])

    def test_a_space_before_a_minus(self):
        self.assertEqual(self.kinds("Значение равно -5 единицам"), ["знак минус перед числом"])
        self.assertEqual(self.kinds("Температура -20 градусов"), ["знак минус перед числом"])
        self.assertEqual(self.kinds("Значение x = -5 и f(-5) = 0"), [])      # the sign is the number's own

    def test_tabulation_and_the_words_of_a_broken_field(self):
        self.assertEqual(self.kinds("Иванов\tИван\tИванович"), ["табуляция внутри строки"] * 2)
        self.assertIn("⇥", found("Иванов\tИван")[0][1])
        self.assertEqual(self.kinds("Ошибка! Источник ссылки не найден."), ["надпись поля об ошибке"])
        self.assertEqual(self.kinds("TOC \\o \"1-3\" набрано как { TOC \\o }"), ["видимый код поля"])
        self.assertEqual(self.kinds("Значение равно ???"), ["строка из знаков вопроса"])

    def test_the_leftovers_of_the_template(self):
        kinds = self.kinds("ТЕКСТ ВВЕДЕНИЯ. ТЕКСТ ВВЕДЕНИЯ")
        self.assertIn("текст шаблона", kinds)
        self.assertEqual(found("Работа выполнена в 20__ году"),
                         [("заглушка шаблона: год", "20__")])
        self.assertIn("заглушка шаблона: название", self.kinds("Название рисунка"))

    def test_describe_groups_and_counts(self):
        line = describe(found(DOUBLE + " " + "Санкт - Петербург"))
        self.assertEqual(line, "двойной пробел (2): «В␣конце␣␣строки␣␣дв…», «…нце␣␣строки␣␣два␣пробел…»; "
                               "дефис между словами: «…один. Санкт - Петербург»")
        self.assertEqual(describe(found("10 ,что")), "пробел перед знаком: «10 ,что»")
        self.assertEqual(describe([]), "")
        thrice = "а  б в  г д  е ж  з"
        self.assertEqual(describe(found(thrice), quotes=2).count("«"), 2)      # no more than asked
        self.assertIn("(4)", describe(found(thrice), quotes=2))


class Across(unittest.TestCase):
    def test_a_unit_torn_from_its_number_by_the_end_of_a_line(self):
        self.assertEqual(across(["значение равно 10", "мм, что меньше", "предельного."]),
                         [(0, "равно 10", "мм, что меньше")])        # the long line is cut at a word
        self.assertEqual(across(["значение равно 10 мм,", "что меньше"]), [])
        self.assertEqual(across(["значение равно", "10 мм, что меньше"]), [])
        self.assertEqual(across(["длина — 5", "м провода"]), [(0, "длина — 5", "м провода")])
        self.assertEqual(across(["значение 10", "минут спустя"]), [])
        self.assertEqual(across(["значение 50", "% текста"]), [(0, "значение 50", "% текста")])
        # the quote of a long line is cut at whole words
        long = "Длина детали составляет 50"
        self.assertEqual(across([long, "мм, а ширина 20 детали"]),
                         [(0, "составляет 50", "мм, а ширина")])
        self.assertEqual(edge("равно 10", 40, "right"), "равно 10")
        self.assertEqual(edge("двенадцать сантиметров", 7, "left"), "двенадц")   # the first word itself

    def test_a_word_beginning_with_the_letters_of_a_unit_is_not_a_unit(self):
        self.assertEqual(across(["значение 12", "метров в секунду"]), [])
        self.assertEqual(across(["значение 12", "ммов"]), [])
        self.assertEqual(across(["скорость 5", "м/с допустима"]), [(0, "скорость 5", "м/с допустима")])
        # «с» and «в» are prepositions as long as something follows them on the line
        self.assertEqual(across(["прошло 5", "с начала"]), [])
        self.assertEqual(across(["прошло 5", "с начала отсчёта"]), [])
        self.assertEqual(across(["напряжение 12", "В цепи"]), [(0, "напряжение 12", "В цепи")])


class Named(unittest.TestCase):
    def test_every_find_has_a_name_of_its_own(self):
        self.assertEqual(len(set(traces.NAMES.values())), len(traces.NAMES))


if __name__ == "__main__":
    unittest.main()
