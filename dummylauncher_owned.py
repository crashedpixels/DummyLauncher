"""
dummylauncher_owned - Lists the games the user owns on Epic, GOG and Amazon, so
they can be installed without looking up IDs. Python 3.9+ stdlib only.
"""

from __future__ import annotations

import json
import subprocess
import time
import urllib.parse
from pathlib import Path
from typing import Any, Dict, List

import dummylauncher_art as art
import dummylauncher_core as core

OWNED_DIR = core.CACHE_DIR / "owned"
GOG_LIBRARY_URL = "https://embed.gog.com/account/getFilteredProducts"
TIMEOUT = 300  # legendary fetches details for every game the first time


def _run(cmd: List[str]) -> str:
    name = Path(cmd[0]).name
    try:
        proc = subprocess.run(cmd, stdin=subprocess.DEVNULL, capture_output=True, text=True, timeout=TIMEOUT, check=False)
    except subprocess.TimeoutExpired as exc:
        raise RuntimeError(f"{name} took too long to list your games. Try again.") from exc
    if proc.returncode != 0:
        lines = [ln for ln in proc.stderr.splitlines() if ln.strip()]
        raise RuntimeError(f"{name} couldn't list your games. {lines[-1] if lines else ''}".strip())
    return proc.stdout


def _game(game_id: Any, title: Any, image: Any = None) -> Dict[str, str]:
    image = image if isinstance(image, str) and image.startswith("https://") else ""
    return {"id": str(game_id), "title": str(title or game_id).strip(), "image": image}


def _epic(tool: str) -> List[Dict[str, str]]:
    try:
        games = json.loads(_run([tool, "list", "--json", "--platform", "Windows"]))
    except ValueError as exc:
        raise RuntimeError("legendary sent a game list that couldn't be read.") from exc
    out = []
    for game in games if isinstance(games, list) else []:
        if art.dig(game, "app_name"):
            images = art.epic_images(art.dig(game, "metadata", "keyImages"))
            out.append(_game(game["app_name"], game.get("app_title"), next(iter(images.get("cover", [])), None)))
    return out


def _amazon(tool: str) -> List[Dict[str, str]]:
    _run([tool, "library", "sync"])
    library = core.load_json(core.NILE_CONFIG_DIR / "library.json", None)
    if not isinstance(library, list):
        raise RuntimeError("nile didn't save a game list. Try signing in to Amazon again.")
    return [
        _game(art.dig(g, "product", "id"), art.dig(g, "product", "title"), art.dig(g, "product", "productDetail", "iconUrl"))
        for g in library if art.dig(g, "product", "id")
    ]


def _gog(tool: str) -> List[Dict[str, str]]:
    # "auth" without a code prints the saved login, renewing it first if needed.
    try:
        token = art.dig(json.loads(_run([tool, "--auth-config-path", str(core.GOG_AUTH_PATH), "auth"])), "access_token")
    except ValueError:
        token = None
    if not token:
        raise RuntimeError("Your GOG login has expired. Sign in again under Stores.")
    out: List[Dict[str, str]] = []
    page = pages = 1
    while page <= min(pages, 200):
        query = urllib.parse.urlencode({"mediaType": 1, "page": page})  # 1 = games, not films
        try:
            reply = json.loads(core.http_get(f"{GOG_LIBRARY_URL}?{query}", {"Authorization": f"Bearer {token}"}))
        except (OSError, ValueError) as exc:
            raise RuntimeError(f"Couldn't get your games from GOG: {exc}") from exc
        products = art.dig(reply, "products")
        if not isinstance(products, list):
            raise RuntimeError("GOG didn't send a game list. Sign in again under Stores.")
        for product in products:
            if art.dig(product, "id") and art.dig(product, "worksOn", "Windows") is not False:
                image = product.get("image")
                out.append(_game(product["id"], product.get("title"), f"https:{image}_392.jpg" if image else None))
        pages = int(art.dig(reply, "totalPages") or 1)
        page += 1
    return out


SOURCES: Dict[str, Any] = {"egs": ("legendary", _epic), "gog": ("gogdl", _gog), "amazon": ("nile", _amazon)}


def owned_games(store: str, cfg: Dict, refresh: bool = False) -> Dict[str, Any]:
    """{"games": [{id, title, image}], "updated": time}. Uses the saved list unless asked to refresh."""
    if store not in SOURCES:
        raise RuntimeError("This store's games can't be listed. Install by ID instead.")
    tool_name, fetch = SOURCES[store]
    path = OWNED_DIR / f"{store}.json"
    saved = core.load_json(path, None)
    if not refresh and isinstance(art.dig(saved, "games"), list):
        return saved
    tool = core.find_tool(cfg, tool_name)[1]
    if not tool:
        raise RuntimeError(f"Install {tool_name} to see your games here.")
    if not core.is_signed_in(store, cfg):
        raise RuntimeError("Sign in to this store first.")
    games = sorted(fetch(tool), key=lambda g: g["title"].casefold())
    result = {"games": games, "updated": time.time()}
    core.save_json(path, result)
    return result
