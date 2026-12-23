"""
dummylauncher_downloads - Installs games from stores that offer plain downloads
(itch.io, ZOOM Platform, Humble), and sets up stores' own Windows apps.
"""

from __future__ import annotations

import json
import os
import re
import shutil
import subprocess
import tarfile
import time
import urllib.parse
import zipfile
from pathlib import Path
from typing import Dict, List, NamedTuple, Optional

import dummylauncher_accounts as accounts
import dummylauncher_art as art
import dummylauncher_core as core

DOWNLOADS_DIR = core.CACHE_DIR / "downloads"
URL_VARIABLE = "DUMMYLAUNCHER_DOWNLOAD_URL"  # for Humble, whose addresses only the app's window can get
ARCHIVES = (".zip", ".tar.gz", ".tgz", ".tar.xz", ".tar.bz2", ".tar")


class Download(NamedTuple):
    url: str
    filename: str
    headers: Dict[str, str]
    silent: bool = False  # its installer is known to accept Inno Setup's options


def itch_download(game_id: str) -> Download:
    if not game_id.isdigit():
        raise RuntimeError(f"'{game_id}' isn't an itch.io game number.")
    key = accounts.owned_game("itchio", game_id).get("key")
    query = "?" + urllib.parse.urlencode({"download_key_id": key}) if key else ""
    headers = accounts.itch_headers()
    reply = accounts._send(f"{accounts.ITCH_API}/games/{game_id}/uploads{query}", headers)
    files = [u for u in accounts._list(art.dig(reply, "uploads"))
             if art.dig(u, "id") and u.get("type") == "default" and "p_windows" in (u.get("traits") or [])]
    if not files:
        raise RuntimeError("This game has no Windows download on itch.io.")

    def rank(upload: Dict) -> tuple:
        name = str(upload.get("filename") or "").lower()
        return ("demo" in (upload.get("traits") or []), not name.endswith((*ARCHIVES, ".exe", ".msi")), "32" in name)

    best = min(files, key=rank)
    return Download(f"{accounts.ITCH_API}/uploads/{best['id']}/download{query}", str(best.get("filename") or "game.zip"), headers)


def zoom_download(game_id: str) -> Download:
    if not game_id.isalnum():
        raise RuntimeError(f"'{game_id}' isn't a ZOOM Platform game ID.")
    headers = accounts.zoom_headers()
    reply = accounts._send(f"{accounts.ZOOM}/li/game/{game_id}/files", headers)
    files = [f for f in accounts._list(art.dig(reply, "windows"))
             if art.dig(f, "id") and str(f.get("name")).lower().endswith((*ARCHIVES, ".exe", ".msi"))]
    if len(files) != 1:
        raise RuntimeError("This game has no Windows download on ZOOM Platform." if not files else
                           "This game comes in several parts. Download it from the ZOOM website, then use Add a Game.")
    link = art.dig(accounts._send(f"{accounts.ZOOM}/li/download/{files[0]['id']}", headers), "url")
    if not isinstance(link, str) or not link.startswith("https://"):
        raise RuntimeError("ZOOM Platform didn't give a download address.")
    return Download(link, files[0]["name"], {}, silent=True)


def humble_url(game_id: str) -> str:
    """Runs in the app, which has the window that is signed in to Humble."""
    item = accounts.owned_game("humble", game_id).get("key")
    if not item:
        raise RuntimeError("Refresh your Humble library, then try again.")
    script = f"const ITEM = {json.dumps(item)};" + accounts.HUMBLE_DOWNLOAD_JS
    url = accounts.need_browser().read("humble", accounts.HUMBLE_LIBRARY, script)
    if not isinstance(url, str) or not url.startswith("https://"):
        raise RuntimeError("This game has no Windows download on Humble.")
    return url


def humble_download(game_id: str) -> Download:
    url = os.environ.get(URL_VARIABLE, "")
    if not url:
        raise RuntimeError("Install Humble games from the app's window.")
    return Download(url, urllib.parse.unquote(urllib.parse.urlparse(url).path.rsplit("/", 1)[-1]), {})


def fetch(download: Download, folder: Path) -> Path:
    """Download to folder, continuing a part that's already there. Progress is printed the way gogdl prints it."""
    folder.mkdir(parents=True, exist_ok=True)
    name = Path(download.filename.replace("\\", "/")).name or "download"
    path, part = folder / name, folder / (name + ".part")
    have = part.stat().st_size if part.exists() else 0
    headers = {**download.headers, **({"Range": f"bytes={have}-"} if have else {})}
    try:
        resp = core.http_open(download.url, headers, 60)
    except OSError as exc:
        if getattr(exc, "code", None) != 416:
            raise RuntimeError(f"The download didn't start: {exc}") from exc
        part.unlink()  # the part doesn't fit the file any more
        return fetch(download, folder)
    with resp:
        if resp.status != 206:
            have = 0
        length = int(resp.headers.get("Content-Length") or 0)
        total = have + length if length else 0
        started, first, shown = time.monotonic(), have, 0.0
        with part.open("ab" if have else "wb") as out:
            while True:
                block = resp.read(1 << 18)
                if not block:
                    break
                out.write(block)
                have += len(block)
                now = time.monotonic()
                if total and now - shown >= 1:
                    shown = now
                    left = int((total - have) * (now - started) / max(have - first, 1))
                    print(f"= Progress: {have * 100 / total:.2f} {have}/{total}, ETA: {left // 3600:02d}:{left // 60 % 60:02d}:{left % 60:02d}", flush=True)
    if total and have != total:
        raise RuntimeError("The download was cut off. Try again to continue it.")
    part.replace(path)
    return path


def is_installer(exe: Path) -> bool:
    if exe.suffix.lower() == ".msi" or core.NOT_THE_GAME_RE.search(exe.name):
        return True
    with exe.open("rb") as fh:
        start = fh.read(4 << 20)
    return any(mark in start for mark in (b"Inno Setup", b"Nullsoft", b"InstallShield"))


def unpack(archive: Path, target: Path) -> None:
    if archive.name.lower().endswith(".zip"):
        with zipfile.ZipFile(archive) as z:  # zipfile keeps everything inside target
            z.extractall(target)
        return
    with tarfile.open(archive) as t:
        if hasattr(tarfile, "data_filter"):
            t.extractall(target, filter="data")
        else:  # an older Python, which doesn't check for paths outside target
            raise RuntimeError("Unpacking this download needs a newer Python.")


def run_in_prefix(store: str, prefix: Path, exe: Path, args: List[str], cfg: Dict, umu_id: Optional[str] = None) -> int:
    steam_path = core.find_steam_path(cfg.get("steam_path"))
    proton = core.pick_proton(None, cfg, steam_path)
    env = core.build_proton_env(store, str(prefix), umu_id, proton, cfg, steam_path)
    prefix.mkdir(parents=True, exist_ok=True)
    return subprocess.run(core.build_proton_cmd(str(exe), cfg, proton, args), env=env, cwd=str(exe.parent), check=False).returncode


def windows_programs(prefix: Path) -> Dict[Path, int]:
    """Programs on the prefix's C: drive that didn't come with Windows, with their sizes."""
    out = {}
    for base in (prefix / "drive_c", prefix / "pfx" / "drive_c"):
        for root, dirs, files in os.walk(base):
            if Path(root) == base:
                dirs[:] = [d for d in dirs if d.lower() not in ("windows", "users", "programdata")]
            for name in files:
                if name.lower().endswith(".exe") and not core.NOT_THE_GAME_RE.search(name):
                    out[Path(root) / name] = (Path(root) / name).stat().st_size
    return out


def run_installer(store: str, game_id: str, installer: Path, target: Path, silent: bool, cfg: Dict) -> Optional[Path]:
    """Run a game's own installer in the game's prefix, then find what it installed."""
    prefix = Path(core.make_entry(store, game_id, game_id, target, installer, cfg, game_id="umu-default").prefix_path)
    before = windows_programs(prefix)
    folder = "Z:" + str(target).replace("/", "\\")
    if silent:
        target.mkdir(parents=True, exist_ok=True)
        print("Installing...", flush=True)
        args = ["/SP-", "/VERYSILENT", "/SUPPRESSMSGBOXES", "/NORESTART", "/NOICONS", f"/DIR={folder}"]
    else:
        print("Follow the game's own installer, which opens in a new window.", flush=True)
        args = []
    code = run_in_prefix(store, prefix, installer, args, cfg)
    exe = core.detect_main_executable(target, game_id) if target.is_dir() else None
    if not exe:
        new = {path: size for path, size in windows_programs(prefix).items() if path not in before}
        exe = max(new, key=lambda p: new[p]) if new else None
    if not exe and code:
        raise RuntimeError(f"The game's installer stopped with an error (code {code}).")
    return exe


SOURCES = {"itchio": itch_download, "zoomplatform": zoom_download, "humble": humble_download}


def install(store: str, game_id: str, install_root: Path, cfg: Dict) -> core.Installed:
    if not core.is_signed_in(store, cfg):
        raise RuntimeError("Sign in to this store first.")
    folder = DOWNLOADS_DIR / core.safe_slug(f"{store}_{game_id}")
    download = SOURCES[store](game_id)
    path = fetch(download, folder)
    target = install_root / {"itchio": "Itch", "zoomplatform": "ZOOM", "humble": "Humble"}[store] / core.safe_slug(game_id)
    name = path.name.lower()
    installer = None
    exe: Optional[Path] = None
    if name.endswith(ARCHIVES):
        print("Unpacking...", flush=True)
        target.mkdir(parents=True, exist_ok=True)
        unpack(path, target)
        exe = core.detect_main_executable(target, game_id)
        if not exe:
            setups = sorted(p for p in target.rglob("*") if p.suffix.lower() in (".exe", ".msi") and re.search(r"setup|install", p.name, re.I))
            installer = next((p for p in setups if "unins" not in p.name.lower()), None)
    elif name.endswith((".exe", ".msi")):
        if is_installer(path):
            installer = path
        else:
            target.mkdir(parents=True, exist_ok=True)
            exe = Path(shutil.move(str(path), str(target / path.name)))
    else:
        raise RuntimeError(f"This game comes as a {path.suffix or 'file'} DummyLauncher can't unpack. It's in {folder}.")
    if installer:
        exe = run_installer(store, game_id, installer, target, download.silent, cfg)
    if exe:
        shutil.rmtree(folder, ignore_errors=True)
        if target not in exe.parents:
            target = exe.parent
    return core.Installed(target, exe, accounts.owned_game(store, game_id).get("title"))
