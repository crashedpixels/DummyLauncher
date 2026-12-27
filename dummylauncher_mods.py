"""
dummylauncher_mods - Mod support for games: picks the mod loader that fits a
game's engine, installs it, and adds mods or turns them on and off.

A loader is a DLL beside the game that Windows would load by itself. Under Proton
it needs a DLL override, which core.game_env adds from GameEntry.mods.
Mods are whatever is in the loader's folders, so ones added by hand count too.
"""

from __future__ import annotations

import hashlib
import io
import os
import re
import shutil
import subprocess
import tempfile
import zipfile
from pathlib import Path
from typing import Dict, Iterator, List, NamedTuple, Optional, Tuple

import dummylauncher_core as core
import dummylauncher_uninstall as uninstall

GITHUB = "https://github.com/"


class Loader(NamedTuple):
    name: str
    version: str
    dll: str  # what the game loads it through, without .dll
    core: str  # only there when the loader is
    own: Tuple[str, ...]  # everything we install, and all that removing it deletes
    places: Tuple[str, ...]  # folders with mods, from the loader's folder
    downloads: Dict[str, Tuple[str, str]]  # architecture: address, SHA-256


UE4SS_MODS = (
    "ActorDumperMod", "BPML_GenericFunctions", "BPModLoaderMod", "CheatManagerEnablerMod", "ConsoleCommandsMod",
    "ConsoleEnablerMod", "Keybinds", "LineTraceMod", "SplitScreenMod", "jsbLuaProfilerMod", "shared", "mods.txt",
)
PAKS = "../../Content/Paks/"
LOADERS = {
    "bepinex": Loader(
        "BepInEx", "5.4.23.6", "winhttp", "BepInEx/core",
        ("winhttp.dll", "doorstop_config.ini", ".doorstop_version", "BepInEx/core"),
        ("BepInEx/plugins", "BepInEx/patchers"),
        {
            "x64": (GITHUB + "BepInEx/BepInEx/releases/download/v5.4.23.6/BepInEx_win_x64_5.4.23.6.zip",
                    "6c57a714a892efb4e9e1fef63d608a3391f30ec984031c465404e4ee381a0755"),
            "x86": (GITHUB + "BepInEx/BepInEx/releases/download/v5.4.23.6/BepInEx_win_x86_5.4.23.6.zip",
                    "a4024dafaca5d3784097e34b3c2921415030c0b461e52f30053ed8914be9622d"),
        }),
    "melonloader": Loader(
        "MelonLoader", "0.7.4", "winhttp", "MelonLoader", ("winhttp.dll", "MelonLoader"), ("Mods", "Plugins"),
        {
            "x64": (GITHUB + "LavaGang/MelonLoader/releases/download/v0.7.4/MelonLoader.x64.zip",
                    "1cf09689e87b3cd152c64bc6a158f115b7b3492e596cd9ca6a4f6bbfe9d1a03a"),
            "x86": (GITHUB + "LavaGang/MelonLoader/releases/download/v0.7.4/MelonLoader.x86.zip",
                    "e8a4025167acdcc500da195389e4716b61b18ad74ef30777fe4d4fac417ff228"),
        }),
    "ue4ss": Loader(
        "UE4SS", "3.0.1", "dwmapi", "UE4SS.dll",
        ("dwmapi.dll", "UE4SS.dll", "UE4SS-settings.ini", *(f"Mods/{m}" for m in UE4SS_MODS)),
        ("Mods", PAKS + "~mods", PAKS + "LogicMods"),
        {"x64": (GITHUB + "UE4SS-RE/RE-UE4SS/releases/download/v3.0.1/UE4SS_v3.0.1.zip",
                 "4b47d4bceddd2f561a4e395bfa00924ccfc945af576a2d0c613e6537846c57ec")}),
}
PAK_FILES = (".pak", ".ucas", ".utoc")
MOD_FILES = (".zip", ".7z", ".rar", ".dll", *PAK_FILES)
ANTI_CHEAT = {"easyanticheat": "Easy Anti-Cheat", "start_protected_game.exe": "Easy Anti-Cheat", "battleye": "BattlEye"}


class Found(NamedTuple):
    loader: str
    folder: Path  # where the loader goes
    arch: str
    watch: List[Path]  # files that change when the game is updated


# ---------------------------------------------------------------------------
# Which loader fits
# ---------------------------------------------------------------------------

def _walk(base: Path, depth: int = 4) -> Iterator[Tuple[Path, List[str], List[str]]]:
    for root, dirs, files in os.walk(base):
        path = Path(root)
        if len(path.relative_to(base).parts) >= depth:
            dirs[:] = []
        dirs.sort()
        yield path, list(dirs), files


def _arch(exe: Path) -> Optional[str]:
    """x64 or x86, from a Windows program's header."""
    try:
        with exe.open("rb") as fh:
            head = fh.read(64)
            fh.seek(int.from_bytes(head[60:64], "little"))
            sig = fh.read(6)
    except OSError:
        return None
    if head[:2] != b"MZ" or sig[:4] != b"PE\0\0":
        return None
    return {0x8664: "x64", 0x14C: "x86"}.get(int.from_bytes(sig[4:6], "little"))


def _unity(folder: Path, dirs: List[str], files: List[str]) -> Optional[Found]:
    for name in files:
        data = name[:-4] + "_Data"
        if not name.lower().endswith(".exe") or data not in dirs:
            continue
        arch = _arch(folder / name)
        il2cpp = (folder / "GameAssembly.dll").is_file()
        if not arch or not (il2cpp or (folder / data / "Managed").is_dir()):
            continue
        code = folder / "GameAssembly.dll" if il2cpp else folder / data / "Managed" / "Assembly-CSharp.dll"
        return Found("melonloader" if il2cpp else "bepinex", folder, arch, [folder / name, code])
    return None


def _unreal(folder: Path, files: List[str]) -> Optional[Found]:
    if [p.lower() for p in folder.parts[-2:]] != ["binaries", "win64"] or folder.parent.parent.name.lower() == "engine":
        return None
    if not (folder.parent.parent / "Content").is_dir():
        return None
    exes = [folder / f for f in files if f.lower().endswith(".exe") and not core.NOT_THE_GAME_RE.search(f)]
    exes = [e for e in exes if e.name.lower().endswith("-shipping.exe")] or exes
    if not exes:
        return None
    return Found("ue4ss", folder, "x64", [max(exes, key=lambda e: e.stat().st_size)])


def _base(entry: core.GameEntry) -> Path:
    """The game's folder. One that holds more than the game isn't searched, only the program's own."""
    install, exe_folder = Path(entry.install_dir), Path(entry.executable).parent
    too_wide = install == Path.home() or install in Path.home().parents
    return install if install in (exe_folder, *exe_folder.parents) and not too_wide else exe_folder


def detect(entry: core.GameEntry) -> Tuple[Optional[Found], str]:
    """The loader for this game, and the anti-cheat it uses, if any."""
    base = _base(entry)
    found, cheat = [], ""
    for folder, dirs, files in _walk(base):
        for name in (*dirs, *files):
            low = name.lower()
            cheat = cheat or next((v for k, v in ANTI_CHEAT.items() if low.startswith(k)), "")
        hit = _unity(folder, dirs, files) or _unreal(folder, files)
        if hit:
            found.append(hit)
    own = Path(entry.executable).parent
    found.sort(key=lambda f: (f.folder != own, len(f.folder.parts)))
    return (found[0] if found else None), cheat


def _stamp(found: Found) -> str:
    """Changes when the game is updated."""
    parts = []
    for path in found.watch:
        try:
            info = path.stat()
            parts.append(f"{info.st_size}-{info.st_mtime_ns}")
        except OSError:
            parts.append("none")
    return " ".join(parts)


# ---------------------------------------------------------------------------
# Mods in the loader's folders
# ---------------------------------------------------------------------------

def _place(found: Found, index: int, on: bool = True) -> Path:
    """A folder with mods, or the one beside it for mods that are off."""
    place = LOADERS[found.loader].places[index]
    if place.startswith(PAKS):  # the game loads everything in Paks, so keep mods that are off out of it
        content = found.folder.parent.parent / "Content"
        name = place[len(PAKS):]
        return content / "Paks" / name if on else content / "Mods-off" / name
    return found.folder / (place if on else place + "-off")


def _mod_name(name: str) -> str:
    return name.rsplit(".", 1)[0] if name.lower().endswith((*PAK_FILES, ".dll")) else name


def _list(found: Found) -> List[Dict]:
    out = {}
    for index, place in enumerate(LOADERS[found.loader].places):
        for on in (True, False):
            folder = _place(found, index, on)
            if not folder.is_dir():
                continue
            for child in folder.iterdir():
                paks = place.startswith(PAKS)
                if child.name.startswith(".") or (found.loader == "ue4ss" and not paks and (child.name in UE4SS_MODS or not child.is_dir())):
                    continue
                if child.is_file() and not child.name.lower().endswith(PAK_FILES if paks else ".dll"):
                    continue
                name = _mod_name(child.name) if child.is_file() else child.name
                out[(index, name.casefold(), on)] = {"place": index, "name": name, "on": on}
    return sorted(out.values(), key=lambda m: (m["name"].casefold(), m["place"], not m["on"]))


def _files(found: Found, index: int, name: str, on: bool) -> List[Path]:
    """What a mod in the list consists of: a folder, a DLL, or a set of .pak files."""
    folder = _place(found, index, on)
    if not folder.is_dir():
        return []
    return [c for c in folder.iterdir()
            if (c.name if c.is_dir() else _mod_name(c.name)).casefold() == name.casefold()
            and (c.is_dir() or c.name.lower().endswith((*PAK_FILES, ".dll")))]


def _delete(path: Path) -> None:
    if path.is_dir() and not path.is_symlink():
        shutil.rmtree(path)
    else:
        path.unlink(missing_ok=True)


# ---------------------------------------------------------------------------
# What the page asks for
# ---------------------------------------------------------------------------

def _present(found: Found) -> bool:
    loader = LOADERS[found.loader]
    return (found.folder / f"{loader.dll}.dll").is_file() and (found.folder / loader.core).exists()


def status(entry: core.GameEntry) -> Dict:
    found, cheat = detect(entry)
    if not found:
        return {"supported": False}
    loader = LOADERS[found.loader]
    present, saved = _present(found), entry.mods
    return {
        "supported": True, "loader": loader.name, "loader_id": found.loader, "anti_cheat": cheat,
        "installed": bool(saved) and present,
        "found": present and not saved,  # set up by hand, or before the game was added again
        "broken": bool(saved) and not present,
        "on": bool(saved.get("on")),
        "updated": bool(saved) and present and saved.get("stamp") != _stamp(found),
        "folder": str(_place(found, 0)),
        "mods": _list(found) if present or saved else [],
    }


def _ready(entry: core.GameEntry) -> Found:
    found = detect(entry)[0]
    if not found:
        raise RuntimeError(f"Mods aren't supported for {entry.title}.")
    if uninstall.is_running(entry):
        raise RuntimeError(f"{entry.title} is running. Close it first.")
    return found


def _save(entry: core.GameEntry, mods: Dict) -> None:
    with core.edit_library() as library:
        if entry.key in library:
            library[entry.key].mods = mods
    entry.mods = mods


def _record(found: Found, on: bool = True) -> Dict:
    return {"loader": found.loader, "dll": LOADERS[found.loader].dll, "on": on, "stamp": _stamp(found)}


def _download(url: str, sha256: str) -> bytes:
    try:
        with core.http_open(url, {}, 60) as resp:
            data = resp.read()
    except OSError as exc:
        raise RuntimeError(f"The download didn't work: {exc}") from exc
    if hashlib.sha256(data).hexdigest() != sha256:
        raise RuntimeError("The download was damaged or isn't the expected file. Nothing was installed.")
    return data


def install(entry: core.GameEntry) -> str:
    """Install the loader, or put back a broken one. Never overwrites a file that isn't the loader's."""
    found = _ready(entry)
    loader = LOADERS[found.loader]
    if _present(found):
        _save(entry, _record(found))
        return f"Mod support is on for {entry.title}."
    clash = [name for name in loader.own if (found.folder / name).exists()]
    if clash and not entry.mods:
        raise RuntimeError(f"{found.folder / clash[0]} is already there, from the game or another tool. Nothing was changed.")
    data = _download(*loader.downloads[found.arch])
    # Unpacked beside the game first, so a full drive can't leave half a loader behind.
    with tempfile.TemporaryDirectory(dir=found.folder, prefix=".dummylauncher-") as tmp:
        with zipfile.ZipFile(io.BytesIO(data)) as z:
            z.extractall(tmp)
        for name in loader.own:
            target = found.folder / name
            _delete(target)
            target.parent.mkdir(parents=True, exist_ok=True)
            os.replace(Path(tmp) / name, target)
    _place(found, 0).mkdir(parents=True, exist_ok=True)
    _save(entry, _record(found))
    return f"{loader.name} is installed. Now add a mod."


def switch(entry: core.GameEntry, on: bool) -> str:
    if not entry.mods:
        raise RuntimeError("Install mod support first.")
    _save(entry, {**entry.mods, "on": on})
    return "Mods are on the next time you start the game." if on else "The next start is without mods."


def seen_update(entry: core.GameEntry) -> str:
    found = detect(entry)[0]
    if found and entry.mods:
        _save(entry, {**entry.mods, "stamp": _stamp(found)})
    return ""


def remove(entry: core.GameEntry) -> str:
    """Delete the loader. Mods and their settings stay, and do nothing without it."""
    found = _ready(entry)
    loader = LOADERS[found.loader]
    if not entry.mods:
        raise RuntimeError("DummyLauncher didn't set up mods for this game.")
    for name in loader.own:
        _delete(found.folder / name)
    _save(entry, {})
    return f"Removed {loader.name}. Your mods are still in their folder, but the game no longer loads them."


def mods_folder(entry: core.GameEntry) -> Path:
    found = detect(entry)[0]
    if not found or not entry.mods:
        raise RuntimeError("Install mod support first.")
    folder = _place(found, 0)
    folder.mkdir(parents=True, exist_ok=True)
    return folder


def _pick(entry: core.GameEntry, place: int, name: str, on: bool) -> Tuple[Found, List[Path]]:
    found = _ready(entry)
    if not any(m["place"] == place and m["name"] == name and m["on"] == on for m in _list(found)):
        raise RuntimeError("That mod isn't there any more.")
    return found, _files(found, place, name, on)


def switch_mod(entry: core.GameEntry, place: int, name: str, on: bool) -> str:
    found, files = _pick(entry, place, name, not on)
    target = _place(found, place, on)
    target.mkdir(parents=True, exist_ok=True)
    if _files(found, place, name, on):
        raise RuntimeError(f"There are two copies of {name}. Delete one first.")
    for path in files:
        os.replace(path, target / path.name)
    return f"{name} is {'on' if on else 'off'}."


def delete_mod(entry: core.GameEntry, place: int, name: str, on: bool) -> str:
    for path in _pick(entry, place, name, on)[1]:
        _delete(path)
    return f"Deleted {name}."


# ---------------------------------------------------------------------------
# Adding a mod from a file
# ---------------------------------------------------------------------------

def _clean_name(stem: str) -> str:
    """The mod's name without version numbers, so that a newer download replaces the older one."""
    name = re.sub(r"-\d+(?:-[0-9A-Za-z]+)*-\d{9,}(?: ?\(\d+\))?$", "", stem)  # Nexus: Name-123-1-0-1699999999
    name = re.sub(r" ?\(\d+\)$", "", name)
    name = re.sub(r"[-_ ]v?\d+(?:\.\d+)+$", "", name)  # Thunderstore: Author-Name-1.2.3
    return re.sub(r"[^\w .+'&()-]", "_", name).strip(" .") or "Mod"


def _unpack(archive: Path, target: Path) -> None:
    if archive.suffix.lower() != ".zip":
        tool = shutil.which("bsdtar")
        if not tool:
            raise RuntimeError(f"This computer can't open {archive.suffix} files here. Unpack it, make a .zip of it, and add that.")
        proc = subprocess.run([tool, "-xf", str(archive), "-C", str(target)], stdin=subprocess.DEVNULL, capture_output=True, text=True, check=False)
        if proc.returncode:
            raise RuntimeError(f"Couldn't open {archive.name}. It may be damaged or need a password.")
        return
    try:
        with zipfile.ZipFile(archive) as z:
            infos = [i for i in z.infolist() if not i.is_dir()]
            if sum(i.file_size for i in infos) > shutil.disk_usage(target).free:
                raise RuntimeError("There isn't enough free space for this mod.")
            for info in infos:
                parts = [p for p in info.filename.replace("\\", "/").split("/") if p not in ("", ".")]
                if not parts or ".." in parts or ":" in parts[0]:
                    raise RuntimeError(f"{archive.name} has unsafe file names, so it wasn't added.")
                path = target.joinpath(*parts)
                path.parent.mkdir(parents=True, exist_ok=True)
                with z.open(info) as src, path.open("wb") as out:
                    shutil.copyfileobj(src, out)
    except (zipfile.BadZipFile, NotImplementedError, OSError) as exc:
        raise RuntimeError(f"Couldn't open {archive.name}: {exc}") from exc


def _after(parts: Tuple[str, ...], name: str) -> Optional[Tuple[str, ...]]:
    """What follows a folder of that name in a path, or None."""
    low = [p.lower() for p in parts[:-1]]
    return parts[low.index(name) + 1:] if name in low else None


Plan = List[Tuple[Path, str, Tuple[str, ...]]]  # file, folder from the loader's (or a place), path inside it


def _plan_bepinex(files: List[Tuple[str, ...]], base: Path, name: str) -> Plan:
    inside = [(f, _after(f, "bepinex")) for f in files]
    out: Plan = []
    if any(rest for _, rest in inside):
        for f, rest in inside:
            if rest and len(rest) > 1 and rest[0].lower() != "core":
                out.append((base.joinpath(*f), "BepInEx", (rest[0].lower(), *rest[1:])))
        return out
    if not any(f[-1].lower().endswith(".dll") for f in files):
        return []
    top = {f[0].lower() for f in files if len(f) > 1}
    split = bool(top & {"plugins", "patchers"})  # Thunderstore's layout
    for f in files:
        kind = f[0].lower() if split and len(f) > 1 else ""
        if kind == "config":
            out.append((base.joinpath(*f), "BepInEx", ("config", *f[1:])))
        elif kind in ("plugins", "patchers"):
            out.append((base.joinpath(*f), "BepInEx", (kind, name, *f[1:])))
        else:
            out.append((base.joinpath(*f), "BepInEx", ("plugins", name, *f)))
    return out


def _plan_melonloader(files: List[Tuple[str, ...]], base: Path, name: str) -> Plan:
    out: Plan = []
    known = {"mods": "Mods", "plugins": "Plugins", "userlibs": "UserLibs", "userdata": "UserData"}
    for f in files:
        folder = next((k for k in known if _after(f, k)), None)
        if folder and _after(f, "melonloader") is None:
            out.append((base.joinpath(*f), known[folder], _after(f, folder) or ()))
    if not out:  # loose files: MelonLoader looks for DLLs straight in Mods
        out = [(base.joinpath(*f), "Mods", (f[-1],)) for f in files
               if f[-1].lower().endswith(".dll") and _after(f, "melonloader") is None and f[-1].lower() not in ("winhttp.dll", "version.dll")]
    return out


def _plan_ue4ss(files: List[Tuple[str, ...]], base: Path, name: str) -> Plan:
    out: Plan = []
    roots = set()  # folders with a script or DLL mod in them
    for f in files:
        if len(f) >= 2 and (f[-2].lower(), f[-1].lower()) in (("scripts", "main.lua"), ("dlls", "main.dll")):
            roots.add(f[:-2])
    for f in files:
        root = next((r for r in roots if f[:len(r)] == r), None)
        mod = (root[-1] if root else name) if root is not None else ""
        if root is not None and mod not in UE4SS_MODS:
            out.append((base.joinpath(*f), "Mods", (mod, *f[len(root):])))
        elif f[-1].lower().endswith(PAK_FILES):
            place = "LogicMods" if _after(f, "logicmods") else "~mods"
            out.append((base.joinpath(*f), PAKS + place, (f[-1],)))
    return out


PLANS = {"bepinex": _plan_bepinex, "melonloader": _plan_melonloader, "ue4ss": _plan_ue4ss}


def _nocase(folder: Path, parts: Tuple[str, ...]) -> Path:
    """Join, reusing folders and files that differ only in upper and lower case, as Windows would."""
    for part in parts:
        if not (folder / part).exists() and folder.is_dir():
            part = next((c.name for c in folder.iterdir() if c.name.lower() == part.lower()), part)
        folder = folder / part
    return folder


def add(entry: core.GameEntry, file: Path) -> str:
    found = _ready(entry)
    if not entry.mods or not _present(found):
        raise RuntimeError("Install mod support first.")
    if not file.is_file() or file.suffix.lower() not in MOD_FILES:
        raise RuntimeError("Choose a .zip, .7z, .rar, .dll or .pak file.")
    loader, name = LOADERS[found.loader], _clean_name(file.stem)
    with tempfile.TemporaryDirectory(dir=found.folder, prefix=".dummylauncher-") as tmp:
        base = Path(tmp)
        if file.suffix.lower() in (".zip", ".7z", ".rar"):
            _unpack(file, base)
        else:
            for part in [p for p in file.parent.iterdir() if p.stem == file.stem and p.suffix.lower() in PAK_FILES] or [file]:
                shutil.copyfile(part, base / part.name)
        files = [p.relative_to(base).parts for p in sorted(base.rglob("*")) if p.is_file() and not p.is_symlink()]
        plan = PLANS[found.loader](files, base, name)
        moves = []  # every destination is decided before anything is changed
        touched = set()
        for source, where, parts in plan:
            if where.startswith(PAKS):
                top, index = _place(found, loader.places.index(where)), loader.places.index(where)
            else:
                top = found.folder / where
                full = "/".join((where, *parts[:-1]))
                index = next((i for i, p in enumerate(loader.places) if (full + "/").startswith(p + "/")), None)
            if index is None:  # settings and libraries
                if where != "UserLibs" and _nocase(top, parts).exists():
                    continue  # keep the user's own settings
            else:
                inside = parts if loader.places[index] in (where, PAKS + "~mods", PAKS + "LogicMods") else parts[1:]
                touched.add((index, inside[0] if len(inside) > 1 else _mod_name(inside[0])))
            moves.append((source, top, parts))
        if not touched:
            raise RuntimeError(f"{file.name} doesn't look like a mod for {loader.name}. Check its page for how to install it.")
        for index, mod in touched:
            for on in (True, False):
                for old in _files(found, index, mod, on):
                    _delete(old)
        for source, top, parts in moves:
            target = _nocase(top, parts)
            target.parent.mkdir(parents=True, exist_ok=True)
            os.replace(source, target)
        if found.loader == "ue4ss":
            for index, mod in touched:
                if index == 0:
                    (_nocase(_place(found, 0), (mod,)) / "enabled.txt").touch()  # how UE4SS knows to load it
    names = sorted({mod for _, mod in touched})
    return f"Added {names[0]}." if len(names) == 1 else f"Added {len(names)} mods from {file.name}."
