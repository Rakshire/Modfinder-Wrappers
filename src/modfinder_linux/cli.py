"""Command-line interface."""

from __future__ import annotations

import argparse
import shlex
import shutil
import sys
from pathlib import Path

from . import __version__
from .audit import audit_game, fix_name_mismatches
from .config import cache_home, load_user_config
from .doctor import gather_checks, has_failures
from .errors import DiscoveryError, ModFinderLinuxError
from .games import game_directory, load_games
from .installer import install_game
from .launcher import exec_launch, prepare_launch
from .releases import configured_app_dir, resolve_app_dir
from .steam import resolve_game_context


def project_root() -> Path:
    return Path(__file__).resolve().parents[2]


def entrypoint_path() -> Path:
    source_entry = project_root() / "modfinder-linux"
    if source_entry.is_file():
        return source_entry
    argv0 = Path(sys.argv[0]).resolve(strict=False)
    if argv0.name == "modfinder-linux" and argv0.is_file():
        return argv0
    installed = shutil.which("modfinder-linux")
    return Path(installed) if installed else source_entry


def _load_games():
    return load_games(game_directory())


def _game_or_error(games, game_id: str):
    if game_id in games:
        return games[game_id]
    for game in games.values():
        if game_id in game.aliases:
            return game
    choices = ", ".join(sorted(games))
    raise DiscoveryError(f"unknown game {game_id!r}; available games: {choices}")


def _print_checks(checks) -> None:
    width = max((len(check.name) for check in checks), default=0)
    for check in checks:
        print(f"{check.status.upper():5}  {check.name:<{width}}  {check.detail}")
        if check.hint and check.status != "ok":
            print(f"       {'':<{width}}  hint: {check.hint}")


def cmd_list(args) -> int:
    games = _load_games()
    for game in sorted(games.values(), key=lambda item: item.id):
        aliases = f" [aliases: {', '.join(game.aliases)}]" if game.aliases else ""
        print(f"{game.id:28} {game.display_name} (Steam app {game.steam_appid}){aliases}")
    return 0


def _resolve_context(args, games):
    user_config = load_user_config(Path(args.config).expanduser() if args.config else None)
    game = _game_or_error(games, args.game)
    context = resolve_game_context(game, user_config=user_config, proton_override=args.proton_dir)
    return user_config, game, context


def cmd_doctor(args) -> int:
    games = _load_games()
    user_config, game, context = _resolve_context(args, games)
    app_dir = resolve_app_dir(game, user_config, args.app_dir)
    print(f"Game:       {game.display_name}")
    print(f"Steam:      {context.steam_root}")
    print(f"Library:    {context.library}")
    print(f"Game root:  {context.game_root}")
    print(f"Prefix:     {context.prefix}")
    print(f"ModFinder:  {app_dir}")
    print()
    checks = gather_checks(context, app_dir, cache_home() / "wine-dnd")
    _print_checks(checks)
    return 1 if has_failures(checks) else 0


def cmd_install(args) -> int:
    games = _load_games()
    user_config, game, context = _resolve_context(args, games)
    print(f"Installing ModFinder for {game.display_name}...")
    app_override = args.app_dir or configured_app_dir(game, user_config)
    summary = install_game(
        context,
        cache_dir=cache_home(),
        explicit_app_dir=app_override,
        force=args.force,
        desktop=not args.no_desktop,
        entrypoint=entrypoint_path(),
    )
    print(f"ModFinder:  {summary.modfinder.path} ({summary.modfinder.tag})")
    if summary.modfinder.backup:
        print(f"Backup:     replaced files were saved in {summary.modfinder.backup}")
    print(f".NET:       {summary.dotnet_root} ({'installed/updated' if summary.dotnet_changed else 'already present'})")
    for line in summary.runtime_list_output.splitlines():
        print(f"            {line}")
    print(f"Settings:   {summary.settings_file} ({'prepared' if summary.settings_changed else 'already correct'})")
    if summary.desktop:
        print(f"Desktop:    {summary.desktop.desktop_file}")
    print(f"Audit:      {summary.audit.umm_mods_scanned} UMM mods, {summary.audit.owlcat_mods_scanned} Owlcat mods scanned")
    if summary.audit.findings:
        print("Audit findings:")
        for finding in summary.audit.findings:
            print(f"  {finding.severity.upper():7} {finding.path}: {finding.message}")
        print("Run audit-mods for details or --fix --yes after reviewing them.")
    print("Installation complete.")
    return 0


def cmd_run(args) -> int:
    games = _load_games()
    user_config, game, context = _resolve_context(args, games)
    app_dir = resolve_app_dir(game, user_config, args.app_dir)
    modfinder_args = list(args.modfinder_args or [])
    if modfinder_args and modfinder_args[0] == "--":
        modfinder_args = modfinder_args[1:]
    preparation = prepare_launch(
        context,
        app_dir,
        modfinder_args=modfinder_args,
        use_dnd_fix=not args.no_dnd_fix,
        cache_dir=cache_home() / "wine-dnd",
        dry_run=args.print_command,
    )
    if args.print_command:
        print(shlex.join(preparation.command))
        for name in ("WINEPREFIX", "DOTNET_ROOT", "WINEFSYNC", "WINEESYNC"):
            if preparation.env.get(name):
                print(f"{name}={shlex.quote(preparation.env[name])}")
        print(f"drag-and-drop patch: {preparation.patch_result.message if preparation.patch_result else 'not used'}")
        if preparation.overlay_problem:
            print(f"drag-and-drop overlay unavailable: {preparation.overlay_problem}")
        return 0
    if preparation.patch_result and preparation.patch_result.status in {"error", "unrecognized"}:
        print(
            f"modfinder-linux: warning: drag-and-drop workaround inactive: {preparation.patch_result.message}",
            file=sys.stderr,
        )
    elif preparation.overlay_problem:
        print(
            f"modfinder-linux: warning: {preparation.overlay_problem}; "
            "drag-and-drop may fail on multi-monitor layouts",
            file=sys.stderr,
        )
    exec_launch(preparation)
    return 127  # pragma: no cover - exec_launch does not return


def _print_audit(report) -> None:
    print(f"Scanned {report.umm_mods_scanned} UMM mods and {report.owlcat_mods_scanned} Owlcat mods.")
    if not report.findings:
        print("No mod directory problems found.")
        return
    for finding in report.findings:
        print(f"{finding.severity.upper():7} {finding.kind:24} {finding.path}")
        print(f"        {finding.message}")


def cmd_audit(args) -> int:
    games = _load_games()
    _user_config, _game, context = _resolve_context(args, games)
    report = audit_game(context)
    _print_audit(report)
    if args.fix:
        actionable = [finding for finding in report.findings if finding.fixable]
        if not actionable:
            print("No safely fixable name mismatches found.")
        elif not args.yes:
            print("Refusing to rename mod directories without --yes.", file=sys.stderr)
            return 2
        else:
            actions = fix_name_mismatches(report)
            for action in actions:
                print(action)
            print("Rescanning after fixes:")
            report = audit_game(context)
            _print_audit(report)
    return 1 if report.errors else 0


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="modfinder-linux",
        description="Install and run Owlcat ModFinder variants inside the correct Steam Proton prefixes.",
    )
    parser.add_argument("--version", action="version", version=f"%(prog)s {__version__}")
    parser.add_argument("--config", help="optional user config.toml path")
    parser.add_argument("--verbose", action="store_true", help="show tracebacks for unexpected errors")
    subparsers = parser.add_subparsers(dest="command", required=True)

    list_parser = subparsers.add_parser("list", help="list supported games")
    list_parser.set_defaults(func=cmd_list)

    def add_resolution_options(subparser, include_app_dir=True):
        subparser.add_argument("game", help="game id, for example rogue-trader")
        subparser.add_argument("--proton-dir", help="override the Proton installation directory")
        if include_app_dir:
            subparser.add_argument("--app-dir", help="use an explicit ModFinder installation directory")

    doctor = subparsers.add_parser("doctor", help="check a game/ModFinder installation")
    add_resolution_options(doctor)
    doctor.set_defaults(func=cmd_doctor)

    install = subparsers.add_parser("install", help="download/install ModFinder and the private .NET runtime")
    add_resolution_options(install)
    install.add_argument("--force", action="store_true", help="reinstall even if the latest release is already installed")
    install.add_argument("--no-desktop", action="store_true", help="do not create an application-menu entry")
    install.set_defaults(func=cmd_install)

    run = subparsers.add_parser("run", help="launch ModFinder inside the game's Proton prefix")
    add_resolution_options(run)
    run.add_argument("--no-dnd-fix", action="store_true", help="disable the Wine drag-and-drop patch overlay")
    run.add_argument("--print-command", action="store_true", help="print the launch command without launching or changing anything")
    run.set_defaults(func=cmd_run)

    audit = subparsers.add_parser("audit-mods", help="audit installed mod directory names against canonical IDs")
    add_resolution_options(audit, include_app_dir=False)
    audit.add_argument("--fix", action="store_true", help="rename safe folder-name mismatches")
    audit.add_argument("--yes", action="store_true", help="confirm renames when used with --fix")
    audit.set_defaults(func=cmd_audit)
    return parser


def main(argv: list[str] | None = None) -> int:
    parser = build_parser()
    argv = list(sys.argv[1:] if argv is None else argv)
    modfinder_args: list[str] = []
    if "--" in argv:
        separator = argv.index("--")
        modfinder_args = argv[separator + 1 :]
        argv = argv[:separator]
    args = parser.parse_args(argv)
    args.modfinder_args = modfinder_args
    try:
        return int(args.func(args))
    except (ModFinderLinuxError, ValueError, OSError) as exc:
        if args.verbose:
            raise
        print(f"modfinder-linux: error: {exc}", file=sys.stderr)
        return 2
    except KeyboardInterrupt:
        print("modfinder-linux: interrupted", file=sys.stderr)
        return 130


if __name__ == "__main__":
    raise SystemExit(main())
