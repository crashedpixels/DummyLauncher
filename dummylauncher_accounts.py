"""
dummylauncher_accounts - Signs in to each store and lists the games on the account.

People sign in on the store's own page, shown in one of our windows (see
dummylauncher_window). We never see the password, only the code, token or
session the store hands back. Python 3.9+ stdlib only; no Qt in here.

These are not official public APIs. How each one works was taken from legendary,
gogdl, nile, Heroic, Lutris and Playnite, which are all open source.
"""

from __future__ import annotations

import json
import re
import subprocess
import time
import urllib.error
import urllib.parse
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Callable, Dict, List, NamedTuple, Optional, Tuple

import dummylauncher_art as art
import dummylauncher_core as core

ACCOUNTS_DIR = core.CONFIG_DIR / "accounts"
OWNED_DIR = core.CACHE_DIR / "owned"
TOOL_TIMEOUT = 600  # legendary fetches details for every game the first time


@dataclass
class SignInPage:
    """A store's sign-in page, and how to tell that the user has finished."""

    url: str
    done: str  # regular expression for the address reached after signing in
    result: str = ""  # JavaScript for the value to return once there; empty = the address itself
    hint: str = ""
    paste: str = ""  # label for a box where the user can paste the value instead
    copied: str = ""  # sign in with the user's web browser instead; matches the text they copy from it
    webkit: Tuple[Tuple[str, str], ...] = ()  # (address, user agent) pairs to try in the separate sign-in window first


class Browser:
    """What the app's window provides. Both calls wait until they have an answer."""

    def sign_in(self, store: str, name: str, page: SignInPage) -> str:
        raise NotImplementedError

    def read(self, store: str, url: str, script: str) -> Any:
        """Open url out of sight in the store's saved session and return what script resolves to."""
        raise NotImplementedError

    def forget(self, store: str) -> None:
        raise NotImplementedError

    def show_site(self, store: str, url: str, home: bool) -> None:
        """Show the store's website beside the sidebar. home: its front page, so a store left elsewhere stays there."""
        raise NotImplementedError

    def hide_site(self) -> None:
        raise NotImplementedError


browser: Optional[Browser] = None  # set by dummylauncher_window


def need_browser() -> Browser:
    if not browser:
        raise RuntimeError("This needs the app's own window.")
    return browser


def account_path(store: str) -> Path:
    return ACCOUNTS_DIR / f"{store}.json"


def load_account(store: str) -> Dict:
    data = core.load_json(account_path(store), {})
    return data if isinstance(data, dict) else {}


def _tool(name: str, cfg: Dict) -> str:
    path = core.find_tool(cfg, name)[1]
    if not path:
        raise RuntimeError(f"{name} is missing. The AppImage includes it; from source, install it yourself.")
    return path


def _run(cmd: List[str], failed: str) -> str:
    name = Path(cmd[0]).name
    try:
        proc = subprocess.run(cmd, stdin=subprocess.DEVNULL, capture_output=True, text=True, timeout=TOOL_TIMEOUT, check=False)
    except subprocess.TimeoutExpired as exc:
        raise RuntimeError(f"{failed} {name} took too long.") from exc
    if proc.returncode != 0:
        lines = [ln for ln in proc.stderr.splitlines() if ln.strip()]
        reason = lines[-1] if lines else ""
        if "ConnectionError" in reason or "Max retries exceeded" in reason:
            reason = "Couldn't connect. Check your internet connection."
        raise RuntimeError(f"{failed} {reason}".strip())
    return proc.stdout


def _send(url: str, headers: Dict[str, str], body: Any = None, method: Optional[str] = None) -> Any:
    """Send JSON (or nothing) and return the JSON reply, including the reply to a refused request."""
    data = None if body is None else json.dumps(body).encode()
    if data is not None:
        headers = {"Content-Type": "application/json", **headers}
    try:
        raw = core.http_send(url, headers, data, method)
    except urllib.error.HTTPError as exc:
        raw = exc.read()
        if exc.code == 401:
            raise Expired() from exc
        if exc.code >= 500 or not raw:
            raise RuntimeError(f"The store's server reported a problem ({exc.code}). Try again later.") from exc
    except OSError as exc:
        raise RuntimeError(f"Couldn't reach the store: {exc}") from exc
    try:
        return json.loads(raw)
    except ValueError as exc:
        raise RuntimeError("The store sent a reply that couldn't be read.") from exc


class Expired(RuntimeError):
    def __init__(self) -> None:
        super().__init__("Your sign-in has expired. Sign in again.")


def _game(game_id: Any, title: Any, image: Any = None, **extra: Any) -> Dict[str, Any]:
    image = image if isinstance(image, str) and image.startswith("https://") else ""
    title = " ".join(str(title or game_id).replace("™", "").replace("®", "").split())
    return {"id": str(game_id), "title": title, "image": image, **extra}


def _list(value: Any) -> List[Any]:
    return value if isinstance(value, list) else []


# ---------------------------------------------------------------------------
# Epic (legendary)
# ---------------------------------------------------------------------------

EPIC_REDIRECT = "https://www.epicgames.com/id/api/redirect"
EPIC_BLOCKED = "corrective_action_required"  # such as new terms to accept, or an email address to confirm
EPIC_CODE = r'[?&]code=([0-9A-Za-z]+)|"?authorizationCode"?\s*:?\s*"([0-9A-Za-z]+)"|^\W*([0-9a-f]{32})\W*$'
EPIC_CLIENT = "34a02cf8f4414e29b15921876da36f9a"  # Epic's own launcher; the one legendary signs in as


def epic_page(cfg: Dict) -> SignInPage:
    _tool("legendary", cfg)
    back = urllib.parse.quote(f"{EPIC_REDIRECT}?clientId={EPIC_CLIENT}&responseType=code", safe="")
    page = f"https://www.epicgames.com/id/login?redirectUrl={back}"
    return SignInPage(
        page, r"(?!)", copied=f"{EPIC_CODE}|{EPIC_BLOCKED}",
        # Epic's bot check refuses Qt's browser engine, so this uses WebKit: first the way Heroic, Playnite and
        # Heronite sign in, then the way Lutris does.
        webkit=(("https://www.epicgames.com/id/login?responseType=code", "Mozilla/5.0 (Windows NT 10.0; Win64; x64) EpicGamesLauncher"),
                (page, "Mozilla/5.0 (X11; Linux x86_64; rv:128.0) Gecko/20100101 Firefox/128.0")),
        hint="Sign in to Epic in the web browser that just opened. Epic then shows a page with a sign-in code.\n\n"
             "Copy that whole page (Ctrl+A, then Ctrl+C) and come back here. The rest is automatic.\n\n"
             "The page warns you not to share the code. That's good advice: the code connects your Epic account to this app, "
             "so only use it here. It stays on this computer.",
        paste="Or paste the page here",
    )


def epic_finish(value: str, cfg: Dict) -> None:
    """value is the address Epic went to, its page's text, or just the code."""
    found = re.search(EPIC_CODE, value)
    if not found and EPIC_BLOCKED in value:
        raise RuntimeError("Epic wants you to do something on your account first, such as accepting new terms. "
                           "Sign in at epicgames.com in your web browser, follow what it asks, then try again here.")
    if not found:
        raise RuntimeError("Epic didn't give a sign-in code. Try again.")
    code = next(filter(None, found.groups()))
    legendary = _tool("legendary", cfg)
    (core.LEGENDARY_CONFIG_DIR / "user.json").unlink(missing_ok=True)  # or it keeps the old account
    _run([legendary, "auth", "--code", code], "Epic refused the sign-in.")
    if not core.is_signed_in("egs", cfg):  # legendary exits 0 even when Epic rejects the code
        raise RuntimeError("Epic refused the sign-in. Try again.")


def epic_games(cfg: Dict) -> List[Dict]:
    try:
        games = json.loads(_run([_tool("legendary", cfg), "list", "--json", "--platform", "Windows"], "Couldn't list your games."))
    except ValueError as exc:
        raise RuntimeError("legendary sent a game list that couldn't be read.") from exc
    out = []
    for game in _list(games):
        if art.dig(game, "app_name"):
            images = art.epic_images(art.dig(game, "metadata", "keyImages"))
            out.append(_game(game["app_name"], game.get("app_title"), next(iter(images.get("cover", [])), None)))
    return out


# ---------------------------------------------------------------------------
# GOG (gogdl)
# ---------------------------------------------------------------------------

GOG_LIBRARY_URL = "https://embed.gog.com/account/getFilteredProducts"


def gog_page(cfg: Dict) -> SignInPage:
    _tool("gogdl", cfg)
    return SignInPage(core.GOG_LOGIN_URL, r"^https://embed\.gog\.com/on_login_success\?.*\bcode=")


def gog_finish(value: str, cfg: Dict) -> None:
    code = urllib.parse.parse_qs(urllib.parse.urlparse(value).query).get("code", [""])[0]
    core.ensure_dirs()
    core.GOG_AUTH_PATH.unlink(missing_ok=True)
    _run([_tool("gogdl", cfg), "--auth-config-path", str(core.GOG_AUTH_PATH), "auth", "--code", code], "GOG refused the sign-in.")
    if core.GOG_AUTH_PATH.exists():
        core.GOG_AUTH_PATH.chmod(0o600)
    if not core.load_json(core.GOG_AUTH_PATH, {}):  # gogdl exits 0 even when GOG rejects the code
        raise RuntimeError("GOG refused the sign-in. Try again.")


def gog_games(cfg: Dict) -> List[Dict]:
    # "auth" without a code prints the saved login, renewing it first if needed.
    try:
        reply = _run([_tool("gogdl", cfg), "--auth-config-path", str(core.GOG_AUTH_PATH), "auth"], "Couldn't list your games.")
        token = art.dig(json.loads(reply), "access_token")
    except ValueError:
        token = None
    if not token:
        raise Expired()
    out: List[Dict] = []
    page = pages = 1
    while page <= min(pages, 200):
        query = urllib.parse.urlencode({"mediaType": 1, "page": page})  # 1 = games, not films
        reply = _send(f"{GOG_LIBRARY_URL}?{query}", {"Authorization": f"Bearer {token}"})
        products = art.dig(reply, "products")
        if not isinstance(products, list):
            raise Expired()
        for product in products:
            if art.dig(product, "id") and art.dig(product, "worksOn", "Windows") is not False:
                image = product.get("image")
                out.append(_game(product["id"], product.get("title"), f"https:{image}_392.jpg" if image else None))
        pages = int(art.dig(reply, "totalPages") or 1)
        page += 1
    return out


# ---------------------------------------------------------------------------
# Amazon (nile)
# ---------------------------------------------------------------------------

_amazon_flow: Dict[str, str] = {}


def amazon_page(cfg: Dict) -> SignInPage:
    nile = _tool("nile", cfg)
    if core.is_signed_in("amazon", cfg):
        amazon_sign_out(cfg)  # nile refuses to sign in twice
    try:
        flow = json.loads(_run([nile, "auth", "--login", "--non-interactive"], "Couldn't start the Amazon sign-in."))
        url = flow["url"]
    except (ValueError, KeyError, TypeError) as exc:
        raise RuntimeError("Couldn't start the Amazon sign-in.") from exc
    _amazon_flow.clear()
    _amazon_flow.update(flow)
    return SignInPage(url, r"^https://www\.amazon\.com/.*openid\.oa2\.authorization_code=")


def amazon_finish(value: str, cfg: Dict) -> None:
    code = urllib.parse.parse_qs(urllib.parse.urlparse(value).query).get("openid.oa2.authorization_code", [""])[0]
    _run([_tool("nile", cfg), "register", "--code", code, "--client-id", _amazon_flow["client_id"],
          "--code-verifier", _amazon_flow["code_verifier"], "--serial", _amazon_flow["serial"]], "Amazon refused the sign-in.")
    if not core.is_signed_in("amazon", cfg):
        raise RuntimeError("Amazon refused the sign-in. Try again.")


def amazon_games(cfg: Dict) -> List[Dict]:
    _run([_tool("nile", cfg), "library", "sync"], "Couldn't list your games.")
    library = core.load_json(core.NILE_CONFIG_DIR / "library.json", None)
    if not isinstance(library, list):
        raise Expired()
    return [
        _game(art.dig(g, "product", "id"), art.dig(g, "product", "title"), art.dig(g, "product", "productDetail", "iconUrl"))
        for g in library if art.dig(g, "product", "id")
    ]


def amazon_sign_out(cfg: Dict) -> None:
    try:
        _run([_tool("nile", cfg), "auth", "--logout"], "")
    finally:
        for name in ("current_user.json", "user.json", "library.json"):
            (core.NILE_CONFIG_DIR / name).unlink(missing_ok=True)


# ---------------------------------------------------------------------------
# itch.io (API key)
# ---------------------------------------------------------------------------

ITCH_API = "https://api.itch.io"
ITCH_KEYS_URL = "https://itch.io/user/settings/api-keys"


def itch_headers() -> Dict[str, str]:
    return {"Authorization": f"Bearer {load_account('itchio').get('key', '')}"}


def itch_page(cfg: Dict) -> SignInPage:
    return SignInPage(
        "https://itch.io/login?return_to=" + urllib.parse.quote(ITCH_KEYS_URL, safe=""), r"(?!)",
        hint="Sign in, open Settings > API keys, click Generate new API key, then copy the key into this box:", paste="API key",
    )


def itch_finish(value: str, cfg: Dict) -> None:
    key = value.strip()
    try:
        known = key.isalnum() and art.dig(_send(f"{ITCH_API}/profile", {"Authorization": f"Bearer {key}"}), "user")
    except Expired:
        known = None
    if not known:
        raise RuntimeError("itch.io doesn't recognise that API key. Copy it again.")
    save_account("itchio", {"key": key})


def itch_games(cfg: Dict) -> List[Dict]:
    out = []
    for page in range(1, 500):
        reply = _send(f"{ITCH_API}/profile/owned-keys?page={page}", itch_headers())
        if art.dig(reply, "errors"):
            raise Expired()
        keys = _list(art.dig(reply, "owned_keys"))
        if not keys:
            break
        for key in keys:
            game = art.dig(key, "game")
            traits = _list(art.dig(game, "traits"))
            windows = "p_windows" in traits or not any(str(t).startswith("p_") for t in traits)
            if art.dig(game, "id") and windows and (game.get("classification") or "game") == "game":
                out.append(_game(game["id"], game.get("title"), game.get("cover_url"), key=str(key.get("id") or "")))
    return out


# ---------------------------------------------------------------------------
# ZOOM Platform (token)
# ---------------------------------------------------------------------------

ZOOM = "https://www.zoom-platform.com"


def zoom_headers() -> Dict[str, str]:
    return {"Authorization": f"Bearer {load_account('zoomplatform').get('token', '')}", "Accept": "application/json"}


def zoom_page(cfg: Dict) -> SignInPage:
    # ZOOM only hands a token to launchers it knows, so this uses the name Lutris registered.
    return SignInPage(f"{ZOOM}/login?li=lutris&return_li_token=true", r"^https://www\.zoom-platform\.com/.*[?&]li_token=.")


def zoom_finish(value: str, cfg: Dict) -> None:
    save_account("zoomplatform", {"token": urllib.parse.parse_qs(urllib.parse.urlparse(value).query)["li_token"][0]})


def zoom_games(cfg: Dict) -> List[Dict]:
    found: Dict[str, Dict] = {}
    page, url = 0, f"{ZOOM}/li/games"
    while page < 200:
        reply = _send(url, zoom_headers())
        if not isinstance(art.dig(reply, "games"), list):
            if page:
                break  # past the last page
            raise Expired()
        before = len(found)
        for game in reply["games"]:
            systems = _list(art.dig(game, "operating_systems"))
            if art.dig(game, "id") and ("windows" in systems or not systems):
                found[str(game["id"])] = _game(game["id"], game.get("name"), game.get("poster_url"))
        page = int(reply.get("current_page") or 0) + 1
        if page > int(reply.get("total_pages") or 0) or (page > 1 and len(found) == before):
            break
        time.sleep(1)  # it refuses faster requests
        url = f"{ZOOM}/li/games?page={page}"
    return list(found.values())


# ---------------------------------------------------------------------------
# Humble (its library page)
# ---------------------------------------------------------------------------

HUMBLE_LIBRARY = "https://www.humblebundle.com/home/library"
HUMBLE_JS = r"""
const LIB = 'https://www.humblebundle.com/home/library';
if (!location.href.startsWith(LIB)) throw new Error('signed out');
const get = async (url, init) => { const r = await fetch(url, init); if (!r.ok) throw new Error(`Humble replied ${r.status}`); return r.text(); };
const answer = text => { const line = text.split('\n').find(l => l.startsWith('1:')); return line ? JSON.parse(line.slice(2)) : null; };
const actionId = async (html, name) => {
  const files = [...new Set(html.match(/\/_next\/static\/chunks\/[A-Za-z0-9._-]+\.js/g) || [])];
  const ids = await Promise.all(files.map(f => get(f).then(js => js.match(new RegExp(`createServerReference\\)\\("([0-9a-f]+)"[^)]*?"${name}"`))?.[1], () => null)));
  const id = ids.find(Boolean);
  if (!id) throw new Error('Humble has changed its website');
  return id;
};
"""
HUMBLE_LIST_JS = HUMBLE_JS + r"""
const id = await actionId(await get(LIB), 'filterUserLibrary');
const form = new FormData();
for (const [k, v] of Object.entries({ requestId: '1', query: '', sort: 'mostRecent', cursor: '0', page: '1', limit: '500', hideRevealed: 'false', hideExpired: 'false', dateExpires: '' })) form.append('_1_' + k, v);
form.append('0', JSON.stringify([{ results: [], pagination: { page: 1, totalPages: 1, totalDocs: 0 }, success: true }, '$K1']));
const found = answer(await get(LIB, { method: 'POST', headers: { 'Next-Action': id, Accept: 'text/x-component' }, body: form }));
return (found?.results || null);
"""
# Returns the signed address of the best Windows download, or null if there isn't one.
HUMBLE_DOWNLOAD_JS = HUMBLE_JS + r"""
const page = `${LIB}/content/${ITEM}`, html = await get(page);
let flight = '';
for (const m of html.matchAll(/self\.__next_f\.push\(\[1,"((?:[^"\\]|\\.)*)"\]\)/g)) flight += JSON.parse('"' + m[1] + '"');
const start = flight.indexOf('{', flight.indexOf('"userLibraryItem":') + 1);
let depth = 0, text = false, end = start;
for (; end < flight.length; end++) {
  const c = flight[end];
  if (text) { if (c === '\\') end++; else if (c === '"') text = false; continue; }
  if (c === '"') text = true; else if (c === '{') depth++; else if (c === '}' && --depth === 0) break;
}
const item = JSON.parse(flight.slice(start, end + 1));
const variants = (item.entitlements?.downloads || []).flatMap(d => d.downloads || []).filter(v => /win/i.test(v.platform));
const rank = f => { const i = ['.zip', '.exe', '.msi'].findIndex(e => f.url.web.toLowerCase().split('?')[0].endsWith(e)); return i < 0 ? 9 : i; };
const files = variants.flatMap(v => (v.downloadStruct || []).filter(f => f.url?.web).map(f => ({ key: v.key, web: f.url.web, rank: rank(f) }))).sort((a, b) => a.rank - b.rank);
if (!files.length) return null;
const id = await actionId(html, 'getSignedUrlsForEntitlements');
const signed = answer(await get(page, { method: 'POST', headers: { 'Next-Action': id, 'Content-Type': 'text/plain;charset=UTF-8', Accept: 'text/x-component' }, body: JSON.stringify([[ITEM]]) }));
for (const product of Object.values(signed?.data?.signedUrls || {})) { const url = product?.[files[0].key]?.[files[0].web]; if (url) return url; }
throw new Error('Humble did not give a download address');
"""


def humble_page(cfg: Dict) -> SignInPage:
    return SignInPage("https://www.humblebundle.com/login?goto=%2Fhome%2Flibrary", r"^https://www\.humblebundle\.com/home/library")


def humble_games(cfg: Dict) -> List[Dict]:
    items = need_browser().read("humble", HUMBLE_LIBRARY, HUMBLE_LIST_JS)
    if not isinstance(items, list):
        raise Expired()
    out = {}
    for item in items:
        if art.dig(item, "contentId") and (item.get("type") == "download_drm_free" or "download" in _list(item.get("deliveryMethods"))):
            out[str(item["contentId"])] = _game(item["contentId"], item.get("title"), key=str(item.get("id") or ""))
    return list(out.values())


# ---------------------------------------------------------------------------
# Ubisoft Connect (session ticket)
# ---------------------------------------------------------------------------

UBI_APP = "82b650c0-6cb3-40c0-9f41-25a53b62b206"
UBI_API = "https://public-ubiservices.ubi.com"
UBI_AGENT = "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/140.0.0.0 Safari/537.36"
UBI_QUERY = """query AllGames { viewer { id ownedGames: games(filterBy: {isOwned: true}) { totalCount nodes {
  id spaceId name coverUrl viewer { meta { id ownedPlatformGroups { id name type } } } } } } }"""


def ubisoft_page(cfg: Dict) -> SignInPage:
    return SignInPage(
        f"https://connect.ubisoft.com/login?appId={UBI_APP}&genomeId=42d07c95-9914-4450-8b38-267c4e462b21"
        "&lang=en-US&nextUrl=https:%2F%2Fconnect.ubisoft.com%2Fready",
        r"^https://connect\.ubisoft\.com/(ready|change_domain)",
        """localStorage.getItem('PRODloginData') && JSON.stringify(Object.assign({},
             ...['PRODloginData', 'PRODrememberMe', 'PRODlastProfile'].map(k => JSON.parse(localStorage.getItem(k) || 'null') || {})))""",
        hint="Tick Remember me, or you'll have to sign in again in a few hours.",
    )


def _ubi_save(data: Any, old: Dict) -> Dict:
    if not art.dig(data, "ticket") or not art.dig(data, "sessionId"):
        raise Expired()
    saved = {k: data.get(k) or old.get(k) for k in ("ticket", "sessionId", "rememberMeTicket", "userId")}
    save_account("ubisoft", saved)
    return saved


def _ubi_headers(authorization: str) -> Dict[str, str]:
    return {"Authorization": authorization, "Ubi-AppId": UBI_APP, "User-Agent": UBI_AGENT,
            "Origin": "https://connect.ubisoft.com", "Referer": "https://connect.ubisoft.com"}


def ubisoft_finish(value: str, cfg: Dict) -> None:
    _ubi_save(json.loads(value), {})


def ubisoft_games(cfg: Dict) -> List[Dict]:
    saved = load_account("ubisoft")

    def ask() -> Any:
        headers = {**_ubi_headers(f"Ubi_v1 t={saved.get('ticket')}"), "Ubi-SessionId": saved.get("sessionId") or ""}
        try:
            reply = _send(f"{UBI_API}/v1/profiles/me/uplay/graphql", headers,
                          {"operationName": "AllGames", "variables": {}, "query": UBI_QUERY})
        except Expired:
            return None
        return art.dig(reply, "data", "viewer", "ownedGames", "nodes")

    games = ask()
    if not isinstance(games, list):  # tickets last a few hours
        if not saved.get("rememberMeTicket"):
            raise Expired()
        saved = _ubi_save(_send(f"{UBI_API}/v3/profiles/sessions", _ubi_headers(f"rm_v1 t={saved['rememberMeTicket']}"), {"rememberMe": True}), saved)
        games = ask()
    if not isinstance(games, list):
        raise Expired()
    out = []
    for game in games:
        groups = _list(art.dig(game, "viewer", "meta", "ownedPlatformGroups"))
        platforms = [p for group in groups for p in (group if isinstance(group, list) else [group])]
        if art.dig(game, "name") and (not platforms or any(art.dig(p, "type") == "PC" for p in platforms)):
            out.append(_game(game.get("spaceId") or game.get("id"), game["name"], game.get("coverUrl")))
    return out


# ---------------------------------------------------------------------------
# EA (its website's session)
# ---------------------------------------------------------------------------

EA_AUTH = "https://accounts.ea.com/connect/auth?"
EA_TOKEN_URL = EA_AUTH + "client_id=ORIGIN_JS_SDK&response_type=token&redirect_uri=nucleus%3Arest&prompt=none"
EA_API = "https://service-aggregation-layer.juno.ea.com/graphql"
EA_OWNED = """query getEntitlements($limit: Int, $next: String) { me { ownedGameProducts(locale: "DEFAULT" entitlementEnabled: true
  storefronts: [EA] type: [DIGITAL_FULL_GAME, PACKAGED_FULL_GAME] platforms: [PC] paging: {limit: $limit, next: $next})
  { next items { originOfferId product { baseItem { gameType } } } } } }"""
EA_DETAILS = """query getOffers($offerIds: [String!]!) {
  legacyOffers(offerIds: $offerIds, locale: "DEFAULT") { offerId: id contentId }
  gameProducts(offerIds: $offerIds, locale: "DEFAULT") { items { id originOfferId baseItem { title packArt { largestImage { path } } } } } }"""


def ea_page(cfg: Dict) -> SignInPage:
    return SignInPage(EA_AUTH + urllib.parse.urlencode({
        "client_id": "DX_DROP_JS_WEB_APP", "response_type": "token", "redirect_uri": "https://www.ea.com/static-pages/auth.html",
    }), r"^https://www\.ea\.com/static-pages/auth\.html")


def ea_games(cfg: Dict) -> List[Dict]:
    reply = need_browser().read("ea", EA_TOKEN_URL, "return document.body.innerText;")
    try:
        token = art.dig(json.loads(reply), "access_token")
    except (TypeError, ValueError):
        token = None
    if not token:
        raise Expired()

    def ask(query: str, variables: Dict) -> Any:
        found = _send(EA_API, {"Authorization": f"Bearer {token}"}, {"query": query, "variables": variables})
        if art.dig(found, "errors"):
            raise RuntimeError(f"EA couldn't list your games: {art.dig(found, 'errors', 0, 'message')}")
        return art.dig(found, "data")

    offers: List[str] = []
    after = None
    for _ in range(100):
        owned = art.dig(ask(EA_OWNED, {"limit": 100, "next": after}), "me", "ownedGameProducts")
        offers += [i["originOfferId"] for i in _list(art.dig(owned, "items"))
                   if art.dig(i, "originOfferId") and art.dig(i, "product", "baseItem", "gameType") == "BASE_GAME"]
        after = art.dig(owned, "next")
        if not after:
            break
    out = {}
    for start in range(0, len(offers), 100):
        data = ask(EA_DETAILS, {"offerIds": offers[start:start + 100]})
        content = {art.dig(o, "offerId"): art.dig(o, "contentId") for o in _list(art.dig(data, "legacyOffers"))}
        for item in _list(art.dig(data, "gameProducts", "items")):
            title = art.dig(item, "baseItem", "title")
            game_id = content.get(art.dig(item, "originOfferId")) or art.dig(item, "originOfferId")
            if title and game_id:
                out[str(game_id)] = _game(game_id, title, art.dig(item, "baseItem", "packArt", "largestImage", "path"))
    return list(out.values())


# ---------------------------------------------------------------------------
# Battle.net (its website's session)
# ---------------------------------------------------------------------------

BNET_REFRESH = "https://account.battle.net:443/oauth2/authorization/account-settings"
BNET_JS = """
if (location.host !== 'account.battle.net') throw new Error('signed out');
const get = async name => { const r = await fetch('/api/' + name); return r.ok ? r.json() : null; };
return { games: await get('games-and-subs'), classic: await get('classic-games') };
"""


def battlenet_page(cfg: Dict) -> SignInPage:
    return SignInPage(BNET_REFRESH, r"^https://account\.battle\.net(:443)?/(overview)?([?#].*)?$")


def battlenet_games(cfg: Dict) -> List[Dict]:
    reply = need_browser().read("battlenet", BNET_REFRESH, BNET_JS)
    games = art.dig(reply, "games", "gameAccounts")
    if not isinstance(games, list):
        raise Expired()
    out = {}
    for game in games + _list(art.dig(reply, "classic", "classicGames")):
        title = art.dig(game, "localizedGameName")
        if title:
            entry = _game(core.safe_slug(title), title.replace("\xa0", " "))
            out[entry["id"]] = entry
    return list(out.values())


# ---------------------------------------------------------------------------
# Common to every store
# ---------------------------------------------------------------------------

def _keep_session(store: str) -> Callable[[str, Dict], None]:
    return lambda _value, _cfg: save_account(store, {"signed_in": time.time()})


class Account(NamedTuple):
    page: Callable[[Dict], SignInPage]
    finish: Callable[[str, Dict], None]
    games: Callable[[Dict], List[Dict]]


ACCOUNTS: Dict[str, Account] = {
    "egs": Account(epic_page, epic_finish, epic_games),
    "gog": Account(gog_page, gog_finish, gog_games),
    "amazon": Account(amazon_page, amazon_finish, amazon_games),
    "itchio": Account(itch_page, itch_finish, itch_games),
    "humble": Account(humble_page, _keep_session("humble"), humble_games),
    "zoomplatform": Account(zoom_page, zoom_finish, zoom_games),
    "ubisoft": Account(ubisoft_page, ubisoft_finish, ubisoft_games),
    "ea": Account(ea_page, _keep_session("ea"), ea_games),
    "battlenet": Account(battlenet_page, _keep_session("battlenet"), battlenet_games),
}


def save_account(store: str, data: Dict) -> None:
    ACCOUNTS_DIR.mkdir(parents=True, exist_ok=True)
    ACCOUNTS_DIR.chmod(0o700)
    core.save_json(account_path(store), data)


def sign_in(store: str, name: str, cfg: Dict) -> None:
    account = ACCOUNTS.get(store)
    if not account:
        raise RuntimeError(f"{name} has no way for other apps to sign in.")
    window = need_browser()
    account.finish(window.sign_in(store, name, account.page(cfg)), cfg)


def sign_out(store: str, cfg: Dict) -> None:
    try:
        if store == "amazon":
            amazon_sign_out(cfg)
    except RuntimeError as exc:
        core.warn(f"Amazon wasn't told about the sign-out: {exc}")
    if store == "egs":
        (core.LEGENDARY_CONFIG_DIR / "user.json").unlink(missing_ok=True)
    if store == "gog":
        core.GOG_AUTH_PATH.unlink(missing_ok=True)
    account_path(store).unlink(missing_ok=True)
    (OWNED_DIR / f"{store}.json").unlink(missing_ok=True)
    if browser:
        browser.forget(store)


def saved_games(store: str) -> Dict[str, Any]:
    """{"games": [{id, title, image}], "updated": time} from the last refresh."""
    saved = core.load_json(OWNED_DIR / f"{store}.json", None)
    if isinstance(saved, dict) and isinstance(saved.get("games"), list):
        return saved
    return {"games": [], "updated": 0}


def refresh_games(store: str, cfg: Dict) -> Dict[str, Any]:
    """Ask the store for the account's games. A failure keeps the saved list."""
    if store not in ACCOUNTS:
        raise RuntimeError("This store doesn't let other apps list your games.")
    if not core.is_signed_in(store, cfg):
        raise RuntimeError("Sign in to this store first.")
    try:
        games = ACCOUNTS[store].games(cfg)
    except RuntimeError as exc:
        if "signed out" in str(exc):
            raise Expired() from exc
        raise
    result = {"games": sorted(games, key=lambda g: g["title"].casefold()), "updated": time.time()}
    core.save_json(OWNED_DIR / f"{store}.json", result)
    return result


def owned_game(store: str, game_id: str) -> Dict[str, Any]:
    return next((g for g in saved_games(store)["games"] if g["id"] == game_id), {})
