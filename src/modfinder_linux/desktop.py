"""Freedesktop application-menu entry generation."""

from __future__ import annotations

import re
import shutil
import subprocess
from dataclasses import dataclass
from pathlib import Path

from .config import data_home
from .games import GameDefinition, asset_directory


@dataclass(frozen=True)
class DesktopResult:
    desktop_file: Path
    icon_file: Path
    validation_output: str


def _desktop_quote(value: str) -> str:
    # Freedesktop Exec quoting is shell-like but not identical to POSIX sh.
    # Percent signs must be doubled even inside quoted arguments.  The quoting
    # backslashes are themselves escaped by the desktop-file string format.
    if "\n" in value or "\r" in value:
        raise ValueError(f"path cannot be used in an application-menu entry: {value!r}")
    quoted = re.sub(r'(["`$\\])', r"\\\1", value.replace("%", "%%"))
    return '"' + quoted.replace("\\", "\\\\") + '"'


_SAFE_EXEC_ARGUMENT = re.compile(r"^[A-Za-z0-9_@%+=:,./-]+$")


def _desktop_argument(value: str) -> str:
    value = str(value)
    if value and _SAFE_EXEC_ARGUMENT.fullmatch(value):
        return value.replace("%", "%%")
    return _desktop_quote(value)


def applications_dir() -> Path:
    return data_home().parent / "applications"


def icon_dir() -> Path:
    return data_home().parent / "icons" / "hicolor" / "256x256" / "apps"


def write_desktop_entry(game: GameDefinition, entrypoint: Path, run_arguments: list[str] | None = None) -> DesktopResult:
    icon_source = asset_directory() / "icons" / game.icon
    if not icon_source.is_file():
        raise FileNotFoundError(f"game icon not found: {icon_source}")
    icons = icon_dir()
    icons.mkdir(parents=True, exist_ok=True)
    icon_target = icons / f"{game.desktop_id}.png"
    shutil.copyfile(icon_source, icon_target)

    apps = applications_dir()
    apps.mkdir(parents=True, exist_ok=True)
    desktop_file = apps / f"{game.desktop_id}.desktop"
    arguments = run_arguments or ["run", game.id]
    exec_line = " ".join(
        _desktop_argument(str(value)) for value in [entrypoint.resolve(), *arguments]
    )
    content = f"""[Desktop Entry]
Type=Application
Name=ModFinder ({game.short_name})
Comment=Browse, install, and update {game.display_name} mods through Proton
Exec={exec_line}
Icon={game.desktop_id}
Terminal=false
Categories=Game;
Keywords=Owlcat;ModFinder;mods;{game.short_name};
StartupNotify=true
X-ModFinder-Game={game.id}
"""
    desktop_file.write_text(content, encoding="utf-8")
    desktop_file.chmod(0o644)

    validation = ""
    validator = shutil.which("desktop-file-validate")
    if validator:
        completed = subprocess.run(
            [validator, str(desktop_file)],
            text=True,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            check=False,
        )
        validation = (completed.stdout + completed.stderr).strip()
        if completed.returncode != 0:
            raise ValueError(f"desktop-file-validate failed for {desktop_file}: {validation}")
    updater = shutil.which("update-desktop-database")
    if updater:
        subprocess.run([updater, str(apps)], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, check=False)
    return DesktopResult(desktop_file=desktop_file, icon_file=icon_target, validation_output=validation)
