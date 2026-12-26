import json
import tempfile
import unittest
import zipfile
from pathlib import Path
from unittest.mock import patch

from modfinder_linux.errors import InstallError
from modfinder_linux.games import game_directory, load_game
from modfinder_linux.net import DownloadResult
from modfinder_linux.releases import (
    INSTALL_METADATA,
    _release_directory_name,
    _safe_extract_zip,
    _tag_from_latest_redirect,
    install_modfinder,
)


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


class ExplicitAppDirTests(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.root = Path(temporary.name).resolve()
        self.app = self.root / "app"
        archive = self.root / "release.zip"
        with zipfile.ZipFile(archive, "w") as zf:
            zf.writestr("ModFinder.exe", "new")
            zf.writestr("lib/a.dll", "new")
        for target, value in {
            "latest_release_asset": ("v2", "https://example.invalid/release.zip"),
            "download_file": DownloadResult(archive, "", 0),
        }.items():
            patcher = patch(f"modfinder_linux.releases.{target}", return_value=value)
            setattr(self, target, patcher.start())
            self.addCleanup(patcher.stop)

    def install(self, **kwargs):
        game = load_game(game_directory() / "rogue-trader.toml")
        return install_modfinder(game, self.root / "cache", explicit_app_dir=self.app, **kwargs)

    def test_overwritten_files_are_backed_up(self):
        (self.app / "lib").mkdir(parents=True)
        (self.app / "ModFinder.exe").write_text("old")
        (self.app / "lib" / "a.dll").write_text("old")
        (self.app / "mine.txt").write_text("keep")
        result = self.install()
        self.assertEqual((self.app / "ModFinder.exe").read_text(), "new")
        self.assertEqual((self.app / "mine.txt").read_text(), "keep")
        self.assertEqual((result.backup / "ModFinder.exe").read_text(), "old")
        self.assertEqual((result.backup / "lib" / "a.dll").read_text(), "old")
        self.assertFalse((result.backup / "mine.txt").exists())
        self.assertEqual(json.loads((self.app / INSTALL_METADATA).read_text())["tag"], "v2")

        self.assertIsNone(self.install().backup)
        self.assertEqual(self.download_file.call_count, 1)
        self.assertIsNotNone(self.install(force=True).backup)

    def test_unrelated_directory_is_refused(self):
        self.app.mkdir()
        (self.app / "document.txt").write_text("keep")
        with self.assertRaises(InstallError):
            self.install()
        self.assertEqual([p.name for p in self.app.iterdir()], ["document.txt"])

    def test_new_directory_needs_no_backup(self):
        self.assertIsNone(self.install().backup)
        self.assertTrue((self.app / "ModFinder.exe").is_file())


if __name__ == "__main__":
    unittest.main()
