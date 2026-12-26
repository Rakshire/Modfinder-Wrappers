import os
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from modfinder_linux.config import UserConfig
from modfinder_linux.games import game_directory, load_game
from modfinder_linux.steam import _official_proton_names, discover_libraries, resolve_game_context



def make_proton(root: Path, files: str = "files") -> Path:
    (root / files / "bin").mkdir(parents=True)
    (root / files / "bin" / "wine").write_text("#!/bin/sh\n", encoding="utf-8")
    return root


class ProtonSelectionTests(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.steam = Path(temporary.name).resolve() / "Steam"
        self.common = self.steam / "steamapps" / "common"
        self.compat = self.steam / "steamapps" / "compatdata" / "2186680"
        self.compat.mkdir(parents=True)
        (self.common / "Warhammer 40,000 Rogue Trader").mkdir(parents=True)
        (self.steam / "config").mkdir()

    def resolve(self, **mapping):
        entries = " ".join(f'"{key.lstrip("_")}" {{ "name" "{name}" }}' for key, name in mapping.items())
        (self.steam / "config" / "config.vdf").write_text(
            f'"InstallConfigStore" {{ "CompatToolMapping" {{ {entries} }} }}', encoding="utf-8"
        )
        environment = {key: value for key, value in os.environ.items() if key != "PROTON_DIR"}
        environment["STEAM_ROOT"] = str(self.steam)
        with patch.dict(os.environ, environment, clear=True):
            game = load_game(game_directory() / "rogue-trader.toml")
            return resolve_game_context(game, user_config=UserConfig(path=self.steam / "none.toml"))

    def record_last_used(self, proton: Path, files: str = "files"):
        (self.compat / "config_info").write_text(
            f"11.0-100\n{proton}/{files}/share/fonts/\n{proton}/{files}/lib/\n1794535548.0\nTrue\n",
            encoding="utf-8",
        )

    def test_official_directory_names(self):
        for directory, name in {
            "Proton - Experimental": "proton_experimental",
            "Proton Hotfix": "proton_hotfix",
            "Proton 9.0 (Beta)": "proton_9",
            "Proton 10.0": "proton_10",
            "Proton 5.13": "proton_513",
            "Proton 6.3": "proton_63",
        }.items():
            self.assertIn(name, _official_proton_names(directory))
        self.assertNotIn("proton_5", _official_proton_names("Proton 5.13"))
        self.assertEqual(_official_proton_names("Proton EasyAntiCheat Runtime"), ())

    def test_official_proton_without_manifest_is_found(self):
        proton = make_proton(self.common / "Proton - Experimental")
        context = self.resolve(_2186680="proton_experimental")
        self.assertIsNone(context.proton_error)
        self.assertEqual(context.proton_dir, proton)

    def test_64_bit_wine_is_preferred_in_older_builds(self):
        proton = make_proton(self.common / "Proton 10.0")
        (proton / "files" / "bin" / "wine64").write_text("#!/bin/sh\n", encoding="utf-8")
        self.assertEqual(self.resolve(_2186680="proton_10").wine_bin, proton / "files" / "bin" / "wine64")

    def test_last_used_proton_is_found_without_a_mapping(self):
        proton = make_proton(self.common / "Proton 8.0", "dist")
        self.record_last_used(proton, "dist")
        context = self.resolve()
        self.assertIsNone(context.proton_error)
        self.assertEqual(context.proton_dir, proton)

    def test_per_game_choice_then_last_used_then_global_default(self):
        chosen = make_proton(self.common / "Proton 10.0")
        used = make_proton(self.common / "Proton 9.0 (Beta)")
        default = make_proton(self.common / "Proton - Experimental")
        self.record_last_used(used)
        self.assertEqual(self.resolve(_2186680="proton_10", _0="proton_experimental").proton_dir, chosen)
        self.assertEqual(self.resolve(_0="proton_experimental").proton_dir, used)
        (self.compat / "config_info").unlink()
        self.assertEqual(self.resolve(_0="proton_experimental").proton_dir, default)

    def test_removed_last_used_proton_is_reported(self):
        self.record_last_used(self.common / "Proton 9.0 (Beta)")
        self.assertIn("Could not determine", self.resolve().proton_error)
        self.assertIn("proton_9", self.resolve(_2186680="proton_9").proton_error)


class SteamDiscoveryTests(unittest.TestCase):
    def test_discovers_game_and_custom_proton(self):
        with tempfile.TemporaryDirectory() as temporary:
            base = Path(temporary)
            steam = base / "Steam"
            library = base / "GameLibrary"
            for path in (steam / "steamapps", library / "steamapps"):
                path.mkdir(parents=True)
            (steam / "steamapps" / "libraryfolders.vdf").write_text(
                f'''"libraryfolders"
{{
  "0" {{ "path" "{steam}" "label" "" }}
  "1" {{ "path" "{library}" "label" "" }}
}}
''',
                encoding="utf-8",
            )
            (steam / "config").mkdir()
            (steam / "config" / "config.vdf").write_text(
                '''"InstallConfigStore"
{
  "Software"
  {
    "Valve"
    {
      "Steam"
      {
        "CompatToolMapping"
        {
          "2186680" { "name" "TestProton" "config" "" "priority" "250" }
        }
      }
    }
  }
}
''',
                encoding="utf-8",
            )
            (library / "steamapps" / "appmanifest_2186680.acf").write_text(
                '''"AppState"
{
  "appid" "2186680"
  "installdir" "Warhammer 40,000 Rogue Trader"
}
''',
                encoding="utf-8",
            )
            game_root = library / "steamapps" / "common" / "Warhammer 40,000 Rogue Trader"
            game_root.mkdir(parents=True)
            (game_root / "WH40KRT.exe").write_bytes(b"exe")
            (library / "steamapps" / "compatdata" / "2186680" / "pfx").mkdir(parents=True)

            proton = steam / "compatibilitytools.d" / "TestProton"
            (proton / "files" / "bin").mkdir(parents=True)
            (proton / "files" / "lib" / "wine" / "x86_64-unix").mkdir(parents=True)
            (proton / "files" / "bin" / "wine").write_text("#!/bin/sh\n", encoding="utf-8")
            (proton / "files" / "lib" / "wine" / "x86_64-unix" / "win32u.so").write_bytes(b"so")
            (proton / "compatibilitytool.vdf").write_text(
                '''"compatibilitytools"
{
  "compat_tools"
  {
    "TestProton" { "install_path" "." "display_name" "TestProton" }
  }
}
''',
                encoding="utf-8",
            )

            with patch.dict(os.environ, {"STEAM_ROOT": str(steam)}):
                game = load_game(game_directory() / "rogue-trader.toml")
                config = UserConfig(path=base / "config.toml")
                context = resolve_game_context(game, user_config=config)

            self.assertIn(library.resolve(), discover_libraries(steam.resolve()))
            self.assertEqual(context.library, library.resolve())
            self.assertEqual(context.game_root, game_root.resolve())
            self.assertEqual(context.proton_name, "TestProton")
            self.assertEqual(context.wine_bin, proton / "files" / "bin" / "wine")
            self.assertEqual(
                context.windows_game_path,
                r"S:\steamapps\common\Warhammer 40,000 Rogue Trader",
            )

    def test_old_dist_lib64_proton_layout(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary) / "ProtonOld"
            (root / "dist" / "bin").mkdir(parents=True)
            (root / "dist" / "lib64" / "wine" / "x86_64-unix").mkdir(parents=True)
            win32u = root / "dist" / "lib64" / "wine" / "x86_64-unix" / "win32u.so"
            win32u.write_bytes(b"so")
            from modfinder_linux.steam import _tool_binary_candidates

            _wine, resolved_win32u = _tool_binary_candidates(root)
            self.assertEqual(resolved_win32u, win32u)

    def test_selects_steam_root_containing_game(self):
        with tempfile.TemporaryDirectory() as temporary:
            base = Path(temporary)
            empty_root = base / "EmptySteam"
            game_root_steam = base / "GameSteam"
            for root in (empty_root, game_root_steam):
                (root / "steamapps" / "common").mkdir(parents=True)
            (game_root_steam / "steamapps" / "appmanifest_2186680.acf").write_text(
                '"AppState" { "appid" "2186680" "installdir" "Warhammer 40,000 Rogue Trader" }',
                encoding="utf-8",
            )
            game_dir = game_root_steam / "steamapps" / "common" / "Warhammer 40,000 Rogue Trader"
            game_dir.mkdir(parents=True)
            (game_dir / "WH40KRT.exe").write_bytes(b"exe")
            proton = base / "proton"
            (proton / "files" / "bin").mkdir(parents=True)
            (proton / "files" / "bin" / "wine").write_text("#!/bin/sh\n", encoding="utf-8")

            game = load_game(game_directory() / "rogue-trader.toml")
            with patch("modfinder_linux.steam.steam_root_candidates", return_value=[empty_root, game_root_steam]):
                with patch.dict(os.environ, {"PROTON_DIR": str(proton)}, clear=False):
                    context = resolve_game_context(game, user_config=UserConfig(path=base / "config.toml"))
            self.assertEqual(context.steam_root, game_root_steam.resolve())
            self.assertEqual(context.game_root, game_dir.resolve())


if __name__ == "__main__":
    unittest.main()
