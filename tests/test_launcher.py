import os
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from modfinder_linux.games import game_directory, load_game
from modfinder_linux.launcher import prepare_launch
from modfinder_linux.steam import GameContext
from modfinder_linux.wine_dnd import UNSIGNED_COORDS, bwrap_problem


class LauncherTests(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.root = Path(temporary.name).resolve()
        self.prefix = self.root / "pfx"
        self.prefix.mkdir()
        self.cache = self.root / "cache"
        self.win32u = self.root / "win32u.so"
        self.win32u.write_bytes(b"x" + UNSIGNED_COORDS)
        self.wine = self.root / "wine"
        patcher = patch("modfinder_linux.launcher.validate_for_launch", return_value=[])
        patcher.start()
        self.addCleanup(patcher.stop)

    def prepare(self, bwrap_script: str | None, **kwargs):
        binaries = self.root / "bin"
        binaries.mkdir(exist_ok=True)
        if bwrap_script is not None:
            fake = binaries / "bwrap"
            fake.write_text(f"#!/bin/sh\n{bwrap_script}\n", encoding="utf-8")
            fake.chmod(0o755)
        context = GameContext(
            game=load_game(game_directory() / "rogue-trader.toml"),
            steam_root=self.root,
            library=self.root,
            game_root=self.root,
            compat_data=self.root,
            prefix=self.prefix,
            proton_name="test",
            proton_dir=self.root,
            wine_bin=self.wine,
            win32u_so=self.win32u,
        )
        with patch.dict(os.environ, {"PATH": str(binaries)}):
            return prepare_launch(context, self.root / "app", cache_dir=self.cache, **kwargs)

    def test_working_bwrap_is_used(self):
        result = self.prepare("exit 0")
        self.assertTrue(result.uses_bwrap)
        self.assertIsNone(result.overlay_problem)
        self.assertTrue(result.command[0].endswith("/bwrap"))

    def test_blocked_bwrap_falls_back_to_plain_wine(self):
        result = self.prepare("echo 'setting up uid map: Permission denied' >&2; exit 1")
        self.assertFalse(result.uses_bwrap)
        self.assertEqual(result.command[0], str(self.wine))
        self.assertIn("Permission denied", result.overlay_problem)

    def test_missing_bwrap_falls_back_to_plain_wine(self):
        result = self.prepare(None)
        self.assertEqual(result.command[0], str(self.wine))
        self.assertIn("not installed", result.overlay_problem)

    def test_dry_run_changes_nothing(self):
        result = self.prepare("exit 0", dry_run=True)
        self.assertTrue(result.uses_bwrap)
        self.assertEqual(list(self.prefix.iterdir()), [])
        self.assertFalse(self.cache.exists())

    def test_matches_protons_synchronization_mode(self):
        env = self.prepare(None).env
        self.assertEqual((env["WINEFSYNC"], env["WINEESYNC"]), ("1", "1"))

    def test_unstartable_bwrap_is_reported(self):
        with patch("modfinder_linux.wine_dnd.bwrap_path", return_value=str(self.root / "missing")):
            self.assertIn("could not be started", bwrap_problem())


if __name__ == "__main__":
    unittest.main()
