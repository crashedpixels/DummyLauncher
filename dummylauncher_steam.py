"""
dummylauncher_steam - Adds games and DummyLauncher itself to Steam as non-Steam
shortcuts, with library art. Python 3.9+ stdlib only.

Steam holds shortcuts.vdf in memory and may overwrite it, so changes are only
written while Steam is closed. Until then they wait in steam_pending.json.
"""

from __future__ import annotations

import contextlib
import os
import re
import shutil
import struct
import sys
import tempfile
import zlib
from pathlib import Path
from typing import Any, Dict, List, NamedTuple, Optional, Tuple

import dummylauncher_art as art
import dummylauncher_core as core

PENDING_PATH = core.CONFIG_DIR / "steam_pending.json"
# This key, shortcut_appid and PLACEHOLDER_TAG keep the app's old name, so that
# shortcuts and art made before the rename are updated instead of duplicated.
APP_KEY = "@protonhook"  # stands for DummyLauncher itself; game keys never start with "@"


# ---------------------------------------------------------------------------
# Binary VDF. Kept as (type, name, value) lists so that everything we don't
# understand or don't touch is written back exactly as it was.
# ---------------------------------------------------------------------------

MAP, STRING, INT32, END = 0, 1, 2, 8
FIXED_SIZE = {INT32: 4, 3: 4, 4: 4, 6: 4, 7: 8, 10: 8}  # other fixed-size types are kept as raw bytes
Node = List[Tuple[int, str, Any]]


def parse_vdf(data: bytes) -> Node:
    pos = 0

    def cstring() -> str:
        nonlocal pos
        end = data.index(b"\0", pos)
        value = data[pos:end].decode("utf-8", "surrogateescape")
        pos = end + 1
        return value

    def node() -> Node:
        nonlocal pos
        out: Node = []
        while True:
            kind = data[pos]
            pos += 1
            if kind == END:
                return out
            name = cstring()
            if kind == MAP:
                out.append((kind, name, node()))
            elif kind == STRING:
                out.append((kind, name, cstring()))
            else:
                size = FIXED_SIZE[kind]
                out.append((kind, name, data[pos:pos + size]))
                pos += size

    return node()


def dump_vdf(node: Node) -> bytes:
    out = b""
    for kind, name, value in node:
        out += bytes([kind]) + name.encode("utf-8", "surrogateescape") + b"\0"
        if kind == MAP:
            out += dump_vdf(value)
        elif kind == STRING:
            out += value.encode("utf-8", "surrogateescape") + b"\0"
        else:
            out += value
    return out + bytes([END])


def get_field(node: Node, name: str) -> Any:
    return next((v for _k, n, v in node if n.lower() == name.lower()), None)


def set_field(node: Node, kind: int, name: str, value: Any) -> None:
    for i, (_kind, existing, _value) in enumerate(node):
        if existing.lower() == name.lower():
            node[i] = (kind, existing, value)
            return
    node.append((kind, name, value))


def read_shortcuts(path: Path) -> Node:
    if not path.exists() or path.stat().st_size == 0:
        return [(MAP, "shortcuts", [])]
    data = path.read_bytes()
    try:
        root = parse_vdf(data)
        ok = dump_vdf(root) == data and isinstance(get_field(root, "shortcuts"), list)
    except (IndexError, KeyError, ValueError, RecursionError):
        ok = False
    if not ok:
        raise RuntimeError(f"Steam's shortcut file has an unexpected format, so it was left alone: {path}")
    return root


def write_shortcuts(path: Path, root: Node) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    mode = 0o644
    if path.exists():
        mode = path.stat().st_mode & 0o777
        shutil.copy2(path, path.with_name(path.name + ".dummylauncher.bak"))
    fd, tmp = tempfile.mkstemp(dir=path.parent, prefix=path.name)
    try:
        with os.fdopen(fd, "wb") as fh:
            fh.write(dump_vdf(root))
        os.chmod(tmp, mode)
        os.replace(tmp, path)
    except BaseException:
        with contextlib.suppress(OSError):
            os.unlink(tmp)
        raise


# ---------------------------------------------------------------------------
# Finding Steam
# ---------------------------------------------------------------------------

def steam_running() -> bool:
    for comm in Path("/proc").glob("[0-9]*/comm"):
        with contextlib.suppress(OSError):
            if comm.read_text().strip() == "steam" and comm.stat().st_uid == os.getuid():
                return True
    return False


def steam_config_dir(cfg: Dict) -> Path:
    """userdata/<account>/config for the account that last signed in to Steam."""
    steam = core.find_steam_path(cfg.get("steam_path"))
    if not steam:
        raise RuntimeError("Steam wasn't found. Set its folder under Settings.")
    accounts = {p.name: p for p in (steam / "userdata").glob("[1-9]*") if p.name.isdigit() and p.is_dir()}
    if not accounts:
        raise RuntimeError("No Steam account found. Sign in to Steam once, then try again.")
    try:
        users = (steam / "config" / "loginusers.vdf").read_text(encoding="utf-8", errors="replace")
    except OSError:
        users = ""
    for steam_id, block in re.findall(r'"(7656\d{13})"\s*\{([^}]*)\}', users):
        account = str(int(steam_id) - 76561197960265728)
        if account in accounts and re.search(r'"MostRecent"\s*"1"', block, re.IGNORECASE):
            return accounts[account] / "config"

    def last_used(folder: Path) -> float:
        try:
            return (folder / "config" / "localconfig.vdf").stat().st_mtime
        except OSError:
            return 0.0

    return max(accounts.values(), key=last_used) / "config"


# ---------------------------------------------------------------------------
# Shortcut art: the game's own where we have it, generated placeholders elsewhere
# ---------------------------------------------------------------------------

PLACEHOLDER_TAG = b"Software\0ProtonHook placeholder"  # early designs, and ones drawn without Qt: replaced when possible
DESIGN_TAG = b"Software\0DummyLauncher placeholder 2"  # raise the number when the design changes
Color = Tuple[int, int, int]


class Canvas:
    """Just enough drawing for simple shapes without Qt."""

    def __init__(self, width: int, height: int, top: Color, bottom: Color, transparent: bool = False) -> None:
        self.w, self.h = width, height
        self.bg = [
            bytes(a + (b - a) * y // height for a, b in zip(top, bottom)) + bytes([0 if transparent else 255])
            for y in range(height)
        ]
        self.rows = [bytearray(px * width) for px in self.bg]

    def span(self, y: int, x0: float, x1: float, color: Optional[Color]) -> None:
        """Fill part of a row; None restores the background."""
        a, b = max(0, round(x0)), min(self.w, round(x1))
        if 0 <= y < self.h and a < b:
            self.rows[y][a * 4:b * 4] = (self.bg[y] if color is None else bytes((*color, 255))) * (b - a)

    def disc(self, cx: float, cy: float, r: float, color: Color, quarters: bool = False) -> None:
        """A filled circle, or just its top left and bottom right quarters."""
        for y in range(int(cy - r), int(cy + r) + 1):
            dy = y + 0.5 - cy
            if abs(dy) < r:
                half = (r ** 2 - dy ** 2) ** 0.5
                self.span(y, cx if quarters and dy > 0 else cx - half, cx if quarters and dy < 0 else cx + half, color)

    def png(self) -> bytes:
        def chunk(kind: bytes, data: bytes) -> bytes:
            return struct.pack(">I", len(data)) + kind + data + struct.pack(">I", zlib.crc32(kind + data))

        pixels = b"".join(b"\0" + row for row in self.rows)
        return (b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", struct.pack(">IIBBBBB", self.w, self.h, 8, 6, 0, 0, 0))
                + chunk(b"IDAT", zlib.compress(pixels, 6)) + chunk(b"IEND", b""))


# Steam's art slots: file name suffix -> size
ART_SIZES = {"p": (600, 900), "": (920, 430), "_hero": (1920, 620), "_logo": (640, 300), "_icon": (256, 256)}


ART_KINDS = {"p": "cover", "": "header", "_hero": "hero", "_logo": "logo", "_icon": "icon"}


def draw_art(slot: str, title: str, is_app: bool = False) -> Optional[bytes]:
    """The full design, or None if Qt isn't there to draw it."""
    try:
        import dummylauncher_artwork as artwork
    except ImportError:
        return None  # run from source without Qt
    return artwork.draw(slot, ART_SIZES[slot], title, is_app) if artwork.available() else None


def drawn_cover(title: str) -> Optional[bytes]:
    """The placeholder cover, for DummyLauncher's own library."""
    return draw_art("p", title)


def make_placeholder(slot: str, title: str, is_app: bool = False) -> bytes:
    """PNG for one of Steam's art slots."""
    if slot == "_icon" and is_app:
        return tag_png(app_icon(), DESIGN_TAG)
    drawn = draw_art(slot, title, is_app)
    if drawn:
        return tag_png(drawn, DESIGN_TAG)
    w, h = ART_SIZES[slot]
    ground, shape = ((17, 18, 20), (242, 194, 27)) if is_app else ((36, 39, 44), (80, 86, 92))
    canvas = Canvas(w, h, ground, ground, transparent=slot == "_logo")
    r = min(w, h) * 0.36
    canvas.disc(w / 2, h / 2, r, shape)
    canvas.disc(w / 2, h / 2, r * 0.9, ground, quarters=True)
    return tag_png(canvas.png(), PLACEHOLDER_TAG)


def tag_png(data: bytes, tag: bytes) -> bytes:
    """Mark a PNG as ours, right after its 33-byte header, so that it can be replaced later."""
    chunk = b"tEXt" + tag
    return data[:33] + struct.pack(">I", len(tag)) + chunk + struct.pack(">I", zlib.crc32(chunk)) + data[33:]


def is_placeholder(path: Path) -> bool:
    with path.open("rb") as f:
        start = f.read(200)
    return PLACEHOLDER_TAG in start or DESIGN_TAG in start


def app_icon() -> bytes:
    """DummyLauncher's own icon, the crash-test marker, as a PNG."""
    size, black, yellow = 512, (17, 18, 20), (242, 194, 27)
    canvas, mid = Canvas(size, size, black, black, transparent=True), size / 2
    for y in range(size):
        edge = max(0.0, abs(y + 0.5 - mid) - (mid - 104))  # rounded corners
        inset = 104 - (104 ** 2 - edge ** 2) ** 0.5
        canvas.span(y, inset, size - inset, black)
    canvas.disc(mid, mid, 204, yellow)
    canvas.disc(mid, mid, 184, black, quarters=True)
    return canvas.png()


def write_art(grid: Path, appid: int, title: str, images: Dict[str, Path], is_app: bool = False) -> Path:
    """
    Fill every art slot. Only empty slots and our placeholders are written, so
    art the user chose is never replaced. Returns the icon's path.
    """
    grid.mkdir(parents=True, exist_ok=True)
    for slot in ART_SIZES:
        path = grid / f"{appid}{slot}.png"
        others = [path.with_suffix(ext) for ext in (".png", ".jpg", ".jpeg", ".webp")]
        if all(not p.exists() or is_placeholder(p) for p in others):
            image = images.get(ART_KINDS[slot])
            if image and image.suffix in (".png", ".jpg"):
                shutil.copyfile(image, path.with_suffix(image.suffix))
                if image.suffix != ".png":  # don't leave a placeholder beside it
                    path.unlink(missing_ok=True)
            else:
                path.write_bytes(make_placeholder(slot, title, is_app))
    return next((p for p in grid.glob(f"{appid}_icon.*")), grid / f"{appid}_icon.png")


# ---------------------------------------------------------------------------
# Shortcuts
# ---------------------------------------------------------------------------

class Shortcut(NamedTuple):
    key: str
    title: str
    command: List[str]
    folder: str
    images: Dict[str, Path]


def shortcut_appid(key: str) -> int:
    """Fixed per game, so adding it again updates the same shortcut even if it was renamed in Steam."""
    return zlib.crc32(f"protonhook:{key}".encode()) | 0x80000000


def make_shortcut(key: str) -> Optional[Shortcut]:
    """Describe the shortcut for a library key, or None if that game has been removed."""
    if key == APP_KEY:
        cli = core.cli_command(persistent=True)
        command = [cli[0]] if cli[-1] == "--cli" else [sys.executable, str(Path(cli[-1]).with_name("dummylauncher_app.py"))]
        return Shortcut(key, "DummyLauncher", command, str(Path(command[-1]).parent), {})
    entry = core.load_library().get(key)
    if not entry:
        return None
    command = [*core.cli_command(persistent=True), "launch", entry.key]
    return Shortcut(key, entry.title, command, entry.install_dir, art.cached_files(entry))


def find_shortcut(shortcuts: Node, appid: int) -> Optional[Node]:
    raw_id = struct.pack("<I", appid)
    return next((v for kind, _n, v in shortcuts if kind == MAP and get_field(v, "appid") == raw_id), None)


def refresh_art(entry: core.GameEntry) -> None:
    """
    Replace placeholders with newly found art, if the game is already in Steam.
    Doesn't touch shortcuts.vdf, so it's fine while Steam is running.
    """
    try:
        config_dir = steam_config_dir(core.load_config())
    except RuntimeError:
        return  # no Steam, so no shortcut
    appid = shortcut_appid(entry.key)
    if find_shortcut(get_field(read_shortcuts(config_dir / "shortcuts.vdf"), "shortcuts"), appid) is not None:
        write_art(config_dir / "grid", appid, entry.title, art.cached_files(entry))


def renew_placeholders() -> bool:
    """
    Redraw older placeholders of games already in Steam, and of DummyLauncher itself.
    Safe while Steam is running. False means to try again once the window is ready.
    """
    try:
        import dummylauncher_artwork as artwork
        config_dir = steam_config_dir(core.load_config())
    except (ImportError, RuntimeError):
        return True  # no Qt to draw better ones with, or no Steam
    grid = config_dir / "grid"
    if not grid.is_dir():
        return True
    if not artwork.available():
        return False
    for key in [APP_KEY, *core.load_library()]:
        appid = shortcut_appid(key)
        old = [p for p in grid.glob(f"{appid}*.png") if PLACEHOLDER_TAG in p.read_bytes()[:200]]
        item = make_shortcut(key) if old else None
        if item:
            write_art(grid, appid, item.title, item.images, key == APP_KEY)
    return True


def write_shortcut(config_dir: Path, item: Shortcut) -> None:
    path = config_dir / "shortcuts.vdf"
    root = read_shortcuts(path)
    shortcuts: Node = get_field(root, "shortcuts")
    appid = shortcut_appid(item.key)
    raw_id = struct.pack("<I", appid)
    icon = write_art(config_dir / "grid", appid, item.title, item.images, item.key == APP_KEY)

    def quote(arg: str) -> str:
        return '"' + arg.replace("\\", "\\\\").replace('"', '\\"') + '"'

    where = {
        "Exe": f'"{item.command[0]}"',
        "StartDir": f'"{item.folder}"',
        "LaunchOptions": " ".join(quote(a) for a in item.command[1:]),
    }
    node = find_shortcut(shortcuts, appid)
    if node is not None:
        for name, value in where.items():
            set_field(node, STRING, name, value)
        if item.key == APP_KEY and get_field(node, "AppName") == "ProtonHook":
            set_field(node, STRING, "AppName", item.title)
    else:
        zero, one = struct.pack("<i", 0), struct.pack("<i", 1)
        node = [
            (INT32, "appid", raw_id), (STRING, "AppName", item.title.replace("\0", "")),
            (STRING, "Exe", where["Exe"]), (STRING, "StartDir", where["StartDir"]),
            (STRING, "icon", str(icon)), (STRING, "ShortcutPath", ""),
            (STRING, "LaunchOptions", where["LaunchOptions"]),
            (INT32, "IsHidden", zero), (INT32, "AllowDesktopConfig", one), (INT32, "AllowOverlay", one),
            (INT32, "OpenVR", zero), (INT32, "Devkit", zero), (STRING, "DevkitGameID", ""),
            (INT32, "DevkitOverrideAppID", zero), (INT32, "LastPlayTime", zero),
            (STRING, "FlatpakAppID", ""), (MAP, "tags", [(STRING, "0", "DummyLauncher")]),
        ]
        index = max((int(n) for _k, n, _v in shortcuts if n.isdigit()), default=-1) + 1
        shortcuts.append((MAP, str(index), node))
    write_shortcuts(path, root)


def delete_shortcut(config_dir: Path, key: str) -> None:
    path = config_dir / "shortcuts.vdf"
    root = read_shortcuts(path)
    shortcuts: Node = get_field(root, "shortcuts")
    node = find_shortcut(shortcuts, shortcut_appid(key))
    if node is not None:
        shortcuts[:] = [item for item in shortcuts if item[2] is not node]
        write_shortcuts(path, root)


# ---------------------------------------------------------------------------
# Queue
# ---------------------------------------------------------------------------

def pending_keys() -> List[str]:
    with core.data_lock():
        return [str(k) for k in core.load_user_json(PENDING_PATH).get("keys") or []]


def flush_pending() -> List[str]:
    """Write waiting shortcuts, and delete those of removed games, if Steam is closed. Returns the titles added."""
    if not pending_keys() or steam_running():
        return []
    added = []
    with core.data_lock():
        config_dir = steam_config_dir(core.load_config())
        for key in pending_keys():
            item = make_shortcut(key)
            if item:
                write_shortcut(config_dir, item)
                added.append(item.title)
            else:
                delete_shortcut(config_dir, key)
            core.save_user_json(PENDING_PATH, {"keys": [k for k in pending_keys() if k != key]})
    return added


def move_old_data() -> None:
    """Carry on from ProtonHook, the app's old name, and point its Steam shortcuts at this copy."""
    if not core.move_old_data():
        return
    try:
        path = steam_config_dir(core.load_config()) / "shortcuts.vdf"
        shortcuts = get_field(read_shortcuts(path), "shortcuts")
    except (RuntimeError, OSError):
        return  # no Steam, so no shortcuts
    ours = [k for k in (APP_KEY, *core.load_library()) if find_shortcut(shortcuts, shortcut_appid(k)) is not None]
    with core.data_lock():
        core.save_user_json(PENDING_PATH, {"keys": list(dict.fromkeys([*pending_keys(), *ours]))})


def remove_from_steam(key: str) -> str:
    """Delete a removed game's shortcut now, or once Steam is closed. Returns a message, if there's anything to say."""
    with core.data_lock():
        waiting = [k for k in pending_keys() if k != key]
        core.save_user_json(PENDING_PATH, {"keys": waiting})
        try:
            path = steam_config_dir(core.load_config()) / "shortcuts.vdf"
        except RuntimeError:
            return ""  # no Steam
        if find_shortcut(get_field(read_shortcuts(path), "shortcuts"), shortcut_appid(key)) is None:
            return ""
        core.save_user_json(PENDING_PATH, {"keys": [*waiting, key]})
    flush_pending()
    return "Its Steam shortcut goes away once you exit Steam with DummyLauncher open." if key in pending_keys() else ""


def add_to_steam(key: str) -> str:
    """Add now, or queue it if Steam is open. Returns a message for the user."""
    item = make_shortcut(key)
    if not item:
        raise RuntimeError(f"Game '{key}' not found.")
    steam_config_dir(core.load_config())  # fail now, not later, if Steam isn't set up
    with core.data_lock():
        core.save_user_json(PENDING_PATH, {"keys": list(dict.fromkeys([*pending_keys(), key]))})
    flush_pending()
    if key in pending_keys():
        return (f"{item.title} is waiting to be added to Steam. Exit Steam completely with DummyLauncher open, "
                "and it will be added within a few seconds.")
    return f"Added {item.title} to Steam. It will be in your library the next time Steam starts."
