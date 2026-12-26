"""ModFinder settings preparation."""

from __future__ import annotations

import json
import os
import shutil
from pathlib import Path
from typing import Any

from .errors import InstallError
from .steam import GameContext


def prepare_modfinder_settings(context: GameContext) -> tuple[Path, bool]:
    """Prepopulate ModFinder's auto-detected game path without clobbering keys.

    Both ModFinder variants can theoretically discover this from Player.log, but
    writing it during setup avoids an unnecessary manual file-picker prompt on
    first launch and preserves any Nexus API key already present.
    """
    path = context.modfinder_settings_file
    data: dict[str, Any] = {}
    if path.exists():
        try:
            loaded = json.loads(path.read_text(encoding="utf-8-sig"))
        except (OSError, json.JSONDecodeError, UnicodeDecodeError) as exc:
            # Never replace an unreadable settings file silently; it may contain
            # the user's Nexus API key or a manually selected game path.
            raise InstallError(f"ModFinder settings file exists but cannot be read: {path}: {exc}") from exc
        if not isinstance(loaded, dict):
            raise InstallError(f"ModFinder settings file has an unexpected format; not replacing it: {path}")
        data = loaded

    changed = False
    wanted = context.windows_game_path
    if data.get(context.game.auto_path_key) != wanted:
        data[context.game.auto_path_key] = wanted
        changed = True
    data.setdefault(context.game.manual_path_key, None)
    data.setdefault("NexusApiKeyBytes", None)

    if changed or not path.exists():
        path.parent.mkdir(parents=True, exist_ok=True)
        target = path.resolve()
        temporary = target.with_name(f".{target.name}.tmp-{os.getpid()}")
        try:
            temporary.write_text(json.dumps(data, indent=2) + "\n", encoding="utf-8")
            if target.exists():
                shutil.copymode(target, temporary)
            temporary.replace(target)
        finally:
            temporary.unlink(missing_ok=True)
        changed = True
    return path, changed
