#!/usr/bin/env python3
"""
dummylauncher_app - Local web app for DummyLauncher, on http://127.0.0.1:<port>.

Game library, storefront logins and Windows clients in their own Proton
prefixes, store installs, SteamID/UMU_ID matching, cover art and Heroic import.
Python 3.9+ standard library only; shared logic lives in dummylauncher_core.py.
"""

from __future__ import annotations

import argparse
import errno
import hmac
import itertools
import json
import mimetypes
import secrets
import shlex
import shutil
import subprocess
import threading
import urllib.parse
import urllib.request
import webbrowser
from collections import deque
from dataclasses import asdict
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Callable, Dict, List, Optional, Tuple

import dummylauncher_art as art
import dummylauncher_core as core
import dummylauncher_owned as owned
import dummylauncher_steam as steam
from dummylauncher_ui import APP_HTML

DEFAULT_PORT = 8765

# Settings the web page may change. post_install_hook runs a command, so it is
# deliberately missing: it can only be set by editing config.json.
WEB_SETTINGS = ("steam_path", "default_proton", "install_root", "steamgriddb_api_key")

# Catalog of storefronts, login hooks, web stores, and Windows client launchers
STOREFRONTS: List[Dict] = [
    {
        "id": "egs",
        "name": "Epic Games Store",
        "kind": "cli",
        "store_url": "https://store.epicgames.com/en-US/",
        "download_url": "https://store.epicgames.com/en-US/download",
        "client_rel_exe": "drive_c/Program Files (x86)/Epic Games/Launcher/Portal/Binaries/Win32/EpicGamesLauncher.exe",
        "notes": "Sign in to download your Epic games.",
        "short": "Epic",
    },
    {
        "id": "gog",
        "name": "GOG",
        "kind": "cli",
        "store_url": "https://www.gog.com/en/games",
        "download_url": "https://www.gog.com/galaxy",
        "client_rel_exe": "drive_c/Program Files (x86)/GOG Galaxy/GalaxyClient.exe",
        "notes": "Sign in to download your DRM-free GOG games.",
        "short": "GOG",
    },
    {
        "id": "amazon",
        "name": "Amazon Games",
        "kind": "cli",
        "store_url": "https://gaming.amazon.com/home",
        "download_url": "https://gaming.amazon.com/intro",
        "client_rel_exe": "drive_c/users/steamuser/AppData/Local/Amazon Games/App/Amazon Games.exe",
        "notes": "Sign in to download your Prime Gaming games.",
        "short": "Amazon",
    },
    {
        "id": "itchio",
        "name": "itch.io",
        "kind": "cli",
        "store_url": "https://itch.io/games",
        "download_url": "https://itch.io/app",
        "client_rel_exe": "",
        "notes": "Sign in to download games from itch.io.",
        "short": "itch.io",
    },
    {
        "id": "ubisoft",
        "name": "Ubisoft Connect",
        "kind": "prefix",
        "store_url": "https://store.ubisoft.com/",
        "download_url": "https://www.ubisoft.com/en-us/ubisoft-connect",
        "client_rel_exe": "drive_c/Program Files (x86)/Ubisoft/Ubisoft Game Launcher/UbisoftConnect.exe",
        "notes": "Install Ubisoft Connect once, then sign in and get your games inside it.",
        "short": "Ubisoft",
    },
    {
        "id": "ea",
        "name": "EA App",
        "kind": "prefix",
        "store_url": "https://www.ea.com/games/library/pc-download",
        "download_url": "https://www.ea.com/ea-app",
        "client_rel_exe": "drive_c/Program Files/Electronic Arts/EA Desktop/EA Desktop/EADesktop.exe",
        "notes": "Install the EA app once, then sign in and get your games inside it.",
        "short": "EA",
    },
    {
        "id": "battlenet",
        "name": "Battle.net",
        "kind": "prefix",
        "store_url": "https://shop.battle.net/",
        "download_url": "https://download.battle.net/en-us/desktop",
        "client_rel_exe": "drive_c/Program Files (x86)/Battle.net/Battle.net.exe",
        "notes": "Install Battle.net once, then sign in and get your games inside it.",
        "short": "Battle.net",
    },
    {
        "id": "rockstar",
        "name": "Rockstar Games",
        "kind": "prefix",
        "store_url": "https://store.rockstargames.com/",
        "download_url": "https://socialclub.rockstargames.com/rockstar-games-launcher",
        "client_rel_exe": "drive_c/Program Files/Rockstar Games/Launcher/Launcher.exe",
        "notes": "Install the Rockstar launcher once, then sign in and get your games inside it.",
        "short": "Rockstar",
    },
    {
        "id": "riot",
        "name": "Riot Client",
        "kind": "prefix",
        "store_url": "https://www.riotgames.com/",
        "download_url": "https://www.leagueoflegends.com/en-us/download/",
        "client_rel_exe": "drive_c/Riot Games/Riot Client/RiotClientServices.exe",
        "notes": "Games that need Vanguard anti-cheat, such as Valorant and League of Legends, don't run on Linux.",
        "short": "Riot",
    },
    {
        "id": "paradox",
        "name": "Paradox Launcher",
        "kind": "prefix",
        "store_url": "https://www.paradoxinteractive.com/games",
        "download_url": "https://www.paradoxinteractive.com/our-games/discover",
        "client_rel_exe": "",
        "notes": "Install the Paradox launcher once, then get your games inside it.",
        "short": "Paradox",
    },
    {
        "id": "zoomplatform",
        "name": "ZOOM Platform",
        "kind": "web",
        "store_url": "https://www.zoom-platform.com/",
        "download_url": "https://www.zoom-platform.com/library",
        "client_rel_exe": "",
        "notes": "Download a game's installer from the website, install it, then use Add a Game.",
        "short": "ZOOM",
    },
    {
        "id": "humble",
        "name": "Humble Store",
        "kind": "web",
        "store_url": "https://www.humblebundle.com/store",
        "download_url": "https://www.humblebundle.com/home/library",
        "client_rel_exe": "",
        "notes": "Download DRM-free games from the website, then use Add a Game.",
        "short": "Humble",
    },
]

STOREFRONT_MAP = {s["id"]: s for s in STOREFRONTS}


# ---------------------------------------------------------------------------
# Running games and clients
# ---------------------------------------------------------------------------

EARLY_EXIT_SECONDS = 2.5
_exit_ids = itertools.count(1)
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


def open_in_terminal(cmd: List[str], title: str) -> str:
    """Run an interactive command in the user's terminal emulator."""
    line = f"{core.quote_cmd(cmd)}; echo; read -r -p 'Press Enter to close...' _"
    terminals = {
        "kitty": ["--title", title, "bash", "-c", line],
        "konsole": ["-p", f"tabtitle={title}", "-e", "bash", "-c", line],
        "gnome-terminal": ["--title", title, "--", "bash", "-c", line],
        "ptyxis": ["-T", title, "--", "bash", "-c", line],
        "xfce4-terminal": ["--title", title, "-e", f"bash -c {shlex.quote(line)}"],
        "alacritty": ["-t", title, "-e", "bash", "-c", line],
        "foot": ["-T", title, "bash", "-c", line],
        "xterm": ["-T", title, "-e", "bash", "-c", line],
    }
    for name, args in terminals.items():
        path = shutil.which(name)
        if path:
            proc = subprocess.Popen([path, *args], start_new_session=True)
            threading.Thread(target=proc.wait, daemon=True).start()
            return name
    raise RuntimeError(f"No supported terminal found. Run this yourself: {core.quote_cmd(cmd)}")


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


def storefront_status(cfg: Dict) -> List[Dict]:
    clients = load_clients()
    out = []
    for sf in STOREFRONTS:
        client = clients[sf["id"]]
        tools = core.STORE_TOOLS.get(sf["id"], ())
        out.append({
            **sf,
            "tools": " or ".join(tools),
            "cli_installed": bool(tools and core.find_tool(cfg, *tools)[1]),
            "authenticated": core.is_signed_in(sf["id"], cfg),
            "supports_client": bool(sf["client_rel_exe"] or sf["kind"] == "prefix"),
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


def api_games(body: Dict) -> Dict:
    return {"games": [asdict(g) for g in core.load_library().values()]}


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
    return {"exits": exits, "last_id": max((e["id"] for e in exits), default=0)}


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


def api_owned(body: Dict) -> Dict:
    store = text(body, "store")
    result = owned.owned_games(store, core.load_config(), refresh=bool(body.get("refresh")))
    have = core.load_library()
    return {**result, "games": [{**g, "installed": core.game_key(store, g["id"]) in have} for g in result["games"]]}


def api_browse(body: Dict) -> Dict:
    """List a folder for the file picker: sub-folders, plus Windows programs."""
    folder = Path(text(body, "path") or Path.home()).expanduser().absolute()
    while not folder.is_dir():  # a file, or something that no longer exists
        folder = folder.parent
    show_hidden = bool(body.get("hidden"))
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
            elif child.suffix.lower() in (".exe", ".msi"):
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
    if store not in core.STORE_TOOLS or not app_id or app_id.startswith("-"):
        raise ValueError("Choose a supported store and enter its app ID.")
    cfg = core.load_config()
    if not core.find_tool(cfg, *core.STORE_TOOLS[store])[1]:
        raise RuntimeError(f"Install {' or '.join(core.STORE_TOOLS[store])} first.")
    if not core.is_signed_in(store, cfg):
        raise RuntimeError("Sign in to this store first, under Stores.")
    cmd = [*core.cli_command(), "install", store, app_id]
    if title:
        cmd.append(f"--title={title}")
    open_in_terminal(cmd, f"Install: {title or app_id}")
    return {"ok": True, "message": "Installing in a terminal window. The game appears in your library when it finishes."}


def api_launch(body: Dict) -> Dict:
    entry = get_game(body)
    run = core.game_run(entry, core.load_config())
    Path(entry.prefix_path).mkdir(parents=True, exist_ok=True)
    start_logged(run, entry.key, entry.title)
    return {"ok": True, "message": f"Launching {entry.title} ({run.env['GAMEID']})"}


def api_log(body: Dict) -> Dict:
    return {"log": tail(log_path(get_game(body).key))}


def api_delete(body: Dict) -> Dict:
    with core.edit_library() as library:
        library.pop(text(body, "key"), None)
    return {"ok": True}


def api_init_fix(body: Dict) -> Dict:
    return {"ok": True, "path": str(core.write_localfix_stub(get_game(body)))}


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
    last_error = ""
    while not stop.wait(4):
        try:
            steam.flush_pending()
            last_error = ""
        except Exception as exc:  # keep trying; the queue is kept
            if str(exc) != last_error:
                last_error = str(exc)
                core.warn(f"could not update Steam shortcuts: {exc}")


def api_open_url(body: Dict) -> Dict:
    sf = get_store(body)
    url = sf["download_url"] if body.get("which") == "download" else sf["store_url"]
    webbrowser.open(url)
    return {"ok": True, "message": f"Opened {url}"}


def api_login(body: Dict) -> Dict:
    sf = get_store(body)
    names = core.STORE_TOOLS.get(sf["id"])
    if not names:
        raise RuntimeError(f"Sign in inside the {sf['name']} client.")
    if not core.find_tool(core.load_config(), *names)[1]:
        raise RuntimeError(f"Install {' or '.join(names)} first.")
    terminal = open_in_terminal([*core.cli_command(), "login", sf["id"]], f"Login: {sf['name']}")
    return {"ok": True, "message": f"Continue signing in to {sf['name']} in the {terminal} window."}


def api_set_client(body: Dict) -> Dict:
    sf = get_store(body)
    raw = text(body, "exe_path")
    path = Path(raw).expanduser().absolute()
    if not raw or not path.is_file() or path.suffix.lower() not in (".exe", ".msi"):
        raise ValueError(f"'{raw}' is not an existing .exe or .msi file.")
    with core.data_lock():
        state = core.load_user_json(core.LAUNCHER_STATE_PATH)
        state[sf["id"]] = {**(state.get(sf["id"]) or {}), "client_exe": str(path)}
        core.save_user_json(core.LAUNCHER_STATE_PATH, state)
    client = load_clients()[sf["id"]]
    if client.ready:
        return {"ok": True, "message": f"{sf['name']} client is ready."}
    return {"ok": True, "message": f"Installer chosen. Click Run installer to set up {sf['name']}."}


def api_launch_client(body: Dict) -> Dict:
    sf = get_store(body)
    client = load_clients()[sf["id"]]
    if not client.exe:
        raise RuntimeError(f"No {sf['name']} client yet. Download it, then choose its installer.")
    cfg = core.load_config()
    steam_path = core.find_steam_path(cfg.get("steam_path"))
    proton = core.pick_proton(None, cfg, steam_path)
    run = core.RunSpec(
        core.build_proton_cmd(str(client.exe), cfg, proton),
        core.build_proton_env(sf["id"], str(client.prefix), f"umu-{sf['id']}", proton, cfg, steam_path),
        str(client.exe.parent),
    )
    client.prefix.mkdir(parents=True, exist_ok=True)
    start_logged(run, f"client-{sf['id']}", sf["name"], is_game=False)
    if client.ready:
        return {"ok": True, "message": f"Launched {sf['name']}."}
    return {"ok": True, "message": f"Running the {sf['name']} installer. When it's done, Open client appears here."}


GET_ROUTES: Dict[str, Callable[[Dict], Dict]] = {
    "/api/games": api_games,
    "/api/storefronts": api_storefronts,
    "/api/config": api_get_config,
    "/api/status": api_status,
    "/api/exits": api_exits,
}
POST_ROUTES: Dict[str, Callable[[Dict], Dict]] = {
    "/api/config": api_set_config,
    "/api/umu-db/update": api_update_umu_db,
    "/api/match": api_match,
    "/api/override": api_override,
    "/api/games/hook": api_hook,
    "/api/owned": api_owned,
    "/api/browse": api_browse,
    "/api/games/install": api_install,
    "/api/games/launch": api_launch,
    "/api/games/log": api_log,
    "/api/games/delete": api_delete,
    "/api/games/init-fix": api_init_fix,
    "/api/games/scan-heroic": api_scan_heroic,
    "/api/steam/add-app": api_steam_add_app,
    "/api/art/fetch": api_fetch_art,
    "/api/storefronts/open-url": api_open_url,
    "/api/storefronts/login": api_login,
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

    def _send(self, raw: bytes, ctype: str, status: int = 200) -> None:
        self.send_response(status)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(raw)))
        self.send_header("Cache-Control", "no-store")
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
        elif path == "/api/ping":
            self._send_json({"app": "dummylauncher"})
        elif path.startswith("/api/art/"):
            self._send_art(path)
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

def is_dummylauncher(port: int) -> bool:
    """Is the program already on this port another copy of us?"""
    opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
    try:
        with opener.open(f"http://127.0.0.1:{port}/api/ping", timeout=2) as resp:
            return json.loads(resp.read(1000)).get("app") == "dummylauncher"
    except (OSError, ValueError, AttributeError):
        return False


def start_server(port: Optional[int]) -> Tuple[Optional[DummyLauncherServer], int]:
    """(server, port), or (None, port) if DummyLauncher is already running there."""
    for candidate in [port] if port is not None else range(DEFAULT_PORT, DEFAULT_PORT + 10):
        try:
            server = DummyLauncherServer(candidate)
            return server, server.server_port
        except OSError as exc:
            if exc.errno != errno.EADDRINUSE:
                raise
            if is_dummylauncher(candidate):
                return None, candidate
    raise RuntimeError(f"Port {port or DEFAULT_PORT} is used by another program. Choose another with --port.")


def main() -> int:
    parser = argparse.ArgumentParser(description="DummyLauncher multi-store Linux game launcher.")
    parser.add_argument("--port", type=int, default=None, help=f"Port for the web app (default: {DEFAULT_PORT}).")
    parser.add_argument("--no-browser", action="store_true", help="Don't open the browser.")
    parser.add_argument("--selftest", action="store_true", help="Run the offline test suite and exit.")
    args = parser.parse_args()
    if args.selftest:
        from dummylauncher import run_selftest
        return run_selftest()

    try:
        steam.move_old_data()
        core.ensure_dirs()
        server, port = start_server(args.port)
    except (RuntimeError, OSError, OverflowError) as exc:
        core.warn(str(exc))
        return 1
    url = f"http://127.0.0.1:{port}/"
    if server is None:
        print(f"DummyLauncher is already running at {url}")
        if not args.no_browser:
            webbrowser.open(url)
        return 0
    print(f"DummyLauncher running at {url}  (Ctrl+C or the Quit button to stop)", flush=True)
    if not args.no_browser:
        threading.Timer(0.3, webbrowser.open, [url]).start()
    stop = threading.Event()
    threading.Thread(target=flush_steam_queue, args=(stop,), daemon=True).start()
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        print("\nShutting down.")
    stop.set()
    server.server_close()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
