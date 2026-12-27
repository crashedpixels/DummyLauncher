"""
dummylauncher_saves - Backs up and restores games' saves.

Every game has its own Windows folder (prefix), which starts without any user
files. So whatever is in its user folders, and in its registry under Software,
belongs to the game. Some games save elsewhere, such as beside the program:
those files are recognised by having changed while the game ran.
"""

from __future__ import annotations

import json
import os
import re
import shutil
import tempfile
import time
import zipfile
from pathlib import Path
from typing import Callable, Dict, Iterator, List, NamedTuple, Optional, Tuple

import dummylauncher_core as core
import dummylauncher_mods as mods
import dummylauncher_uninstall as uninstall

KEEP = 10
AUTOMATIC = ("play", "missed")  # these count towards how many to keep; ones made by the user stay
SAFETY = ("restore", "mods")  # made before a change; the last few of each stay
KEEP_SAFETY = 3
INFO = "backup.json"
REGISTRY = "registry.txt"

SKIP_FOLDERS = {
    "temp", "cache", "caches", "code cache", "gpucache", "shadercache", "shader cache", "d3dscache", "dxcache", "webcache", "inetcache",
    "crashdumps", "crashes", "crashreportclient", "logs", "nvidia", "nvidia corporation", "amd",
}
SKIP_FILES = (".log", ".dmp", ".tmp", ".upipelinecache")
# Parts of the game rather than saves, when they change while it runs
SKIP_GAME_FOLDERS = SKIP_FOLDERS | {"bepinex", "melonloader", "mods", "plugins", "userlibs", "mods-off", "plugins-off", "~mods", "logicmods"}
SKIP_GAME_FILES = (*SKIP_FILES, ".exe", ".dll", ".pak", ".ucas", ".utoc", ".sig", ".assets", ".bundle", ".cache")
BIGGEST_SAVE = 50 << 20
MOST_FILES = 1000
WINDOWS_KEYS = {"wine", "microsoft", "classes", "valve", "khronos"}


class Data(NamedTuple):
    files: Dict[str, Path]  # name in the backup: where it is
    registry: str


# ---------------------------------------------------------------------------
# Finding saves
# ---------------------------------------------------------------------------

def _windows(entry: core.GameEntry) -> Optional[Path]:
    """The folder with drive_c and user.reg, once the game has been started."""
    prefix = Path(entry.prefix_path)
    return next((b for b in (prefix, prefix / "pfx") if (b / "drive_c/users").is_dir()), None)


def _own_prefix(entry: core.GameEntry) -> bool:
    """Whether the Windows folder is only this game's. Games imported from Heroic may share one."""
    prefix = Path(entry.prefix_path).resolve()
    root = Path(core.load_config()["prefix_root"]).expanduser().resolve()
    return root in prefix.parents and not any(
        other.key != entry.key and Path(other.prefix_path).resolve() == prefix for other in core.load_library().values())


def _roots(entry: core.GameEntry) -> Dict[str, Path]:
    out = {"game": mods._base(entry)}
    windows = _windows(entry)
    if windows:
        out.update(users=windows / "drive_c/users", programdata=windows / "drive_c/ProgramData")
    out.update({f"folder{i}": Path(f) for i, f in enumerate(entry.backups.get("folders") or [])})
    return out


def _walk(root: Path, folders: set, suffixes: Tuple[str, ...]) -> Iterator[Tuple[str, Path]]:
    """Files with their paths inside root. Links aren't followed, as they can lead out of the game's folders."""
    for base, dirs, files in os.walk(root):
        inside = Path(base).relative_to(root)
        # AppData/Local/Microsoft and the like belong to Windows
        windows = len(inside.parts) == 3 and inside.parts[1].lower() == "appdata"
        dirs[:] = sorted(d for d in dirs if d.lower() not in folders and not (windows and folders and d.lower() == "microsoft"))
        for name in files:
            path = Path(base) / name
            if name.lower().endswith(suffixes) or path.is_symlink() or not path.is_file():
                continue
            yield (inside / name).as_posix(), path


def _registry_blocks(text: str) -> Tuple[List[str], List[str]]:
    """(Windows' own parts, the game's parts) of user.reg."""
    parts = re.split(r"(?m)^(?=\[)", text)
    keep, game = parts[:1], []
    for part in parts[1:]:
        match = re.match(r"\[Software\\\\([^\\\]]+)", part)
        (game if match and match[1].lower() not in WINDOWS_KEYS else keep).append(part)
    return keep, game


def _read_registry(entry: core.GameEntry) -> str:
    windows = _windows(entry)
    try:
        return "".join(_registry_blocks((windows / "user.reg").read_bytes().decode("latin-1"))[1]) if windows else ""
    except FileNotFoundError:
        return ""


def collect(entry: core.GameEntry) -> Data:
    roots, own = _roots(entry), _own_prefix(entry)
    files = {}
    if own and "users" in roots:
        files.update({f"users/{name}": path for name, path in _walk(roots["users"], SKIP_FOLDERS, SKIP_FILES)})
    for name in entry.backups.get("files") or []:
        root, _, inside = name.partition("/")
        if root in roots and (roots[root] / inside).is_file():
            files[name] = roots[root] / inside
    for root, folder in roots.items():
        if root.startswith("folder"):
            files.update({f"{root}/{name}": path for name, path in _walk(folder, set(), ())})
    return Data(files, _read_registry(entry) if own else "")


def _changed_since(entry: core.GameEntry, start: float) -> List[str]:
    """Files outside the usual places that the game wrote while it ran."""
    out = []
    for root, folder in _roots(entry).items():
        if root.startswith("folder") or (root == "users" and _own_prefix(entry)):
            continue
        for name, path in _walk(folder, SKIP_GAME_FOLDERS | {"microsoft"}, SKIP_GAME_FILES):
            info = path.stat()
            if info.st_mtime >= start and info.st_size <= BIGGEST_SAVE:
                out.append(f"{root}/{name}")
    return out


# ---------------------------------------------------------------------------
# Backups
# ---------------------------------------------------------------------------

def folder(entry: core.GameEntry) -> Path:
    base = core.load_config().get("backup_folder") or core.default_config()["backup_folder"]
    return Path(base).expanduser() / core.safe_slug(entry.key)


def _info(path: Path) -> Optional[Dict]:
    try:
        with zipfile.ZipFile(path) as z:
            info = json.loads(z.read(INFO))
        return info if info["key"] and isinstance(info["files"], dict) else None
    except (OSError, ValueError, KeyError, TypeError, zipfile.BadZipFile):
        return None


def _list(entry: core.GameEntry) -> List[Tuple[Path, Dict]]:
    """This game's backups, newest first."""
    found = [(path, _info(path)) for path in folder(entry).glob("*.zip")]
    return sorted(((p, i) for p, i in found if i and i["key"] == entry.key), key=lambda b: (b[1]["time"], b[0].name), reverse=True)


def _state(data: Data) -> Dict[str, List[int]]:
    out = {}
    for name, path in data.files.items():
        info = path.stat()
        out[name] = [info.st_size, info.st_mtime_ns]
    return out


def _prune(entry: core.GameEntry) -> None:
    backups = _list(entry)
    groups = [(AUTOMATIC, int(entry.backups.get("keep") or KEEP)), *(((kind,), KEEP_SAFETY) for kind in SAFETY)]
    for kinds, keep in groups:
        for path, _ in [b for b in backups if b[1]["kind"] in kinds][keep:]:
            path.unlink(missing_ok=True)


def back_up(entry: core.GameEntry, kind: str) -> Optional[bool]:
    """True if a backup was made, False if there already is one of these saves, None if there are no saves."""
    data = collect(entry)
    if not data.files and not data.registry:
        return None
    state = _state(data)
    if any(i["files"] == state and i.get("registry", "") == data.registry for _, i in _list(entry)):
        return False
    target = folder(entry)
    target.mkdir(parents=True, exist_ok=True)
    size = sum(s for s, _ in state.values())
    if size > shutil.disk_usage(target).free:
        raise RuntimeError(f"There isn't enough free space in {target}.")
    now = time.time()
    name = time.strftime("%Y-%m-%d_%H-%M-%S", time.localtime(now))
    path = next(p for p in (target / f"{name}{n}.zip" for n in ("", *(f"-{i}" for i in range(2, 1000)))) if not p.exists())
    info = {"key": entry.key, "title": entry.title, "time": now, "kind": kind, "size": size, "files": state,
            "folders": entry.backups.get("folders") or [], "registry": data.registry}
    fd, tmp = tempfile.mkstemp(dir=target, suffix=".part")
    try:
        with os.fdopen(fd, "wb") as fh, zipfile.ZipFile(fh, "w", zipfile.ZIP_DEFLATED, strict_timestamps=False) as z:
            z.writestr(INFO, json.dumps(info))
            for arc, source in data.files.items():
                z.write(source, arc)
        os.replace(tmp, path)
    except BaseException:
        Path(tmp).unlink(missing_ok=True)
        raise
    _prune(entry)
    return True


def _edit(entry: core.GameEntry, **changes) -> None:
    with core.edit_library() as library:
        current = library[entry.key].backups if entry.key in library else entry.backups
        entry.backups = {**current, **changes}
        if entry.key in library:
            library[entry.key].backups = entry.backups


def _attempt(entry: core.GameEntry, work: Callable[[], object]) -> None:
    """Around a game, where a problem must not stop someone from playing. It's shown in the Saves window."""
    problem = ""
    try:
        work()
    except (RuntimeError, OSError, ValueError, zipfile.LargeZipFile) as exc:
        problem = str(exc) or type(exc).__name__
        core.warn(f"saves not backed up: {problem}")
    if problem != entry.backups.get("problem", ""):
        _edit(entry, problem=problem)


def before_play(entry: core.GameEntry) -> None:
    """Catch what the last run left behind, in case it was cut off before its backup."""
    if _windows(entry):
        _attempt(entry, lambda: back_up(entry, "missed"))


def after_play(entry: core.GameEntry, start: float) -> None:
    deadline = time.monotonic() + 15  # Windows' last programs write the registry as they close
    while uninstall.is_running(entry) and time.monotonic() < deadline:
        time.sleep(0.5)

    def work() -> None:
        # Settings may have been changed in the app while the game ran
        entry.backups = getattr(core.load_library().get(entry.key), "backups", entry.backups)
        known = entry.backups.get("files") or []
        new = [f for f in _changed_since(entry, start) if f not in known]
        if new:
            _edit(entry, files=[*known, *new][:MOST_FILES])
        back_up(entry, "play")

    _attempt(entry, work)


# ---------------------------------------------------------------------------
# What the page asks for
# ---------------------------------------------------------------------------

def _describe(entry: core.GameEntry, data: Data) -> List[str]:
    """The folders a backup covers, in words the user can check."""
    folders, out = entry.backups.get("folders") or [], set()
    for name in data.files:
        root, *parts = name.split("/")
        if root == "game":
            out.add("Game folder/" + "/".join(parts[:-1][:2] or parts))
        elif root == "programdata":
            out.add("ProgramData/" + parts[0])
        elif root == "users":
            parts = parts[1:]
            depth = 4 if parts[0].lower() == "appdata" else 3 if len(parts) > 1 and parts[1].lower() == "my games" else 2
            out.add("/".join(parts[:-1][:depth] or parts))
        else:
            out.add(folders[int(root[len("folder"):])])
    return [*sorted(out), *(["The game's registry settings"] if data.registry else [])]


def status(entry: core.GameEntry) -> Dict:
    data = collect(entry)
    return {
        "on": bool(entry.backups.get("on")), "keep": int(entry.backups.get("keep") or KEEP),
        "folders": entry.backups.get("folders") or [], "problem": entry.backups.get("problem", ""),
        "played": _windows(entry) is not None, "includes": _describe(entry, data), "where": str(folder(entry)),
        "backups": [{"id": p.stem, "time": i["time"], "kind": i["kind"], "size": i["size"]} for p, i in _list(entry)],
    }


def check_keep(value: object) -> int:
    keep = int(value or 0)
    if not 1 <= keep <= 100:
        raise ValueError("Keep between 1 and 100 backups.")
    return keep


def configure(entry: core.GameEntry, on: bool, keep: object) -> str:
    _edit(entry, on=on, keep=check_keep(keep), problem="")
    return "Saves are backed up each time you stop playing." if on else "Automatic backups are off. The ones you have are kept."


def _ready(entry: core.GameEntry) -> None:
    if uninstall.is_running(entry):
        raise RuntimeError(f"{entry.title} is running. Close it first.")


def back_up_now(entry: core.GameEntry) -> str:
    _ready(entry)
    made = back_up(entry, "manual")
    if made is None:
        raise RuntimeError("No saves were found, so nothing was backed up.")
    if entry.backups.get("problem"):
        _edit(entry, problem="")
    return "Backed up." if made else "There's already a backup of these saves."


def _find(entry: core.GameEntry, backup_id: str) -> Tuple[Path, Dict]:
    found = next((b for b in _list(entry) if b[0].stem == backup_id), None)
    if not found:
        raise RuntimeError("That backup isn't there any more.")
    return found


def delete(entry: core.GameEntry, backup_id: str) -> str:
    _find(entry, backup_id)[0].unlink()
    return "Deleted the backup."


def add_folder(entry: core.GameEntry, path: str) -> str:
    chosen = Path(path).expanduser().absolute()
    home, real = Path.home().resolve(), chosen.resolve()
    if not chosen.is_dir():
        raise RuntimeError("Choose a folder.")
    backups = folder(entry).parent.resolve()
    if real in (home, *home.parents) or real in (backups, *backups.parents):
        raise RuntimeError("That folder holds more than this game's saves. Choose the one with the saves in it.")
    if len(real.parts) < 3 or real.parts[1] in ("usr", "etc", "var", "proc", "sys", "dev", "boot"):
        raise RuntimeError("Choose the folder with the game's saves in it.")
    folders = entry.backups.get("folders") or []
    if str(chosen) not in folders:
        _edit(entry, folders=[*folders, str(chosen)])
    return "Added. It's part of the next backup."


def remove_folder(entry: core.GameEntry, path: str) -> str:
    _edit(entry, folders=[f for f in entry.backups.get("folders") or [] if f != path])
    return "That folder isn't backed up any more. Nothing in it was deleted."


def _write_registry(entry: core.GameEntry, saved: str) -> None:
    path = _windows(entry) / "user.reg"
    keep, _ = _registry_blocks(path.read_bytes().decode("latin-1"))
    if not keep[-1].endswith("\n\n"):
        keep.append("\n")
    fd, tmp = tempfile.mkstemp(dir=path.parent, suffix=".tmp")
    try:
        with os.fdopen(fd, "wb") as fh:
            fh.write(("".join(keep) + saved).encode("latin-1"))
        shutil.copymode(path, tmp)
        os.replace(tmp, path)
    except BaseException:
        Path(tmp).unlink(missing_ok=True)
        raise


def _targets(entry: core.GameEntry, info: Dict) -> Dict[str, Path]:
    """Where each file goes. Everything is checked before anything is changed."""
    roots = _roots(entry)
    now = entry.backups.get("folders") or []
    places = {k: v for k, v in roots.items() if not k.startswith("folder")}
    out = {}
    for name in info["files"]:
        root, _, inside = name.partition("/")
        if root.startswith("folder"):
            saved = info["folders"][int(root[len("folder"):])]
            if saved not in now:
                raise RuntimeError(f"This backup includes {saved}. Add that folder first, under What's included.")
            places[root] = Path(saved)
        elif root not in places:
            raise RuntimeError("Start the game once first, so that its Windows folder exists. Then restore.")
        parts = inside.split("/")
        target = places[root].joinpath(*parts)
        if not inside or ".." in parts or "" in parts or places[root].resolve() not in target.resolve().parents:
            raise RuntimeError("This backup has files that belong outside the game's folders, so it wasn't restored.")
        out[name] = target
    if info.get("registry") and not (_windows(entry) and (_windows(entry) / "user.reg").is_file()):
        raise RuntimeError("Start the game once first, so that its Windows folder exists. Then restore.")
    return out


def restore(entry: core.GameEntry, backup_id: str) -> str:
    """Put saves back as they were. What's there now is backed up first."""
    _ready(entry)
    path, info = _find(entry, backup_id)
    targets, own = _targets(entry, info), _own_prefix(entry)
    if info.get("registry") and not own:
        raise RuntimeError("This game now shares its Windows folder with another, so restoring could change both.")
    core.DATA_DIR.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(dir=core.DATA_DIR, prefix="restore-") as tmp:
        unpacked = {}
        try:
            with zipfile.ZipFile(path) as z:
                for n, name in enumerate(targets):  # reads all of it, so a damaged backup changes nothing
                    unpacked[name] = Path(tmp) / str(n)
                    with z.open(name) as src, unpacked[name].open("wb") as out:
                        shutil.copyfileobj(src, out)
        except (zipfile.BadZipFile, KeyError, EOFError, OSError) as exc:
            raise RuntimeError(f"This backup can't be read, so nothing was changed: {exc}") from exc
        # The backup itself may be the oldest, and must survive the tidying up
        saved = back_up(entry, "restore")
        current = collect(entry)
        wanted = {t.resolve() for t in targets.values()}
        for name, target in targets.items():
            target.parent.mkdir(parents=True, exist_ok=True)
            part = target.with_name(f".{target.name[:200]}.part")
            shutil.copyfile(unpacked[name], part)
            mtime = info["files"][name][1]
            os.utime(part, ns=(mtime, mtime))
            os.replace(part, target)
        covered = {f"folder{i}" for i, f in enumerate(entry.backups.get("folders") or []) if f in info["folders"]} | {"users"}
        for name, extra in current.files.items():  # saves from later, or the game would go on from those
            if name.partition("/")[0] in covered and name not in (entry.backups.get("files") or []) and extra.resolve() not in wanted:
                extra.unlink(missing_ok=True)
        if own and (info.get("registry") or current.registry):
            _write_registry(entry, info.get("registry", ""))
    # After reinstalling, the game doesn't know yet which files beside it are saves
    known = entry.backups.get("files") or []
    new = [n for n in targets if n.partition("/")[0] in ("game", "programdata") and n not in known]
    if new:
        _edit(entry, files=[*known, *new][:MOST_FILES])
    return "Restored." + (" The saves you had before are in the list too." if saved is not None else "")
