"""High-level installation orchestration."""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path

from .audit import AuditReport, audit_game
from .desktop import DesktopResult, write_desktop_entry
from .dotnet import bootstrap_dotnet, dotnet_list_runtimes, validate_modfinder_runtimeconfig
from .errors import InstallError
from .launcher import ensure_steam_drive_link
from .releases import InstalledModFinder, install_modfinder
from .settings import prepare_modfinder_settings
from .steam import GameContext


@dataclass(frozen=True)
class InstallSummary:
    modfinder: InstalledModFinder
    dotnet_root: Path
    dotnet_changed: bool
    settings_file: Path
    settings_changed: bool
    desktop: DesktopResult | None
    audit: AuditReport
    runtime_list_output: str


def install_game(
    context: GameContext,
    cache_dir: Path,
    explicit_app_dir: str | Path | None = None,
    force: bool = False,
    desktop: bool = True,
    entrypoint: Path | None = None,
) -> InstallSummary:
    game_exe = context.game_root / context.game.executable
    if not game_exe.is_file():
        raise InstallError(f"{context.game.display_name} executable was not found at {game_exe}")
    if not context.prefix.is_dir():
        raise InstallError(f"the Proton prefix does not exist at {context.prefix}; launch the game once first")
    if context.proton_error:
        raise InstallError(context.proton_error)
    if not context.wine_bin or not context.wine_bin.is_file():
        raise InstallError(f"the Proton Wine executable was not found: {context.wine_bin}")

    modfinder = install_modfinder(
        context.game,
        cache_dir=cache_dir,
        explicit_app_dir=explicit_app_dir,
        force=force,
    )
    validate_modfinder_runtimeconfig(modfinder.path, context.game.dotnet_version)
    dotnet_root, dotnet_changed = bootstrap_dotnet(context.game.dotnet_version, cache_dir)

    verification = dotnet_list_runtimes(context.wine_bin, context.prefix, dotnet_root)
    runtime_output = (verification.stdout + verification.stderr).strip()
    if verification.returncode != 0 or "Microsoft.WindowsDesktop.App" not in verification.stdout:
        raise InstallError(
            "the private .NET runtime did not verify inside the Proton prefix. "
            "If the game is open, close it and try again. "
            f"exit={verification.returncode}; output={runtime_output}"
        )

    ensure_steam_drive_link(context)
    settings_file, settings_changed = prepare_modfinder_settings(context)
    desktop_result = None
    if desktop:
        if entrypoint is None:
            raise InstallError("entrypoint is required when desktop entry generation is enabled")
        run_arguments = ["run", context.game.id]
        if explicit_app_dir:
            run_arguments.extend(["--app-dir", str(modfinder.path)])
        desktop_result = write_desktop_entry(context.game, entrypoint, run_arguments)

    return InstallSummary(
        modfinder=modfinder,
        dotnet_root=dotnet_root,
        dotnet_changed=dotnet_changed,
        settings_file=settings_file,
        settings_changed=settings_changed,
        desktop=desktop_result,
        audit=audit_game(context),
        runtime_list_output=verification.stdout.strip(),
    )
