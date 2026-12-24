import tempfile
import unittest
import zipfile
from pathlib import Path

from modfinder_linux.errors import InstallError
from modfinder_linux.releases import _release_directory_name, _safe_extract_zip, _tag_from_latest_redirect


class ReleaseExtractionTests(unittest.TestCase):
    def test_zip_slip_is_rejected(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            archive = root / "bad.zip"
            with zipfile.ZipFile(archive, "w") as zf:
                zf.writestr("../evil.txt", "bad")
            with self.assertRaises(InstallError):
                _safe_extract_zip(archive, root / "out")
            self.assertFalse((root / "evil.txt").exists())

    def test_normal_archive_extracts(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            archive = root / "good.zip"
            with zipfile.ZipFile(archive, "w") as zf:
                zf.writestr("ModFinder.exe", "exe")
                zf.writestr("nested/file.txt", "content")
            destination = root / "out"
            _safe_extract_zip(archive, destination)
            self.assertEqual((destination / "ModFinder.exe").read_text(), "exe")
            self.assertEqual((destination / "nested" / "file.txt").read_text(), "content")

    def test_latest_release_tag_redirect_parsing(self):
        self.assertEqual(
            _tag_from_latest_redirect("https://github.com/example/repo/releases/tag/v1.6.3"),
            "v1.6.3",
        )
        self.assertIsNone(_tag_from_latest_redirect("https://github.com/example/repo/releases"))

    def test_release_directory_name_rejects_traversal(self):
        self.assertEqual(_release_directory_name("v1.6.3"), "v1.6.3")
        self.assertEqual(_release_directory_name("feature/test"), "feature__test")
        for bad in ("../x", "x/../y", r"x\\y", "", "."):
            with self.assertRaises(InstallError, msg=bad):
                _release_directory_name(bad)


if __name__ == "__main__":
    unittest.main()
