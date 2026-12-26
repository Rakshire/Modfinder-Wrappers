"""Feature-detected workaround for the Wine XDnD signed-coordinate bug.

Proton 10 and 11 builds based on vulnerable Wine code unpack XDnD's signed
16-bit coordinates as unsigned values.  On multi-monitor layouts where a display is
left of or above the primary monitor, valid negative coordinates become huge
positive values and WPF never sees a valid drop target.

Wine upstream fixed this in commit e45f9ad9 by sign-extending the coordinate
words.  This module performs the equivalent two-instruction byte patch on a
cached copy of win32u.so only when an exact known vulnerable machine-code
sequence is present.  The user's Proton installation is never modified.

Proton 9 and older pass these coordinates as full integers and are unaffected.
"""

from __future__ import annotations

import hashlib
import os
import shutil
import subprocess
from dataclasses import dataclass
from pathlib import Path

# (vulnerable, fixed) code in win32u's drag_drop_call.  Each fix turns movzx into
# movsx for x and shr into sar for y, without changing instruction lengths.
SIGNATURES = tuple(
    (bytes.fromhex(vulnerable), bytes.fromhex(fixed))
    for vulnerable, fixed in (
        # Proton 11, and later GE-Proton 10 builds
        (
            "44 0f b7 fb 41 89 de 31 c0 45 31 e4 41 c1 ee 10",
            "44 0f bf fb 41 89 de 31 c0 45 31 e4 41 c1 fe 10",
        ),
        # Valve Proton 10.0, and earlier GE-Proton 10 builds
        (
            "41 89 dc 44 0f b7 eb 66 0f ef c0 4c 89 5d b0 41 c1 ec 10 4d 89 ee",
            "41 89 dc 44 0f bf eb 66 0f ef c0 4c 89 5d b0 41 c1 fc 10 4d 89 ee",
        ),
    )
)
# The function's name is embedded for tracing in every build that contains it.
AFFECTED_FUNCTION = b"drag_drop_call"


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

    matches = [(old, new) for old, new in SIGNATURES for _ in range(data.count(old))]
    if not matches:
        if any(new in data for _old, new in SIGNATURES):
            return PatchResult(
                "already-fixed",
                None,
                "this Wine build already contains the signed drag-coordinate fix",
            ), None
        if AFFECTED_FUNCTION not in data:
            return PatchResult(
                "not-affected",
                None,
                "this Wine build predates the drag-coordinate bug",
            ), None
        return PatchResult(
            "unrecognized",
            None,
            "win32u.so does not contain the recognized vulnerable or fixed byte sequence",
        ), None
    if len(matches) != 1:
        return PatchResult(
            "unrecognized",
            None,
            f"win32u.so contains {len(matches)} vulnerable byte sequences; not patching",
        ), None

    patched = data.replace(*matches[0], 1)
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
