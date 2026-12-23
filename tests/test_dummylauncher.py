"""Offline tests. Store tools are small fakes that copy the real tools' behaviour."""

import http.client
import json
import os
import re
import shlex
import stat
import subprocess
import sys
import tempfile
import threading
import time
import unittest
import urllib.error
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parent.parent
_tmp = tempfile.TemporaryDirectory()
HOME = Path(_tmp.name)
BIN = HOME / "bin"
BIN.mkdir()
for _name in [n for n in os.environ if n.startswith(("XDG_", "Steam", "STEAM", "PROTON"))]:
    del os.environ[_name]
os.environ.update(HOME=str(HOME), PATH=f"{BIN}:/usr/bin:/bin")
for _name in ("NILE_CONFIG_PATH", "LEGENDARY_CONFIG_PATH", "BUTLER_API_KEY", "APPIMAGE", "APPDIR"):
    os.environ.pop(_name, None)
sys.path.insert(0, str(ROOT))

import dummylauncher as cli  # noqa: E402
import dummylauncher_app as app  # noqa: E402
import dummylauncher_art as art  # noqa: E402
import dummylauncher_core as core  # noqa: E402
import dummylauncher_owned as owned  # noqa: E402
import dummylauncher_steam as steam  # noqa: E402

if HOME not in core.CONFIG_DIR.parents:
    raise RuntimeError("Refusing to run: dummylauncher_core was loaded with the real home folder.")

STEAM = HOME / ".local/share/Steam"


def write(path, text="", executable=False):
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text)
    if executable:
        path.chmod(path.stat().st_mode | stat.S_IXUSR)
    return path


def fake_tool(name, body):
    return write(BIN / name, f"#!{sys.executable}\nimport json, os, sys\nfrom pathlib import Path\n"
                             f"HOME = Path({str(HOME)!r})\nargs = sys.argv[1:]\n{body}", True)


def fake_proton(name):
    return write(STEAM / "compatibilitytools.d" / name / "proton", "#!/bin/sh\n"
                 'echo "$1 $STEAM_COMPAT_DATA_PATH $2" >> "$HOME/runs"\n', True).parent


class Base(unittest.TestCase):
    def setUp(self):
        for child in HOME.iterdir():
            subprocess.run(["rm", "-rf", str(child)], check=True)
        BIN.mkdir()
        (STEAM / "steamapps").mkdir(parents=True)
        no_net = mock.patch.object(core, "http_get", side_effect=OSError("offline"))
        no_net.start()
        self.addCleanup(no_net.stop)
        quiet = mock.patch.object(core, "warn")
        self.warn = quiet.start()
        self.addCleanup(quiet.stop)
        self.steam_open = mock.patch.object(steam, "steam_running", return_value=False).start()
        self.addCleanup(mock.patch.stopall)

    def cli(self, *argv):
        with mock.patch("sys.stdout"):
            return cli.main(list(argv))

    def runs(self):
        path = HOME / "runs"
        return path.read_text().splitlines() if path.exists() else []

    def add_portal(self):
        exe = write(HOME / "Games/Portal/Portal.exe")
        self.assertEqual(self.cli("hook", "custom", str(exe), "--title", "Portal", "--appid", "400"), 0)
        return core.load_library()["none:Portal"]


class MatchingTests(Base):
    def score(self, a, b):
        return core.title_similarity(a, b)

    def test_same_game(self):
        for a, b in [
            ("The Witcher® 3: Wild Hunt - GOTY Edition", "The Witcher 3: Wild Hunt"),
            ("Borderlands 2 Game of the Year Edition", "Borderlands 2"),
            ("Control™: Ultimate Edition", "Control"),
            ("Assassin's Creed II", "Assassins Creed 2"),
            ("DARK SOULS™: REMASTERED", "Dark Souls Remastered"),
        ]:
            self.assertGreaterEqual(self.score(a, b), core.MIN_AUTO_SCORE, (a, b))

    def test_different_games_are_not_auto_matched(self):
        for a, b in [
            ("Dark Souls Remastered", "Dark Souls"),
            ("The Elder Scrolls V: Skyrim Special Edition", "The Elder Scrolls V: Skyrim"),
            ("Assassins Creed II", "Assassins Creed III"),
            ("Portal", "Portal 2"),
            ("Borderlands 2", "Borderlands 3"),
        ]:
            self.assertLess(self.score(a, b), core.MIN_AUTO_SCORE, (a, b))

    def test_database(self):
        write(core.UMU_DB_CACHE, "TITLE,STORE,CODENAME,UMU_ID\nStar Citizen,none,,umu-starcitizen\n"
                                 "Cyberpunk 2077,gog,1423049311,umu-1091500\n")
        hit = core.SteamIDMatcher().match("Star Citizen")[0]
        self.assertEqual((hit.umu_id, hit.steam_appid), ("umu-starcitizen", None))
        hit = core.SteamIDMatcher().match("Renamed", "gog", "1423049311")[0]
        self.assertEqual((hit.umu_id, hit.score), ("umu-1091500", 1.0))

    def test_overrides(self):
        core.save_override("none", None, "Star Citizen", "umu-starcitizen")
        core.save_override("epic", "abc", "", "400")
        self.assertEqual(core.SteamIDMatcher().match("Star Citizen")[0].umu_id, "umu-starcitizen")
        self.assertEqual(core.SteamIDMatcher().match("x", "egs", "abc")[0].steam_appid, 400)
        with self.assertRaises(ValueError):
            core.save_override("epic", "abc", "", "../evil")


class ProtonTests(Base):
    def test_newest_ge_proton_first(self):
        for name in ("GE-Proton8-32", "GE-Proton9-27", "GE-Proton10-1", "GE-Proton10-25"):
            fake_proton(name)
        names = [p["name"] for p in core.discover_protons()]
        self.assertEqual(names, ["GE-Proton10-25", "GE-Proton10-1", "GE-Proton9-27", "GE-Proton8-32"])

    def test_each_game_gets_its_own_prefix(self):
        entry = self.add_portal()
        env = core.game_env(entry, core.load_config(), None)
        self.assertEqual(env["WINEPREFIX"], entry.prefix_path)
        self.assertEqual(env["STEAM_COMPAT_DATA_PATH"], entry.prefix_path)
        self.assertEqual((env["GAMEID"], env["SteamAppId"]), ("umu-400", "400"))

    def test_unmatched_game_does_not_inherit_ids(self):
        env = core.build_proton_env("none", "/p", None, None, core.load_config(), base_env={"SteamAppId": "7"})
        self.assertNotIn("SteamAppId", env)

    def test_prefix_init_uses_a_verb_that_creates_the_prefix(self):
        fake_proton("GE-Proton10-1")
        entry = self.add_portal()
        self.assertTrue(core.initialize_prefix(entry, core.load_config()))
        self.assertEqual(self.runs(), [f"waitforexitandrun {entry.prefix_path} cmd.exe"])
        self.assertTrue(core.load_library()[entry.key].prefix_initialized)

    def test_removed_proton_falls_back(self):
        old = fake_proton("GE-Proton9-1")
        entry = self.add_portal()
        self.assertEqual(entry.proton_path, str(old))
        subprocess.run(["rm", "-r", str(old)], check=True)
        new = fake_proton("GE-Proton10-1")
        self.assertEqual(core.game_run(entry, core.load_config()).cmd[0], str(new / "proton"))

    def test_msi_runs_through_msiexec(self):
        fake_tool("umu-run", "")
        cmd = core.build_proton_cmd("/a/b.msi", core.load_config(), None)
        self.assertEqual(cmd[1:], ["msiexec", "/i", "Z:\\a\\b.msi"])


class CliTests(Base):
    def test_dry_run_does_not_launch(self):
        fake_proton("GE-Proton10-1")
        self.add_portal()
        self.assertEqual(self.cli("launch", "none:Portal", "--dry-run"), 0)
        self.assertEqual(self.runs(), [])
        self.assertEqual(self.cli("launch", "Portal", "--", "-windowed"), 0)
        self.assertEqual(len(self.runs()), 1)

    def test_fix_stub_uses_the_name_protonfixes_looks_for(self):
        path = core.write_localfix_stub(self.add_portal())
        self.assertEqual(path, HOME / ".config/protonfixes/localfixes/umu-400.py")
        compile(path.read_text(), str(path), "exec")

    def test_desktop_entry(self):
        entry = self.add_portal()
        text = core.export_desktop_entry(entry).read_text()
        self.assertIn('"launch" "none:Portal"', text)
        self.assertEqual(core.desktop_quote("a b%$"), '"a b%%\\\\$"')
        mount = {"APPIMAGE": "/apps/PH.AppImage", "APPDIR": str(ROOT)}
        with mock.patch.dict(os.environ, mount):
            self.assertIn('Exec="/apps/PH.AppImage" "--cli" "launch" "none:Portal"',
                          core.export_desktop_entry(entry).read_text())


class SavedDataTests(Base):
    def test_cli_and_app_share_the_library(self):
        entry = self.add_portal()
        with core.edit_library() as lib:
            lib[entry.key].art = {"cover": "/api/art/x/cover.jpg"}
        self.assertEqual(self.cli("list"), 0)
        self.add_portal()  # re-adding keeps the art
        self.assertTrue(core.load_library()[entry.key].art)

    def test_damaged_library_is_recovered(self):
        self.add_portal()
        self.add_portal()  # second save creates the backup
        core.LIBRARY_PATH.write_text("{bad")
        self.assertIn("none:Portal", core.load_library())
        kept = list(core.CONFIG_DIR.glob("library.json.corrupt-*"))
        self.assertEqual([p.read_text() for p in kept], ["{bad"])

    def test_simultaneous_edits_are_all_kept(self):
        def add(i):
            core.save_entry(core.GameEntry(f"k{i}", "none", str(i), str(i), "/", "/x.exe", "/p"))

        threads = [threading.Thread(target=add, args=(i,)) for i in range(20)]
        [t.start() for t in threads]
        [t.join() for t in threads]
        self.assertEqual(len(core.load_library()), 20)

    def test_config_is_private(self):
        core.update_config({"steamgriddb_api_key": "k"})
        self.assertEqual(stat.S_IMODE(core.CONFIG_PATH.stat().st_mode), 0o600)


class StoreTests(Base):
    def test_gog_login_and_install(self):
        # Like gogdl: "auth" needs --auth-config-path and --code, exits 0 on failure,
        # and "download" appends the game's own folder name to --path.
        fake_tool("gogdl", """
assert args[0] == "--auth-config-path"
auth = Path(args[1])
if args[2] == "auth":
    if args[args.index("--code") + 1] == "GOOD":
        auth.write_text('{"id": {"access_token": "x"}}')
    else:
        print('{"error": true}')
else:
    assert args[2:4] == ["download", "123"] and auth.exists()
    game = Path(args[args.index("--path") + 1]) / "My Game"
    (game / "bin").mkdir(parents=True)
    (game / "Big.exe").write_text("x" * 99)
    (game / "bin/Real.EXE").write_text("")
    (game / "goggame-123.info").write_text(json.dumps(
        {"name": "My Game", "playTasks": [{"isPrimary": True, "path": "BIN\\\\real.exe"}]}))
""")
        with mock.patch("webbrowser.open"), mock.patch("builtins.input", return_value="BAD"):
            self.assertEqual(self.cli("login", "gog"), 1)
        self.assertEqual(self.cli("install", "gog", "123"), 1)  # not signed in
        url = "https://embed.gog.com/on_login_success?origin=client&code=GOOD"
        with mock.patch("webbrowser.open"), mock.patch("builtins.input", return_value=url):
            self.assertEqual(self.cli("login", "gog"), 0)
        self.assertEqual(self.cli("install", "gog", "123"), 0)
        entry = core.load_library()["gog:123"]
        self.assertEqual(entry.title, "My Game")
        self.assertTrue(entry.executable.endswith("My Game/bin/Real.EXE"))

    def test_lgogdownloader_login(self):
        fake_tool("lgogdownloader", "(HOME / 'args').write_text(' '.join(args))")
        self.assertEqual(self.cli("login", "gog"), 0)
        self.assertEqual((HOME / "args").read_text(), "--login")

    def test_amazon_login_and_install(self):
        # Like nile: "auth" alone does nothing, installing needs a synced library,
        # the folder is named after the title, and an unknown ID still exits 0.
        fake_tool("nile", """
conf = HOME / ".config/nile"
conf.mkdir(parents=True, exist_ok=True)
if args == ["auth", "--login"]:
    (conf / "user.json").write_text("{}")
elif args == ["library", "sync"]:
    (conf / "library.json").write_text('[{"product": {"id": "amzn1.x", "title": "Some Game"}}]')
elif args[0] == "install" and args[1] == "amzn1.x":
    assert (conf / "library.json").exists()
    game = Path(args[args.index("--base-path") + 1]) / "Some Game"
    game.mkdir(parents=True)
    (game / "Game.exe").write_text("")
    (conf / "installed.json").write_text(json.dumps([{"id": "amzn1.x", "path": str(game)}]))
""")
        self.assertEqual(self.cli("login", "amazon"), 0)
        self.assertEqual(self.cli("install", "amazon", "amzn1.x"), 0)
        entry = core.load_library()["amazon:amzn1.x"]
        self.assertEqual(entry.title, "Some Game")
        self.assertTrue(entry.executable.endswith("Amazon/Some Game/Game.exe"))
        self.assertEqual(self.cli("install", "amazon", "wrong"), 1)

    def test_epic_install(self):
        fake_tool("legendary", """
game = HOME / "Games/Epic/Folder"
if args[0] == "install":
    game.mkdir(parents=True)
    (game / "Start.exe").write_text("")
    (game / "Other.exe").write_text("xxxx")
else:
    assert args == ["info", "app", "--json"]
    print(json.dumps({"game": {"title": "T"}, "install": {"install_path": str(game)},
                      "manifest": {"launch_exe": "Start.exe"}}))
""")
        write(HOME / ".config/legendary/user.json", "{}")
        self.assertEqual(self.cli("install", "epic", "app"), 0)
        self.assertTrue(core.load_library()["egs:app"].executable.endswith("Folder/Start.exe"))

    def test_heroic_import_finds_titles(self):
        game = HOME / "Games/G"
        write(game / "Play.exe")
        write(game / "goggame-9.info", '{"name": "Real Name", "playTasks": [{"path": "Play.exe"}]}')
        flatpak = HOME / ".var/app/com.heroicgameslauncher.hgl/config/heroic"
        write(flatpak / "gog_store/installed.json",
              json.dumps({"installed": [{"appName": "9", "install_path": str(game)}]}))
        self.assertEqual(self.cli("scan-heroic"), 0)
        self.assertEqual(core.load_library()["gog:9"].title, "Real Name")

    def test_exe_detection(self):
        write(HOME / "g/CrashBandicoot.EXE")
        write(HOME / "g/CrashReporter.exe", "xxx")
        write(HOME / "g/setup.exe", "xxxxx")
        self.assertEqual(core.detect_main_executable(HOME / "g").name, "CrashBandicoot.EXE")


class SteamTests(Base):  # shared set-up; no tests of its own
    def setUp(self):
        super().setUp()
        for account in ("111", "222"):
            (STEAM / "userdata" / account / "config").mkdir(parents=True)
        write(STEAM / "config/loginusers.vdf", '"users" { "%d" { "MostRecent" "0" } "%d" { "MostRecent" "1" } }'
              % (76561197960265728 + 111, 76561197960265728 + 222))
        self.config = STEAM / "userdata/222/config"
        self.vdf = self.config / "shortcuts.vdf"

    def shortcuts(self):
        return [v for _k, _n, v in steam.get_field(steam.read_shortcuts(self.vdf), "shortcuts")]

    def install(self):
        fake_tool("legendary", """
game = HOME / "Games/Epic/G"
game.mkdir(parents=True, exist_ok=True)
(game / "G.exe").write_text("")
if args[0] == "info":
    print(json.dumps({"game": {"title": "My Game"}, "install": {"install_path": str(game)}}))
""")
        write(HOME / ".config/legendary/user.json", "{}")
        self.assertEqual(self.cli("install", "epic", "app"), 0)


class SteamShortcutTests(SteamTests):
    def test_install_adds_shortcut_with_all_art(self):
        self.install()
        self.install()  # updates, doesn't duplicate
        [item] = self.shortcuts()
        self.assertEqual(steam.get_field(item, "AppName"), "My Game")
        self.assertTrue(steam.get_field(item, "LaunchOptions").endswith('"launch" "egs:app"'))
        appid = steam.shortcut_appid("egs:app")
        self.assertEqual({p.name for p in (self.config / "grid").iterdir()},
                         {f"{appid}{s}.png" for s in ("p", "", "_hero", "_logo", "_icon")})

    def test_waits_until_steam_is_closed(self):
        self.steam_open.return_value = True
        self.install()
        self.assertFalse(self.vdf.exists())
        self.assertEqual(steam.flush_pending(), [])
        self.steam_open.return_value = False
        self.assertEqual(steam.flush_pending(), ["My Game"])
        self.assertEqual((len(self.shortcuts()), steam.pending_keys()), (1, []))

    def test_other_shortcuts_are_untouched(self):
        other = [(1, "appname", "Other"), (2, "appid", b"abcd"), (7, "x", b"12345678"), (0, "tags", [])]
        self.vdf.write_bytes(steam.dump_vdf([(0, "shortcuts", [(0, "4", other)])]))
        steam.add_to_steam(steam.APP_KEY)
        self.assertEqual(self.shortcuts()[0], other)
        self.assertEqual(steam.get_field(self.shortcuts()[1], "AppName"), "DummyLauncher")
        self.assertIn("dummylauncher_app.py", steam.get_field(self.shortcuts()[1], "LaunchOptions"))

    def test_unreadable_file_is_left_alone(self):
        self.vdf.write_bytes(b"\x00shortcuts\x00\x00junk")
        with self.assertRaises(RuntimeError):
            steam.add_to_steam(steam.APP_KEY)
        self.assertEqual(self.vdf.read_bytes(), b"\x00shortcuts\x00\x00junk")

    def test_users_own_art_is_kept(self):
        mine = write(self.config / "grid" / f"{steam.shortcut_appid(steam.APP_KEY)}p.jpg", "mine")
        steam.add_to_steam(steam.APP_KEY)
        self.assertEqual(mine.read_text(), "mine")
        self.assertFalse(mine.with_suffix(".png").exists())

    def test_install_succeeds_without_steam(self):
        subprocess.run(["rm", "-r", str(STEAM / "userdata")], check=True)
        self.install()
        self.assertIn("egs:app", core.load_library())

    def test_upgrade_from_protonhook(self):
        self.install()
        steam.add_to_steam(steam.APP_KEY)
        root = steam.read_shortcuts(self.vdf)
        for node in (n for _k, _i, n in steam.get_field(root, "shortcuts")):
            steam.set_field(node, steam.STRING, "Exe", '"/old/ProtonHook.AppImage"')
            if steam.get_field(node, "AppName") == "DummyLauncher":
                steam.set_field(node, steam.STRING, "AppName", "ProtonHook")
        steam.write_shortcuts(self.vdf, root)
        prefix = Path(core.load_library()["egs:app"].prefix_path)
        old_path = Path(str(prefix).replace("dummylauncher", "protonhook"))
        write(prefix / "drive_c/save", "progress")
        for folder in (core.CONFIG_DIR, core.DATA_DIR, core.CACHE_DIR):
            folder.rename(folder.with_name("protonhook"))

        self.assertEqual(self.cli("list"), 0)
        self.assertIn("egs:app", core.load_library())
        self.assertEqual((old_path / "drive_c/save").read_text(), "progress")  # old paths still work
        self.assertEqual((prefix / "drive_c/save").read_text(), "progress")
        self.assertEqual(sorted(steam.flush_pending()), ["DummyLauncher", "My Game"])
        self.assertEqual(sorted(steam.get_field(n, "AppName") for n in self.shortcuts()), ["DummyLauncher", "My Game"])
        self.assertFalse([n for n in self.shortcuts() if "/old/" in steam.get_field(n, "Exe")])
        self.assertFalse(core.move_old_data())  # only once

    def test_steam_shortcut_id_reaches_umu(self):
        shortcut_id = str(steam.shortcut_appid("x") << 32 | 0x02000000)
        env = {"SteamGameId": shortcut_id}
        build = lambda: core.build_proton_env("none", "/p", "umu-400", None, core.load_config(), base_env=env)
        self.assertEqual(build()["SteamGameId"], "400")
        fake_tool("umu-run", "")
        self.assertEqual(build()["SteamGameId"], shortcut_id)


PNG, JPG = b"\x89PNG\r\n\x1a\n", b"\xff\xd8\xff"


class ArtTests(SteamTests):
    """SteamGridDB and Steam's image servers are faked by URL."""

    def setUp(self):
        super().setUp()
        self.requests = []
        self.bad_key = False
        self.by_appid = True
        self.names = [{"id": 1, "name": "Portal 2"}, {"id": 9, "name": "Portal"}]
        self.missing = ()
        self.steam_items = {"response": {}}
        self.gamesdb = ()
        self.old_steam_art = True
        core.http_get.side_effect = self.http
        core.update_config({"steamgriddb_api_key": "KEY"})

    def http(self, url, headers=None, timeout=12):
        self.requests.append(url)
        api = art.STEAMGRIDDB_API_BASE + "/"
        if not url.startswith(api):
            self.assertNotIn("Authorization", headers or {})  # the key only goes to the API
            if url.startswith("https://cdn2.example/"):
                return (PNG if "/logos" in url or "/icons" in url else JPG) + url.encode()
            if url.startswith(art.STEAM_ITEMS_URL):
                return json.dumps(self.steam_items).encode()
            if url.startswith(art.GAMESDB_BASE) and url[len(art.GAMESDB_BASE):] in self.gamesdb:
                game = {name: {"url_format": f"https://images.example/{name}{{formatter}}.{{ext}}"}
                        for name in ("vertical_cover", "logo", "background", "square_icon")}
                return json.dumps({"game": game}).encode()
            if url.startswith(("https://images.example/", art.STEAM_ASSET_BASE)):
                return (PNG if url.endswith(".png") else JPG) + url.encode()
            if url.startswith(art.STEAM_CDN_BASE) and self.old_steam_art:
                return JPG + b"steam"
            raise OSError("offline")
        self.assertEqual(headers, {"Authorization": "Bearer KEY"})
        path = url[len(api):]
        if self.bad_key:
            raise urllib.error.HTTPError(url, 401, "Unauthorized", {}, None)
        if path == "games/steam/400" and self.by_appid:
            return b'{"success": true, "data": {"id": 9, "name": "Portal"}}'
        if path.startswith("search/autocomplete/"):
            return json.dumps({"data": self.names}).encode()
        found = re.match(r"(grids|heroes|logos|icons)/game/9\?", path)
        if not found or found.group(1) in self.missing:
            raise urllib.error.HTTPError(url, 404, "Not Found", {}, None)
        self.assertIn("nsfw=false", path)
        return json.dumps({"data": [{"url": f"https://cdn2.example/{path.split('&')[0]}"}]}).encode()

    def pull(self):
        entry = self.add_portal()
        found, problem = art.pull_and_save(entry, core.load_config())
        return entry, set(found), problem

    ALL = {"cover", "header", "hero", "logo", "icon"}

    def test_steamgriddb_fills_every_kind(self):
        entry, found, problem = self.pull()
        self.assertEqual((found, problem), (self.ALL, ""))
        files = art.cached_files(entry)
        self.assertIn(b"dimensions=600x900", files["cover"].read_bytes())
        self.assertIn(b"dimensions=920x430", files["header"].read_bytes())
        self.assertFalse([u for u in self.requests if u.startswith(art.STEAM_CDN_BASE)])

    def test_steam_fills_the_gaps(self):
        self.missing = ("heroes", "icons")
        entry, found, _ = self.pull()
        self.assertEqual(found, self.ALL - {"icon"})
        self.assertTrue(art.cached_files(entry)["hero"].read_bytes().endswith(b"steam"))

    def test_works_without_a_key(self):
        core.update_config({"steamgriddb_api_key": ""})
        self.assertEqual(self.pull()[1:], (self.ALL - {"icon"}, ""))

    def no_key(self, store, store_id, appid=None):
        core.update_config({"steamgriddb_api_key": ""})
        entry = core.GameEntry(f"{store}:{store_id}", store, store_id, "Game", "/", "/g.exe", "/p", steam_appid=appid)
        art.pull_game_art(entry, core.load_config())
        self.assertFalse([u for u in self.requests if "steamgriddb" in u])
        return {k: p.read_bytes().split(b"https://")[-1].decode("latin-1") for k, p in art.cached_files(entry).items()}

    def test_no_key_new_steam_game(self):
        self.old_steam_art = False
        self.steam_items = {"response": {"store_items": [{"assets": {
            "asset_url_format": "steam/apps/7/${FILENAME}?t=1", "library_capsule": "aa/c.jpg",
            "library_capsule_2x": "aa/c2.jpg", "header": "bb/h.jpg", "library_hero": "cc/hero.jpg"}}]}}
        self.gamesdb = ("/steam/external_releases/7",)
        got = self.no_key("none", "x", 7)
        base = "shared.cloudflare.steamstatic.com/store_item_assets/steam/apps/7/"
        self.assertEqual(got, {"cover": base + "aa/c2.jpg?t=1", "header": base + "bb/h.jpg?t=1",
                               "hero": base + "cc/hero.jpg?t=1", "icon": "images.example/square_icon.png"})

    def test_no_key_epic(self):
        images = [{"type": t, "url": f"https://images.example/{n}"} for t, n in (
            ("DieselGameBox", "wide one.jpg"), ("DieselGameBoxTall", "tall.jpg"), ("DieselGameBoxLogo", "l.png"))]
        write(HOME / ".config/legendary/metadata/Fox.json", json.dumps({"metadata": {"keyImages": images}}))
        self.gamesdb = ("/epic/external_releases/Fox",)
        self.assertEqual(self.no_key("egs", "Fox"), {
            "cover": "images.example/tall.jpg", "header": "images.example/wide%20one.jpg",
            "hero": "images.example/wide%20one.jpg", "logo": "images.example/l.png",
            "icon": "images.example/square_icon.png"})

    def test_no_key_amazon_from_heroic(self):
        detail = {"iconUrl": "https://images.example/i.png", "details": {
            "backgroundUrl1": "https://images.example/b1.jpg", "backgroundUrl2": "", "logoUrl": None}}
        write(HOME / ".config/heroic/nile_config/nile/library.json",
              json.dumps([{"product": {"id": "amzn1.x", "productDetail": detail}}]))
        self.assertEqual(self.no_key("amazon", "amzn1.x"), {
            "header": "images.example/b1.jpg", "hero": "images.example/b1.jpg", "icon": "images.example/i.png"})

    def test_no_key_gog(self):
        self.gamesdb = ("/gog/external_releases/123",)
        self.assertEqual(self.no_key("gog", "123"), {
            "cover": "images.example/vertical_cover.jpg", "header": "images.example/logo.jpg",
            "hero": "images.example/background.jpg", "icon": "images.example/square_icon.png"})

    def test_no_key_and_nothing_found(self):
        write(HOME / ".config/legendary/metadata/Fox.json", '{"metadata": {"keyImages": ["odd", {"type": 1}]}}')
        self.steam_items = ["unexpected"]
        self.assertEqual(self.no_key("egs", "Fox"), {})

    def test_wrong_key_is_reported_and_steam_still_used(self):
        self.bad_key = True
        _entry, found, problem = self.pull()
        self.assertEqual(found, self.ALL - {"icon"})
        self.assertIn("rejected the API key", problem)

    def test_title_search_wants_the_right_game(self):
        self.by_appid = False
        self.assertEqual(self.pull()[1], self.ALL)
        self.names = [{"id": 9, "name": "Portal 2"}]
        core.update_config({"steamgriddb_api_key": "KEY"})
        entry = core.load_library()["none:Portal"]
        entry.steam_appid, entry.art = None, {}
        self.assertEqual(art.pull_game_art(entry, core.load_config()), ({}, ""))

    def grid(self, key):
        appid = str(steam.shortcut_appid(key))
        return {p.name[len(appid):]: p.read_bytes() for p in (self.config / "grid").iterdir()}

    def test_installed_game_gets_real_art_in_steam(self):
        self.names = [{"id": 9, "name": "My Game"}]
        self.install()
        grid = self.grid("egs:app")
        self.assertEqual(set(grid), {"p.jpg", ".jpg", "_hero.jpg", "_logo.png", "_icon.png"})
        self.assertFalse([n for n, d in grid.items() if steam.PLACEHOLDER_TAG in d[:200]])

    def test_art_button_upgrades_placeholders_but_not_the_users_art(self):
        entry = self.add_portal()
        steam.add_to_steam(entry.key)  # no art pulled yet
        self.assertEqual(set(self.grid(entry.key)), {"p.png", ".png", "_hero.png", "_logo.png", "_icon.png"})
        mine = self.config / "grid" / f"{steam.shortcut_appid(entry.key)}_hero.png"
        mine.write_bytes(b"mine")
        self.steam_open.return_value = True
        before = self.vdf.read_bytes()
        app.api_fetch_art({"key": entry.key})
        grid = self.grid(entry.key)
        self.assertEqual(set(grid), {"p.jpg", ".jpg", "_hero.png", "_logo.png", "_icon.png"})
        self.assertEqual(grid["_hero.png"], b"mine")
        self.assertEqual(self.vdf.read_bytes(), before)

    def test_art_button_does_not_add_the_game_to_steam(self):
        entry = self.add_portal()
        app.api_fetch_art({"key": entry.key})
        self.assertFalse((self.config / "grid").exists())


class ServerTests(Base):
    def setUp(self):
        super().setUp()
        self.server = app.DummyLauncherServer(0)
        self.port = self.server.server_port
        thread = threading.Thread(target=self.server.serve_forever, kwargs={"poll_interval": 0.02})
        thread.start()
        self.addCleanup(lambda: (self.server.shutdown(), thread.join(), self.server.server_close()))

    def request(self, path, body=None, token=True, **headers):
        conn = http.client.HTTPConnection("127.0.0.1", self.port, timeout=20)
        if token:
            headers["X-DummyLauncher-Token"] = self.server.token
        conn.request("GET" if body is None else "POST", path,
                     None if body is None else json.dumps(body), headers)
        resp = conn.getresponse()
        raw = resp.read()
        conn.close()
        return resp.status, json.loads(raw) if "json" in resp.headers["Content-Type"] else raw.decode()

    def test_other_websites_are_refused(self):
        evil = {"install_root": "/evil"}
        self.assertEqual(self.request("/api/config", evil, token=False)[0], 403)
        self.assertEqual(self.request("/api/config", evil, Origin="https://evil.example")[0], 403)
        self.assertEqual(self.request("/", Host=f"evil.example:{self.port}")[0], 403)
        self.assertEqual(self.request("/api/config", token=False)[0], 403)
        self.assertEqual(self.request("/api/quit", {}, token=False)[0], 403)
        self.assertNotEqual(core.load_config()["install_root"], "/evil")

    def test_own_page_works(self):
        status, page = self.request("/", token=False)
        self.assertEqual(status, 200)
        self.assertEqual(re.search(r"TOKEN = '([^']+)'", page).group(1), self.server.token)
        origin = f"http://127.0.0.1:{self.port}"
        self.assertEqual(self.request("/api/config", {"install_root": "/g"}, Origin=origin)[0], 200)

    def test_command_hook_cannot_be_set_from_the_web(self):
        self.request("/api/config", {"post_install_hook": "touch /tmp/x"})
        self.assertFalse(core.load_config()["post_install_hook"])

    def test_launch_reports_failure(self):
        write(HOME / "bin/umu-run", "#!/bin/sh\necho 'something broke'\nexit 3\n", True)
        key = self.add_portal().key
        status, reply = self.request("/api/games/launch", {"key": key})
        self.assertEqual(status, 400)
        self.assertIn("something broke", reply["error"])
        self.assertIn("something broke", self.request("/api/games/log", {"key": key})[1]["log"])

    def test_late_failure_is_reported(self):
        write(HOME / "bin/umu-run", "#!/bin/sh\nsleep 0.4\nexit 5\n", True)
        key = self.add_portal().key
        with mock.patch.object(app, "EARLY_EXIT_SECONDS", 0.1):
            self.assertEqual(self.request("/api/games/launch", {"key": key})[0], 200)
        deadline = time.time() + 5
        while time.time() < deadline and not self.request("/api/exits")[1]["exits"]:
            time.sleep(0.05)
        self.assertEqual(self.request("/api/exits")[1]["exits"][-1]["code"], 5)

    def store(self, sid):
        return next(s for s in self.request("/api/storefronts")[1]["storefronts"] if s["id"] == sid)

    def test_client_replaces_installer_once_installed(self):
        rel = app.STOREFRONT_MAP["ubisoft"]["client_rel_exe"]
        for layout in ("", "pfx"):  # umu-run, plain Proton
            with self.subTest(layout=layout):
                setup = write(HOME / "Downloads/UbisoftConnectInstaller.exe")
                self.assertEqual(
                    self.request("/api/storefronts/set-client", {"id": "ubisoft", "exe_path": str(setup)})[0], 200)
                before = self.store("ubisoft")
                self.assertEqual((before["client_ready"], before["client_exe"]), (False, str(setup)))
                client = write(core.LAUNCHER_PREFIX_ROOT / "ubisoft" / layout / rel)
                after = self.store("ubisoft")
                self.assertEqual((after["client_ready"], after["client_exe"]), (True, str(client)))
                client.unlink()

    def test_install_opens_terminal(self):
        fake_tool("legendary", "")
        write(HOME / ".config/legendary/user.json", "{}")
        with mock.patch.object(app, "open_in_terminal") as term:
            status, _ = self.request("/api/games/install", {"store": "egs", "app_id": "a;b", "title": "T"})
        self.assertEqual(status, 200)
        self.assertEqual(shlex.join(term.call_args[0][0][-4:]), "install egs 'a;b' --title=T")


class AppImageTest(Base):
    def test_terminals_use_the_appimage_when_mounted(self):
        env = {"APPIMAGE": "/x/D.AppImage", "APPDIR": str(ROOT)}
        with mock.patch.dict(os.environ, env):
            self.assertEqual(core.cli_command(persistent=True), ["/x/D.AppImage", "--cli"])
            self.assertEqual(core.cli_command()[0], sys.executable)  # extracted, not mounted
            with mock.patch("os.path.ismount", return_value=True):
                self.assertEqual(core.cli_command(), ["/x/D.AppImage", "--cli"])


class OwnedGamesTest(Base):
    def setUp(self):
        super().setUp()
        self.cfg = core.load_config()

    def test_epic(self):
        write(core.LEGENDARY_CONFIG_DIR / "user.json", "{}")
        fake_tool("legendary", """
assert args == ["list", "--json", "--platform", "Windows"], args
print(json.dumps([{"app_name": "b", "app_title": "Zed", "metadata": {}},
    {"app_name": "a", "app_title": "Alpha", "metadata": {"keyImages": [{"type": "DieselGameBoxTall", "url": "https://x/a.jpg"}]}}]))
""")
        games = owned.owned_games("egs", self.cfg, refresh=True)["games"]
        self.assertEqual(games, [{"id": "a", "title": "Alpha", "image": "https://x/a.jpg"}, {"id": "b", "title": "Zed", "image": ""}])
        fake_tool("legendary", "print('Login failed', file=sys.stderr); sys.exit(1)")
        self.assertEqual(owned.owned_games("egs", self.cfg)["games"], games)  # saved list
        with self.assertRaisesRegex(RuntimeError, "Login failed"):
            owned.owned_games("egs", self.cfg, refresh=True)
        self.assertEqual(owned.owned_games("egs", self.cfg)["games"], games)  # a failure doesn't lose it

    def test_gog_reads_every_page(self):
        core.save_json(core.GOG_AUTH_PATH, {"x": 1})
        fake_tool("gogdl", 'print(json.dumps({"access_token": "tok"}))')
        pages = {"1": {"totalPages": 2, "products": [{"id": 1, "title": "B", "image": "//img/b", "worksOn": {"Windows": True}},
                                                     {"id": 3, "title": "Mac only", "worksOn": {"Windows": False}}]},
                 "2": {"totalPages": 2, "products": [{"id": 2, "title": "A"}]}}

        def get(url, headers=None, timeout=0):
            self.assertEqual(headers["Authorization"], "Bearer tok")
            return json.dumps(pages[url.rsplit("page=")[-1]]).encode()

        with mock.patch.object(core, "http_get", get):
            games = owned.owned_games("gog", self.cfg, refresh=True)["games"]
        self.assertEqual([(g["id"], g["title"], g["image"]) for g in games], [("2", "A", ""), ("1", "B", "https://img/b_392.jpg")])

    def test_amazon(self):
        write(core.NILE_CONFIG_DIR / "user.json", "{}")
        fake_tool("nile", f"""
assert args == ["library", "sync"], args
Path({str(core.NILE_CONFIG_DIR / "library.json")!r}).write_text(json.dumps([{{"product": {{"id": "p1", "title": "Game"}}}}]))
""")
        self.assertEqual(owned.owned_games("amazon", self.cfg, refresh=True)["games"], [{"id": "p1", "title": "Game", "image": ""}])

    def test_unsupported_store(self):
        with self.assertRaises(RuntimeError):
            owned.owned_games("itchio", self.cfg)


class PageTest(Base):
    def test_browse(self):
        for name in ("sub/x", "game.EXE", "setup.msi", "notes.txt", ".hidden/x"):
            write(HOME / "pick" / name)
        result = app.api_browse({"path": str(HOME / "pick/game.EXE")})  # a file opens its folder
        self.assertEqual((result["path"], result["folders"], result["files"]), (str(HOME / "pick"), ["sub"], ["game.EXE", "setup.msi"]))
        self.assertIn(".hidden", app.api_browse({"path": str(HOME / "pick"), "hidden": True})["folders"])
        self.assertEqual(app.api_browse({"path": str(HOME / "gone/deeper")})["path"], str(HOME))

    def test_every_button_works(self):
        used = set(re.findall(r'data-act="(\w+)"', app.APP_HTML)) | set(re.findall(r"\bact\('(\w+)'", app.APP_HTML))
        defined = set(re.findall(r"^  (\w+): ", app.APP_HTML.split("const ACTIONS = {")[1], re.M))
        self.assertEqual(used - defined, set())
        routes = {*app.GET_ROUTES, *app.POST_ROUTES, "/api/quit"}
        self.assertEqual(set(re.findall(r"api\('([^']+)'", app.APP_HTML)) - routes, set())

    def test_weak_matches_are_marked(self):
        hits = [core.MatchCandidate(1, "A", 0.95, "umu-db", "umu-1"), core.MatchCandidate(2, "B", 0.6, "umu-db", "umu-2")]
        with mock.patch.object(core.SteamIDMatcher, "match", return_value=hits):
            self.assertEqual([c["strong"] for c in app.api_match({"title": "x"})["candidates"]], [True, False])


if __name__ == "__main__":
    unittest.main()
