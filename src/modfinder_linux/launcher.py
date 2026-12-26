"""Launch preparation and validation."""

from __future__ import annotations

import os
from dataclasses import dataclass
from pathlib import Path

from .dotnet import runtime_status, validate_modfinder_runtimeconfig, wine_environment
from .errors import InstallError, LaunchError
from .steam import GameContext
from .wine_dnd import PatchResult, bwrap_path, bwrap_problem, inspect_win32u_patch, prepare_win32u_patch


@dataclass(frozen=True)
class LaunchPreparation:
    command: list[str]
    env: dict[str, str]
    patch_result: PatchResult | None
    dotnet_source: str | None
    dotnet_windows_root: str | None
    uses_bwrap: bool
    overlay_problem: str | None = None


def validate_for_launch(context: GameContext, app_dir: Path) -> list[str]:
    errors: list[str] = []
    modfinder_exe = app_dir / "ModFinder.exe"
    if not modfinder_exe.is_file():
        errors.append(f"ModFinder.exe was not found at {modfinder_exe}; run the install command first")
    if not (context.game_root / context.game.executable).is_file():
        errors.append(
            f"{context.game.display_name} executable was not found at "
            f"{context.game_root / context.game.executable}"
        )
    if not context.prefix.is_dir():
        errors.append(f"the Proton prefix does not exist yet: {context.prefix}; launch the game once")
    if context.proton_error:
        errors.append(context.proton_error)
    elif not context.wine_bin or not context.wine_bin.is_file():
        errors.append(f"the Proton Wine executable was not found: {context.wine_bin}")
    if not context.umm_params.is_file():
        errors.append(f"{context.umm_params} was not found. {context.game.missing_mod_infra_hint}")
    runtime = runtime_status(context.prefix, preferred_version=context.game.dotnet_version)
    if not runtime.ok:
        errors.append(f".NET problem: {runtime.message}; run the install command first")
    elif runtime.versions:
        try:
            validate_modfinder_runtimeconfig(app_dir, runtime.versions[-1])
        except InstallError as exc:
            errors.append(str(exc))
    return errors


def ensure_steam_drive_link(context: GameContext) -> None:
    link = context.drive_link
    target = str(context.library)
    if link.is_symlink():
        if os.readlink(link) != target:
            link.unlink()
            link.symlink_to(target, target_is_directory=True)
        return
    if link.exists():
        raise LaunchError(f"{link} exists but is not a symlink; not replacing it")
    link.parent.mkdir(parents=True, exist_ok=True)
    link.symlink_to(target, target_is_directory=True)


def windows_z_path(path: Path) -> str:
    return "Z:" + str(path).replace("/", "\\")


def prepare_launch(
    context: GameContext,
    app_dir: Path,
    modfinder_args: list[str] | None = None,
    use_dnd_fix: bool = True,
    cache_dir: Path | None = None,
    dry_run: bool = False,
) -> LaunchPreparation:
    """Validate and build the launch command.  dry_run changes nothing on disk."""
    errors = validate_for_launch(context, app_dir)
    if errors:
        raise LaunchError("\n".join(errors))
    if not dry_run:
        ensure_steam_drive_link(context)

    assert context.wine_bin is not None
    modfinder_exe = app_dir / "ModFinder.exe"
    modfinder_win = windows_z_path(modfinder_exe)
    runtime = runtime_status(context.prefix, preferred_version=context.game.dotnet_version)
    env = wine_environment(context.prefix, runtime.windows_root if runtime.ok else None)

    patch_result: PatchResult | None = None
    command = [str(context.wine_bin), modfinder_win]
    uses_bwrap = False
    overlay_problem = None
    if (
        use_dnd_fix
        and cache_dir is not None
        and context.win32u_so is not None
        and context.win32u_so.is_file()
    ):
        patch_result = (inspect_win32u_patch if dry_run else prepare_win32u_patch)(context.win32u_so, cache_dir)
        needs_overlay = patch_result.path is not None
        if needs_overlay:
            overlay_problem = bwrap_problem()
        if needs_overlay and overlay_problem is None:
            command = [
                bwrap_path() or "bwrap",
                "--dev-bind",
                "/",
                "/",
                "--ro-bind",
                str(patch_result.path),
                str(context.win32u_so),
                "--",
                str(context.wine_bin),
                modfinder_win,
            ]
            uses_bwrap = True

    command.extend(modfinder_args or [])
    return LaunchPreparation(
        command=command,
        env=env,
        patch_result=patch_result,
        dotnet_source=runtime.source if runtime.ok else None,
        dotnet_windows_root=runtime.windows_root if runtime.ok else None,
        uses_bwrap=uses_bwrap,
        overlay_problem=overlay_problem,
    )


def exec_launch(preparation: LaunchPreparation) -> None:
    os.execvpe(preparation.command[0], preparation.command, preparation.env)
