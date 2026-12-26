"""Steam library, game-installation, and Proton-runtime discovery."""

from __future__ import annotations

import os
import re
from dataclasses import dataclass
from pathlib import Path
from typing import Iterable

from .config import UserConfig
from .errors import DiscoveryError
from .games import GameDefinition
from .vdf import find_key_ci, get_ci, load


@dataclass(frozen=True)
class GameInstall:
    library: Path
    root: Path
    compat_data: Path
    manifest: Path | None


@dataclass(frozen=True)
class ProtonTool:
    name: str
    root: Path
    wine_bin: Path
    win32u_so: Path


@dataclass(frozen=True)
class GameContext:
    game: GameDefinition
    steam_root: Path
    library: Path
    game_root: Path
    compat_data: Path
    prefix: Path
    proton_name: str | None
    proton_dir: Path | None
    wine_bin: Path | None
    win32u_so: Path | None
    proton_error: str | None = None

    def _template_values(self) -> dict[str, str]:
        return {
            "game": str(self.game_root),
            "prefix": str(self.prefix),
            "compat_data": str(self.compat_data),
            "library": str(self.library),
            "steam_root": str(self.steam_root),
        }

    def render_path(self, template: str) -> Path:
        return Path(template.format(**self._template_values())).expanduser()

    @property
    def umm_mods(self) -> Path:
        return self.render_path(self.game.umm_mods_template)

    @property
    def umm_params(self) -> Path:
        return self.render_path(self.game.umm_params_template)

    @property
    def owlcat_mods(self) -> Path:
        return self.render_path(self.game.owlcat_mods_template)

    @property
    def portraits(self) -> Path:
        return self.render_path(self.game.portraits_template)

    @property
    def modfinder_settings_file(self) -> Path:
        return self.render_path(self.game.settings_file_template)

    @property
    def drive_letter(self) -> str:
        return self.game.steam_drive.lower()

    @property
    def drive_link(self) -> Path:
        return self.prefix / "dosdevices" / f"{self.drive_letter}:"

    @property
    def windows_game_path(self) -> str:
        try:
            relative = self.game_root.resolve(strict=False).relative_to(
                self.library.resolve(strict=False)
            )
        except ValueError:
            relative = Path("steamapps") / "common" / self.game.installdir
        windows_relative = str(relative).replace("/", "\\")
        return f"{self.drive_letter.upper()}:\\{windows_relative}"


def _clean(path: str | Path) -> Path:
    return Path(path).expanduser().resolve(strict=False)


def steam_root_candidates() -> list[Path]:
    home = Path.home()
    return [
        home / ".local/share/Steam",
        home / ".steam/steam",
        home / ".steam/root",
        home / ".var/app/com.valvesoftware.Steam/.local/share/Steam",
        home / ".var/app/com.valvesoftware.Steam/.steam/steam",
        home / "snap/steam/common/.local/share/Steam",
        home / ".snap/data/steam/common/.local/share/Steam",
    ]


def find_steam_roots(user_config: UserConfig | None = None) -> list[Path]:
    """Return valid Steam roots, with an explicit override taking precedence."""
    for value in (
        os.environ.get("STEAM_ROOT"),
        user_config.steam_root if user_config else None,
    ):
        if value:
            candidate = _clean(value)
            if (candidate / "steamapps").is_dir():
                return [candidate]
            raise DiscoveryError(f"configured Steam root does not look valid: {candidate}")

    roots: list[Path] = []
    for candidate in steam_root_candidates():
        candidate = candidate.expanduser().resolve(strict=False)
        if (candidate / "steamapps").is_dir() and candidate not in roots:
            roots.append(candidate)
    if roots:
        return roots
    raise DiscoveryError(
        "Steam was not found. Set STEAM_ROOT or configure steam.root in "
        f"{user_config.path if user_config else 'the user config'}."
    )


def find_steam_root(user_config: UserConfig | None = None) -> Path:
    return find_steam_roots(user_config)[0]


def discover_libraries(steam_root: Path) -> list[Path]:
    libraries: list[Path] = []

    def add(path: Path) -> None:
        path = path.expanduser().resolve(strict=False)
        if path not in libraries and (path / "steamapps").is_dir():
            libraries.append(path)

    add(steam_root)
    library_file = steam_root / "steamapps" / "libraryfolders.vdf"
    if library_file.exists():
        try:
            data = load(library_file)
            root = get_ci(data, "libraryfolders", {})
            if isinstance(root, dict):
                for key, value in root.items():
                    if not str(key).isdigit():
                        continue
                    if isinstance(value, str):
                        add(Path(value))
                    elif isinstance(value, dict):
                        path = get_ci(value, "path")
                        if isinstance(path, str):
                            add(Path(path))
        except Exception:
            # A malformed library file should not hide the primary Steam library.
            pass
    return libraries


def _appmanifest_installdir(path: Path) -> str | None:
    try:
        data = load(path)
    except Exception:
        return None
    app_state = get_ci(data, "AppState", data)
    if not isinstance(app_state, dict):
        return None
    installdir = get_ci(app_state, "installdir")
    return str(installdir) if installdir else None


def find_game_install(game: GameDefinition, libraries: Iterable[Path]) -> GameInstall:
    selected_library: Path | None = None
    selected_root: Path | None = None
    selected_manifest: Path | None = None
    fallback_library: Path | None = None
    fallback_root: Path | None = None

    for library in libraries:
        steamapps = library / "steamapps"
        manifest = steamapps / f"appmanifest_{game.steam_appid}.acf"
        if manifest.exists():
            installdir = _appmanifest_installdir(manifest) or game.installdir
            selected_library = library
            selected_root = steamapps / "common" / installdir
            selected_manifest = manifest
            break
        guessed = steamapps / "common" / game.installdir
        if guessed.exists() and fallback_root is None:
            fallback_library = library
            fallback_root = guessed

    if selected_root is None:
        selected_library = fallback_library
        selected_root = fallback_root

    if selected_library is None or selected_root is None:
        raise DiscoveryError(
            f"{game.display_name} (Steam app {game.steam_appid}) was not found in any "
            "discovered Steam library."
        )

    same_library_compat = selected_library / "steamapps" / "compatdata" / str(game.steam_appid)
    compat_data = same_library_compat
    if not same_library_compat.exists():
        for library in libraries:
            candidate = library / "steamapps" / "compatdata" / str(game.steam_appid)
            if candidate.exists():
                compat_data = candidate
                break

    return GameInstall(
        library=selected_library,
        root=selected_root,
        compat_data=compat_data,
        manifest=selected_manifest,
    )


def configured_compat_tool_name(steam_root: Path, key: str | int) -> str | None:
    """Return the tool mapped to an app id, or to "0" for Steam's global default."""
    config_file = steam_root / "config" / "config.vdf"
    if not config_file.exists():
        return None
    try:
        data = load(config_file)
    except Exception:
        return None
    mapping = find_key_ci(data, "CompatToolMapping")
    if not isinstance(mapping, dict):
        return None
    entry = get_ci(mapping, str(key))
    name = get_ci(entry, "name") if isinstance(entry, dict) else None
    return name if isinstance(name, str) and name else None


def _tool_binary_candidates(root: Path) -> tuple[Path, Path]:
    files_root = root / "files"
    dist_root = root / "dist"
    if files_root.is_dir():
        base = files_root
    elif dist_root.is_dir():
        base = dist_root
    else:
        base = files_root
    win32u_candidates = (
        base / "lib" / "wine" / "x86_64-unix" / "win32u.so",
        base / "lib64" / "wine" / "x86_64-unix" / "win32u.so",
    )
    win32u = next((path for path in win32u_candidates if path.exists()), win32u_candidates[0])
    # Proton 10 and older ship a 32-bit "wine" plus "wine64"; newer builds only
    # have a 64-bit "wine".  ModFinder and its .NET runtime are 64-bit.
    wine64 = base / "bin" / "wine64"
    return wine64 if wine64.is_file() else base / "bin" / "wine", win32u


def _read_compat_manifest(manifest: Path) -> list[tuple[str, Path]]:
    try:
        data = load(manifest)
    except Exception:
        return []
    root_obj = get_ci(data, "compatibilitytools", {})
    tools_obj = get_ci(root_obj, "compat_tools", {}) if isinstance(root_obj, dict) else {}
    if not isinstance(tools_obj, dict):
        return []
    result: list[tuple[str, Path]] = []
    for name, value in tools_obj.items():
        if not isinstance(value, dict):
            continue
        install_path = get_ci(value, "install_path", ".")
        install_path = str(install_path or ".")
        base = manifest.parent
        root = base if install_path == "." else (base / install_path)
        result.append((str(name), root.resolve(strict=False)))
    return result


def _official_proton_names(directory_name: str) -> tuple[str, ...]:
    """Map a Valve Proton directory to the internal names Steam's config uses.

    Valve's own builds have no compatibilitytool.vdf.  Steam refers to them as
    proton_experimental, proton_hotfix, proton_9 ("Proton 9.0 (Beta)") or
    proton_513 ("Proton 5.13").
    """
    folded = directory_name.casefold()
    if folded == "proton - experimental":
        return ("proton_experimental",)
    if folded == "proton hotfix":
        return ("proton_hotfix",)
    match = re.match(r"proton (\d+)\.(\d+)\b", folded)
    if not match:
        return ()
    major, minor = match.groups()
    names = (f"proton_{major}{minor}",)
    return (f"proton_{major}", *names) if minor == "0" else names


def last_used_proton(compat_data: Path) -> ProtonTool | None:
    """Return the Proton build that last ran this prefix, if still installed.

    Proton records its own resource paths in compatdata/<appid>/config_info.
    """
    try:
        lines = (compat_data / "config_info").read_text(encoding="utf-8", errors="replace").splitlines()
    except OSError:
        return None
    for line in lines:
        if not line.startswith("/"):
            continue
        for parent in Path(line).parents:
            if parent.name in {"files", "dist"} and (parent / "bin" / "wine").is_file():
                return _proton_override_path(parent.parent)
    return None


def discover_proton_tools(steam_root: Path, libraries: Iterable[Path]) -> dict[str, ProtonTool]:
    tools: dict[str, ProtonTool] = {}

    def add(name: str, root: Path) -> None:
        if not root.exists() or name in tools:
            return
        wine, win32u = _tool_binary_candidates(root)
        tools[name] = ProtonTool(name=name, root=root, wine_bin=wine, win32u_so=win32u)

    custom_dirs = [
        steam_root / "compatibilitytools.d",
        Path("/usr/local/share/steam/compatibilitytools.d"),
        Path("/usr/share/steam/compatibilitytools.d"),
    ]
    for custom_dir in custom_dirs:
        if not custom_dir.is_dir():
            continue
        for child in sorted(custom_dir.iterdir()):
            manifests: list[Path] = []
            if child.is_dir():
                manifest = child / "compatibilitytool.vdf"
                if manifest.exists():
                    manifests.append(manifest)
            elif child.name == "compatibilitytool.vdf" or child.suffix == ".vdf":
                manifests.append(child)
            for manifest in manifests:
                entries = _read_compat_manifest(manifest)
                if entries:
                    for name, root in entries:
                        if not root.is_absolute():
                            root = (manifest.parent / root).resolve(strict=False)
                        add(name, root)
                elif child.is_dir():
                    add(child.name, child)

    for library in libraries:
        common = library / "steamapps" / "common"
        if not common.is_dir():
            continue
        for child in sorted(common.iterdir()):
            manifest = child / "compatibilitytool.vdf" if child.is_dir() else None
            if manifest and manifest.exists():
                for name, root in _read_compat_manifest(manifest):
                    add(name, root)
            elif child.is_dir():
                if _tool_binary_candidates(child)[0].is_file():
                    for name in _official_proton_names(child.name):
                        add(name, child)
    return tools


def _proton_override_path(value: str | Path) -> ProtonTool:
    root = _clean(value)
    wine, win32u = _tool_binary_candidates(root)
    return ProtonTool(name=root.name, root=root, wine_bin=wine, win32u_so=win32u)


def _configured_value_for_game(values, game: GameDefinition) -> str | None:
    if game.id in values:
        return values[game.id]
    for alias in game.aliases:
        if alias in values:
            return values[alias]
    return None


def _find_named_tool(
    name: str | None,
    tools: dict[str, ProtonTool],
    steam_root: Path,
    libraries: Iterable[Path],
) -> ProtonTool | None:
    if not name:
        return None
    if name in tools:
        return tools[name]
    for parent in (steam_root / "compatibilitytools.d", *(lib / "steamapps" / "common" for lib in libraries)):
        if (parent / name).is_dir():
            return _proton_override_path(parent / name)
    return None


def resolve_proton(
    steam_root: Path,
    libraries: Iterable[Path],
    game: GameDefinition,
    user_config: UserConfig | None = None,
    cli_override: str | Path | None = None,
    compat_data: Path | None = None,
) -> ProtonTool:
    override = cli_override or os.environ.get("PROTON_DIR")
    if override:
        return _proton_override_path(override)
    if user_config:
        configured = _configured_value_for_game(user_config.proton_dirs, game)
        if configured:
            return _proton_override_path(configured)

    # A per-game choice wins.  Without one Steam may pick a Valve-recommended
    # build instead of the global default, so prefer what actually ran the game.
    tools = discover_proton_tools(steam_root, libraries)
    chosen = configured_compat_tool_name(steam_root, game.steam_appid)
    default = configured_compat_tool_name(steam_root, 0)
    tool = (
        _find_named_tool(chosen, tools, steam_root, libraries)
        or (last_used_proton(compat_data) if compat_data else None)
        or _find_named_tool(default, tools, steam_root, libraries)
    )
    if tool:
        return tool
    if chosen or default:
        raise DiscoveryError(
            f"Steam is configured to use Proton tool {chosen or default!r}, but it was not found. "
            "Install it in Steam and launch the game once, or pass --proton-dir."
        )
    raise DiscoveryError(
        f"Could not determine which Proton build runs app {game.steam_appid}. "
        "Launch the game once through Steam, or pass --proton-dir."
    )


def resolve_game_context(
    game: GameDefinition,
    user_config: UserConfig | None = None,
    proton_override: str | Path | None = None,
) -> GameContext:
    install: GameInstall | None = None
    steam_root: Path | None = None
    libraries: list[Path] = []
    discovery_errors: list[str] = []
    for candidate_root in find_steam_roots(user_config):
        candidate_libraries = discover_libraries(candidate_root)
        try:
            candidate_install = find_game_install(game, candidate_libraries)
        except DiscoveryError as exc:
            discovery_errors.append(str(exc))
            continue
        steam_root = candidate_root
        libraries = candidate_libraries
        install = candidate_install
        break
    if install is None or steam_root is None:
        detail = " ".join(dict.fromkeys(discovery_errors))
        raise DiscoveryError(
            detail
            or f"{game.display_name} (Steam app {game.steam_appid}) was not found in any Steam installation."
        )
    proton_name = None
    proton_dir = None
    wine_bin = None
    win32u_so = None
    proton_error = None
    try:
        proton = resolve_proton(
            steam_root,
            libraries,
            game,
            user_config=user_config,
            cli_override=proton_override,
            compat_data=install.compat_data,
        )
        proton_name = proton.name
        proton_dir = proton.root
        wine_bin = proton.wine_bin
        win32u_so = proton.win32u_so
    except DiscoveryError as exc:
        proton_error = str(exc)

    return GameContext(
        game=game,
        steam_root=steam_root,
        library=install.library,
        game_root=install.root,
        compat_data=install.compat_data,
        prefix=install.compat_data / "pfx",
        proton_name=proton_name,
        proton_dir=proton_dir,
        wine_bin=wine_bin,
        win32u_so=win32u_so,
        proton_error=proton_error,
    )
