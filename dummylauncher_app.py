#!/usr/bin/env python3
"""
dummylauncher_app - Local web app for DummyLauncher, on http://127.0.0.1:<port>.

Game library, store accounts and installs, stores' own Windows apps in their
own Proton prefixes, SteamID/UMU_ID matching, cover art and Heroic import.
Python 3.9+ standard library only; shared logic lives in dummylauncher_core.py.
"""

from __future__ import annotations

import argparse
import hmac
import itertools
import json
import mimetypes
import os
import secrets
import shutil
import subprocess
import threading
import urllib.parse
from collections import deque
from dataclasses import asdict
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Callable, Dict, List, Optional

import dummylauncher_accounts as accounts
import dummylauncher_art as art
import dummylauncher_backup as backup
import dummylauncher_controller as controller
import dummylauncher_core as core
import dummylauncher_downloads as downloads
import dummylauncher_jobs as jobs
import dummylauncher_mods as mods
import dummylauncher_saves as saves
import dummylauncher_steam as steam
import dummylauncher_uninstall as uninstall
from dummylauncher_ui import APP_HTML


# Settings the web page may change. post_install_hook runs a command, so it is
# deliberately missing: it can only be set by editing config.json.
WEB_SETTINGS = ("steam_path", "default_proton", "install_root", "backup_folder", "steamgriddb_api_key")

# Catalog of storefronts, login hooks, web stores, and Windows client launchers
STOREFRONTS: List[Dict] = [
    {
        "id": "egs",
        "name": "Epic Games Store",
        "kind": "direct",
        "store_url": "https://store.epicgames.com/en-US/",
        "download_url": "https://store.epicgames.com/en-US/download",
        "client_rel_exe": "drive_c/Program Files (x86)/Epic Games/Launcher/Portal/Binaries/Win32/EpicGamesLauncher.exe",
        "notes": "Install and play your Epic games.",
        "short": "Epic",
    },
    {
        "id": "gog",
        "name": "GOG",
        "kind": "direct",
        "store_url": "https://www.gog.com/en/games",
        "download_url": "https://www.gog.com/galaxy",
        "client_rel_exe": "drive_c/Program Files (x86)/GOG Galaxy/GalaxyClient.exe",
        "notes": "Install and play your DRM-free GOG games.",
        "short": "GOG",
    },
    {
        "id": "amazon",
        "name": "Amazon Games",
        "kind": "direct",
        "store_url": "https://gaming.amazon.com/home",
        "download_url": "https://gaming.amazon.com/intro",
        "client_rel_exe": "drive_c/users/steamuser/AppData/Local/Amazon Games/App/Amazon Games.exe",
        "notes": "Install and play your Prime Gaming games.",
        "short": "Amazon",
    },
    {
        "id": "itchio",
        "name": "itch.io",
        "kind": "direct",
        "store_url": "https://itch.io/games",
        "download_url": "https://itch.io/app",
        "client_rel_exe": "",
        "notes": "Install and play your itch.io games. Signing in uses an API key from itch.io.",
        "short": "itch.io",
    },
    {
        "id": "ubisoft",
        "name": "Ubisoft Connect",
        "kind": "client",
        "store_url": "https://store.ubisoft.com/",
        "download_url": "https://www.ubisoft.com/en-us/ubisoft-connect",
        "client_rel_exe": "drive_c/Program Files (x86)/Ubisoft/Ubisoft Game Launcher/UbisoftConnect.exe",
        "notes": "Games install and start through Ubisoft Connect, which DummyLauncher sets up for you.",
        "short": "Ubisoft",
        "installer_url": "https://static3.cdn.ubi.com/orbit/launcher_installer/UbisoftConnectInstaller.exe",
    },
    {
        "id": "ea",
        "name": "EA App",
        "kind": "client",
        "store_url": "https://www.ea.com/games/library/pc-download",
        "download_url": "https://www.ea.com/ea-app",
        "client_rel_exe": "drive_c/Program Files/Electronic Arts/EA Desktop/EA Desktop/EADesktop.exe",
        "notes": "Games install and start through the EA app, which DummyLauncher sets up for you.",
        "short": "EA",
        "installer_url": "https://origin-a.akamaihd.net/EA-Desktop-Client-Download/installer-releases/EAappInstaller.exe",
    },
    {
        "id": "battlenet",
        "name": "Battle.net",
        "kind": "client",
        "store_url": "https://shop.battle.net/",
        "download_url": "https://download.battle.net/en-us/desktop",
        "client_rel_exe": "drive_c/Program Files (x86)/Battle.net/Battle.net.exe",
        "notes": "Games install and start through Battle.net, which DummyLauncher sets up for you.",
        "short": "Battle.net",
        "installer_url": "https://www.battle.net/download/getInstallerForGame?os=win&gameProgram=BATTLENET_APP&version=Live",
    },
    {
        "id": "rockstar",
        "name": "Rockstar Games",
        "kind": "client",
        "store_url": "https://store.rockstargames.com/",
        "download_url": "https://socialclub.rockstargames.com/rockstar-games-launcher",
        "client_rel_exe": "drive_c/Program Files/Rockstar Games/Launcher/Launcher.exe",
        "notes": "Rockstar has no way for other apps to list your games. Sign in inside its own app.",
        "short": "Rockstar",
        "installer_url": "https://gamedownloads.rockstargames.com/public/installer/Rockstar-Games-Launcher.exe",
    },
    {
        "id": "riot",
        "name": "Riot Client",
        "kind": "client",
        "store_url": "https://www.riotgames.com/",
        "download_url": "https://www.leagueoflegends.com/en-us/download/",
        "client_rel_exe": "drive_c/Riot Games/Riot Client/RiotClientServices.exe",
        "notes": "Riot's games are free and need its own app. Valorant and League of Legends don't run on Linux.",
        "short": "Riot",
    },
    {
        "id": "paradox",
        "name": "Paradox Launcher",
        "kind": "client",
        "store_url": "https://www.paradoxinteractive.com/games",
        "download_url": "https://www.paradoxinteractive.com/our-games/discover",
        "client_rel_exe": "",
        "notes": "Paradox has no way for other apps to list your games. Sign in inside its own app.",
        "short": "Paradox",
    },
    {
        "id": "zoomplatform",
        "name": "ZOOM Platform",
        "kind": "direct",
        "store_url": "https://www.zoom-platform.com/",
        "download_url": "https://www.zoom-platform.com/library",
        "client_rel_exe": "",
        "notes": "Install and play your ZOOM Platform games.",
        "short": "ZOOM",
    },
    {
        "id": "humble",
        "name": "Humble Bundle",
        "kind": "direct",
        "store_url": "https://www.humblebundle.com/store",
        "download_url": "https://www.humblebundle.com/home/library",
        "client_rel_exe": "",
        "notes": "Install and play your DRM-free Humble games.",
        "short": "Humble",
    },
]

STOREFRONT_MAP = {s["id"]: s for s in STOREFRONTS}


# ---------------------------------------------------------------------------
# Running games and clients
# ---------------------------------------------------------------------------

EARLY_EXIT_SECONDS = 2.5
_exit_ids = itertools.count(1)
_started: "deque[subprocess.Popen]" = deque(maxlen=50)  # games and stores' apps opened from here
_exits: "deque[Dict]" = deque(maxlen=50)


def log_path(key: str) -> Path:
    return core.LOG_DIR / f"{core.safe_slug(key)}.log"


def tail(path: Path, limit: int = 20000) -> str:
    try:
        with path.open("rb") as fh:
            fh.seek(0, 2)
            fh.seek(max(0, fh.tell() - limit))
            return fh.read().decode("utf-8", errors="replace")
    except OSError:
        return ""


def start_logged(run: core.RunSpec, key: str, name: str, is_game: bool = True) -> None:
    """Start a program that outlives the app. Raises if it fails straight away."""
    path = log_path(key)
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("wb") as log:
        log.write(f"$ {core.quote_cmd(run.cmd)}\n".encode())
        log.flush()
        proc = subprocess.Popen(
            run.cmd, env=run.env, cwd=run.cwd, stdin=subprocess.DEVNULL,
            stdout=log, stderr=subprocess.STDOUT, start_new_session=True,
        )
    _started.append(proc)
    try:
        code = proc.wait(timeout=EARLY_EXIT_SECONDS)
    except subprocess.TimeoutExpired:
        def watch() -> None:
            hint = "Open its log to see why." if is_game else f"Log: {path}"
            _exits.append({"name": name, "code": proc.wait(), "hint": hint, "id": next(_exit_ids)})

        threading.Thread(target=watch, daemon=True).start()
        return
    if code != 0:
        lines = [ln for ln in tail(path).splitlines()[1:] if ln.strip()]
        raise RuntimeError(f"{name} failed to start (exit code {code}). {lines[-1] if lines else ''} Log: {path}")


class Client:
    """A store's Windows client: where it lives, and whether we have it or only its installer."""

    def __init__(self, sf: Dict, state: Dict[str, Dict]) -> None:
        saved = state.get(sf["id"]) or {}
        self.sf = sf
        self.prefix = Path(saved.get("prefix_path") or core.LAUNCHER_PREFIX_ROOT / sf["id"])
        custom = Path(saved["client_exe"]) if saved.get("client_exe") else None
        if custom and not custom.is_file():
            custom = None
        # A path outside the prefix is the installer, so once the real client
        # shows up inside the prefix it takes over.
        inside = bool(custom and self.prefix.resolve() in custom.resolve().parents)
        installed = custom if inside else self._find_installed()
        self.exe: Optional[Path] = installed or custom
        self.ready = installed is not None

    def _find_installed(self) -> Optional[Path]:
        rel = self.sf["client_rel_exe"]
        if not rel:
            return None
        # umu-run uses the prefix folder itself; Proton on its own adds "pfx"
        return next((p for p in (self.prefix / rel, self.prefix / "pfx" / rel) if p.is_file()), None)


def load_clients() -> Dict[str, Client]:
    with core.data_lock():
        state = core.load_user_json(core.LAUNCHER_STATE_PATH)
    return {sf["id"]: Client(sf, state) for sf in STOREFRONTS}


def run_client(sf: Dict, args: List[str], exe: Optional[Path] = None) -> int:
    """Run a store's Windows app, or the installer given, until it closes."""
    client = load_clients()[sf["id"]]
    exe = exe or (client.exe if client.ready else None)
    if not exe:
        raise RuntimeError(f"The {sf['name']} app isn't set up yet.")
    return downloads.run_in_prefix(sf["id"], client.prefix, exe, args, core.load_config(), f"umu-{sf['id']}")


def set_up_client(sf: Dict) -> None:
    client = load_clients()[sf["id"]]
    installer = None if client.ready else client.exe
    if not client.ready and not installer:
        if not sf.get("installer_url"):
            raise RuntimeError(f"Get the {sf['name']} installer from its website first, then use Choose installer.")
        print(f"Getting {sf['name']}...", flush=True)
        name = f"{sf['id']}-setup.exe"
        installer = downloads.fetch(downloads.Download(sf["installer_url"], name, {}), downloads.DOWNLOADS_DIR / "clients")
        with installer.open("rb") as fh:
            if fh.read(2) != b"MZ":
                installer.unlink()
                raise RuntimeError(f"The {sf['name']} download wasn't a Windows program. Get it from the website instead.")
    if not client.ready:
        print("Follow the installer, which opens in a new window. Close the app when it asks you to sign in.", flush=True)
        run_client(sf, [], installer)
        if not load_clients()[sf["id"]].ready:
            raise RuntimeError(f"{sf['name']} wasn't installed. Try again, or choose its installer yourself.")


def storefront_status(cfg: Dict) -> List[Dict]:
    clients = load_clients()
    out = []
    for sf in STOREFRONTS:
        client = clients[sf["id"]]
        out.append({
            **sf,
            "can_sign_in": sf["id"] in accounts.ACCOUNTS,
            "authenticated": sf["id"] in accounts.ACCOUNTS and core.is_signed_in(sf["id"], cfg),
            "supports_client": bool(sf["client_rel_exe"] or sf["kind"] == "client"),
            "client_exe": str(client.exe or ""),
            "client_ready": client.ready,
        })
    return out


# ---------------------------------------------------------------------------
# API actions (each takes the request body and returns the JSON reply)
# ---------------------------------------------------------------------------

class NotFound(Exception):
    pass


def text(body: Dict, name: str) -> str:
    value = body.get(name)
    return value.strip() if isinstance(value, str) else ""


def get_game(body: Dict) -> core.GameEntry:
    entry = core.load_library().get(text(body, "key"))
    if not entry:
        raise NotFound("Game not found")
    return entry


def get_store(body: Dict) -> Dict:
    sf = STOREFRONT_MAP.get(text(body, "id"))
    if not sf:
        raise NotFound("Unknown storefront")
    return sf


def last_played(key: str) -> float:
    """Each launch writes the game's log anew. 0: never."""
    try:
        return log_path(key).stat().st_mtime
    except OSError:
        return 0


def api_games(body: Dict) -> Dict:
    """Installed games, and the rest of what the user owns on the stores they're signed in to."""
    cfg = core.load_config()
    library = core.load_library()
    owned = []
    updated = {}
    for sf in STOREFRONTS:
        store = sf["id"]
        if store not in accounts.ACCOUNTS or not core.is_signed_in(store, cfg):
            continue
        saved = accounts.saved_games(store)
        updated[store] = saved["updated"]
        owned += [{"store": store, "id": g["id"], "title": g["title"], "image": g["image"], "key": core.game_key(store, g["id"])}
                  for g in saved["games"] if core.game_key(store, g["id"]) not in library]
    return {"games": [{**asdict(g), "can_uninstall": uninstall.game_folder(g, cfg) is not None, "played": last_played(g.key)} for g in library.values()], "owned": owned, "updated": updated}


def api_storefronts(body: Dict) -> Dict:
    return {"storefronts": storefront_status(core.load_config())}


def api_get_config(body: Dict) -> Dict:
    cfg = core.load_config()
    return {k: cfg.get(k) for k in WEB_SETTINGS}


def api_set_config(body: Dict) -> Dict:
    changes = {k: v for k, v in body.items() if k in WEB_SETTINGS}
    if not all(v is None or isinstance(v, str) for v in changes.values()):
        raise ValueError("Settings must be text.")
    core.update_config(changes)
    return {"ok": True}


def api_export(body: Dict) -> Dict:
    return {"ok": True, "message": f"Saved as {backup.export(Path(text(body, 'folder')).expanduser())}."}


def api_import(body: Dict) -> Dict:
    return {"ok": True, "message": backup.load(Path(text(body, "file")).expanduser())}


def api_status(body: Dict) -> Dict:
    cfg = core.load_config()
    steam_path = core.find_steam_path(cfg.get("steam_path"))
    return {
        "doctor": {
            "steam_path": str(steam_path) if steam_path else None,
            "umu_db_present": core.UMU_DB_CACHE.exists(),
            "binaries": {name: core.find_tool(cfg, name)[1] for name in cfg["binaries"]},
        },
        "protons": core.discover_protons(steam_path),
    }


def api_exits(body: Dict) -> Dict:
    exits = list(_exits)
    return {"exits": exits, "last_id": max((e["id"] for e in exits), default=0), "playing": core.anything_running() or any(p.poll() is None for p in _started)}


def api_update_umu_db(body: Dict) -> Dict:
    return {"ok": True, "entries": core.SteamIDMatcher().update_umu_db()}


def api_match(body: Dict) -> Dict:
    hits = core.SteamIDMatcher().match(text(body, "title"), text(body, "store") or "none", text(body, "store_id") or None)
    return {"candidates": [
        {**asdict(c), "strong": c.score >= core.MIN_AUTO_SCORE, "cover_url": art.steam_art_urls(c.steam_appid)["cover"] if c.steam_appid else None} for c in hits
    ]}


def api_override(body: Dict) -> Dict:
    key, umu_id = core.save_override(
        text(body, "store") or "none", text(body, "store_id") or None, text(body, "title"), body.get("game_id") or ""
    )
    return {"ok": True, "message": f"Saved. This title will always use {umu_id}."}


def finish_setup(entry: core.GameEntry, cfg: Dict, init_prefix: bool) -> None:
    """Slow or optional steps after a game is saved, run in the background."""
    if not init_prefix and not core.post_install_hook_cmd(cfg):
        return

    def work() -> None:
        code = 0
        with log_path(entry.key).open("wb") as log:
            if init_prefix:
                try:
                    code = 0 if core.initialize_prefix(entry, cfg, log) else 1
                except (RuntimeError, OSError) as exc:
                    log.write(f"{exc}\n".encode())
                    code = 1
            core.run_post_install_hook(entry, cfg, log)
        if code:
            _exits.append({"name": f"Setup for {entry.title}", "code": code,
                           "hint": "Open the game's log to see why.", "id": next(_exit_ids)})

    threading.Thread(target=work, daemon=True).start()


def api_hook(body: Dict) -> Dict:
    title = text(body, "title")
    if not title:
        raise ValueError("A game title is required.")
    cfg = core.load_config()
    install_dir, exe = core.resolve_target(text(body, "target"))
    entry = core.make_entry(
        text(body, "store") or "none", text(body, "store_id") or core.safe_slug(title), title, install_dir, exe, cfg,
        game_id=body.get("game_id"), requested_proton=text(body, "proton") or None,
    )
    if body.get("pull_art", True):
        art.pull_game_art(entry, cfg)
    core.save_entry(entry)
    finish_setup(entry, cfg, bool(body.get("init_prefix")))
    return {"ok": True, "game": asdict(entry)}


def api_refresh(body: Dict) -> Dict:
    return {"ok": True, "count": len(accounts.refresh_games(get_store(body)["id"], core.load_config())["games"])}


def api_browse(body: Dict) -> Dict:
    """List a folder for the file picker: sub-folders, plus Windows programs or mods."""
    folder = Path(text(body, "path") or Path.home()).expanduser().absolute()
    while not folder.is_dir():  # a file, or something that no longer exists
        folder = folder.parent
    show_hidden = bool(body.get("hidden"))
    wanted = {"mods": mods.MOD_FILES, "settings": (".json",)}.get(text(body, "kind"), (".exe", ".msi"))
    folders, files = [], []
    try:
        children = sorted(folder.iterdir(), key=lambda p: p.name.casefold())
    except PermissionError as exc:
        raise RuntimeError(f"You don't have permission to open {folder}.") from exc
    for child in children:
        if child.name.startswith(".") and not show_hidden:
            continue
        try:
            if child.is_dir():
                folders.append(child.name)
            elif child.suffix.lower() in wanted:
                files.append(child.name)
        except OSError:
            continue
    places = {
        "Home": Path.home(), "Games": Path(core.load_config()["install_root"]).expanduser(),
        "Downloads": Path.home() / "Downloads", "Drives": Path("/run/media") / Path.home().name, "Computer": Path("/"),
    }
    return {
        "path": str(folder), "parent": str(folder.parent), "folders": folders, "files": files,
        "places": [{"name": n, "path": str(p)} for n, p in places.items() if p.is_dir()],
    }


def api_install(body: Dict) -> Dict:
    store, app_id, title = core.canonical_store(text(body, "store")), text(body, "app_id"), text(body, "title")
    if store not in core.INSTALLABLE or not app_id or app_id.startswith("-"):
        raise ValueError("Choose a supported store and enter the game's ID.")
    cfg = core.load_config()
    if not core.is_signed_in(store, cfg):
        raise RuntimeError("Sign in to this store first, under Stores.")
    args = ["install", store, app_id]
    if title:
        args.append(f"--title={title}")
    if body.get("backups"):
        args.append(f"--backups={saves.check_keep(body['backups'])}")
    humble = (lambda: {downloads.URL_VARIABLE: downloads.humble_url(app_id)}) if store == "humble" else None
    job = jobs.queue.add(core.game_key(store, app_id), title or app_id, args, humble)
    return {"ok": True, "job": job.public()}


def api_jobs(body: Dict) -> Dict:
    return {"jobs": jobs.queue.list()}


def api_cancel_job(body: Dict) -> Dict:
    jobs.queue.cancel(int(body.get("id") or 0))
    return {"ok": True}


def api_clear_jobs(body: Dict) -> Dict:
    jobs.queue.clear()
    return {"ok": True}


def first_run_note(cfg: Dict) -> str:
    """umu-run downloads what's missing before the first game, which can take a while."""
    if (core.XDG_DATA_HOME / "umu").is_dir() or not core.umu_binary(cfg):
        return ""
    return " The first game takes several minutes, because Proton and its files are downloaded first."


def api_launch(body: Dict) -> Dict:
    entry = get_game(body)
    cfg = core.load_config()
    env = core.game_run(entry, cfg).env  # also checks that there's something to run it with
    Path(entry.prefix_path).mkdir(parents=True, exist_ok=True)
    note = first_run_note(cfg)
    # Through the command line, whose process keeps the AppImage's files available after the app closes.
    start_logged(core.RunSpec([*core.cli_command(), "launch", entry.key], dict(os.environ), None), entry.key, entry.title)
    return {"ok": True, "message": f"Launching {entry.title} ({env['GAMEID']}).{note}"}


def api_log(body: Dict) -> Dict:
    return {"log": tail(log_path(get_game(body).key))}


def api_delete(body: Dict) -> Dict:
    return {"ok": True, "message": uninstall.remove(get_game(body), "Removed from your library.")}


def not_installing(entry: core.GameEntry) -> None:
    if any(j["key"] == entry.key and j["state"] in (jobs.WAITING, jobs.RUNNING) for j in jobs.queue.list()):
        raise RuntimeError(f"{entry.title} is being installed. Wait for that to finish, or stop it.")


def api_uninstall(body: Dict) -> Dict:
    entry = get_game(body)
    not_installing(entry)
    return {"ok": True, "message": uninstall.uninstall(entry, core.load_config(), body.get("delete_saves") is True)}


def api_init_fix(body: Dict) -> Dict:
    return {"ok": True, "path": str(core.write_localfix_stub(get_game(body)))}


def api_controller(body: Dict) -> Dict:
    settings = controller.clean(text(body, "mode"), text(body, "color"))
    key = get_game(body).key
    with core.edit_library() as library:
        library[key].controller = settings
    return {"ok": True, "message": "Saved. It's used the next time you start the game." if settings else "The controller stays as it is for this game."}


def api_mods(body: Dict) -> Dict:
    return {"ok": True, **mods.status(get_game(body))}


def api_change_mods(body: Dict) -> Dict:
    """Do one thing, then report how things are now."""
    entry, action, on = get_game(body), text(body, "action"), body.get("on") is True
    not_installing(entry)
    if action in ("switch-mod", "delete-mod"):
        change = mods.switch_mod if action == "switch-mod" else mods.delete_mod
        message = change(entry, int(body.get("place") or 0), str(body.get("name") or ""), on)
    elif action == "switch":
        message = mods.switch(entry, on)
    elif action == "add":
        message = mods.add(entry, Path(text(body, "file")))
    elif action in ("install", "remove", "seen"):
        if action == "install" and not entry.mods and not uninstall.is_running(entry):
            saves.back_up(entry, "mods")
        message = {"install": mods.install, "remove": mods.remove, "seen": mods.seen_update}[action](entry)
    else:
        raise ValueError("Unknown action.")
    return {"message": message, **api_mods(body)}


def api_saves(body: Dict) -> Dict:
    return {"ok": True, **saves.status(get_game(body))}


def api_change_saves(body: Dict) -> Dict:
    """Do one thing, then report how things are now."""
    entry, action = get_game(body), text(body, "action")
    not_installing(entry)
    if action == "set":
        message = saves.configure(entry, body.get("on") is True, body.get("keep"))
    elif action == "now":
        message = saves.back_up_now(entry)
    elif action in ("restore", "delete"):
        message = {"restore": saves.restore, "delete": saves.delete}[action](entry, text(body, "id"))
    elif action in ("add-folder", "remove-folder"):
        message = {"add-folder": saves.add_folder, "remove-folder": saves.remove_folder}[action](entry, text(body, "folder"))
    else:
        raise ValueError("Unknown action.")
    return {"message": message, **api_saves(body)}


def api_open_mods(body: Dict) -> Dict:
    folder = mods.mods_folder(get_game(body))
    if not shutil.which("xdg-open"):
        raise RuntimeError(f"Open this folder in your file manager: {folder}")
    subprocess.Popen(["xdg-open", str(folder)], stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, start_new_session=True)
    return {"ok": True}


def api_fetch_art(body: Dict) -> Dict:
    entry = get_game(body)
    found, problem = art.pull_and_save(entry, core.load_config())
    try:
        steam.refresh_art(entry)
    except (RuntimeError, OSError) as exc:
        core.warn(f"Steam shortcut art not updated: {exc}")
    return {"ok": True, "art": found, "problem": problem}


def api_scan_heroic(body: Dict) -> Dict:
    cfg = core.load_config()
    known = core.load_library()
    matcher = core.SteamIDMatcher()
    imported = 0
    for item in core.scan_heroic_installed():
        if not item["executable"] or core.game_key(item["store"], item["store_id"]) in known:
            continue
        entry = core.make_entry(
            item["store"], item["store_id"], item["title"],
            Path(item["install_dir"]), Path(item["executable"]), cfg, matcher=matcher,
        )
        art.pull_game_art(entry, cfg)
        core.save_entry(entry)
        finish_setup(entry, cfg, False)
        imported += 1
    return {"ok": True, "imported": imported}


def api_steam_add_app(body: Dict) -> Dict:
    return {"ok": True, "message": steam.add_to_steam(steam.APP_KEY)}


def flush_steam_queue(stop: threading.Event) -> None:
    """Add waiting Steam shortcuts once the user closes Steam."""
    last_error, renewed = "", False
    while not stop.wait(4):
        try:
            renewed = renewed or steam.renew_placeholders()
            steam.flush_pending()
            last_error = ""
        except Exception as exc:  # keep trying; the queue is kept
            if str(exc) != last_error:
                last_error = str(exc)
                core.warn(f"could not update Steam shortcuts: {exc}")


def api_show_site(body: Dict) -> Dict:
    """Show a store's website beside the sidebar, or go back to our own page if there's no id."""
    window = accounts.need_browser()
    if not text(body, "id"):
        window.hide_site()
        return {"ok": True}
    sf, download = get_store(body), body.get("which") == "download"
    window.show_site(sf["id"], sf["download_url" if download else "store_url"], not download)
    return {"ok": True}


def api_login(body: Dict) -> Dict:
    """Answers once the user has finished signing in."""
    sf = get_store(body)
    accounts.sign_in(sf["id"], sf["name"], core.load_config())
    return {"ok": True, "message": f"Signed in to {sf['name']}. Getting your games…"}


def api_logout(body: Dict) -> Dict:
    sf = get_store(body)
    if sf["id"] not in accounts.ACCOUNTS:
        raise ValueError(f"DummyLauncher isn't signed in to {sf['name']}.")
    accounts.sign_out(sf["id"], core.load_config())
    return {"ok": True, "message": f"Signed out of {sf['name']}. Installed games stay in your library."}


def set_client(sf: Dict, path: Path) -> None:
    with core.data_lock():
        state = core.load_user_json(core.LAUNCHER_STATE_PATH)
        state[sf["id"]] = {**(state.get(sf["id"]) or {}), "client_exe": str(path)}
        core.save_user_json(core.LAUNCHER_STATE_PATH, state)


def api_set_client(body: Dict) -> Dict:
    sf = get_store(body)
    raw = text(body, "exe_path")
    path = Path(raw).expanduser().absolute()
    if not raw or not path.is_file() or path.suffix.lower() not in (".exe", ".msi"):
        raise ValueError(f"'{raw}' is not an existing .exe or .msi file.")
    set_client(sf, path)
    if load_clients()[sf["id"]].ready:
        return {"ok": True, "message": f"The {sf['name']} app is ready."}
    return {"ok": True, "message": f"Installer chosen. Click Set up to install {sf['name']}."}


def api_setup_client(body: Dict) -> Dict:
    sf = get_store(body)
    if not load_clients()[sf["id"]].exe and not sf.get("installer_url"):
        raise RuntimeError(f"Get the {sf['name']} installer from its website first.")
    job = jobs.queue.add(f"client:{sf['id']}", f"{sf['name']} app", ["setup-client", sf["id"]])
    return {"ok": True, "job": job.public()}


def api_launch_client(body: Dict) -> Dict:
    sf = get_store(body)
    if not load_clients()[sf["id"]].ready:
        return api_setup_client(body)
    args: List[str] = []
    game_id = text(body, "game_id")
    if sf["id"] == "ea" and game_id:  # the EA app installs the game first if it has to
        args = ["--", "origin2://game/launch?" + urllib.parse.urlencode({"offerIds": game_id, "autoDownload": 1})]
    run = core.RunSpec([*core.cli_command(), "client", sf["id"], *args], dict(os.environ), None)
    start_logged(run, f"client-{sf['id']}", sf["name"], is_game=False)
    return {"ok": True, "message": f"Opening {sf['name']}…{first_run_note(core.load_config())}"}


GET_ROUTES: Dict[str, Callable[[Dict], Dict]] = {
    "/api/games": api_games,
    "/api/storefronts": api_storefronts,
    "/api/config": api_get_config,
    "/api/status": api_status,
    "/api/exits": api_exits,
    "/api/jobs": api_jobs,
}
POST_ROUTES: Dict[str, Callable[[Dict], Dict]] = {
    "/api/config": api_set_config,
    "/api/settings/export": api_export,
    "/api/settings/import": api_import,
    "/api/umu-db/update": api_update_umu_db,
    "/api/match": api_match,
    "/api/override": api_override,
    "/api/games/hook": api_hook,
    "/api/games/refresh": api_refresh,
    "/api/jobs/cancel": api_cancel_job,
    "/api/jobs/clear": api_clear_jobs,
    "/api/browse": api_browse,
    "/api/games/install": api_install,
    "/api/games/launch": api_launch,
    "/api/games/log": api_log,
    "/api/games/delete": api_delete,
    "/api/games/uninstall": api_uninstall,
    "/api/games/init-fix": api_init_fix,
    "/api/games/controller": api_controller,
    "/api/games/saves": api_saves,
    "/api/games/saves/change": api_change_saves,
    "/api/games/mods": api_mods,
    "/api/games/mods/change": api_change_mods,
    "/api/games/mods/open": api_open_mods,
    "/api/games/scan-heroic": api_scan_heroic,
    "/api/steam/add-app": api_steam_add_app,
    "/api/art/fetch": api_fetch_art,
    "/api/storefronts/show": api_show_site,
    "/api/storefronts/login": api_login,
    "/api/storefronts/logout": api_logout,
    "/api/storefronts/setup-client": api_setup_client,
    "/api/storefronts/set-client": api_set_client,
    "/api/storefronts/launch-client": api_launch_client,
}


# ---------------------------------------------------------------------------
# Local HTTP server
# ---------------------------------------------------------------------------

class DummyLauncherServer(ThreadingHTTPServer):
    daemon_threads = True

    def __init__(self, port: int) -> None:
        super().__init__(("127.0.0.1", port), DummyLauncherHandler)
        self.token = secrets.token_urlsafe(32)
        self.hosts = {f"{name}:{self.server_port}" for name in ("127.0.0.1", "localhost")}


class DummyLauncherHandler(BaseHTTPRequestHandler):
    """
    Any website the user visits can send requests to 127.0.0.1, so:
    - Host must be ours, which stops DNS rebinding;
    - Origin, when sent, must be ours;
    - API calls need the token embedded in our page, which other sites can't read.
    """

    server: DummyLauncherServer

    def log_message(self, format: str, *args) -> None:  # quiet stdout
        return

    def _send(self, raw: bytes, ctype: str, status: int = 200, cache: str = "no-store") -> None:
        self.send_response(status)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(raw)))
        self.send_header("Cache-Control", cache)
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("X-Frame-Options", "DENY")
        self.send_header("Referrer-Policy", "no-referrer")
        self.end_headers()
        self.wfile.write(raw)

    def _send_json(self, payload: Dict, status: int = 200) -> None:
        self._send(json.dumps(payload).encode("utf-8"), "application/json; charset=utf-8", status)

    def _from_us(self) -> bool:
        origin = self.headers.get("Origin")
        return self.headers.get("Host") in self.server.hosts and (
            origin is None or origin in {f"http://{h}" for h in self.server.hosts}
        )

    def _has_token(self) -> bool:
        sent = self.headers.get("X-DummyLauncher-Token") or ""
        return hmac.compare_digest(sent.encode("utf-8", "replace"), self.server.token.encode())

    def _read_json(self) -> Dict:
        length = int(self.headers.get("Content-Length") or 0)
        if length > 1_000_000:
            raise ValueError("Request too large.")
        body = json.loads(self.rfile.read(length)) if length > 0 else {}
        if not isinstance(body, dict):
            raise ValueError("Expected a JSON object.")
        return body

    def _run(self, action: Optional[Callable[[Dict], Dict]], read_body: bool) -> None:
        if not self._has_token():
            self._send_json({"error": "Missing or expired session. Reload the page."}, 403)
            return
        if not action:
            self._send_json({"error": "Unknown endpoint"}, 404)
            return
        try:
            payload, status = action(self._read_json() if read_body else {}), 200
        except NotFound as exc:
            payload, status = {"error": str(exc)}, 404
        except Exception as exc:  # shown to the user as a message in the page
            payload, status = {"error": str(exc) or type(exc).__name__}, 400
        self._send_json(payload, status)

    def _send_art(self, path: str) -> None:
        parts = [urllib.parse.unquote(p) for p in path.split("/")[3:]]
        if len(parts) == 2:
            file_path = core.ART_CACHE_DIR / core.safe_slug(parts[0]) / Path(parts[1]).name
            if file_path.is_file():
                self._send(file_path.read_bytes(), mimetypes.guess_type(file_path.name)[0] or "application/octet-stream")
                return
        self._send_json({"error": "Art file not found"}, 404)

    def do_GET(self) -> None:
        path = urllib.parse.urlparse(self.path).path
        if not self._from_us():
            self._send_json({"error": "Forbidden"}, 403)
        elif path in ("/", "/index.html"):
            self._send(APP_HTML.replace("__TOKEN__", self.server.token).encode("utf-8"), "text/html; charset=utf-8")
        elif path.startswith("/api/art/"):
            self._send_art(path)
        elif path == "/api/placeholder":
            query = urllib.parse.parse_qs(urllib.parse.urlparse(self.path).query)
            image = steam.drawn_cover(query.get("title", [""])[0][:200])
            if image:
                self._send(image, "image/png", cache="max-age=86400")
            else:
                self._send_json({"error": "Not found"}, 404)
        else:
            self._run(GET_ROUTES.get(path), read_body=False)

    def do_POST(self) -> None:
        path = urllib.parse.urlparse(self.path).path
        if not self._from_us():
            self._send_json({"error": "Forbidden"}, 403)
        elif path == "/api/quit" and self._has_token():
            self._send_json({"ok": True})
            threading.Thread(target=self.server.shutdown, daemon=True).start()
        else:
            self._run(POST_ROUTES.get(path), read_body=True)


# ---------------------------------------------------------------------------
# Entrypoint
# ---------------------------------------------------------------------------

def prepare(port: int = 0) -> DummyLauncherServer:
    """Get the user's data ready and create the server. Port 0 means any free one."""
    steam.move_old_data()
    core.ensure_dirs()
    try:
        core.publish_cli()
    except OSError as exc:
        core.warn(f"DummyDeck won't find this copy of DummyLauncher: {exc}")
    return DummyLauncherServer(port)


def main() -> int:
    parser = argparse.ArgumentParser(description="DummyLauncher, a launcher for Windows games on Linux.")
    parser.add_argument("--no-window", action="store_true", help="Only run the local server, for development.")
    parser.add_argument("--port", type=int, default=0, help="Port for --no-window (default: any free port).")
    parser.add_argument("--selftest", action="store_true", help="Run the offline test suite and exit.")
    args = parser.parse_args()
    if args.selftest:
        from dummylauncher import run_selftest
        return run_selftest()

    stop = threading.Event()
    threading.Thread(target=flush_steam_queue, args=(stop,), daemon=True).start()
    try:
        if not args.no_window:
            try:
                import dummylauncher_window as window
            except ImportError as exc:
                core.warn(f"The window needs PySide6 ({exc}). Use the AppImage, or run: pip install -r requirements.txt")
                return 1
            return window.run(prepare)
        try:
            server = prepare(args.port)
        except (RuntimeError, OSError, OverflowError) as exc:
            core.warn(str(exc))
            return 1
        print(f"DummyLauncher running at http://127.0.0.1:{server.server_port}/  (Ctrl+C to stop)", flush=True)
        try:
            server.serve_forever()
        except KeyboardInterrupt:
            print("\nShutting down.")
        server.server_close()
        return 0
    finally:
        stop.set()
        jobs.queue.close()


if __name__ == "__main__":
    raise SystemExit(main())
