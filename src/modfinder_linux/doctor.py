"""Read-only installation diagnostics."""

from __future__ import annotations

import json
import os
from dataclasses import dataclass
from pathlib import Path

from .audit import audit_game
from .dotnet import runtime_status
from .steam import GameContext
from .wine_dnd import bwrap_path, bwrap_problem, inspect_win32u_patch


@dataclass(frozen=True)
class CheckResult:
    name: str
    status: str  # ok, warn, fail, info
    detail: str
    hint: str = ""


def gather_checks(context: GameContext, app_dir: Path, cache_dir: Path) -> list[CheckResult]:
    checks: list[CheckResult] = []

    def add(name: str, ok: bool, detail: str, hint: str = "", warn: bool = False) -> None:
        checks.append(CheckResult(name, "warn" if warn else ("ok" if ok else "fail"), detail, hint))

    game_exe = context.game_root / context.game.executable
    add("game installation", game_exe.is_file(), str(game_exe))

    prefix_exists = context.prefix.is_dir()
    add("Proton prefix", prefix_exists, str(context.prefix), "launch the game once first")

    if context.proton_error:
        checks.append(CheckResult("Proton runtime", "fail", context.proton_error, "pass --proton-dir or configure a proton override"))
    else:
        wine_ok = bool(context.wine_bin and context.wine_bin.is_file())
        detail = f"{context.proton_name or 'unknown'}: {context.wine_bin}"
        add("Proton runtime", wine_ok, detail)

    add(
        "Unity Mod Manager state",
        context.umm_params.is_file(),
        str(context.umm_params),
        context.game.missing_mod_infra_hint,
    )

    runtime = runtime_status(context.prefix, preferred_version=context.game.dotnet_version)
    add(".NET Desktop Runtime", runtime.ok, runtime.message, "run the install command")

    modfinder_exe = app_dir / "ModFinder.exe"
    add("ModFinder installation", modfinder_exe.is_file(), str(modfinder_exe), "run the install command")

    settings = context.modfinder_settings_file
    if settings.is_file():
        try:
            data = json.loads(settings.read_text(encoding="utf-8-sig"))
            configured = data.get(context.game.auto_path_key) if isinstance(data, dict) else None
            if configured == context.windows_game_path:
                checks.append(CheckResult("ModFinder game path", "ok", f"{settings}: {configured}"))
            else:
                checks.append(CheckResult("ModFinder game path", "warn", f"{settings}: {configured!r}, expected {context.windows_game_path!r}", "run the install command to prepare settings"))
        except (OSError, json.JSONDecodeError, UnicodeDecodeError) as exc:
            checks.append(CheckResult("ModFinder game path", "fail", f"cannot read {settings}: {exc}"))
    else:
        checks.append(CheckResult("ModFinder game path", "warn", f"{settings} does not exist yet", "run the install command to prepare settings"))

    link = context.drive_link
    expected = str(context.library)
    if link.is_symlink() and os.readlink(link) == expected:
        checks.append(CheckResult("Steam library drive", "ok", f"{link} -> {expected}"))
    elif link.is_symlink():
        checks.append(CheckResult("Steam library drive", "warn", f"{link} points to {os.readlink(link)}, expected {expected}", "the run command will correct it"))
    elif link.exists():
        checks.append(CheckResult("Steam library drive", "fail", f"{link} exists but is not a symlink"))
    else:
        checks.append(CheckResult("Steam library drive", "warn", f"{link} does not exist yet", "the run command will create it"))

    problem = bwrap_problem()
    if problem is None:
        checks.append(CheckResult("bubblewrap", "ok", bwrap_path() or "bwrap"))
    else:
        checks.append(CheckResult("bubblewrap", "warn", problem, "ModFinder still runs, but without the drag-and-drop fix; see the README troubleshooting section"))

    if context.win32u_so and context.win32u_so.is_file():
        patch = inspect_win32u_patch(context.win32u_so, cache_dir)
        status = "ok" if patch.status in {"patch-needed", "cached", "already-fixed", "not-affected"} else "warn"
        checks.append(CheckResult("Wine drag-and-drop", status, patch.message))
    else:
        checks.append(CheckResult("Wine drag-and-drop", "warn", "win32u.so was not found for the selected Proton runtime"))

    report = audit_game(context)
    if report.ok:
        checks.append(CheckResult("mod directory audit", "ok", f"UMM mods: {report.umm_mods_scanned}; Owlcat mods: {report.owlcat_mods_scanned}"))
    else:
        severity = "fail" if report.errors else "warn"
        checks.append(CheckResult("mod directory audit", severity, f"{len(report.errors)} errors, {len(report.warnings)} warnings", "run audit-mods for details"))
    return checks


def has_failures(checks: list[CheckResult]) -> bool:
    return any(check.status == "fail" for check in checks)
