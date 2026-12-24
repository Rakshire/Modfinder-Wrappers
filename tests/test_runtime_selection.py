import os
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from modfinder_linux.dotnet import runtime_status, shared_runtime_root, windows_z_path


def make_runtime(root: Path, version: str) -> None:
    target = root / "shared" / "Microsoft.WindowsDesktop.App" / version
    target.mkdir(parents=True)
    (root / "dotnet.exe").write_bytes(b"exe")


class RuntimeSelectionTests(unittest.TestCase):
    def test_shared_runtime_is_preferred_and_gets_z_path(self):
        with tempfile.TemporaryDirectory() as temporary:
            base = Path(temporary)
            xdg = base / "xdg"
            prefix = base / "prefix"
            with patch.dict(os.environ, {"XDG_DATA_HOME": str(xdg)}):
                root = shared_runtime_root("10.0.16")
                make_runtime(root, "10.0.16")
                status = runtime_status(prefix)
            self.assertTrue(status.ok)
            self.assertEqual(status.source, "shared")
            self.assertEqual(status.versions[-1], "10.0.16")
            self.assertEqual(status.windows_root, windows_z_path(root))
            self.assertTrue(status.windows_root.startswith("Z:"))


if __name__ == "__main__":
    unittest.main()
