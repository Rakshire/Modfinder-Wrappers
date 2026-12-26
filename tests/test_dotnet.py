import subprocess
import unittest
from pathlib import Path
from unittest.mock import patch

from modfinder_linux.dotnet import dotnet_list_runtimes, parse_checksums, runtime_allows_version
from modfinder_linux.errors import InstallError


class DotnetTests(unittest.TestCase):
    def test_parse_checksums(self):
        parsed = parse_checksums(
            "a" * 128 + "  dotnet-runtime-10.0.16-win-x64.zip\n"
            "# comment\n"
            + "b" * 128
            + "  windowsdesktop-runtime-10.0.16-win-x64.zip\n"
        )
        self.assertEqual(parsed["dotnet-runtime-10.0.16-win-x64.zip"], "a" * 128)
        self.assertEqual(parsed["windowsdesktop-runtime-10.0.16-win-x64.zip"], "b" * 128)

    def test_rollforward_compatibility(self):
        self.assertTrue(runtime_allows_version("8.0.0", "10.0.16", "Major"))
        self.assertTrue(runtime_allows_version("8.0.0", "8.0.34", "Minor"))
        self.assertFalse(runtime_allows_version("8.0.0", "10.0.16", "Minor"))
        self.assertFalse(runtime_allows_version("8.0.0", "8.0.34", "Disable"))
        self.assertFalse(runtime_allows_version("10.0.0", "8.0.34", "Major"))

    def test_slow_wine_is_an_expected_error(self):
        with patch("modfinder_linux.dotnet.subprocess.run", side_effect=subprocess.TimeoutExpired("wine", 1)):
            with self.assertRaises(InstallError):
                dotnet_list_runtimes(Path("/wine"), Path("/prefix"), Path("/runtime"))


if __name__ == "__main__":
    unittest.main()
