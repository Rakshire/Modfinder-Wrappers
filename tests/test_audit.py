import json
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace

from modfinder_linux.audit import audit_game, fix_name_mismatches


def write_umm_info(directory: Path, mod_id: str) -> None:
    directory.mkdir(parents=True)
    (directory / "Info.json").write_text(json.dumps({"Id": mod_id, "Version": "1.0"}), encoding="utf-8")


class AuditTests(unittest.TestCase):
    def context(self, root: Path):
        return SimpleNamespace(
            umm_mods=root / "umm",
            owlcat_mods=root / "owlcat",
        )

    def test_matching_directory_is_clean(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            write_umm_info(root / "umm" / "ToyBox", "ToyBox")
            report = audit_game(self.context(root))
            self.assertTrue(report.ok)
            self.assertEqual(report.umm_mods_scanned, 1)

    def test_mismatch_can_be_fixed(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            write_umm_info(root / "umm" / "0Toybox0", "0ToyBox0")
            report = audit_game(self.context(root))
            self.assertEqual(len(report.warnings), 1)
            actions = fix_name_mismatches(report)
            self.assertEqual(len(actions), 1)
            self.assertTrue((root / "umm" / "0ToyBox0").is_dir())
            self.assertFalse((root / "umm" / "0Toybox0").exists())
            self.assertTrue(audit_game(self.context(root)).ok)

    def test_duplicate_ids_are_errors_and_not_fixed(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            write_umm_info(root / "umm" / "OldName", "SameMod")
            write_umm_info(root / "umm" / "SameMod", "SameMod")
            report = audit_game(self.context(root))
            self.assertTrue(report.errors)
            actions = fix_name_mismatches(report)
            self.assertEqual(actions, [])
            self.assertTrue((root / "umm" / "OldName").is_dir())

    def test_path_separators_in_ids_are_invalid(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            write_umm_info(root / "umm" / "Bad", "../Escape")
            report = audit_game(self.context(root))
            self.assertTrue(any(f.kind == "umm-invalid-manifest" for f in report.findings))

    def test_case_only_duplicate_ids_are_errors(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            write_umm_info(root / "umm" / "0Toybox0", "0ToyBox0")
            write_umm_info(root / "umm" / "0ToyBox0", "0ToyBox0")
            report = audit_game(self.context(root))
            self.assertTrue(any(f.kind == "umm-duplicate-id" for f in report.errors))
            self.assertEqual(fix_name_mismatches(report), [])
            self.assertTrue((root / "umm" / "0Toybox0").is_dir())


if __name__ == "__main__":
    unittest.main()
