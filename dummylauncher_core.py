"""
dummylauncher_core - Everything shared by the DummyLauncher CLI and the web app.

Paths, saved data, Proton discovery, SteamID/UMU_ID matching, the Proton
environment, storefront logins and installs. Python 3.9+ stdlib only.
"""

from __future__ import annotations

import contextlib
import csv
import difflib
import fcntl
import http.client
import io
import json
import os
import re
import shlex
import shutil
import ssl
import subprocess
import sys
import tempfile
import threading
import time
import urllib.error
import urllib.parse
import urllib.request
from dataclasses import asdict, dataclass, field
from pathlib import Path
from typing import Callable, Dict, Iterator, List, NamedTuple, Optional, Tuple, Union


# ---------------------------------------------------------------------------
# Paths & Constants
# ---------------------------------------------------------------------------

XDG_CONFIG_HOME = Path(os.environ.get("XDG_CONFIG_HOME") or Path.home() / ".config")
XDG_DATA_HOME = Path(os.environ.get("XDG_DATA_HOME") or Path.home() / ".local" / "share")
XDG_CACHE_HOME = Path(os.environ.get("XDG_CACHE_HOME") or Path.home() / ".cache")

CONFIG_DIR = XDG_CONFIG_HOME / "dummylauncher"
DATA_DIR = XDG_DATA_HOME / "dummylauncher"
CACHE_DIR = XDG_CACHE_HOME / "dummylauncher"
PREFIX_ROOT = DATA_DIR / "prefixes"
LAUNCHER_PREFIX_ROOT = DATA_DIR / "launcher_prefixes"
ART_CACHE_DIR = CACHE_DIR / "art"
LOG_DIR = CACHE_DIR / "logs"

CONFIG_PATH = CONFIG_DIR / "config.json"
LIBRARY_PATH = CONFIG_DIR / "library.json"
OVERRIDES_PATH = CONFIG_DIR / "overrides.json"
LAUNCHER_STATE_PATH = CONFIG_DIR / "launchers.json"
CLI_PATH = CONFIG_DIR / "cli.json"
RUNNING_DIR = CONFIG_DIR / "running"
GOG_AUTH_PATH = CONFIG_DIR / "gog_auth.json"
UMU_DB_CACHE = CACHE_DIR / "umu-database.csv"
STEAM_CACHE_PATH = CACHE_DIR / "steam_search_cache.json"
# protonfixes hardcodes ~/.config here; it does not honour XDG_CONFIG_HOME.
LOCALFIXES_DIR = Path.home() / ".config" / "protonfixes" / "localfixes"
APPLICATIONS_DIR = XDG_DATA_HOME / "applications"
NILE_CONFIG_DIR = Path(os.environ.get("NILE_CONFIG_PATH") or XDG_CONFIG_HOME) / "nile"

LEGENDARY_CONFIG_DIR = Path(os.environ.get("LEGENDARY_CONFIG_PATH") or XDG_CONFIG_HOME / "legendary")
HEROIC_DIRS = [  # native, Flatpak
    XDG_CONFIG_HOME / "heroic",
    Path.home() / ".var" / "app" / "com.heroicgameslauncher.hgl" / "config" / "heroic",
]

USER_AGENT = "dummylauncher/3.0"
UMU_DB_URL = (
    "https://raw.githubusercontent.com/Open-Wine-Components/"
    "umu-database/main/umu-database.csv"
)
STEAM_SEARCH_URL = "https://store.steampowered.com/api/storesearch/"
GOG_LOGIN_URL = (
    "https://auth.gog.com/auth?client_id=46899977096215655"
    "&redirect_uri=https%3A%2F%2Fembed.gog.com%2Fon_login_success%3Forigin%3Dclient"
    "&response_type=code&layout=client2"
)

# A match below this score is never applied without the user picking it.
MIN_AUTO_SCORE = 0.82

DEFAULT_STEAM_PATHS = [
    Path.home() / ".local" / "share" / "Steam",
    Path.home() / ".steam" / "steam",
    Path.home() / ".steam" / "root",
    Path.home() / ".var" / "app" / "com.valvesoftware.Steam" / ".local" / "share" / "Steam",
]

# Store names mapped to the STORE values used by umu-database and protonfixes
STORE_ALIASES = {
    "epic": "egs",
    "egs": "egs",
    "epicgames": "egs",
    "gog": "gog",
    "amazon": "amazon",
    "prime": "amazon",
    "itch": "itchio",
    "itchio": "itchio",
    "ubisoft": "ubisoft",
    "uplay": "ubisoft",
    "ea": "ea",
    "origin": "ea",
    "battlenet": "battlenet",
    "bnet": "battlenet",
    "blizzard": "battlenet",
    "rockstar": "rockstar",
    "riot": "riot",
    "paradox": "paradox",
    "zoom": "zoomplatform",
    "zoomplatform": "zoomplatform",
    "humble": "humble",
    "custom": "none",
    "none": "none",
}


# ---------------------------------------------------------------------------
# Small helpers
# ---------------------------------------------------------------------------

def move_old_data() -> bool:
    """
    DummyLauncher used to be called ProtonHook. Move its folders to the new
    name once, leaving links behind because saved paths and old shortcuts
    point there. Returns whether anything was moved.
    """
    moved = False
    for new in (CONFIG_DIR, DATA_DIR, CACHE_DIR):
        old = new.with_name("protonhook")
        if not old.is_dir() or new.exists() or new.is_symlink():
            continue
        try:
            old.rename(new)
            old.symlink_to(new.name)
        except FileNotFoundError:
            continue  # another copy of us moved it first
        except OSError as exc:
            if not new.exists():
                raise RuntimeError(f"Couldn't move your ProtonHook data from {old} to {new}: {exc}") from exc
            warn(f"moved {old} to {new}, but couldn't leave a link behind: {exc}")
        moved = True
    return moved


def ensure_dirs() -> None:
    for d in (CONFIG_DIR, DATA_DIR, CACHE_DIR, PREFIX_ROOT, LAUNCHER_PREFIX_ROOT, ART_CACHE_DIR, LOG_DIR):
        d.mkdir(parents=True, exist_ok=True)


def warn(message: str) -> None:
    print(f"dummylauncher: {message}", file=sys.stderr)


def canonical_store(store: str) -> str:
    key = re.sub(r"[^a-z0-9]", "", store.strip().lower())
    return STORE_ALIASES.get(key, key)


def safe_slug(value: str) -> str:
    slug = re.sub(r"[^a-zA-Z0-9._-]+", "_", value).strip("_")
    return slug if slug.strip(".") else "game"


def quote_cmd(cmd: List[str]) -> str:
    return " ".join(shlex.quote(c) for c in cmd)


def certificates() -> Optional[str]:
    """This distribution's file of trusted certificates."""
    return next((path for path in ("/etc/ssl/certs/ca-certificates.crt", "/etc/pki/tls/certs/ca-bundle.crt",
                                   "/etc/ssl/ca-bundle.pem", "/etc/pki/ca-trust/extracted/pem/tls-ca-bundle.pem") if os.path.isfile(path)), None)


def tls_context() -> ssl.SSLContext:
    """The AppImage's own Python doesn't know where every distribution keeps its certificates."""
    context = ssl.create_default_context()
    if not context.cert_store_stats()["x509_ca"] and certificates():
        context.load_verify_locations(certificates())
    return context


class _SafeRedirects(urllib.request.HTTPRedirectHandler):
    """Don't pass a store's token on to another site, such as its download servers."""

    def redirect_request(self, req, fp, code, msg, headers, newurl):
        new = super().redirect_request(req, fp, code, msg, headers, newurl)
        if new and new.host != req.host:
            new.remove_header("Authorization")
        return new


def http_open(url: str, headers: Optional[Dict[str, str]] = None, timeout: int = 12,
              data: Optional[bytes] = None, method: Optional[str] = None):
    req = urllib.request.Request(url, headers={"User-Agent": USER_AGENT, **(headers or {})}, data=data, method=method)
    opener = urllib.request.build_opener(urllib.request.HTTPSHandler(context=tls_context()), _SafeRedirects())
    try:
        return opener.open(req, timeout=timeout)
    except http.client.HTTPException as exc:  # not an OSError, unlike other network failures
        raise OSError(f"bad reply or address: {exc!r}") from exc


def http_send(url: str, headers: Dict[str, str], data: Optional[bytes] = None, method: Optional[str] = None) -> bytes:
    try:
        with http_open(url, headers, 60, data, method) as resp:
            return resp.read()
    except http.client.HTTPException as exc:
        raise OSError(f"bad reply or address: {exc!r}") from exc


def http_get(url: str, headers: Optional[Dict[str, str]] = None, timeout: int = 12) -> bytes:
    try:
        with http_open(url, headers, timeout) as resp:
            return resp.read()
    except http.client.HTTPException as exc:
        raise OSError(f"bad reply or address: {exc!r}") from exc


# ---------------------------------------------------------------------------
# Saved data
# ---------------------------------------------------------------------------

def load_json(path: Path, default):
    """Read a JSON file we don't own, or can afford to lose. Never modifies it."""
    try:
        with path.open("r", encoding="utf-8") as fh:
            return json.load(fh)
    except (OSError, ValueError):
        return default


def save_json(path: Path, data) -> None:
    path = path.resolve()  # keep symlinked dotfiles as symlinks
    path.parent.mkdir(parents=True, exist_ok=True)
    # mkstemp gives a unique name and 0600 permissions (config holds an API key)
    fd, tmp = tempfile.mkstemp(dir=path.parent, prefix=path.name + ".", suffix=".tmp")
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as fh:
            json.dump(data, fh, indent=2, sort_keys=True)
            fh.write("\n")
        os.replace(tmp, path)
    except BaseException:
        with contextlib.suppress(OSError):
            os.unlink(tmp)
        raise


def _backup_path(path: Path) -> Path:
    return path.with_name(path.name + ".bak")


def _parse_dict(path: Path) -> Dict:
    data = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(data, dict):
        raise ValueError("expected a JSON object")
    return data


def load_user_json(path: Path) -> Dict:
    """
    Read one of our own files. If it is damaged, set it aside and use the last
    good backup, so the next save can't silently wipe the user's data.
    """
    if not path.exists():
        return {}
    try:
        return _parse_dict(path)
    except ValueError as exc:
        aside = path.with_name(f"{path.name}.corrupt-{time.time_ns()}")
        with contextlib.suppress(FileNotFoundError):
            path.replace(aside)
        warn(f"{path} is damaged ({exc}); kept a copy at {aside}")
    try:
        data = _parse_dict(_backup_path(path))
    except (OSError, ValueError):
        return {}
    save_json(path, data)
    warn(f"restored {path} from its backup")
    return data


def save_user_json(path: Path, data: Dict) -> None:
    if path.exists():
        with contextlib.suppress(OSError, ValueError):
            save_json(_backup_path(path), _parse_dict(path))
    save_json(path, data)


_thread_lock = threading.RLock()
_lock_depth = 0


@contextlib.contextmanager
def data_lock() -> Iterator[None]:
    """Hold while doing read-change-save, so the app, its threads and the CLI don't overwrite each other."""
    global _lock_depth
    with _thread_lock:
        if _lock_depth:
            yield
            return
        CONFIG_DIR.mkdir(parents=True, exist_ok=True)
        with (CONFIG_DIR / ".lock").open("w") as fh:
            fcntl.flock(fh, fcntl.LOCK_EX)
            _lock_depth += 1
            try:
                yield
            finally:
                _lock_depth -= 1


@dataclass
class MatchCandidate:
    steam_appid: Optional[int]  # None for umu-only IDs such as umu-starcitizen
    name: str
    score: float
    source: str  # "override", "umu-db", "steam-api"
    umu_id: str


@dataclass
class GameEntry:
    key: str
    store: str
    store_id: str
    title: str
    install_dir: str
    executable: str
    prefix_path: str
    steam_appid: Optional[int] = None
    umu_id: Optional[str] = None
    match_source: Optional[str] = None
    proton_path: Optional[str] = None
    launch_args: List[str] = field(default_factory=list)
    extra_env: Dict[str, str] = field(default_factory=dict)
    controller: Dict[str, str] = field(default_factory=dict)  # DummyController settings while it runs
    mods: Dict = field(default_factory=dict)  # the mod loader, see dummylauncher_mods.py
    backups: Dict = field(default_factory=dict)  # of saves, see dummylauncher_saves.py
    art: Dict[str, str] = field(default_factory=dict)
    prefix_initialized: bool = False
    installed_here: bool = False  # we downloaded it, so we may delete it


def default_config() -> Dict:
    return {
        "steam_path": str(find_steam_path() or DEFAULT_STEAM_PATHS[0]),
        "default_proton": None,
        "prefix_root": str(PREFIX_ROOT),
        "install_root": str(Path.home() / "Games"),
        "backup_folder": str(DATA_DIR / "backups"),
        "steamgriddb_api_key": "",
        "post_install_hook": None,
        "binaries": {
            "legendary": "legendary",
            "gogdl": "gogdl",
            "nile": "nile",
            "umu-run": "umu-run",
        },
    }


def load_config() -> Dict:
    cfg = default_config()
    with data_lock():
        user_cfg = load_user_json(CONFIG_PATH)
    binaries = {**cfg["binaries"], **{k: v for k, v in (user_cfg.get("binaries") or {}).items() if k in cfg["binaries"]}}
    cfg.update(user_cfg)
    cfg["binaries"] = binaries
    return cfg


def update_config(changes: Dict) -> None:
    with data_lock():
        save_user_json(CONFIG_PATH, {**load_config(), **changes})


def load_library() -> Dict[str, GameEntry]:
    with data_lock():
        raw = load_user_json(LIBRARY_PATH)
    known = set(GameEntry.__dataclass_fields__)
    out: Dict[str, GameEntry] = {}
    for key, val in raw.items():
        try:
            out[key] = GameEntry(**{k: v for k, v in val.items() if k in known})
        except (TypeError, AttributeError):
            warn(f"ignoring unreadable library entry '{key}'")
    return out


@contextlib.contextmanager
def edit_library() -> Iterator[Dict[str, GameEntry]]:
    """Load the library, let the caller change it, then save it. Keep the body quick."""
    with data_lock():
        library = load_library()
        yield library
        save_user_json(LIBRARY_PATH, {k: asdict(v) for k, v in library.items()})


# ---------------------------------------------------------------------------
# Steam & Proton Discovery
# ---------------------------------------------------------------------------

def find_steam_path(configured: Optional[str] = None) -> Optional[Path]:
    candidates = [Path(configured).expanduser()] if configured else []
    for p in candidates + DEFAULT_STEAM_PATHS:
        if (p / "steamapps").exists():
            return p
    return None


def version_key(name: str) -> Tuple[int, ...]:
    """'GE-Proton10-25' -> (10, 25), so versions sort as numbers rather than text."""
    return tuple(int(n) for n in re.findall(r"\d+", name))


def discover_protons(steam_path: Optional[Path] = None) -> List[Dict[str, str]]:
    """Installed Proton builds, best default first: GE-Proton, then others, newest first."""
    found: List[Dict[str, str]] = []
    seen = set()
    for base in ([steam_path] if steam_path else []) + DEFAULT_STEAM_PATHS:
        for kind, root in (("custom", base / "compatibilitytools.d"), ("valve", base / "steamapps" / "common")):
            if not root.is_dir():
                continue
            for child in root.iterdir():
                if not (child / "proton").is_file():
                    continue
                if kind == "valve" and not child.name.lower().startswith("proton"):
                    continue
                resolved = str(child.resolve())
                if resolved in seen:
                    continue
                seen.add(resolved)
                label = "ge-proton" if "ge-proton" in child.name.lower() else kind
                found.append({"name": child.name, "kind": label, "path": resolved})
    found.sort(key=lambda p: (p["kind"] == "ge-proton", version_key(p["name"]), p["name"]), reverse=True)
    return found


def pick_proton(requested: Optional[str], cfg: Dict, steam_path: Optional[Path]) -> Optional[str]:
    if requested:
        req_path = Path(requested).expanduser()
        if (req_path / "proton").is_file():
            return str(req_path.resolve())
        for p in discover_protons(steam_path):
            if requested.lower() in p["name"].lower():
                return p["path"]
        return requested  # symbolic values such as "GE-Proton", which umu-run downloads
    default = cfg.get("default_proton")
    if default and not (os.path.isabs(default) and not Path(default).exists()):
        return default
    protons = discover_protons(steam_path)
    return protons[0]["path"] if protons else None


def usable_proton(saved: Optional[str], cfg: Dict, steam_path: Optional[Path]) -> Optional[str]:
    """The game's saved Proton, or the current default if that build has been removed."""
    if saved and not (os.path.isabs(saved) and not Path(saved).exists()):
        return saved
    return pick_proton(None, cfg, steam_path)


# ---------------------------------------------------------------------------
# SteamID & UMU-ID Matching
# ---------------------------------------------------------------------------

# Same game with extras: the Steam AppID is normally unchanged.
BUNDLE_RE = re.compile(
    r"\b(?:(?:game of the year|goty)(?: edition)?"
    r"|(?:complete|ultimate|deluxe|gold|standard|premium) edition|for windows|pc version|edition)\b"
)
# Re-releases that normally have their own AppID, and so their own fixes.
RERELEASE_RE = re.compile(
    r"\b(hd remaster|remaster(?:ed)?|remake|definitive|enhanced|special edition|anniversary|directors cut|redux)\b"
)
ROMAN = {
    r: str(i)
    for i, r in enumerate("ii iii iv v vi vii viii ix x xi xii xiii xiv xv xvi".split(), start=2)
}


def normalize_title(title: str) -> str:
    """Lowercase, no punctuation. Edition words are kept; see title_similarity."""
    t = re.sub(r"[™®©'’]", "", title.lower()).replace("&", " and ")
    return " ".join(re.sub(r"[^\w\s]|_", " ", t).split())


def _core_title(norm: str) -> str:
    return " ".join(BUNDLE_RE.sub(" ", RERELEASE_RE.sub(" ", norm)).split())


def _numbers(norm: str) -> List[str]:
    words = [ROMAN.get(w, w) for w in norm.split()]
    return sorted(w for w in words if w.isdigit() and w != "1")


def _rereleases(norm: str) -> set:
    return {m.replace("remastered", "remaster").replace("hd ", "") for m in RERELEASE_RE.findall(norm)}


def title_similarity(a: str, b: str) -> float:
    """
    0..1 score for two titles. A different sequel number or a different
    re-release is a different game, so those are held below MIN_AUTO_SCORE.
    """
    na, nb = normalize_title(a), normalize_title(b)
    if not na or not nb:
        return 0.0
    if na == nb:
        return 1.0
    ca, cb = _core_title(na) or na, _core_title(nb) or nb
    ca, cb = (" ".join(ROMAN.get(w, w) for w in c.split()) for c in (ca, cb))
    if ca == cb:
        score = 0.98
    else:
        ta, tb = set(ca.split()), set(cb.split())
        ratio = difflib.SequenceMatcher(None, ca, cb).ratio()
        score = 0.65 * ratio + 0.35 * len(ta & tb) / len(ta | tb)
    if _numbers(na) != _numbers(nb):
        score = min(score, 0.60)
    elif _rereleases(na) != _rereleases(nb):
        score = min(score, 0.75)
    return round(score, 4)


def umu_appid(umu_id: str) -> Optional[int]:
    m = re.fullmatch(r"umu-(\d+)", umu_id)
    return int(m.group(1)) if m else None


def parse_game_id(value: Union[str, int]) -> str:
    """Accept 400, '400' or 'umu-starcitizen' and return the UMU_ID."""
    text = str(value).strip()
    if re.fullmatch(r"[1-9]\d*", text):
        return f"umu-{text}"
    if re.fullmatch(r"umu-[A-Za-z0-9][A-Za-z0-9_-]*", text):
        return text
    raise ValueError(f"'{value}' is not a Steam AppID or UMU_ID (expected e.g. 400 or umu-starcitizen)")


def override_key(store: str, store_id: Optional[str], title: str) -> str:
    return f"{canonical_store(store)}:{store_id}" if store_id else f"title:{normalize_title(title)}"


def save_override(store: str, store_id: Optional[str], title: str, game_id: Union[str, int]) -> Tuple[str, str]:
    umu_id = parse_game_id(game_id)
    if not store_id and not normalize_title(title):
        raise ValueError("A title or store ID is required.")
    key = override_key(store, store_id, title)
    with data_lock():
        overrides = load_user_json(OVERRIDES_PATH)
        overrides[key] = umu_appid(umu_id) or umu_id
        save_user_json(OVERRIDES_PATH, overrides)
    return key, umu_id


class SteamIDMatcher:
    def __init__(
        self,
        overrides_path: Path = OVERRIDES_PATH,
        umu_db_path: Path = UMU_DB_CACHE,
        steam_cache_path: Path = STEAM_CACHE_PATH,
    ) -> None:
        self.overrides_path = overrides_path
        self.umu_db_path = umu_db_path
        self.steam_cache_path = steam_cache_path
        self._rows: Optional[List[Dict[str, str]]] = None

    def update_umu_db(self, timeout: int = 20) -> int:
        data = http_get(UMU_DB_URL, timeout=timeout)
        rows = self._parse_rows(data.decode("utf-8", errors="replace"))
        if not rows:
            raise RuntimeError("The downloaded umu-database.csv has no entries; keeping the old copy.")
        self.umu_db_path.parent.mkdir(parents=True, exist_ok=True)
        tmp = self.umu_db_path.with_suffix(f".{os.getpid()}-{threading.get_ident()}.tmp")
        tmp.write_bytes(data)
        tmp.replace(self.umu_db_path)
        self._rows = rows
        return len(rows)

    @staticmethod
    def _parse_rows(text: str) -> List[Dict[str, str]]:
        return [r for r in csv.DictReader(io.StringIO(text)) if (r.get("UMU_ID") or "").startswith("umu-")]

    def _load_rows(self, allow_network: bool) -> List[Dict[str, str]]:
        if self._rows is None:
            self._rows = []
            if not self.umu_db_path.exists() and allow_network:
                try:
                    self.update_umu_db()
                except (OSError, RuntimeError) as exc:
                    warn(f"could not download umu-database.csv: {exc}")
            elif self.umu_db_path.exists():
                self._rows = self._parse_rows(self.umu_db_path.read_text(encoding="utf-8", errors="replace"))
        return self._rows

    def _match_override(self, store: str, store_id: Optional[str], title: str) -> Optional[MatchCandidate]:
        with data_lock():
            overrides = load_user_json(self.overrides_path)
        norm = normalize_title(title)
        keys = [override_key(store, store_id, title)] if store_id else []
        keys.append(f"title:{norm}")
        if not _rereleases(norm):
            keys.append(f"title:{_core_title(norm)}")  # saved by versions before 3.0
        for key in keys:
            if key in overrides:
                try:
                    umu_id = parse_game_id(overrides[key])
                except ValueError as exc:
                    warn(f"ignoring override {key}: {exc}")
                    continue
                return MatchCandidate(umu_appid(umu_id), title, 1.0, "override", umu_id)
        return None

    def _search_steam(self, title: str) -> List[Dict]:
        norm = normalize_title(title)
        cache = load_json(self.steam_cache_path, {})
        if not isinstance(cache, dict):
            cache = {}
        if norm in cache:
            return cache[norm]
        query = urllib.parse.urlencode({"term": title, "l": "english", "cc": "US"})
        try:
            items = json.loads(http_get(f"{STEAM_SEARCH_URL}?{query}")).get("items", [])
        except (OSError, ValueError):
            return []
        cache[norm] = items
        save_json(self.steam_cache_path, cache)
        return items

    def match(
        self,
        title: str,
        store: str = "none",
        store_id: Optional[str] = None,
        allow_network: bool = True,
        limit: int = 8,
    ) -> List[MatchCandidate]:
        """Candidates for a game, best first."""
        store = canonical_store(store)
        override = self._match_override(store, store_id, title)
        if override:
            return [override]

        best: Dict[str, MatchCandidate] = {}

        def add(cand: MatchCandidate) -> None:
            if cand.umu_id not in best or best[cand.umu_id].score < cand.score:
                best[cand.umu_id] = cand

        for row in self._load_rows(allow_network):
            umu_id = row["UMU_ID"].strip()
            row_title = (row.get("TITLE") or "").strip()
            codename = (row.get("CODENAME") or "").strip()
            if store_id and codename.lower() == store_id.lower() and canonical_store(row.get("STORE") or "") == store:
                # The store's own ID is conclusive, whatever the titles say.
                return [MatchCandidate(umu_appid(umu_id), row_title or title, 1.0, "umu-db", umu_id)]
            score = title_similarity(title, row_title)
            if score >= 0.60:
                add(MatchCandidate(umu_appid(umu_id), row_title, score, "umu-db", umu_id))

        if allow_network and not any(c.score == 1.0 for c in best.values()):
            for item in self._search_steam(title):
                if item.get("type") in (None, "app") and item.get("id") and item.get("name"):
                    appid = int(item["id"])
                    score = title_similarity(title, item["name"])
                    add(MatchCandidate(appid, item["name"], score, "steam-api", f"umu-{appid}"))

        return sorted(best.values(), key=lambda c: c.score, reverse=True)[:limit]


def auto_choose(candidates: List[MatchCandidate]) -> Optional[MatchCandidate]:
    return candidates[0] if candidates and candidates[0].score >= MIN_AUTO_SCORE else None


# ---------------------------------------------------------------------------
# Proton environment & commands
# ---------------------------------------------------------------------------

def umu_binary(cfg: Dict) -> Optional[str]:
    return find_tool(cfg, "umu-run")[1]


def build_proton_env(
    store: str,
    prefix_path: str,
    umu_id: Optional[str],
    proton_path: Optional[str],
    cfg: Dict,
    steam_path: Optional[Path] = None,
    steam_appid: Optional[int] = None,
    extra_env: Optional[Dict[str, str]] = None,
    disable_fixes: bool = False,
    base_env: Optional[Dict[str, str]] = None,
) -> Dict[str, str]:
    """Environment for umu-run, or for running a Proton build directly."""
    env = dict(os.environ if base_env is None else base_env)
    steam_game_id = env.get("SteamGameId", "")
    # Don't leak another game's IDs, e.g. when DummyLauncher was started from Steam.
    for name in ("SteamAppId", "SteamGameId", "PROTONPATH", "PROTON_VERB", "PROTONFIXES_DISABLE"):
        env.pop(name, None)

    # umu-run reads WINEPREFIX and overwrites STEAM_COMPAT_DATA_PATH with it;
    # Proton on its own does the reverse. Both must name this game's prefix.
    env["WINEPREFIX"] = prefix_path
    env["STEAM_COMPAT_DATA_PATH"] = prefix_path
    env["STEAM_COMPAT_CLIENT_INSTALL_PATH"] = str(steam_path or cfg.get("steam_path") or DEFAULT_STEAM_PATHS[0])
    env["STORE"] = canonical_store(store)

    if not umu_id:
        umu_id = f"umu-{steam_appid}" if steam_appid else "umu-default"
    env["GAMEID"] = umu_id
    env["UMU_ID"] = umu_id
    appid = steam_appid or umu_appid(umu_id)
    env["STEAM_COMPAT_APP_ID"] = str(appid or 0)
    if appid:
        env["SteamAppId"] = str(appid)
        env["SteamGameId"] = str(appid)

    # A non-Steam shortcut has a 64-bit ID. umu needs it to give the game window
    # focus in Game Mode, and works out the game's own ID from GAMEID instead.
    if steam_game_id.isdigit() and int(steam_game_id) >> 32 and umu_binary(cfg):
        env["SteamGameId"] = steam_game_id

    if proton_path:
        env["PROTONPATH"] = proton_path
    if disable_fixes:
        env["PROTONFIXES_DISABLE"] = "1"
    env.update({str(k): str(v) for k, v in (extra_env or {}).items()})
    return env


def build_proton_cmd(exe: str, cfg: Dict, proton_path: Optional[str], args: Optional[List[str]] = None) -> List[str]:
    cmd = [exe, *(args or [])]
    if exe.lower().endswith(".msi"):
        cmd = ["msiexec", "/i", "Z:" + exe.replace("/", "\\"), *(args or [])]
    umu = umu_binary(cfg)
    if umu:
        return [umu, *cmd]
    script = Path(proton_path) / "proton" if proton_path else None
    if script and script.is_file():
        return [str(script), "waitforexitandrun", *cmd]
    raise RuntimeError(
        "Neither 'umu-run' nor a usable Proton installation was found. Use the AppImage, or install umu-launcher."
    )


class RunSpec(NamedTuple):
    cmd: List[str]
    env: Dict[str, str]
    cwd: Optional[str]


def dll_override(current: str, dll: str, order: str) -> str:
    """Add a DLL to a WINEDLLOVERRIDES value such as "a,b=n;c=", replacing what it says about that DLL."""
    rules = []
    for rule in filter(None, (r.strip() for r in current.split(";"))):
        names, sep, value = rule.partition("=")
        names = ",".join(n for n in names.split(",") if n.strip().lower() not in (dll, dll + ".dll"))
        if names:
            rules.append(names + sep + value)
    return ";".join([*rules, f"{dll}={order}"])


def game_env(entry: GameEntry, cfg: Dict, steam_path: Optional[Path], disable_fixes: bool = False) -> Dict[str, str]:
    env = build_proton_env(
        entry.store, entry.prefix_path, entry.umu_id, usable_proton(entry.proton_path, cfg, steam_path), cfg,
        steam_path=steam_path, steam_appid=entry.steam_appid, extra_env=entry.extra_env, disable_fixes=disable_fixes,
    )
    if entry.mods.get("dll"):  # with mods off, Windows' own DLL is used instead of the mod loader's
        env["WINEDLLOVERRIDES"] = dll_override(env.get("WINEDLLOVERRIDES", ""), entry.mods["dll"], "n,b" if entry.mods.get("on") else "b")
    return env


def game_run(
    entry: GameEntry, cfg: Dict, extra_args: Optional[List[str]] = None, disable_fixes: bool = False
) -> RunSpec:
    steam_path = find_steam_path(cfg.get("steam_path"))
    proton = usable_proton(entry.proton_path, cfg, steam_path)
    cmd = build_proton_cmd(entry.executable, cfg, proton, [*entry.launch_args, *(extra_args or [])])
    cwd = entry.install_dir if Path(entry.install_dir).is_dir() else None
    return RunSpec(cmd, game_env(entry, cfg, steam_path, disable_fixes), cwd)


def prefix_init_run(entry: GameEntry, cfg: Dict) -> RunSpec:
    """
    Create the prefix and run its fixes without starting the game. Must not use
    Proton's 'runinprefix' verb, which skips creating the prefix.
    """
    steam_path = find_steam_path(cfg.get("steam_path"))
    proton = usable_proton(entry.proton_path, cfg, steam_path)
    return RunSpec(
        build_proton_cmd("cmd.exe", cfg, proton, ["/c", "exit"]), game_env(entry, cfg, steam_path), None
    )


def initialize_prefix(entry: GameEntry, cfg: Dict, output=None) -> bool:
    run = prefix_init_run(entry, cfg)
    Path(entry.prefix_path).mkdir(parents=True, exist_ok=True)
    ok = subprocess.run(run.cmd, env=run.env, stdout=output, stderr=output, check=False).returncode == 0
    if ok:
        entry.prefix_initialized = True
        with edit_library() as library:
            if entry.key in library:
                library[entry.key].prefix_initialized = True
    return ok


def post_install_hook_cmd(cfg: Dict) -> List[str]:
    return shlex.split(cfg.get("post_install_hook") or "")


def run_post_install_hook(entry: GameEntry, cfg: Dict, output=None) -> None:
    """Run the user's own command. It can only be set by editing config.json, never over HTTP."""
    cmd = post_install_hook_cmd(cfg)
    if not cmd:
        return
    env = {
        **game_env(entry, cfg, find_steam_path(cfg.get("steam_path"))),
        "DUMMYLAUNCHER_STORE": entry.store,
        "DUMMYLAUNCHER_STORE_ID": entry.store_id,
        "DUMMYLAUNCHER_TITLE": entry.title,
        "DUMMYLAUNCHER_EXE": entry.executable,
        "DUMMYLAUNCHER_INSTALL_DIR": entry.install_dir,
        "DUMMYLAUNCHER_STEAM_APPID": str(entry.steam_appid or ""),
        "DUMMYLAUNCHER_UMU_ID": entry.umu_id or "",
    }
    # Names from before the rename, for hooks written back then.
    env.update({k.replace("DUMMYLAUNCHER_", "PROTONHOOK_"): v for k, v in env.items() if k.startswith("DUMMYLAUNCHER_")})
    try:
        subprocess.run(cmd, env=env, stdout=output, stderr=output, check=False)
    except OSError as exc:
        warn(f"post-install hook failed: {exc}")


# ---------------------------------------------------------------------------
# Finding a game's executable
# ---------------------------------------------------------------------------

NOT_THE_GAME_RE = re.compile(
    r"unins|setup|install|redist|directx|dxweb|dotnet|prereq"
    r"|crash_?(?:report|handler|pad|sender|dump|uploader)|unitycrash|bugreport",
    re.IGNORECASE,
)


def _find_nocase(base: Path, relative: str) -> Optional[Path]:
    """Resolve a Windows-style relative path on a case-sensitive filesystem."""
    current = base
    for part in relative.replace("\\", "/").split("/"):
        if part in ("", "."):
            continue
        if part == "..":
            return None
        if not (current / part).exists():
            if not current.is_dir():
                return None
            part = next((c.name for c in current.iterdir() if c.name.lower() == part.lower()), None)
            if part is None:
                return None
        current = current / part
    return current if current.is_file() else None


class GameInfo(NamedTuple):
    exe: Optional[Path]
    title: Optional[str]


def read_store_manifest(install_dir: Path, store_id: str = "") -> GameInfo:
    """GOG and Amazon games ship a file that names the real executable."""
    infos = sorted(install_dir.glob("goggame-*.info")) or sorted(install_dir.glob("*/goggame-*.info"))
    infos.sort(key=lambda p: p.name != f"goggame-{store_id}.info")
    title = None
    for path in infos:
        info = load_json(path, {})
        if not isinstance(info, dict):
            continue
        title = title or info.get("name")
        tasks = [t for t in info.get("playTasks") or [] if isinstance(t, dict)]
        for task in sorted(tasks, key=lambda t: not t.get("isPrimary")):
            exe = _find_nocase(path.parent, task.get("path") or "") if task.get("path") else None
            if exe and exe.suffix.lower() == ".exe":
                return GameInfo(exe, title)
    fuel = load_json(install_dir / "fuel.json", {})
    main = fuel.get("Main") if isinstance(fuel, dict) else None
    if isinstance(main, dict) and main.get("Command"):
        return GameInfo(_find_nocase(install_dir, main["Command"]), title)
    return GameInfo(None, title)


def detect_main_executable(install_dir: Path, store_id: str = "") -> Optional[Path]:
    """The store's own answer if there is one, else the largest .exe nearest the top."""
    if not install_dir.is_dir():
        return install_dir if install_dir.is_file() else None
    exe = read_store_manifest(install_dir, store_id).exe
    if exe:
        return exe
    found = []
    for root, _dirs, files in os.walk(install_dir):
        depth = len(Path(root).relative_to(install_dir).parts)
        for name in files:
            if name.lower().endswith(".exe") and not NOT_THE_GAME_RE.search(name):
                path = Path(root) / name
                with contextlib.suppress(OSError):
                    found.append((depth, -path.stat().st_size, path))
    return min(found)[2] if found else None


# ---------------------------------------------------------------------------
# Store tools and sign-ins
# ---------------------------------------------------------------------------

TOOLS_DIR = Path(__file__).resolve().parent / "tools"  # the AppImage's own copies


def find_tool(cfg: Dict, *names: str) -> Tuple[Optional[str], Optional[str]]:
    """First usable tool from names, as (name, path): the user's choice, then ours, then the system's."""
    for name in names:
        chosen = cfg["binaries"].get(name) or name
        if chosen == name and (TOOLS_DIR / name).is_file():
            return name, str(TOOLS_DIR / name)
        path = shutil.which(chosen)
        if path:
            return name, path
    return None, None


STORE_TOOLS = {"egs": "legendary", "gog": "gogdl", "amazon": "nile"}
DIRECT_STORES = ("itchio", "zoomplatform", "humble")  # we download these ourselves
INSTALLABLE = (*STORE_TOOLS, *DIRECT_STORES)


def is_signed_in(store: str, cfg: Dict) -> bool:
    if store == "egs":
        return (LEGENDARY_CONFIG_DIR / "user.json").is_file()
    if store == "gog":
        return bool(load_json(GOG_AUTH_PATH, {}))
    if store == "amazon":  # the second name is from older versions of nile
        return any((NILE_CONFIG_DIR / name).is_file() for name in ("current_user.json", "user.json"))
    return (CONFIG_DIR / "accounts" / f"{store}.json").is_file()


def epic_launch_args(app_name: str, cfg: Dict) -> List[str]:
    """Arguments that sign an Epic game in, like Epic's launcher does. Many games won't start without them."""
    tool = find_tool(cfg, "legendary")[1]
    if not tool or not is_signed_in("egs", cfg):
        return []
    for extra in (["--skip-version-check"], ["--offline"]):
        try:
            proc = subprocess.run([tool, "launch", app_name, "--json", "--no-wine", *extra],
                                  stdin=subprocess.DEVNULL, capture_output=True, text=True, timeout=60, check=False)
            params = json.loads(proc.stdout)
            return [str(a) for k in ("game_parameters", "user_parameters", "egl_parameters") for a in params.get(k) or []]
        except (OSError, ValueError, AttributeError, subprocess.TimeoutExpired):
            continue
    warn("Couldn't sign the game in to Epic, so it may refuse to start.")
    return []


# ---------------------------------------------------------------------------
# Storefront installs
# ---------------------------------------------------------------------------

class Installed(NamedTuple):
    install_dir: Path
    exe: Optional[Path]
    title: Optional[str]


def install_command(store: str, app_id: str, install_root: Path, cfg: Dict) -> Tuple[List[str], Path]:
    """(command, folder it installs under). Works even if the tool is missing, for dry runs."""
    if store not in STORE_TOOLS:
        raise RuntimeError(f"Can't install from '{store}' automatically. Supported: {', '.join(INSTALLABLE)}.")
    name = STORE_TOOLS[store]
    path = find_tool(cfg, name)[1] or name
    if name == "legendary":
        target = install_root / "Epic"
        return [path, "install", app_id, "--base-path", str(target), "-y"], target
    if name == "gogdl":
        target = install_root / "GOG" / safe_slug(app_id)
        return [path, "--auth-config-path", str(GOG_AUTH_PATH), "download", app_id,
                "--path", str(target), "--platform", "windows"], target
    target = install_root / "Amazon"
    return [path, "install", app_id, "--base-path", str(target)], target


def _legendary_result(path: str, app_id: str) -> Installed:
    proc = subprocess.run([path, "info", app_id, "--json"], capture_output=True, text=True, check=False)
    try:
        info = json.loads(proc.stdout)
    except ValueError:
        info = {}
    install_path = (info.get("install") or {}).get("install_path")
    if not install_path:
        raise RuntimeError("legendary finished, but doesn't list the game as installed.")
    folder = Path(install_path)
    launch_exe = (info.get("manifest") or {}).get("launch_exe")
    exe = _find_nocase(folder, launch_exe) if launch_exe else None
    return Installed(folder, exe or detect_main_executable(folder), (info.get("game") or {}).get("title"))


def nile_titles(config_dir: Path) -> Dict[str, str]:
    library = load_json(config_dir / "library.json", [])
    out = {}
    for game in library if isinstance(library, list) else []:
        product = game.get("product") if isinstance(game, dict) else None
        if isinstance(product, dict) and product.get("id"):
            out[product["id"]] = product.get("title") or ""
    return out


def _nile_result(app_id: str) -> Installed:
    # nile names the folder after the title, so ask its manifest where the game went.
    installed = load_json(NILE_CONFIG_DIR / "installed.json", [])
    for game in installed if isinstance(installed, list) else []:
        if game.get("id") == app_id and game.get("path"):
            folder = Path(game["path"])
            return Installed(folder, detect_main_executable(folder), nile_titles(NILE_CONFIG_DIR).get(app_id))
    raise RuntimeError(f"nile didn't install '{app_id}'. Check the ID with 'nile library list'.")


def install_game(store: str, app_id: str, install_root: Path, cfg: Dict) -> Installed:
    if app_id.startswith("-"):
        raise RuntimeError(f"'{app_id}' is not a valid game ID.")
    cmd, target = install_command(store, app_id, install_root, cfg)
    if not shutil.which(cmd[0]):
        raise RuntimeError(f"{STORE_TOOLS[store]} is missing. The AppImage includes it; from source, install it yourself.")
    if not is_signed_in(store, cfg):
        raise RuntimeError(f"Sign in first: dummylauncher.py login {store}")
    target.mkdir(parents=True, exist_ok=True)
    if store == "amazon" and app_id not in nile_titles(NILE_CONFIG_DIR):
        subprocess.run([cmd[0], "library", "sync"], check=True)
    subprocess.run(cmd, check=True)

    if store == "egs":
        return _legendary_result(cmd[0], app_id)
    if store == "amazon":
        return _nile_result(app_id)
    info = read_store_manifest(target, app_id)
    exe = detect_main_executable(target, app_id)
    if not exe and not any(target.iterdir()):
        raise RuntimeError("gogdl finished without downloading anything. Check the game ID and your sign-in.")
    return Installed(target, exe, info.title)


# ---------------------------------------------------------------------------
# Heroic import
# ---------------------------------------------------------------------------

def scan_heroic_installed() -> List[Dict[str, str]]:
    """Games installed by Heroic, native or Flatpak."""
    found: List[Dict[str, str]] = []

    def add(store: str, store_id: str, title: Optional[str], folder: str, exe: Optional[str] = None) -> None:
        path = Path(folder)
        exe_path = _find_nocase(path, exe) if exe else detect_main_executable(path, store_id)
        if exe_path:
            title = title or read_store_manifest(path, store_id).title or path.name
        found.append({
            "store": store, "store_id": store_id, "title": title or store_id,
            "install_dir": folder, "executable": str(exe_path) if exe_path else "",
        })

    for base in HEROIC_DIRS:
        epic = load_json(base / "legendaryConfig" / "legendary" / "installed.json", {})
        for app_name, meta in (epic.items() if isinstance(epic, dict) else ()):
            if isinstance(meta, dict) and meta.get("install_path") and meta.get("executable"):
                add("egs", app_name, meta.get("title"), meta["install_path"], meta["executable"])
        gog = load_json(base / "gog_store" / "installed.json", {})
        for meta in (gog.get("installed") or [] if isinstance(gog, dict) else ()):
            if isinstance(meta, dict) and meta.get("install_path") and meta.get("appName"):
                add("gog", str(meta["appName"]), meta.get("title"), meta["install_path"])
        nile_dir = base / "nile_config" / "nile"
        titles = nile_titles(nile_dir)
        nile = load_json(nile_dir / "installed.json", [])
        for meta in (nile if isinstance(nile, list) else ()):
            if isinstance(meta, dict) and meta.get("path") and meta.get("id"):
                add("amazon", str(meta["id"]), titles.get(str(meta["id"])), meta["path"])
    return found


# ---------------------------------------------------------------------------
# Registering games
# ---------------------------------------------------------------------------

def game_key(store: str, store_id: str) -> str:
    return f"{canonical_store(store)}:{safe_slug(store_id)}"


def make_entry(
    store: str,
    store_id: str,
    title: str,
    install_dir: Path,
    executable: Path,
    cfg: Dict,
    game_id: Optional[Union[str, int]] = None,
    requested_proton: Optional[str] = None,
    allow_network: bool = True,
    choose: Callable[[List[MatchCandidate]], Optional[MatchCandidate]] = auto_choose,
    matcher: Optional[SteamIDMatcher] = None,
) -> GameEntry:
    """Match a game and build its library entry, without saving anything."""
    store = canonical_store(store)
    umu_id = source = None
    if game_id:
        umu_id, source = parse_game_id(game_id), "explicit"
    else:
        hits = (matcher or SteamIDMatcher()).match(title, store, store_id, allow_network=allow_network)
        chosen = choose(hits)
        if chosen:
            umu_id, source = chosen.umu_id, chosen.source
    prefix_root = Path(cfg.get("prefix_root") or PREFIX_ROOT).expanduser()
    return GameEntry(
        key=game_key(store, store_id),
        store=store,
        store_id=store_id,
        title=title,
        install_dir=str(Path(install_dir).absolute()),
        executable=str(Path(executable).absolute()),
        prefix_path=str(prefix_root / f"{store}_{safe_slug(store_id)}"),
        steam_appid=umu_appid(umu_id) if umu_id else None,
        umu_id=umu_id,
        match_source=source,
        proton_path=pick_proton(requested_proton, cfg, find_steam_path(cfg.get("steam_path"))),
    )


def save_entry(entry: GameEntry) -> None:
    """Add to the library. Re-adding a game keeps its custom arguments, environment, controller, mods, backups and art."""
    ensure_dirs()
    with edit_library() as library:
        old = library.get(entry.key)
        if old:
            entry.launch_args = entry.launch_args or old.launch_args
            entry.extra_env = entry.extra_env or old.extra_env
            entry.controller = entry.controller or old.controller
            entry.mods = entry.mods or old.mods
            entry.backups = entry.backups or old.backups
            entry.prefix_path = old.prefix_path
            entry.prefix_initialized = old.prefix_initialized
            if old.umu_id == entry.umu_id:
                entry.art = entry.art or old.art
        library[entry.key] = entry


def resolve_target(target: str) -> Tuple[Path, Path]:
    """(install folder, executable) for a path the user typed."""
    path = Path(target).expanduser().absolute()
    if not path.exists():
        raise RuntimeError(f"'{path}' does not exist.")
    exe = detect_main_executable(path)
    if not exe:
        raise RuntimeError(f"No game executable found inside '{path}'. Choose the .exe file itself.")
    return (path if path.is_dir() else path.parent), exe


# ---------------------------------------------------------------------------
# Local ProtonFixes stub & .desktop export
# ---------------------------------------------------------------------------

def write_localfix_stub(entry: GameEntry) -> Path:
    if not entry.umu_id:
        raise RuntimeError(f"Game '{entry.title}' has no matched Steam AppID or UMU_ID.")
    LOCALFIXES_DIR.mkdir(parents=True, exist_ok=True)
    # protonfixes looks for the full UMU_ID (umu-400.py) when a game runs outside Steam.
    path = LOCALFIXES_DIR / f"{parse_game_id(entry.umu_id)}.py"
    if path.exists():
        return path
    old = LOCALFIXES_DIR / f"{entry.steam_appid}.py"
    if entry.steam_appid and old.exists():
        shutil.copyfile(old, path)  # keep edits made to a stub from before 3.0
        return path
    title = re.sub(r"[^\w .:'&!-]", " ", entry.title)
    path.write_text(
        f"# Local ProtonFixes override for {title} ({entry.umu_id})\n"
        "# While this file exists, it replaces the built-in fix for this game.\n"
        "from protonfixes import util\n\n\n"
        "def main() -> None:\n"
        "    # Uncomment what this game needs:\n"
        "    # util.protontricks('vcrun2022')\n"
        "    # util.protontricks('d3dcompiler_47')\n"
        "    # util.set_environment('WINEDLLOVERRIDES', 'version=n,b')\n"
        "    # util.replace_command('Launcher.exe', 'Game.exe')\n"
        "    pass\n",
        encoding="utf-8",
    )
    return path


def own_cli() -> List[str]:
    """How to run the CLI as part of this process, for work that stops when the app does."""
    flags = ["-BEs"] if sys.flags.ignore_environment else []  # as in the AppImage's AppRun
    return [sys.executable, *flags, "-u", str(Path(__file__).resolve().with_name("dummylauncher.py"))]


def cli_command(persistent: bool = False) -> List[str]:
    """
    How to run the CLI. An AppImage is mounted at a temporary path, so anything
    that outlives this process must go through the AppImage file itself.
    """
    script = Path(__file__).resolve().with_name("dummylauncher.py")
    appimage, appdir = os.environ.get("APPIMAGE"), os.environ.get("APPDIR")
    # Games we start may also outlive us, so prefer it whenever we're mounted.
    if appimage and appdir and Path(appdir).resolve() in script.parents and (persistent or os.path.ismount(appdir)):
        return [appimage, "--cli"]
    return own_cli()


def publish_cli() -> None:
    """Tell other apps (DummyDeck) how to run the command line, wherever this copy lives."""
    command = cli_command(persistent=True)
    if load_json(CLI_PATH, None) != {"command": command}:
        save_json(CLI_PATH, {"command": command})


def process_start(pid: int) -> Optional[int]:
    """When a process started, in clock ticks since boot. None if it's gone. Tells a reused PID apart."""
    try:
        return int(Path(f"/proc/{pid}/stat").read_text().rsplit(")", 1)[1].split()[19])
    except (OSError, ValueError, IndexError):
        return None


def is_live(marker: Path) -> bool:
    """Whether the launcher that wrote this file in RUNNING_DIR still runs its game."""
    data = load_json(marker, None)
    return isinstance(data, dict) and data.get("started") is not None and process_start(data.get("pid", 0)) == data["started"]


def anything_running() -> bool:
    return any(is_live(marker) for marker in RUNNING_DIR.glob("*.json"))


@contextlib.contextmanager
def mark_running(entry: GameEntry) -> Iterator[None]:
    """Tell other apps (DummyDeck) that a game runs. A killed launcher leaves its file, so check its process too."""
    path = RUNNING_DIR / f"{os.getpid()}.json"
    try:
        for old in RUNNING_DIR.glob("*.json"):
            if not is_live(old):
                old.unlink(missing_ok=True)
        save_json(path, {"key": entry.key, "pid": os.getpid(), "started": process_start(os.getpid())})
    except OSError as exc:
        warn(f"DummyDeck won't notice this game: {exc}")  # no reason to keep someone from playing
    try:
        yield
    finally:
        with contextlib.suppress(OSError):
            path.unlink(missing_ok=True)


def desktop_quote(arg: str) -> str:
    """Quote one Exec argument as the Desktop Entry spec requires (not shell quoting)."""
    arg = re.sub(r'(["`$\\])', r"\\\1", arg).replace("\\", "\\\\").replace("%", "%%")
    return f'"{arg}"'


def export_desktop_entry(entry: GameEntry) -> Path:
    APPLICATIONS_DIR.mkdir(parents=True, exist_ok=True)
    path = APPLICATIONS_DIR / f"dummylauncher-{safe_slug(entry.key)}.desktop"
    title = " ".join(entry.title.split()).replace("\\", "\\\\")
    command = " ".join(desktop_quote(a) for a in [*cli_command(persistent=True), "launch", entry.key])
    path.write_text(
        "[Desktop Entry]\n"
        "Type=Application\n"
        f"Name={title}\n"
        f"Comment=Launch {title} ({entry.store}) via DummyLauncher\n"
        f"Exec={command}\n"
        "Terminal=false\n"
        "Categories=Game;\n",
        encoding="utf-8",
    )
    # The same entry from before the rename.
    (APPLICATIONS_DIR / path.name.replace("dummylauncher-", "protonhook-", 1)).unlink(missing_ok=True)
    return path
