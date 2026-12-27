"""
dummylauncher_uninstall - Deletes games that DummyLauncher installed. Games that
were added from elsewhere are only ever taken out of the library.
"""

from __future__ import annotations

import shutil
import subprocess
from pathlib import Path
from typing import Dict, Optional

import dummylauncher_core as core
import dummylauncher_steam as steam

STORE_FOLDERS = {"egs": "Epic", "gog": "GOG", "amazon": "Amazon", "itchio": "Itch", "zoomplatform": "ZOOM", "humble": "Humble"}


def _inside(path: Path, parent: Path) -> bool:
    return parent in path.parents


def _tool_folder(store: str, game_id: str) -> Optional[Path]:
    """Where legendary or nile says it installed the game."""
    if store == "egs":
        games = core.load_json(core.LEGENDARY_CONFIG_DIR / "installed.json", {})
        path = (games.get(game_id) or {}).get("install_path") if isinstance(games, dict) else None
    elif store == "amazon":
        games = core.load_json(core.NILE_CONFIG_DIR / "installed.json", [])
        path = next((g.get("path") for g in games if g.get("id") == game_id), None) if isinstance(games, list) else None
    else:
        path = None
    return Path(path).resolve() if path else None


def _in_prefix(folder: Path, prefix: Path) -> Optional[Path]:
    """The program's own folder on the game's C: drive, never one that belongs to Windows."""
    for drive in (prefix / "drive_c", prefix / "pfx" / "drive_c"):
        if _inside(folder, drive):
            parts = folder.relative_to(drive).parts
            if parts[0].lower().startswith("program files"):
                return drive / parts[0] / parts[1] if len(parts) > 1 else None
            return None if parts[0].lower() in ("windows", "users", "programdata") else drive / parts[0]
    return None


def game_folder(entry: core.GameEntry, cfg: Dict) -> Optional[Path]:
    """The folder to delete, or None if we didn't install this game."""
    if entry.store not in core.INSTALLABLE or not entry.install_dir:
        return None
    folder = Path(entry.install_dir).resolve()
    prefix = Path(entry.prefix_path).resolve()
    if _inside(folder, prefix):  # put there by the game's own installer
        return _in_prefix(folder, prefix)
    recorded = _tool_folder(entry.store, entry.store_id)
    if recorded and (recorded == folder or _inside(folder, recorded)):
        return recorded
    if entry.installed_here:
        return folder
    # Installed before installed_here was recorded: look for <install folder>/<store>/<game>.
    store_folder = Path(cfg["install_root"]).expanduser().resolve() / STORE_FOLDERS[entry.store]
    return store_folder / folder.relative_to(store_folder).parts[0] if _inside(folder, store_folder) else None


def _check_safe(folder: Path, entry: core.GameEntry, cfg: Dict) -> None:
    home = Path.home().resolve()
    root = Path(cfg["install_root"]).expanduser().resolve()
    keep = [home, root, *(root / name for name in STORE_FOLDERS.values()), Path(cfg["prefix_root"]).expanduser().resolve(), core.CONFIG_DIR.resolve(),
            Path(cfg.get("backup_folder") or core.DATA_DIR).expanduser().resolve()]
    if len(folder.parts) < 3 or any(folder == k or _inside(k, folder) for k in keep):
        raise RuntimeError(f"Not deleting {folder}, because it holds more than this game.")
    for other in core.load_library().values():
        if other.key == entry.key:
            continue
        for used in (other.install_dir, other.prefix_path):
            path = Path(used).resolve()
            if path == folder or _inside(path, folder):
                raise RuntimeError(f"Not deleting {folder}, because {other.title} uses it too.")


def is_running(entry: core.GameEntry) -> bool:
    wanted = {f"WINEPREFIX={entry.prefix_path}".encode(), f"STEAM_COMPAT_DATA_PATH={entry.prefix_path}".encode()}
    for path in Path("/proc").glob("[0-9]*/environ"):
        try:
            if wanted.intersection(path.read_bytes().split(b"\0")):
                return True
        except OSError:
            pass  # ended, or someone else's
    return False


def _delete(folder: Path) -> None:
    if not folder.exists():
        return
    try:
        shutil.rmtree(folder)
    except OSError as exc:
        raise RuntimeError(f"Some files couldn't be deleted: {exc}") from exc


def uninstall(entry: core.GameEntry, cfg: Dict, delete_saves: bool = False) -> str:
    folder = game_folder(entry, cfg)
    if not folder:
        raise RuntimeError(f"DummyLauncher didn't install {entry.title}, so it won't delete its files. Remove it from the library instead.")
    if is_running(entry):
        raise RuntimeError(f"{entry.title} is running. Close it first.")
    _check_safe(folder, entry, cfg)
    prefix = Path(entry.prefix_path).resolve()
    if delete_saves:
        if not _inside(prefix, Path(cfg["prefix_root"]).expanduser().resolve()):
            raise RuntimeError(f"Not deleting {prefix}, because it isn't one of DummyLauncher's own folders.")
        _check_safe(prefix, entry, cfg)

    if _tool_folder(entry.store, entry.store_id):  # legendary and nile keep their own records
        name = core.STORE_TOOLS[entry.store]
        tool = core.find_tool(cfg, name)[1]
        if not tool:
            raise RuntimeError(f"{name} is missing, and it's needed to uninstall this game.")
        args = ["uninstall", entry.store_id, *(["-y"] if name == "legendary" else [])]
        proc = subprocess.run([tool, *args], stdin=subprocess.DEVNULL, capture_output=True, text=True, check=False)
        if _tool_folder(entry.store, entry.store_id):
            lines = [ln for ln in proc.stderr.splitlines() if ln.strip()]
            raise RuntimeError(f"Couldn't uninstall {entry.title}. If another game is installing, wait for it to finish. {lines[-1] if lines else ''}".strip())
    _delete(folder)
    if delete_saves:
        _delete(prefix)
    return remove(entry, f"Uninstalled {entry.title}." + ("" if delete_saves else " Its saves and settings were kept."))


def remove(entry: core.GameEntry, message: str) -> str:
    """Take a game out of the library, and out of Steam, where its shortcut would no longer work."""
    with core.edit_library() as library:
        library.pop(entry.key, None)
    try:
        note = steam.remove_from_steam(entry.key)
    except (RuntimeError, OSError) as exc:
        core.warn(f"Its Steam shortcut wasn't removed: {exc}")
        note = ""
    return f"{message} {note}".strip()
