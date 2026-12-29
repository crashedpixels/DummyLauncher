"""
dummylauncher_backup - Your settings, game matches and library list as one file, to keep or to take to another computer.

Sign-ins and the SteamGridDB key are left out, and so are the post-install command and environment variables.
"""

from __future__ import annotations

import json
import time
from dataclasses import asdict
from pathlib import Path
from typing import Any, Dict, Optional

import dummylauncher_core as core

SETTINGS = ("steam_path", "default_proton", "install_root", "backup_folder")
NOT_SAVED = ("art", "mods", "extra_env")  # pictures and mod loaders are files elsewhere


def export(folder: Path) -> Path:
    cfg = core.load_config()
    with core.data_lock():
        matches = core.load_user_json(core.OVERRIDES_PATH)
    games = {key: {k: v for k, v in asdict(entry).items() if k not in NOT_SAVED} for key, entry in core.load_library().items()}
    path = folder / f"DummyLauncher-settings-{time.strftime('%Y-%m-%d')}.json"
    data = {"app": "DummyLauncher", "settings": {k: cfg.get(k) for k in SETTINGS}, "matches": matches, "games": games}
    folder.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(data, indent=2), encoding="utf-8")
    return path


def _game(key: str, saved: Any, install_root: Path) -> Optional[core.GameEntry]:
    """The game if it can be used here, otherwise None."""
    fields = core.GameEntry.__dataclass_fields__
    if not isinstance(saved, dict) or saved.get("key") != key:
        return None
    try:
        entry = core.GameEntry(**{k: v for k, v in saved.items() if k in fields and k not in NOT_SAVED})
    except TypeError:
        return None
    needed = (entry.store, entry.store_id, entry.title, entry.install_dir, entry.executable, entry.prefix_path)
    if not all(isinstance(v, str) for v in needed) or not isinstance(entry.launch_args, list) \
            or not all(isinstance(d, dict) for d in (entry.controller, entry.backups)):
        return None
    folder = Path(entry.install_dir)
    if not entry.install_dir or not folder.is_dir():
        return None
    entry.prefix_initialized = entry.prefix_initialized is True and Path(entry.prefix_path).is_dir()
    # Uninstalling deletes the folder, so only believe this for folders where we install games
    entry.installed_here = entry.installed_here is True and install_root.resolve() in folder.resolve().parents
    return entry


def load(path: Path) -> str:
    """Returns what to tell the user. Games already in the library stay as they are."""
    try:
        data: Dict[str, Any] = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError) as exc:
        raise RuntimeError("That file couldn't be read.") from exc
    if not isinstance(data, dict) or data.get("app") != "DummyLauncher":
        raise RuntimeError("That isn't a DummyLauncher settings file.")
    settings, matches, games = (v if isinstance(v, dict) else {} for v in (data.get("settings"), data.get("matches"), data.get("games")))
    core.update_config({k: v for k, v in settings.items() if k in SETTINGS and (isinstance(v, str) or (v is None and k == "default_proton"))})
    with core.data_lock():
        mine = core.load_user_json(core.OVERRIDES_PATH)
        core.save_user_json(core.OVERRIDES_PATH, {**mine, **{k: v for k, v in matches.items() if type(v) in (str, int)}})
    root = Path(core.load_config()["install_root"]).expanduser()
    added = missing = 0
    with core.edit_library() as library:
        for key, saved in games.items():
            if key in library:
                continue
            entry = _game(key, saved, root)
            if entry:
                library[key] = entry
                added += 1
            else:
                missing += 1
    count = lambda n: f"{n} game{'' if n == 1 else 's'}"  # noqa: E731
    return "Settings loaded." + (f" Added {count(added)}." if added else "") + (
        f" {count(missing)} {'is' if missing == 1 else 'are'} not on this computer, so install {'it' if missing == 1 else 'them'} again." if missing else "")
