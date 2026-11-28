"""The rule book: every rule carries all a finding needs, the reference file is what the code writes,
and the kinds of the work are described the same way in the code and in the specification."""
import re
import unittest
from pathlib import Path

import tests  # noqa: F401  (puts scripts/ on sys.path)
from gostreview import cli
from gostreview.rules_meta import GEN, GROUPS, M, R, RULES, T, U, WORD_FEATURES, rules_markdown
from gostreview.spec import KIND_LABELS, kind_spec, kinds_markdown, load, placeholders
from gostreview.textutil import STRUCT_TITLES

SPEC = load()
REFERENCES = Path(__file__).resolve().parent.parent / "references"
GOSTS = ("ГОСТ 7.32-2017", "ГОСТ Р 2.105-2019", "ГОСТ Р 7.0.100-2018")


class RuleBook(unittest.TestCase):
    def test_every_rule_is_complete(self):
        groups = {code for code, _title in GROUPS}
        self.assertEqual(len(RULES), 121)
        for rid, rule in RULES.items():
            with self.subTest(rule=rid):
                self.assertEqual(rid.split("-")[0], rule["group"])
                self.assertIn(rule["group"], groups)
                self.assertIn(rule["sev"], ("major", "minor"))
                self.assertIn(rule["layers"], ("*", "docx", "pdf"))
                for key in ("title", "req", "fix"):
                    self.assertTrue(rule[key].strip(), key)
                self.assertTrue(rule["src"], "the rule names where it comes from")
                for source in rule["src"]:
                    self.assertTrue(source.startswith(GOSTS + (U, T, R, M, GEN)), source)

    def test_rule_ids_are_numbered_without_gaps(self):
        by_group: dict[str, list[int]] = {}
        for rid in RULES:
            group, number = rid.split("-")
            by_group.setdefault(group, []).append(int(number))
        for group, numbers in by_group.items():
            self.assertEqual(numbers, list(range(1, len(numbers) + 1)), group)

    def test_every_rule_stands_in_the_table_with_its_source(self):
        text = rules_markdown(SPEC)
        for code, title in GROUPS:
            self.assertIn(f"## {code}. {title}", text)
        for rid, rule in RULES.items():
            row = next((line for line in text.splitlines() if line.startswith(f"| {rid} |")), "")
            self.assertTrue(row, rid)
            self.assertIn("грубое" if rule["sev"] == "major" else "мелкое", row)
            for cell in (rule["title"], rule["req"], "; ".join(rule["src"])):
                self.assertIn(cell.replace("|", "/"), row)

    def test_the_reference_file_is_what_the_code_writes(self):
        on_disk = (REFERENCES / "rules.md").read_text(encoding="utf-8").replace("\r\n", "\n")
        self.assertEqual(on_disk.strip(), rules_markdown().strip())

    def test_the_rules_that_disagree_with_a_source_say_so(self):
        notes = [(rid, rule["note"]) for rid, rule in RULES.items() if rule["note"]]
        self.assertTrue(notes)
        text = rules_markdown(SPEC)
        for rid, note in notes:
            self.assertIn(f"- **{rid}**: {note}", text)

    def test_the_word_features_are_numbered_once_each(self):
        ids = [code for code, _title in WORD_FEATURES]
        self.assertEqual(ids, [f"W-{n:02d}" for n in range(1, len(ids) + 1)])


class Kinds(unittest.TestCase):
    def test_the_kinds_of_the_command_are_the_kinds_of_the_specification(self):
        self.assertEqual(tuple(SPEC["kinds"]), tuple(name for name, _label in KIND_LABELS))
        self.assertEqual(set(SPEC["kinds"]), set(cli.KINDS))

    def test_every_kind_says_how_it_is_checked(self):
        for kind, spec in SPEC["kinds"].items():
            with self.subTest(kind=kind):
                self.assertIn(spec["label"].lower(), kind_spec(SPEC, kind)["label"].lower())
                self.assertIn(spec["toc"], ("always", "if_long"))
                self.assertIn(spec["sources"], ("major", "minor"))
                self.assertIsInstance(spec["assignment"], bool)
                self.assertTrue(spec["detect"] and spec["title"]["work_type"] and spec["title"]["lines"])
                for key in ("required_parts", "optional_parts"):
                    self.assertTrue(all(part in STRUCT_TITLES for part in spec[key]), key)
                if spec["toc"] == "if_long":
                    self.assertIn(spec["toc_missing"], ("major", "minor"))
                    self.assertEqual(spec["new_page"]["sev"], "minor")
                    self.assertGreaterEqual(spec["new_page"]["min_pages"], 2)

    def test_the_table_of_differences_names_every_kind_and_rule(self):
        text = kinds_markdown(SPEC)
        for _name, label in KIND_LABELS:
            self.assertIn(label, text)
        for rule in ("ST-01", "ST-02", "ST-03", "ST-05", "HD-01", "HD-02", "HD-03", "HD-11"):
            self.assertIn(rule, text)
        self.assertIn(f"от {SPEC['toc_min_pages']} страниц", text)
        # the heading row and seven rules
        self.assertEqual(len([line for line in text.splitlines() if line.startswith("| ")]), 8)

    def test_placeholders_are_regular_expressions_with_a_comment(self):
        found = placeholders(SPEC)
        self.assertTrue(found)
        for pattern, comment in found:
            self.assertTrue(comment.strip())
            self.assertEqual(pattern.flags & re.MULTILINE, 0)


if __name__ == "__main__":
    unittest.main()
