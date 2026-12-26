import os
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from modfinder_linux.desktop import _desktop_argument, write_desktop_entry
from modfinder_linux.games import game_directory, load_game


class DesktopTests(unittest.TestCase):
    def test_writes_desktop_entry_and_icon_under_xdg_data(self):
        with tempfile.TemporaryDirectory() as temporary:
            xdg = Path(temporary) / "xdg"
            with patch.dict(os.environ, {"XDG_DATA_HOME": str(xdg)}):
                game = load_game(game_directory() / "rogue-trader.toml")
                result = write_desktop_entry(game, Path("/tmp/example entry/modfinder-linux"))
            content = result.desktop_file.read_text(encoding="utf-8")
            self.assertIn('Exec="/tmp/example entry/modfinder-linux" run rogue-trader', content)
            self.assertIn("Icon=owlcat-modfinder-rogue-trader", content)
            self.assertTrue(result.icon_file.is_file())
            self.assertEqual(
                result.desktop_file,
                xdg / "applications" / "owlcat-modfinder-rogue-trader.desktop",
            )

    def test_explicit_app_dir_is_encoded_in_exec(self):
        with tempfile.TemporaryDirectory() as temporary:
            xdg = Path(temporary) / "xdg"
            with patch.dict(os.environ, {"XDG_DATA_HOME": str(xdg)}):
                game = load_game(game_directory() / "rogue-trader.toml")
                result = write_desktop_entry(
                    game,
                    Path("/opt/modfinder-linux"),
                    ["run", game.id, "--app-dir", "/opt/custom modfinder"],
                )
            content = result.desktop_file.read_text(encoding="utf-8")
            self.assertIn('Exec=/opt/modfinder-linux run rogue-trader --app-dir "/opt/custom modfinder"', content)

    def test_special_characters_are_escaped(self):
        self.assertEqual(_desktop_argument("/a$b`c"), r'"/a\\$b\\`c"')
        self.assertEqual(_desktop_argument('/a"b\\c'), r'"/a\\"b\\\\c"')
        self.assertEqual(_desktop_argument("/100% x"), '"/100%% x"')
        with self.assertRaises(ValueError):
            _desktop_argument("/a\nb")

    def test_entry_with_special_characters_validates(self):
        with tempfile.TemporaryDirectory() as temporary:
            with patch.dict(os.environ, {"XDG_DATA_HOME": str(Path(temporary) / "xdg")}):
                game = load_game(game_directory() / "rogue-trader.toml")
                write_desktop_entry(game, Path("/tmp/a$b`c \"d\" \\e/modfinder-linux"))


if __name__ == "__main__":
    unittest.main()
