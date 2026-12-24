import tempfile
import unittest
from pathlib import Path

from modfinder_linux.wine_dnd import SIGNED_COORDS, UNSIGNED_COORDS, prepare_win32u_patch


class WineDndTests(unittest.TestCase):
    def test_vulnerable_binary_is_patched_once(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            source = root / "win32u.so"
            payload = b"before" + UNSIGNED_COORDS + b"after"
            source.write_bytes(payload)
            result = prepare_win32u_patch(source, root / "cache")
            self.assertEqual(result.status, "patched")
            self.assertIsNotNone(result.path)
            self.assertEqual(result.path.read_bytes(), b"before" + SIGNED_COORDS + b"after")
            self.assertEqual(source.read_bytes(), payload)

            cached = prepare_win32u_patch(source, root / "cache")
            self.assertEqual(cached.status, "cached")
            self.assertEqual(cached.path, result.path)

    def test_fixed_binary_is_detected(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            source = root / "win32u.so"
            source.write_bytes(b"x" + SIGNED_COORDS + b"y")
            result = prepare_win32u_patch(source, root / "cache")
            self.assertEqual(result.status, "already-fixed")
            self.assertIsNone(result.path)

    def test_unknown_binary_is_not_touched(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            source = root / "win32u.so"
            source.write_bytes(b"unrecognized")
            result = prepare_win32u_patch(source, root / "cache")
            self.assertEqual(result.status, "unrecognized")
            self.assertFalse(result.usable)


if __name__ == "__main__":
    unittest.main()
