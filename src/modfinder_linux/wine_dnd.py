"""Feature-detected workaround for the Wine XDnD signed-coordinate bug.

GE-Proton builds based on vulnerable Wine code unpack XDnD's signed 16-bit
coordinates as unsigned values.  On multi-monitor layouts where a display is
left of or above the primary monitor, valid negative coordinates become huge
positive values and WPF never sees a valid drop target.

Wine upstream fixed this in commit e45f9ad9 by sign-extending the coordinate
words.  This module performs the equivalent two-instruction byte patch on a
cached copy of win32u.so only when the exact vulnerable machine-code sequence
is present.  The user's Proton installation is never modified.
"""

from __future__ import annotations

import hashlib
import os
import shutil
from dataclasses import dataclass
from pathlib import Path

UNSIGNED_COORDS = bytes.fromhex(
    "44 0f b7 fb 41 89 de 31 c0 45 31 e4 41 c1 ee 10"
)
SIGNED_COORDS = bytes.fromhex(
    "44 0f bf fb 41 89 de 31 c0 45 31 e4 41 c1 fe 10"
)


@dataclass(frozen=True)
class PatchResult:
    status: str
    path: Path | None
    message: str

    @property
    def usable(self) -> bool:
        return self.path is not None and self.status in {"patched", "cached"}


def prepare_win32u_patch(win32u_so: str | Path, cache_dir: str | Path) -> PatchResult:
    source = Path(win32u_so)
    cache_dir = Path(cache_dir)
    try:
        data = source.read_bytes()
    except OSError as exc:
        return PatchResult("error", None, f"unable to read {source}: {exc}")

    unsigned_matches = data.count(UNSIGNED_COORDS)
    signed_matches = data.count(SIGNED_COORDS)
    if unsigned_matches == 0:
        if signed_matches:
            return PatchResult(
                "already-fixed",
                None,
                "this Wine build already contains the signed drag-coordinate fix",
            )
        return PatchResult(
            "unrecognized",
            None,
            "win32u.so does not contain the recognized vulnerable or fixed byte sequence",
        )
    if unsigned_matches != 1:
        return PatchResult(
            "unrecognized",
            None,
            f"win32u.so contains {unsigned_matches} vulnerable byte sequences; not patching",
        )

    patched = data.replace(UNSIGNED_COORDS, SIGNED_COORDS, 1)
    digest = hashlib.sha256(data).hexdigest()[:16]
    output = cache_dir / f"win32u-dndfix-{digest}.so"
    try:
        cache_dir.mkdir(parents=True, exist_ok=True)
        if output.exists() and output.read_bytes() == patched:
            return PatchResult("cached", output, f"using cached patched win32u: {output}")
        temporary = cache_dir / f".{output.name}.tmp-{os.getpid()}"
        temporary.write_bytes(patched)
        temporary.chmod(0o755)
        temporary.replace(output)
    except OSError as exc:
        return PatchResult("error", None, f"unable to prepare patched win32u: {exc}")
    return PatchResult("patched", output, f"created patched win32u: {output}")


def inspect_win32u_patch(win32u_so: str | Path, cache_dir: str | Path) -> PatchResult:
    """Inspect drag-and-drop patch state without creating cache files."""
    source = Path(win32u_so)
    cache_dir = Path(cache_dir)
    try:
        data = source.read_bytes()
    except OSError as exc:
        return PatchResult("error", None, f"unable to read {source}: {exc}")

    unsigned_matches = data.count(UNSIGNED_COORDS)
    signed_matches = data.count(SIGNED_COORDS)
    if unsigned_matches == 0:
        if signed_matches:
            return PatchResult(
                "already-fixed",
                None,
                "this Wine build already contains the signed drag-coordinate fix",
            )
        return PatchResult(
            "unrecognized",
            None,
            "win32u.so does not contain the recognized vulnerable or fixed byte sequence",
        )
    if unsigned_matches != 1:
        return PatchResult(
            "unrecognized",
            None,
            f"win32u.so contains {unsigned_matches} vulnerable byte sequences; not patching",
        )

    patched = data.replace(UNSIGNED_COORDS, SIGNED_COORDS, 1)
    digest = hashlib.sha256(data).hexdigest()[:16]
    output = cache_dir / f"win32u-dndfix-{digest}.so"
    if output.exists():
        try:
            if output.read_bytes() == patched:
                return PatchResult("cached", output, f"using cached patched win32u: {output}")
        except OSError:
            pass
    return PatchResult(
        "patch-needed",
        None,
        "vulnerable Wine drag-coordinate code detected; the run command will create a patched overlay",
    )


def bwrap_path() -> str | None:
    return shutil.which("bwrap")
