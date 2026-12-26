"""ModFinder release download and installation."""

from __future__ import annotations

import json
import os
import re
import shutil
import time
import urllib.error
import urllib.parse
import urllib.request
import zipfile
from dataclasses import dataclass
from pathlib import Path

from .config import UserConfig, data_home
from .errors import InstallError
from .games import GameDefinition
from .net import USER_AGENT, download_file, sha256_file


INSTALL_METADATA = "MODFINDER_LINUX_INSTALL.json"


class _NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return None


def _tag_from_latest_redirect(location: str) -> str | None:
    match = re.search(r"/releases/tag/([^?#]+)", location)
    if not match:
        return None
    tag = urllib.parse.unquote(match.group(1)).strip("/")
    return tag or None


def latest_release_asset(game: GameDefinition) -> tuple[str, str]:
    """Return (tag, stable tagged download URL) for the configured asset.

    GitHub's releases/latest endpoint is a small redirect and avoids the much
    tighter unauthenticated REST API rate limit.  The resulting asset URL
    intentionally contains the resolved tag rather than a temporary signed
    release-assets URL.
    """
    latest = f"https://github.com/{game.modfinder_repo}/releases/latest"
    request = urllib.request.Request(
        latest,
        method="HEAD",
        headers={"User-Agent": USER_AGENT},
    )
    opener = urllib.request.build_opener(_NoRedirect)
    location = None
    try:
        with opener.open(request, timeout=30) as response:
            location = response.headers.get("Location")
    except urllib.error.HTTPError as exc:
        if 300 <= exc.code < 400:
            location = exc.headers.get("Location")
        else:
            raise InstallError(f"GitHub error {exc.code} while resolving {latest}: {exc.reason}") from exc
    except OSError as exc:
        raise InstallError(f"unable to resolve latest ModFinder release for {game.modfinder_repo}: {exc}") from exc

    tag = _tag_from_latest_redirect(location or "")
    if not tag:
        raise InstallError(f"unable to determine latest release tag for {game.modfinder_repo}")
    quoted_tag = urllib.parse.quote(tag, safe="")
    quoted_asset = urllib.parse.quote(game.modfinder_asset, safe="")
    return tag, f"https://github.com/{game.modfinder_repo}/releases/download/{quoted_tag}/{quoted_asset}"


@dataclass(frozen=True)
class InstalledModFinder:
    path: Path
    tag: str
    final_url: str
    managed: bool
    backup: Path | None = None


def managed_app_root(game: GameDefinition) -> Path:
    return data_home() / "apps" / game.id


def configured_app_dir(game: GameDefinition, user_config: UserConfig | None = None) -> Path | None:
    if not user_config:
        return None
    configured_value = user_config.app_dirs.get(game.id)
    if configured_value is None:
        for alias in game.aliases:
            configured_value = user_config.app_dirs.get(alias)
            if configured_value is not None:
                break
    if configured_value:
        return Path(configured_value).expanduser().resolve(strict=False)
    return None


def resolve_app_dir(
    game: GameDefinition,
    user_config: UserConfig | None = None,
    explicit: str | Path | None = None,
) -> Path:
    if explicit:
        return Path(explicit).expanduser().resolve(strict=False)
    configured = configured_app_dir(game, user_config)
    if configured:
        return configured
    return managed_app_root(game) / "current"


def _check_zip_paths(archive_path: Path, destination: Path) -> None:
    destination = destination.resolve()
    with zipfile.ZipFile(archive_path) as archive:
        for member in archive.infolist():
            target = (destination / member.filename).resolve()
            if target != destination and destination not in target.parents:
                raise InstallError(f"unsafe path in archive {archive_path}: {member.filename}")


def _safe_extract_zip(archive_path: Path, destination: Path) -> None:
    _check_zip_paths(archive_path, destination)
    with zipfile.ZipFile(archive_path) as archive:
        archive.extractall(destination)


def _finish_release_files(path: Path, tag: str, final_url: str, archive_sha256: str | None = None) -> None:
    exe = path / "ModFinder.exe"
    if not exe.exists():
        raise InstallError(f"release archive did not contain ModFinder.exe in {path}")
    try:
        exe.chmod(exe.stat().st_mode | 0o111)
    except OSError:
        pass
    metadata = {
        "tag": tag,
        "url": final_url,
        "installed_at": int(time.time()),
    }
    if archive_sha256:
        metadata["archive_sha256"] = archive_sha256
    (path / INSTALL_METADATA).write_text(
        json.dumps(metadata, indent=2) + "\n", encoding="utf-8"
    )


def _release_directory_name(tag: str) -> str:
    if not tag or tag in {".", ".."} or "\\" in tag or any(part in {"", ".", ".."} for part in tag.split("/")):
        raise InstallError(f"unsafe or unsupported release tag for local installation: {tag!r}")
    return tag.replace("/", "__")


def _installed_tag(path: Path) -> str | None:
    try:
        data = json.loads((path / INSTALL_METADATA).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None
    return data.get("tag") if isinstance(data, dict) else None


def _back_up_overwritten_files(archive_path: Path, destination: Path) -> Path | None:
    """Copy every file an extraction would overwrite into a sibling directory."""
    with zipfile.ZipFile(archive_path) as archive:
        names = [member.filename for member in archive.infolist() if not member.is_dir()]
    existing = [name for name in (*names, INSTALL_METADATA) if (destination / name).is_file()]
    if not existing:
        return None
    backup = destination.with_name(
        f"{destination.name}.backup-{time.strftime('%Y%m%d%H%M%S')}-{os.getpid()}"
    )
    for name in existing:
        target = backup / name
        target.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(destination / name, target)
    return backup


def _install_explicit(
    game: GameDefinition, destination: Path, cache_dir: Path, tag: str, url: str, force: bool
) -> InstalledModFinder:
    has_modfinder = (destination / "ModFinder.exe").is_file()
    if has_modfinder and not force and _installed_tag(destination) == tag:
        return InstalledModFinder(destination, tag, url, managed=False)
    if not has_modfinder and destination.exists() and (
        not destination.is_dir() or any(destination.iterdir())
    ):
        raise InstallError(
            f"{destination} is not empty and does not contain ModFinder.exe; "
            "choose an empty directory or an existing ModFinder installation"
        )
    archive = download_file(url, cache_dir / "downloads" / f"{game.id}-{game.modfinder_asset}")
    destination.mkdir(parents=True, exist_ok=True)
    _check_zip_paths(archive.path, destination)
    backup = _back_up_overwritten_files(archive.path, destination)
    _safe_extract_zip(archive.path, destination)
    _finish_release_files(destination, tag, url, sha256_file(archive.path))
    return InstalledModFinder(destination, tag, url, managed=False, backup=backup)


def install_modfinder(
    game: GameDefinition,
    cache_dir: Path,
    explicit_app_dir: str | Path | None = None,
    force: bool = False,
) -> InstalledModFinder:
    tag, stable_url = latest_release_asset(game)

    if explicit_app_dir:
        destination = Path(explicit_app_dir).expanduser().resolve(strict=False)
        return _install_explicit(game, destination, cache_dir, tag, stable_url, force)

    app_root = managed_app_root(game)
    releases_dir = app_root / "releases"
    destination = releases_dir / _release_directory_name(tag)
    complete = destination.is_dir() and (destination / "ModFinder.exe").is_file()

    if complete and not force:
        current = app_root / "current"
        if current.exists() and not current.is_symlink():
            raise InstallError(
                f"{current} exists and is not a symlink; not replacing an unmanaged installation"
            )
        if not current.exists() or current.resolve(strict=False) != destination.resolve(strict=False):
            current.unlink(missing_ok=True)
            current.symlink_to(destination, target_is_directory=True)
        return InstalledModFinder(destination, tag, stable_url, managed=True)

    archive = download_file(stable_url, cache_dir / "downloads" / f"{game.id}-{game.modfinder_asset}")
    if destination.exists():
        if not destination.is_dir():
            raise InstallError(f"release destination exists but is not a directory: {destination}")
        reason = "replaced" if force or complete else "incomplete"
        backup = releases_dir / (
            f"{destination.name}.{reason}-{time.strftime('%Y%m%d%H%M%S')}-{os.getpid()}"
        )
        shutil.move(str(destination), str(backup))

    temporary = releases_dir / f".{destination.name}.tmp-{os.getpid()}"
    shutil.rmtree(temporary, ignore_errors=True)
    temporary.mkdir(parents=True, exist_ok=True)
    try:
        _safe_extract_zip(archive.path, temporary)
        _finish_release_files(temporary, tag, stable_url, sha256_file(archive.path))
        destination.parent.mkdir(parents=True, exist_ok=True)
        temporary.rename(destination)
    finally:
        if temporary.exists():
            shutil.rmtree(temporary, ignore_errors=True)

    current = app_root / "current"
    if current.exists() and not current.is_symlink():
        raise InstallError(
            f"{current} exists and is not a symlink; not replacing an unmanaged installation"
        )
    if not current.exists() or current.resolve(strict=False) != destination.resolve(strict=False):
        current.unlink(missing_ok=True)
        current.symlink_to(destination, target_is_directory=True)
    return InstalledModFinder(destination, tag, stable_url, managed=True)
