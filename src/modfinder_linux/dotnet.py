"""Shared .NET Windows Desktop Runtime bootstrapper.

ModFinder targets .NET 8 with roll-forward to newer major versions.  The
wrapper keeps one private, shared x64 runtime under XDG data rather than
installing .NET into every game's Proton prefix.  Wine can consume that Linux
path through Z:, and the launcher sets DOTNET_ROOT only for ModFinder.  This
avoids interference with anything else in the prefix and allows use of a
currently supported .NET release.
"""

from __future__ import annotations

import json
import os
import re
import shutil
import subprocess
import time
import zipfile
from dataclasses import dataclass
from pathlib import Path

from .config import data_home
from .errors import InstallError
from .net import download_file, sha512_file

MINIMUM_MAJOR = 8
WINE_VERIFY_TIMEOUT = 180


@dataclass(frozen=True)
class RuntimeStatus:
    ok: bool
    source: str | None
    root: Path | None
    windows_root: str | None
    versions: tuple[str, ...]
    message: str


def windows_z_path(path: Path) -> str:
    return "Z:" + str(path).replace("/", "\\")


def private_runtime_root(prefix: Path) -> Path:
    return prefix / "drive_c" / "ModFinderLinux" / "dotnet"


def global_runtime_root(prefix: Path) -> Path:
    return prefix / "drive_c" / "Program Files" / "dotnet"


def shared_runtime_base() -> Path:
    return data_home() / "runtimes"


def shared_runtime_root(version: str) -> Path:
    return shared_runtime_base() / f"dotnet-windowsdesktop-{version}"


def _version_key(value: str) -> tuple[int, ...]:
    parts: list[int] = []
    for piece in value.split("."):
        digits = "".join(ch for ch in piece if ch.isdigit())
        parts.append(int(digits or 0))
    return tuple(parts)


def desktop_versions(root: Path) -> tuple[str, ...]:
    shared = root / "shared" / "Microsoft.WindowsDesktop.App"
    if not shared.is_dir():
        return ()
    versions = [child.name for child in shared.iterdir() if child.is_dir()]
    return tuple(sorted(versions, key=_version_key))


def _major(version: str) -> int | None:
    try:
        return int(version.split(".", 1)[0])
    except (ValueError, IndexError):
        return None


def _compatible(versions: tuple[str, ...], minimum_major: int = MINIMUM_MAJOR) -> bool:
    return any((major := _major(version)) is not None and major >= minimum_major for version in versions)


def _candidate(source: str, root: Path, windows_root: str) -> RuntimeStatus | None:
    versions = desktop_versions(root)
    if versions and (root / "dotnet.exe").exists():
        return RuntimeStatus(
            ok=True,
            source=source,
            root=root,
            windows_root=windows_root,
            versions=versions,
            message=f"{source} .NET Desktop Runtime {versions[-1]}",
        )
    return None


def shared_runtime_candidates(preferred_version: str | None = None) -> list[tuple[Path, str]]:
    base = shared_runtime_base()
    if not base.is_dir():
        return []
    candidates: list[tuple[Path, str]] = []
    runtime_dir_name = re.compile(r"^dotnet-windowsdesktop-\d+\.\d+\.\d+$")
    for child in base.iterdir():
        if child.is_dir() and runtime_dir_name.match(child.name):
            candidates.append((child, windows_z_path(child)))
    def newest(item: tuple[Path, str]) -> tuple[int, ...]:
        versions = desktop_versions(item[0])
        if not versions:
            return (0,)
        exact = (1,) if preferred_version in versions else (0,)
        return exact + _version_key(versions[-1])
    return sorted(candidates, key=newest, reverse=True)


def runtime_status(prefix: Path, minimum_major: int = MINIMUM_MAJOR, preferred_version: str | None = None) -> RuntimeStatus:
    incompatible: RuntimeStatus | None = None
    candidates: list[tuple[str, Path, str]] = []
    candidates.extend(("shared", root, windows) for root, windows in shared_runtime_candidates(preferred_version))
    candidates.append(("legacy-private", private_runtime_root(prefix), r"C:\ModFinderLinux\dotnet"))
    candidates.append(("legacy-global", global_runtime_root(prefix), r"C:\Program Files\dotnet"))

    for source, root, windows_root in candidates:
        candidate = _candidate(source, root, windows_root)
        if candidate is None:
            continue
        if _compatible(candidate.versions, minimum_major):
            return candidate
        problem = RuntimeStatus(
            ok=False,
            source=source,
            root=root,
            windows_root=windows_root,
            versions=candidate.versions,
            message=(
                f"{source} .NET Desktop Runtime {candidate.versions[-1]} is older than "
                f"the required major version {minimum_major}"
            ),
        )
        if incompatible is None:
            incompatible = problem

    if incompatible is not None:
        return incompatible
    return RuntimeStatus(
        ok=False,
        source=None,
        root=None,
        windows_root=None,
        versions=(),
        message="no .NET Windows Desktop Runtime installation was found",
    )


def parse_checksums(text: str) -> dict[str, str]:
    result: dict[str, str] = {}
    for line in text.splitlines():
        line = line.strip()
        if not line or line.startswith("#"):
            continue
        parts = line.split()
        if len(parts) >= 2 and len(parts[0]) == 128:
            result[parts[-1]] = parts[0].lower()
    return result


def _safe_extract_zip(archive_path: Path, destination: Path) -> None:
    destination = destination.resolve()
    with zipfile.ZipFile(archive_path) as archive:
        for member in archive.infolist():
            target = (destination / member.filename).resolve()
            if target != destination and destination not in target.parents:
                raise InstallError(f"unsafe path in archive {archive_path}: {member.filename}")
        archive.extractall(destination)


def bootstrap_dotnet(version: str, cache_dir: Path) -> tuple[Path, bool]:
    """Install the shared runtime.  Returns (root, changed)."""
    target = shared_runtime_root(version)
    existing_versions = desktop_versions(target)
    if (target / "dotnet.exe").exists() and version in existing_versions:
        return target, False

    runtime_name = f"dotnet-runtime-{version}-win-x64.zip"
    desktop_name = f"windowsdesktop-runtime-{version}-win-x64.zip"
    checksum_url = f"https://builds.dotnet.microsoft.com/dotnet/checksums/{version}-sha.txt"
    checksum_path = cache_dir / "checksums" / f"{version}-sha.txt"
    downloaded_checksums = download_file(checksum_url, checksum_path)
    checksums = parse_checksums(downloaded_checksums.path.read_text(encoding="utf-8"))

    staging = cache_dir / f"dotnet-staging-{os.getpid()}"
    shutil.rmtree(staging, ignore_errors=True)
    staging.mkdir(parents=True, exist_ok=True)
    try:
        for filename, url in (
            (runtime_name, f"https://builds.dotnet.microsoft.com/dotnet/Runtime/{version}/{runtime_name}"),
            (desktop_name, f"https://builds.dotnet.microsoft.com/dotnet/WindowsDesktop/{version}/{desktop_name}"),
        ):
            expected = checksums.get(filename)
            if not expected:
                raise InstallError(f"Microsoft checksum file did not contain {filename}")
            archive_path = cache_dir / "downloads" / filename
            if archive_path.exists() and sha512_file(archive_path).lower() == expected.lower():
                archive = archive_path
            else:
                archive = download_file(url, archive_path).path
            actual = sha512_file(archive)
            if actual.lower() != expected.lower():
                raise InstallError(
                    f"SHA-512 mismatch for {filename}: expected {expected}, got {actual}"
                )
            _safe_extract_zip(archive, staging)

        if not (staging / "dotnet.exe").exists():
            raise InstallError("downloaded .NET runtime did not contain dotnet.exe")
        if not (staging / "shared" / "Microsoft.WindowsDesktop.App" / version).is_dir():
            raise InstallError("downloaded .NET runtime did not contain the expected Windows Desktop runtime")

        target.parent.mkdir(parents=True, exist_ok=True)
        temporary_target = target.with_name(f".{target.name}.tmp-{os.getpid()}")
        shutil.rmtree(temporary_target, ignore_errors=True)
        shutil.copytree(staging, temporary_target)
        if target.exists():
            backup = target.with_name(f"{target.name}.replaced-{time.strftime('%Y%m%d%H%M%S')}-{os.getpid()}")
            target.rename(backup)
        temporary_target.rename(target)
    finally:
        shutil.rmtree(staging, ignore_errors=True)
    return target, True


def _normalized_version(value: str) -> tuple[int, int, int]:
    pieces = _version_key(value)
    return tuple((pieces + (0, 0, 0))[:3])


def runtime_allows_version(required: str, available: str, roll_forward: str) -> bool:
    """Approximate .NET framework-reference compatibility for one runtime.

    This is intentionally conservative.  It is used to produce a clear
    installation error before launching rather than to reimplement the host
    resolver exactly.
    """
    req = _normalized_version(required)
    avail = _normalized_version(available)
    mode = (roll_forward or "Minor").strip().casefold()
    if avail < req:
        return False
    if req == avail:
        return True
    if mode == "disable":
        return False
    if req[:2] == avail[:2]:
        return True
    if req[0] != avail[0]:
        return mode in {"major", "latestmajor"}
    # Same major but a different minor line.
    return mode in {"minor", "latestminor", "major", "latestmajor"}


def validate_modfinder_runtimeconfig(app_dir: Path, available_version: str) -> str:
    """Validate ModFinder's desktop framework reference against the runtime."""
    config_path = app_dir / "ModFinder.runtimeconfig.json"
    try:
        raw = json.loads(config_path.read_text(encoding="utf-8-sig"))
    except (OSError, json.JSONDecodeError, UnicodeDecodeError) as exc:
        raise InstallError(f"unable to read {config_path}: {exc}") from exc
    options = raw.get("runtimeOptions") if isinstance(raw, dict) else None
    frameworks = options.get("frameworks") if isinstance(options, dict) else None
    if not isinstance(frameworks, list):
        raise InstallError(f"{config_path} does not contain runtimeOptions.frameworks")
    desktop = None
    for framework in frameworks:
        if isinstance(framework, dict) and framework.get("name") == "Microsoft.WindowsDesktop.App":
            desktop = framework
            break
    if desktop is None or not isinstance(desktop.get("version"), str):
        raise InstallError(f"{config_path} does not declare Microsoft.WindowsDesktop.App")
    required = str(desktop["version"])
    roll_forward = str(options.get("rollForward", "Minor")) if isinstance(options, dict) else "Minor"
    if not runtime_allows_version(required, available_version, roll_forward):
        raise InstallError(
            f"this ModFinder build requests Microsoft.WindowsDesktop.App {required} "
            f"with rollForward={roll_forward!r}, which is not compatible with the "
            f"configured runtime {available_version}. Update the game definition's "
            "dotnet.version or use a compatible ModFinder release."
        )
    return f"requires Windows Desktop Runtime {required}, rollForward={roll_forward}"


def wine_environment(prefix: Path, runtime_windows_root: str | None) -> dict[str, str]:
    """Environment for running Proton's Wine directly in a game prefix.

    Every process in a prefix must use the same synchronization mode.  Proton 10
    and older enable fsync/esync by default, so match that; otherwise ModFinder
    and the game cannot run at the same time.  Newer builds prefer ntsync.
    """
    env = os.environ.copy()
    env["WINEPREFIX"] = str(prefix)
    env.setdefault("WINEDEBUG", "-all")
    env.setdefault("WINEFSYNC", "1")
    env.setdefault("WINEESYNC", "1")
    if runtime_windows_root:
        env["DOTNET_ROOT"] = runtime_windows_root
    return env


def dotnet_list_runtimes(wine_bin: Path, prefix: Path, runtime_root: Path) -> subprocess.CompletedProcess[str]:
    windows_root = windows_z_path(runtime_root)
    env = wine_environment(prefix, windows_root)
    try:
        return subprocess.run(
            [str(wine_bin), windows_root + r"\dotnet.exe", "--list-runtimes"],
            env=env,
            text=True,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            timeout=WINE_VERIFY_TIMEOUT,
            check=False,
        )
    except subprocess.TimeoutExpired as exc:
        raise InstallError(
            f"Wine did not finish verifying the .NET runtime within {WINE_VERIFY_TIMEOUT} seconds. "
            "Launch the game once through Steam, close it, and run install again."
        ) from exc
