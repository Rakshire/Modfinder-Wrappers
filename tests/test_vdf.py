import unittest

from modfinder_linux.vdf import find_key_ci, get_ci, loads


class VDFTests(unittest.TestCase):
    def test_nested_empty_strings_and_comments(self):
        data = loads('''"root"
{
  "path" "/tmp/example" // trailing comment
  "label" ""
  "nested"
  {
    "value" "1"
  }
}
''')
        root = data["root"]
        self.assertEqual(root["path"], "/tmp/example")
        self.assertEqual(root["label"], "")
        self.assertEqual(root["nested"]["value"], "1")

    def test_duplicate_keys_become_lists(self):
        data = loads('"root" { "item" "one" "item" "two" }')
        self.assertEqual(data["root"]["item"], ["one", "two"])

    def test_case_insensitive_helpers(self):
        data = {"Outer": {"CompatToolMapping": {"0": {"name": "tool"}}}}
        self.assertEqual(get_ci(data, "outer"), {"CompatToolMapping": {"0": {"name": "tool"}}})
        self.assertEqual(find_key_ci(data, "compattoolmapping"), {"0": {"name": "tool"}})

    def test_quoted_braces_are_values(self):
        self.assertEqual(loads('"root" { "label" "{" "other" "}" }')["root"], {"label": "{", "other": "}"})


if __name__ == "__main__":
    unittest.main()
