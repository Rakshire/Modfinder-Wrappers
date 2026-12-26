import tempfile
import unittest
from pathlib import Path

from modfinder_linux.wine_dnd import AFFECTED_FUNCTION, SIGNATURES, prepare_win32u_patch


class WineDndTests(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.root = Path(temporary.name)
        self.source = self.root / "win32u.so"

    def prepare(self, payload: bytes):
        self.source.write_bytes(payload)
        return prepare_win32u_patch(self.source, self.root / "cache")

    def test_vulnerable_binaries_are_patched_once(self):
        for vulnerable, fixed in SIGNATURES:
            with self.subTest(vulnerable=vulnerable.hex()):
                payload = b"before" + vulnerable + b"after"
                result = self.prepare(payload)
                self.assertEqual(result.status, "patched")
                self.assertEqual(result.path.read_bytes(), b"before" + fixed + b"after")
                self.assertEqual(self.source.read_bytes(), payload)

                cached = self.prepare(payload)
                self.assertEqual(cached.status, "cached")
                self.assertEqual(cached.path, result.path)

    def test_signatures_only_change_two_opcode_bytes(self):
        for vulnerable, fixed in SIGNATURES:
            self.assertEqual(len(vulnerable), len(fixed))
            changes = [(old, new) for old, new in zip(vulnerable, fixed) if old != new]
            self.assertEqual(len(changes), 2)
            self.assertEqual(changes[0], (0xB7, 0xBF))
            self.assertEqual(changes[1][0] ^ changes[1][1], 0x10)

    def test_fixed_binaries_are_detected(self):
        for _vulnerable, fixed in SIGNATURES:
            result = self.prepare(b"x" + fixed + b"y")
            self.assertEqual(result.status, "already-fixed")
            self.assertIsNone(result.path)

    def test_unknown_or_ambiguous_binary_is_not_touched(self):
        for payload in (AFFECTED_FUNCTION, SIGNATURES[0][0] + SIGNATURES[1][0], SIGNATURES[1][0] * 2):
            result = self.prepare(payload)
            self.assertEqual(result.status, "unrecognized")
            self.assertFalse(result.usable)
        self.assertFalse((self.root / "cache").exists())

    def test_older_wine_without_the_function_is_not_affected(self):
        self.assertEqual(self.prepare(b"old wine").status, "not-affected")


if __name__ == "__main__":
    unittest.main()
