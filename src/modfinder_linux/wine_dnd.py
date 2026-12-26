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
import subprocess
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


def _analyze(source: Path, cache_dir: Path) -> tuple[PatchResult, bytes | None]:
    """Classify win32u.so.  Patched bytes are returned only when a write is needed."""
    try:
        data = source.read_bytes()
    except OSError as exc:
        return PatchResult("error", None, f"unable to read {source}: {exc}"), None

    unsigned_matches = data.count(UNSIGNED_COORDS)
    if unsigned_matches == 0:
        if SIGNED_COORDS in data:
            return PatchResult(
                "already-fixed",
                None,
                "this Wine build already contains the signed drag-coordinate fix",
            ), None
        return PatchResult(
            "unrecognized",
            None,
            "win32u.so does not contain the recognized vulnerable or fixed byte sequence",
        ), None
    if unsigned_matches != 1:
        return PatchResult(
            "unrecognized",
            None,
            f"win32u.so contains {unsigned_matches} vulnerable byte sequences; not patching",
        ), None

    patched = data.replace(UNSIGNED_COORDS, SIGNED_COORDS, 1)
    digest = hashlib.sha256(data).hexdigest()[:16]
    output = cache_dir / f"win32u-dndfix-{digest}.so"
    try:
        if output.exists() and output.read_bytes() == patched:
            return PatchResult("cached", output, f"using cached patched win32u: {output}"), None
    except OSError:
        pass
    return PatchResult(
        "patch-needed",
        output,
        "vulnerable Wine drag-coordinate code detected; the run command will create a patched overlay",
    ), patched


def prepare_win32u_patch(win32u_so: str | Path, cache_dir: str | Path) -> PatchResult:
    cache_dir = Path(cache_dir)
    result, patched = _analyze(Path(win32u_so), cache_dir)
    if patched is None or result.path is None:
        return result
    output = result.path
    try:
        cache_dir.mkdir(parents=True, exist_ok=True)
        temporary = cache_dir / f".{output.name}.tmp-{os.getpid()}"
        temporary.write_bytes(patched)
        temporary.chmod(0o755)
        temporary.replace(output)
    except OSError as exc:
        return PatchResult("error", None, f"unable to prepare patched win32u: {exc}")
    return PatchResult("patched", output, f"created patched win32u: {output}")


def inspect_win32u_patch(win32u_so: str | Path, cache_dir: str | Path) -> PatchResult:
    """Inspect drag-and-drop patch state without creating cache files."""
    return _analyze(Path(win32u_so), Path(cache_dir))[0]


def bwrap_path() -> str | None:
    return shutil.which("bwrap")


def bwrap_problem() -> str | None:
    """Return why bubblewrap cannot be used, or None when it works.

    Being installed is not enough: some distributions, notably Ubuntu 24.04 and
    later, block the unprivileged user namespaces bubblewrap depends on.
    """
    bwrap = bwrap_path()
    if not bwrap:
        return "bubblewrap (bwrap) is not installed"
    try:
        completed = subprocess.run(
            [bwrap, "--dev-bind", "/", "/", "--", shutil.which("true") or "/bin/true"],
            stdout=subprocess.DEVNULL,
            stderr=subprocess.PIPE,
            text=True,
            timeout=15,
            check=False,
        )
    except (OSError, subprocess.TimeoutExpired) as exc:
        return f"bubblewrap could not be started: {exc}"
    if completed.returncode == 0:
        return None
    return f"bubblewrap is installed but not permitted to run: {completed.stderr.strip() or completed.returncode}"
