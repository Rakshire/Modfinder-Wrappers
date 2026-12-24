"""Game-definition loading and validation."""

from __future__ import annotations

import tomllib
from dataclasses import dataclass
from importlib import resources
from pathlib import Path
from typing import Any

from .errors import DiscoveryError


@dataclass(frozen=True)
class GameDefinition:
    id: str
    display_name: str
    short_name: str
    steam_appid: int
    installdir: str
    executable: str
    steam_drive: str
    modfinder_repo: str
    modfinder_asset: str
    window_title: str
    settings_file_template: str
    auto_path_key: str
    manual_path_key: str
    desktop_id: str
    icon: str
    umm_mods_template: str
    umm_params_template: str
    owlcat_mods_template: str
    portraits_template: str
    missing_mod_infra_hint: str
    dotnet_version: str
    aliases: tuple[str, ...]
    source_path: Path


_REQUIRED_TOP = (
    "id",
    "display_name",
    "short_name",
    "steam_appid",
    "installdir",
    "executable",
    "steam_drive",
)
_REQUIRED_MODFINDER = (
    "repo",
    "asset",
    "window_title",
    "settings_file",
    "auto_path_key",
    "manual_path_key",
    "desktop_id",
    "icon",
)
_REQUIRED_PATHS = (
    "umm_mods",
    "umm_params",
    "owlcat_mods",
    "portraits",
    "missing_mod_infra_hint",
)


def _need(section: dict[str, Any], key: str, section_name: str, path: Path) -> Any:
    if key not in section:
        raise DiscoveryError(f"{path}: missing required key {section_name}.{key}")
    return section[key]


def load_game(path: str | Path) -> GameDefinition:
    path = Path(path)
    try:
        raw = tomllib.loads(path.read_text(encoding="utf-8"))
    except (OSError, tomllib.TOMLDecodeError) as exc:
        raise DiscoveryError(f"unable to read game definition {path}: {exc}") from exc

    for key in _REQUIRED_TOP:
        _need(raw, key, "", path)
    modfinder = raw.get("modfinder")
    paths = raw.get("paths")
    dotnet = raw.get("dotnet", {})
    if not isinstance(modfinder, dict) or not isinstance(paths, dict):
        raise DiscoveryError(f"{path}: [modfinder] and [paths] sections are required")
    for key in _REQUIRED_MODFINDER:
        _need(modfinder, key, "modfinder", path)
    for key in _REQUIRED_PATHS:
        _need(paths, key, "paths", path)
    if not isinstance(dotnet, dict) or not dotnet.get("version"):
        raise DiscoveryError(f"{path}: missing required key dotnet.version")

    raw_aliases = raw.get("aliases", [])
    if not isinstance(raw_aliases, list) or any(not isinstance(value, str) for value in raw_aliases):
        raise DiscoveryError(f"{path}: aliases must be a list of strings")

    return GameDefinition(
        id=str(raw["id"]),
        display_name=str(raw["display_name"]),
        short_name=str(raw["short_name"]),
        steam_appid=int(raw["steam_appid"]),
        installdir=str(raw["installdir"]),
        executable=str(raw["executable"]),
        steam_drive=str(raw["steam_drive"]).lower(),
        modfinder_repo=str(modfinder["repo"]),
        modfinder_asset=str(modfinder["asset"]),
        window_title=str(modfinder["window_title"]),
        settings_file_template=str(modfinder["settings_file"]),
        auto_path_key=str(modfinder["auto_path_key"]),
        manual_path_key=str(modfinder["manual_path_key"]),
        desktop_id=str(modfinder["desktop_id"]),
        icon=str(modfinder["icon"]),
        umm_mods_template=str(paths["umm_mods"]),
        umm_params_template=str(paths["umm_params"]),
        owlcat_mods_template=str(paths["owlcat_mods"]),
        portraits_template=str(paths["portraits"]),
        missing_mod_infra_hint=str(paths["missing_mod_infra_hint"]),
        dotnet_version=str(dotnet["version"]),
        aliases=tuple(raw_aliases),
        source_path=path,
    )


def load_games(directory: str | Path) -> dict[str, GameDefinition]:
    directory = Path(directory)
    games: dict[str, GameDefinition] = {}
    aliases_seen: dict[str, str] = {}
    for path in sorted(directory.glob("*.toml")):
        game = load_game(path)
        if game.id in games:
            raise DiscoveryError(f"duplicate game id {game.id!r} in {path}")
        for alias in game.aliases:
            if alias in aliases_seen:
                raise DiscoveryError(
                    f"game alias {alias!r} in {path} conflicts with alias for {aliases_seen[alias]!r}"
                )
            aliases_seen[alias] = game.id
        games[game.id] = game
    for game in games.values():
        for alias in game.aliases:
            if alias in games:
                raise DiscoveryError(f"game alias {alias!r} conflicts with game id {alias!r}")
    if not games:
        raise DiscoveryError(f"no game definitions found in {directory}")
    return games


def game_directory() -> Path:
    """Location of bundled game definitions.

    Definitions live inside the Python package so non-editable installations
    work as well as source checkouts.  A top-level games/ directory, if a
    downstream source tree provides one, intentionally takes precedence for
    development overrides.
    """
    project_override = Path(__file__).resolve().parents[2] / "games"
    if project_override.is_dir():
        return project_override
    return Path(str(resources.files("modfinder_linux") / "data" / "games"))


def asset_directory() -> Path:
    project_override = Path(__file__).resolve().parents[2] / "assets"
    if project_override.is_dir():
        return project_override
    return Path(str(resources.files("modfinder_linux") / "data"))
