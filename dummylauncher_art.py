"""
dummylauncher_art - Finds game art and keeps it in the local cache.

No account or key is needed: art comes from Steam, then the launcher the game
came from, then GOG's art database. If the user has added a SteamGridDB key,
that is tried first. Python 3.9+ stdlib only.
"""

from __future__ import annotations

import json
import urllib.error
import urllib.parse
from pathlib import Path
from typing import Any, Callable, Dict, List, Optional, Tuple

import dummylauncher_core as core

STEAM_CDN_BASE = "https://cdn.cloudflare.steamstatic.com/steam/apps"
STEAM_ASSET_BASE = "https://shared.cloudflare.steamstatic.com/store_item_assets/"
STEAM_ITEMS_URL = "https://api.steampowered.com/IStoreBrowseService/GetItems/v1/"
GAMESDB_BASE = "https://gamesdb.gog.com/platforms"
GAMESDB_PLATFORMS = {"egs": "epic", "gog": "gog", "amazon": "amazon", "itchio": "itch"}
STEAMGRIDDB_API_BASE = "https://www.steamgriddb.com/api/v2"
IMAGE_TYPES = ((b"\xff\xd8\xff", ".jpg"), (b"\x89PNG\r\n\x1a\n", ".png"))

# Kind of art -> SteamGridDB endpoint and filters. PNG and JPEG only, because
# those are what Steam reliably shows for shortcuts.
STEAMGRIDDB_KINDS = {
    "cover": ("grids", {"dimensions": "600x900", "mimes": "image/png,image/jpeg"}),
    "header": ("grids", {"dimensions": "920x430,460x215", "mimes": "image/png,image/jpeg"}),
    "hero": ("heroes", {"mimes": "image/png,image/jpeg"}),
    "logo": ("logos", {"mimes": "image/png"}),
    "icon": ("icons", {"mimes": "image/png"}),
}


class ArtError(RuntimeError):
    """A problem the user can fix, such as a wrong API key."""


def steam_art_urls(appid: int) -> Dict[str, str]:
    base = f"{STEAM_CDN_BASE}/{appid}"
    return {
        "cover": f"{base}/library_600x900.jpg",
        "header": f"{base}/header.jpg",
        "hero": f"{base}/library_hero.jpg",
        "logo": f"{base}/logo.png",
    }


def dig(data: Any, *path: Any) -> Any:
    """data[path[0]][path[1]]..., or None if any step is missing or the wrong type."""
    for step in path:
        try:
            data = data[step]
        except (KeyError, IndexError, TypeError):
            return None
    return data


def _get_json(url: str) -> Any:
    try:
        return json.loads(core.http_get(url))
    except (OSError, ValueError):
        return None


# ---------------------------------------------------------------------------
# Sources. Each returns {kind: [addresses, best first]}.
# ---------------------------------------------------------------------------

Urls = Dict[str, List[str]]


def steam_urls(entry: core.GameEntry) -> Urls:
    if not entry.steam_appid:
        return {}
    # Newer games keep their art under names that only this lookup knows.
    query = {
        "ids": [{"appid": entry.steam_appid}],
        "context": {"language": "english", "country_code": "US"},
        "data_request": {"include_assets": True},
    }
    reply = _get_json(f"{STEAM_ITEMS_URL}?{urllib.parse.urlencode({'input_json': json.dumps(query)})}")
    assets = dig(reply, "response", "store_items", 0, "assets")
    template = dig(assets, "asset_url_format")

    def asset(*names: str) -> List[str]:
        files = [dig(assets, n) for n in names]
        if not isinstance(template, str):
            return []
        return [STEAM_ASSET_BASE + template.replace("${FILENAME}", f) for f in files if isinstance(f, str) and f]

    fixed = steam_art_urls(entry.steam_appid)
    double = fixed["cover"].replace(".jpg", "_2x.jpg")  # the plain one is only 300x450
    return {
        "cover": [*asset("library_capsule_2x"), double, *asset("library_capsule"), fixed["cover"]],
        "header": [*asset("header_2x", "header"), fixed["header"]],
        "hero": [*asset("library_hero"), fixed["hero"]],
        "logo": [fixed["logo"]],
    }


def epic_images(images: Any) -> Urls:
    """Sort Epic's list of typed images into our kinds."""
    def pick(*types: str) -> List[str]:
        items = images if isinstance(images, list) else []
        return [i["url"] for t in types for i in items if dig(i, "type") == t and dig(i, "url")]

    wide = pick("DieselGameBox", "OfferImageWide")
    return {
        "cover": pick("DieselGameBoxTall", "OfferImageTall", "DieselStoreFrontTall"),
        "header": wide, "hero": wide, "logo": pick("DieselGameBoxLogo"),
    }


def epic_urls(entry: core.GameEntry) -> Urls:
    """Addresses that legendary, or Heroic's copy of it, saved with the game's details."""
    if entry.store != "egs" or "/" in entry.store_id:
        return {}
    for base in [core.LEGENDARY_CONFIG_DIR, *(h / "legendaryConfig" / "legendary" for h in core.HEROIC_DIRS)]:
        images = dig(core.load_json(base / "metadata" / f"{entry.store_id}.json", {}), "metadata", "keyImages")
        if isinstance(images, list) and images:
            return epic_images(images)
    return {}


def amazon_urls(entry: core.GameEntry) -> Urls:
    """Addresses from the library that nile, or Heroic's copy of it, saved."""
    if entry.store != "amazon":
        return {}
    for base in [core.NILE_CONFIG_DIR, *(h / "nile_config" / "nile" for h in core.HEROIC_DIRS)]:
        library = core.load_json(base / "library.json", [])
        for game in library if isinstance(library, list) else []:
            if dig(game, "product", "id") == entry.store_id:
                info = dig(game, "product", "productDetail")
                back1, back2, logo = (dig(info, "details", k) for k in ("backgroundUrl1", "backgroundUrl2", "logoUrl"))
                urls = {"header": [back2, back1], "hero": [back1, back2], "logo": [logo], "icon": [dig(info, "iconUrl")]}
                return {kind: [u for u in found if u] for kind, found in urls.items()}
    return {}


def gamesdb_urls(entry: core.GameEntry) -> Urls:
    """GOG's art database. It knows games from other stores too, and is what Heroic uses."""
    lookups = []
    if entry.store in GAMESDB_PLATFORMS:
        lookups.append((GAMESDB_PLATFORMS[entry.store], entry.store_id))
    if entry.steam_appid:
        lookups.append(("steam", str(entry.steam_appid)))
    urls: Urls = {}
    for platform, game_id in lookups:
        game = dig(_get_json(f"{GAMESDB_BASE}/{platform}/external_releases/{urllib.parse.quote(game_id, safe='')}"), "game")

        def image(ext: str, *names: str) -> List[str]:
            formats = [dig(game, n, "url_format") for n in names]
            return [f.replace("{formatter}", "").replace("{ext}", ext) for f in formats if isinstance(f, str)]

        # What GOG calls "logo" is a banner with a background, not a cut-out logo.
        for kind, found in {
            "cover": image("jpg", "vertical_cover"),
            "header": image("jpg", "logo", "horizontal_artwork"),
            "hero": image("jpg", "background", "horizontal_artwork"),
            "icon": image("png", "square_icon", "icon"),
        }.items():
            urls.setdefault(kind, []).extend(found)
    return urls


def _steamgriddb_get(path: str, api_key: str):
    try:
        reply = json.loads(core.http_get(f"{STEAMGRIDDB_API_BASE}/{path}", {"Authorization": f"Bearer {api_key}"}))
    except urllib.error.HTTPError as exc:
        if exc.code == 404:  # its way of saying "nothing found"
            return None
        if exc.code == 401:
            raise ArtError("SteamGridDB rejected the API key. Check it under Settings.") from exc
        raise ArtError(f"SteamGridDB returned an error ({exc.code}).") from exc
    except (OSError, ValueError) as exc:
        raise ArtError(f"Could not reach SteamGridDB: {exc}") from exc
    return reply.get("data") if isinstance(reply, dict) else None


def _steamgriddb_game(entry: core.GameEntry, api_key: str) -> Optional[int]:
    if entry.steam_appid:
        game = _steamgriddb_get(f"games/steam/{entry.steam_appid}", api_key)
        if isinstance(game, dict) and game.get("id"):
            return game["id"]
    games = _steamgriddb_get(f"search/autocomplete/{urllib.parse.quote(entry.title, safe='')}", api_key)
    scored = [
        (core.title_similarity(entry.title, g.get("name") or ""), g["id"])
        for g in games or [] if isinstance(g, dict) and g.get("id")
    ]
    # Search always offers something, so apply the same bar as SteamID matching.
    score, game_id = max(scored, key=lambda s: s[0], default=(0.0, None))
    return game_id if score >= core.MIN_AUTO_SCORE else None


def steamgriddb_urls(entry: core.GameEntry, api_key: str) -> Urls:
    """The top few images for each kind of art."""
    game_id = _steamgriddb_game(entry, api_key)
    urls: Urls = {}
    if game_id is None:
        return urls
    for kind, (endpoint, filters) in STEAMGRIDDB_KINDS.items():
        query = urllib.parse.urlencode({**filters, "types": "static", "nsfw": "false", "humor": "false"}, safe=",/")
        items = _steamgriddb_get(f"{endpoint}/game/{game_id}?{query}", api_key) or []
        urls[kind] = [i["url"] for i in items if dig(i, "url")][:3]
    return urls


def _download(url: str, folder: Path, kind: str) -> Optional[str]:
    """Save an image and return its file name. The extension comes from the data, not the URL."""
    if not isinstance(url, str) or not url.startswith("https://"):
        return None
    try:
        data = core.http_get(urllib.parse.quote(url, safe=":/?&=%,+~@"))  # Epic has spaces in some
    except (OSError, ValueError):
        return None
    ext = next((e for magic, e in IMAGE_TYPES if data.startswith(magic)), None)
    if not ext or (kind == "icon" and ext != ".png"):  # Steam's shortcut points at a .png icon
        return None
    folder.mkdir(parents=True, exist_ok=True)
    (folder / f"{kind}{ext}").write_bytes(data)
    return f"{kind}{ext}"


def pull_game_art(entry: core.GameEntry, cfg: Dict) -> Tuple[Dict[str, str], str]:
    """
    Download art into the cache and set entry.art. Art we can't fetch again is
    kept. Returns (art found now, problem to tell the user about or "").
    """
    slug = core.safe_slug(entry.key)
    saved: Dict[str, str] = {}
    problem = ""

    def fetch(urls: Urls) -> None:
        for kind, choices in urls.items():
            for url in dict.fromkeys(choices if kind not in saved else []):
                name = _download(url, core.ART_CACHE_DIR / slug, kind)
                if name:
                    saved[kind] = f"/api/art/{urllib.parse.quote(slug)}/{name}"
                    break

    api_key = (cfg.get("steamgriddb_api_key") or "").strip()
    if api_key:
        try:
            fetch(steamgriddb_urls(entry, api_key))
        except ArtError as exc:
            problem = str(exc)
            core.warn(problem)
    sources: List[Callable[[core.GameEntry], Urls]] = [steam_urls, epic_urls, amazon_urls, gamesdb_urls]
    for source in sources:
        if len(saved) < len(STEAMGRIDDB_KINDS):
            fetch(source(entry))
    entry.art = {**entry.art, **saved}
    return saved, problem


def pull_and_save(entry: core.GameEntry, cfg: Dict) -> Tuple[Dict[str, str], str]:
    """pull_game_art for a game that is already in the library."""
    result = pull_game_art(entry, cfg)
    with core.edit_library() as library:
        if entry.key in library:
            library[entry.key].art = entry.art
    return result


def cached_files(entry: core.GameEntry) -> Dict[str, Path]:
    folder = core.ART_CACHE_DIR / core.safe_slug(entry.key)
    files = {kind: folder / Path(urllib.parse.unquote(url)).name for kind, url in entry.art.items()}
    return {kind: path for kind, path in files.items() if path.is_file()}
