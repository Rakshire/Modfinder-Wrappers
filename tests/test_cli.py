import unittest

from modfinder_linux.cli import _game_or_error, build_parser
from modfinder_linux.games import game_directory, load_games


class CliTests(unittest.TestCase):
    def test_game_aliases_resolve(self):
        games = load_games(game_directory())
        self.assertEqual(_game_or_error(games, "rt").id, "rogue-trader")
        self.assertEqual(_game_or_error(games, "wrath").id, "wrath-of-the-righteous")
        self.assertEqual(_game_or_error(games, "wotr").id, "wrath-of-the-righteous")

    def test_run_print_command_parses(self):
        args = build_parser().parse_args(["run", "rogue-trader", "--print-command"])
        self.assertEqual(args.game, "rogue-trader")
        self.assertTrue(args.print_command)


if __name__ == "__main__":
    unittest.main()
