import json
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace

from modfinder_linux.errors import InstallError
from modfinder_linux.settings import prepare_modfinder_settings


class SettingsTests(unittest.TestCase):
    def test_prepares_path_and_preserves_api_key(self):
        with tempfile.TemporaryDirectory() as temporary:
            path = Path(temporary) / "Settings.json"
            path.write_text(json.dumps({"NexusApiKeyBytes": [1, 2, 3], "RTPath": "manual"}), encoding="utf-8")
            game = SimpleNamespace(auto_path_key="AutoRTPath", manual_path_key="RTPath")
            context = SimpleNamespace(
                modfinder_settings_file=path,
                windows_game_path=r"S:\steamapps\common\Warhammer 40,000 Rogue Trader",
                game=game,
            )
            returned, changed = prepare_modfinder_settings(context)
            self.assertEqual(returned, path)
            self.assertTrue(changed)
            data = json.loads(path.read_text(encoding="utf-8"))
            self.assertEqual(data["AutoRTPath"], r"S:\steamapps\common\Warhammer 40,000 Rogue Trader")
            self.assertEqual(data["RTPath"], "manual")
            self.assertEqual(data["NexusApiKeyBytes"], [1, 2, 3])

    def test_malformed_existing_settings_are_not_overwritten(self):
        with tempfile.TemporaryDirectory() as temporary:
            path = Path(temporary) / "Settings.json"
            path.write_text("not json", encoding="utf-8")
            game = SimpleNamespace(auto_path_key="AutoRTPath", manual_path_key="RTPath")
            context = SimpleNamespace(
                modfinder_settings_file=path,
                windows_game_path=r"S:\game",
                game=game,
            )
            with self.assertRaises(InstallError):
                prepare_modfinder_settings(context)
            self.assertEqual(path.read_text(encoding="utf-8"), "not json")

    def test_unexpected_json_format_is_not_overwritten(self):
        with tempfile.TemporaryDirectory() as temporary:
            path = Path(temporary) / "Settings.json"
            path.write_text('["user data"]', encoding="utf-8")
            context = SimpleNamespace(
                modfinder_settings_file=path,
                windows_game_path=r"S:\game",
                game=SimpleNamespace(auto_path_key="AutoRTPath", manual_path_key="RTPath"),
            )
            with self.assertRaises(InstallError):
                prepare_modfinder_settings(context)
            self.assertEqual(path.read_text(encoding="utf-8"), '["user data"]')
            self.assertEqual(list(Path(temporary).iterdir()), [path])


if __name__ == "__main__":
    unittest.main()
