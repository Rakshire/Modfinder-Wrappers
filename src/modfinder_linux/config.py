"""XDG locations and optional user configuration."""

from __future__ import annotations

import os
import tomllib
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

APP_ID = "owlcat-modfinder-linux"


def _xdg_dir(env_name: str, default_suffix: str) -> Path:
    value = os.environ.get(env_name)
    if value:
        return Path(value).expanduser()
    return Path.home() / default_suffix


def config_home() -> Path:
    return _xdg_dir("XDG_CONFIG_HOME", ".config") / APP_ID


def data_home() -> Path:
    return _xdg_dir("XDG_DATA_HOME", ".local/share") / APP_ID


def cache_home() -> Path:
    return _xdg_dir("XDG_CACHE_HOME", ".cache") / APP_ID


@dataclass
class UserConfig:
    path: Path
    steam_root: str | None = None
    proton_dirs: dict[str, str] = field(default_factory=dict)
    app_dirs: dict[str, str] = field(default_factory=dict)

    def proton_dir_for(self, game_id: str) -> Path | None:
        value = self.proton_dirs.get(game_id)
        return Path(value).expanduser() if value else None

    def app_dir_for(self, game_id: str) -> Path | None:
        value = self.app_dirs.get(game_id)
        return Path(value).expanduser() if value else None


def default_config_path() -> Path:
    override = os.environ.get("MODFINDER_LINUX_CONFIG")
    if override:
        return Path(override).expanduser()
    return config_home() / "config.toml"


def load_user_config(path: Path | None = None) -> UserConfig:
    path = path or default_config_path()
    if not path.exists():
        return UserConfig(path=path)
    try:
        raw: dict[str, Any] = tomllib.loads(path.read_text(encoding="utf-8"))
    except (OSError, tomllib.TOMLDecodeError) as exc:
        raise ValueError(f"unable to read user configuration {path}: {exc}") from exc

    steam = raw.get("steam", {}) if isinstance(raw.get("steam", {}), dict) else {}
    proton = raw.get("proton", {}) if isinstance(raw.get("proton", {}), dict) else {}
    apps = raw.get("apps", {}) if isinstance(raw.get("apps", {}), dict) else {}
    return UserConfig(
        path=path,
        steam_root=steam.get("root") if isinstance(steam.get("root"), str) else None,
        proton_dirs={str(k): str(v) for k, v in proton.items() if isinstance(v, str)},
        app_dirs={str(k): str(v) for k, v in apps.items() if isinstance(v, str)},
    )
