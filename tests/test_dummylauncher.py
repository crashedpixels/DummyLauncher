"""Offline tests. Store tools are small fakes that copy the real tools' behaviour."""

import hashlib
import http.client
import http.server
import importlib.util
import io
import json
import os
import re
import shutil
import stat
import struct
import subprocess
import sys
import tempfile
import threading
import time
import unittest
import urllib.error
import zipfile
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
import dummylauncher_controller as controller  # noqa: E402
import dummylauncher_core as core  # noqa: E402
import dummylauncher_accounts as accounts  # noqa: E402
import dummylauncher_downloads as downloads  # noqa: E402
import dummylauncher_jobs as jobs  # noqa: E402
import dummylauncher_mods as mods  # noqa: E402
import dummylauncher_saves as saves  # noqa: E402
import dummylauncher_uninstall as uninstall  # noqa: E402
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
        no_send = mock.patch.object(core, "http_send", side_effect=OSError("offline"))
        no_send.start()
        self.addCleanup(no_send.stop)
        accounts.browser = None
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


class EpicSignInWindow(Base):
    def test_page_tries_the_window_then_the_browser(self):
        with mock.patch.object(accounts, "_tool", return_value="legendary"):
            page = accounts.epic_page({})
        self.assertEqual(len(page.webkit), 2)
        for url, _agent in page.webkit:
            self.assertTrue(url.startswith("https://www.epicgames.com/id/login?"))
        self.assertTrue(page.copied)

    def test_answers_are_recognised(self):
        code = "0123456789abcdef0123456789abcdef"
        for answer in (f"https://localhost/launcher/authorized?code={code}", '{"authorizationCode":"%s","sid":null}' % code, code):
            found = re.search(accounts.EPIC_CODE, answer)
            self.assertEqual(next(filter(None, found.groups())), code)

    def test_account_needing_attention_is_explained(self):
        with self.assertRaisesRegex(RuntimeError, "on your account first"):
            accounts.epic_finish('{"errorCode":"errors.com.epicgames.oauth.corrective_action_required"}', {})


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

    def test_other_apps_can_see_which_game_runs(self):
        entry = self.add_portal()
        core.save_json(core.RUNNING_DIR / "1.json", {"key": "x", "pid": 1, "started": -1})  # its launcher was killed
        with core.mark_running(entry):
            (path,) = core.RUNNING_DIR.glob("*.json")
            self.assertEqual(json.loads(path.read_text()),
                             {"key": entry.key, "pid": os.getpid(), "started": core.process_start(os.getpid())})
        self.assertEqual(list(core.RUNNING_DIR.iterdir()), [])
        with mock.patch.object(core, "save_json", side_effect=PermissionError("read-only")), core.mark_running(entry):
            pass  # the game still starts

    def test_controller_settings_for_a_game(self):
        entry = self.add_portal()
        settings = {"output_mode": "sony", "lightbar_color": "#111111"}
        calls = []

        def fake(path, body=None):
            if body:
                calls.append(body)
                settings.update(body)
            return dict(settings)

        with mock.patch.object(controller, "_ask", fake):
            with controller.settings_for(entry):  # nothing chosen
                self.assertEqual(calls, [])
            entry.controller = controller.clean("xbox", "#FF8800")
            with controller.settings_for(entry):
                self.assertEqual(settings, {"output_mode": "xbox", "lightbar_color": "#ff8800"})
                with controller.settings_for(entry):  # a second game doesn't take over
                    pass
                self.assertEqual(settings["output_mode"], "xbox")
                settings["lightbar_color"] = "#222222"  # changed by hand
            self.assertEqual(settings, {"output_mode": "sony", "lightbar_color": "#222222"})
            self.assertFalse(controller.RESTORE_PATH.exists())
            # A launcher that was killed: the next game puts its settings back
            settings["output_mode"] = "xbox"
            core.save_json(controller.RESTORE_PATH, {"pid": 1, "started": -1, "before": {"output_mode": "sony"}, "set": {"output_mode": "xbox"}})
            entry.controller = {}
            with controller.settings_for(entry):
                self.assertEqual(settings["output_mode"], "sony")
        entry.controller = {"output_mode": "xbox"}
        with mock.patch.object(controller, "CONTROLLER_URL", "http://127.0.0.1:9"), controller.settings_for(entry):
            pass  # DummyPSC isn't open: the game still starts
        with self.assertRaises(ValueError):
            controller.clean("xbox", "red")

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
        url = "https://embed.gog.com/on_login_success?origin=client&code="
        accounts.browser = FakeBrowser(url + "BAD")
        with self.assertRaises(RuntimeError):
            accounts.sign_in("gog", "GOG", core.load_config())
        self.assertEqual(self.cli("install", "gog", "123"), 1)  # not signed in
        accounts.browser = FakeBrowser(url + "GOOD")
        accounts.sign_in("gog", "GOG", core.load_config())
        self.assertEqual(stat.S_IMODE(core.GOG_AUTH_PATH.stat().st_mode), 0o600)
        self.assertEqual(self.cli("install", "gog", "123"), 0)
        entry = core.load_library()["gog:123"]
        self.assertEqual(entry.title, "My Game")
        self.assertTrue(entry.executable.endswith("My Game/bin/Real.EXE"))

    def test_amazon_login_and_install(self):
        # Like nile: "auth" alone does nothing, installing needs a synced library,
        # the folder is named after the title, and an unknown ID still exits 0.
        fake_tool("nile", """
conf = HOME / ".config/nile"
conf.mkdir(parents=True, exist_ok=True)
if args == ["auth", "--login", "--non-interactive"]:
    print(json.dumps({"client_id": "c", "code_verifier": "v", "serial": "s", "url": "https://amazon/x"}))
elif args[0] == "register":
    assert args[1:] == ["--code", "CODE", "--client-id", "c", "--code-verifier", "v", "--serial", "s"], args
    (conf / "current_user.json").write_text("{}")
elif args == ["library", "sync"]:
    (conf / "library.json").write_text('[{"product": {"id": "amzn1.x", "title": "Some Game"}}]')
elif args[0] == "install" and args[1] == "amzn1.x":
    assert (conf / "library.json").exists()
    game = Path(args[args.index("--base-path") + 1]) / "Some Game"
    game.mkdir(parents=True)
    (game / "Game.exe").write_text("")
    (conf / "installed.json").write_text(json.dumps([{"id": "amzn1.x", "path": str(game)}]))
""")
        accounts.browser = FakeBrowser("https://www.amazon.com/?openid.oa2.authorization_code=CODE&x=1")
        accounts.sign_in("amazon", "Amazon", core.load_config())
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


class ArtworkTests(SteamTests):
    """Drawn placeholder art. Needs Qt, so the build also runs these with the AppImage's own Python."""

    def setUp(self):
        super().setUp()
        if not importlib.util.find_spec("PySide6"):
            self.skipTest("needs PySide6")

    def test_every_slot_is_drawn(self):
        titles = ["Portal", "", "   ", "ペルソナ5", "W" * 90, "A very long title that goes on " * 6]
        for title in titles:
            for slot, size in steam.ART_SIZES.items():
                data = steam.make_placeholder(slot, title)
                self.assertIn(steam.DESIGN_TAG, data[:200])
                if slot != "_logo":
                    self.assertEqual(struct.unpack(">II", data[16:24]), size)
                else:
                    self.assertLessEqual(struct.unpack(">II", data[16:24])[0], size[0] + 8)

    def test_library_shows_the_same_cover_as_steam(self):
        steam.make_placeholder("p", "x")  # makes the Qt application, as the window does
        server = app.DummyLauncherServer(0)
        self.addCleanup(server.server_close)
        thread = threading.Thread(target=server.serve_forever, kwargs={"poll_interval": 0.02})
        thread.start()
        self.addCleanup(lambda: (server.shutdown(), thread.join()))
        conn = http.client.HTTPConnection("127.0.0.1", server.server_port, timeout=20)
        self.addCleanup(conn.close)
        conn.request("GET", "/api/placeholder?title=Alan%20Wake%20%26%20Co")
        resp = conn.getresponse()
        self.assertEqual((resp.status, resp.headers["Content-Type"]), (200, "image/png"))
        self.assertEqual(steam.tag_png(resp.read(), steam.DESIGN_TAG), steam.make_placeholder("p", "Alan Wake & Co"))

    def test_old_placeholders_are_redrawn_but_not_the_users_art(self):
        self.install()
        steam.add_to_steam(steam.APP_KEY)
        self.steam_open.return_value = True
        grid = self.config / "grid"
        for path in grid.iterdir():
            path.write_bytes(steam.tag_png(PNG + bytes(25), steam.PLACEHOLDER_TAG))
        mine = grid / f"{steam.shortcut_appid('egs:app')}p.png"
        mine.write_bytes(b"mine")
        before = self.vdf.read_bytes()
        self.assertTrue(steam.renew_placeholders())
        self.assertEqual(mine.read_bytes(), b"mine")
        self.assertEqual([p.name for p in grid.iterdir() if p != mine and steam.DESIGN_TAG not in p.read_bytes()[:200]], [])
        self.assertEqual((len(list(grid.iterdir())), self.vdf.read_bytes()), (10, before))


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

    def test_other_apps_can_find_the_command_line(self):
        core.CLI_PATH.unlink(missing_ok=True)
        app.prepare().server_close()
        command = json.loads(core.CLI_PATH.read_text())["command"]
        out = subprocess.run([*command, "list"], capture_output=True, text=True, check=True, timeout=30).stdout
        self.assertIn("|" if core.load_library() else "No hooked games", out)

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

    def wait_for_jobs(self):
        deadline = time.time() + 20
        while time.time() < deadline and jobs.queue.active():
            time.sleep(0.05)
        return self.request("/api/jobs")[1]["jobs"]

    def test_install_in_the_background(self):
        fake_tool("legendary", """
import time
game = HOME / "Games/Epic/G"
if args[0] == "install":
    print("[DLManager] INFO: = Progress: 12.50% (1/8), Running for 00:00:01, ETA: 00:00:07", file=sys.stderr)
    if args[1] == "slow":
        time.sleep(30)
    if args[1] == "bad":
        print("[cli] ERROR: Not enough disk space", file=sys.stderr); sys.exit(1)
    game.mkdir(parents=True); (game / "G.exe").write_text("")
else:
    print(json.dumps({"game": {"title": "My Game"}, "install": {"install_path": str(game)}}))
""")
        body = {"store": "egs", "app_id": "app", "title": "My Game", "backups": 5}
        self.assertEqual(self.request("/api/games/install", body)[0], 400)  # not signed in
        write(HOME / ".config/legendary/user.json", "{}")
        jobs.queue.clear()
        self.assertEqual(self.request("/api/games/install", body)[0], 200)
        [job] = self.wait_for_jobs()
        self.assertEqual((job["state"], job["key"], job["title"]), ("done", "egs:app", "My Game"), job)
        self.assertEqual(core.load_library()["egs:app"].backups, {"on": True, "keep": 5})
        self.request("/api/games/install", {"store": "egs", "app_id": "bad"})
        self.assertEqual(self.wait_for_jobs()[-1]["state"], "failed")

        self.request("/api/games/install", {"store": "egs", "app_id": "slow"})
        self.request("/api/games/install", {"store": "egs", "app_id": "next"})
        self.request("/api/games/install", {"store": "egs", "app_id": "next"})  # a double click
        deadline = time.time() + 10
        while time.time() < deadline and jobs.queue.list()[-2]["percent"] is None:
            time.sleep(0.05)
        slow, following = self.request("/api/jobs")[1]["jobs"][-2:]
        self.assertEqual((slow["state"], slow["percent"], slow["eta"], following["state"], following["title"]), ("running", 12.5, "00:00:07", "waiting", "next"))
        for job in (following, slow):
            self.request("/api/jobs/cancel", {"id": job["id"]})
        started = time.time()
        self.assertEqual([j["state"] for j in self.wait_for_jobs()[-2:]], ["cancelled", "cancelled"])
        self.assertLess(time.time() - started, 5)

    def test_grid_joins_installed_and_owned_games(self):
        self.add_portal()
        write(HOME / ".config/legendary/user.json", "{}")
        core.save_json(accounts.OWNED_DIR / "egs.json", {"games": [accounts._game("a", "Alan Wake"), accounts._game("b", "Bastion")], "updated": 5})
        core.save_json(accounts.OWNED_DIR / "gog.json", {"games": [accounts._game("1", "Signed out")], "updated": 5})
        with core.edit_library() as library:
            library["egs:b"] = core.GameEntry("egs:b", "egs", "b", "Bastion", "/", "/b.exe", "/p")
        reply = self.request("/api/games")[1]
        self.assertEqual({g["key"] for g in reply["games"]}, {"none:Portal", "egs:b"})
        self.assertEqual([g["key"] for g in reply["owned"]], ["egs:a"])
        self.assertEqual(reply["updated"], {"egs": 5})

    def test_client_is_set_up_first(self):
        real = write(core.LAUNCHER_PREFIX_ROOT / "ea" / "x").parent / app.STOREFRONT_MAP["ea"]["client_rel_exe"]
        write(HOME / "bin/umu-run", f"""#!/bin/sh
echo "$WINEPREFIX $@" >> "$HOME/runs"
mkdir -p '{real.parent}'; touch '{real}'
""", True)
        setup = write(HOME / "Downloads/EA.exe", "MZ")
        self.request("/api/storefronts/set-client", {"id": "ea", "exe_path": str(setup)})
        self.assertIn("job", self.request("/api/storefronts/launch-client", {"id": "ea", "game_id": "5"})[1])
        self.assertEqual(self.wait_for_jobs()[-1]["state"], "done")
        self.assertEqual(self.request("/api/storefronts/launch-client", {"id": "ea", "game_id": "5"})[0], 200)
        self.assertTrue(self.runs()[-1].endswith("EADesktop.exe origin2://game/launch?offerIds=5&autoDownload=1"), self.runs())


class AppImageTest(Base):
    def test_terminals_use_the_appimage_when_mounted(self):
        env = {"APPIMAGE": "/x/D.AppImage", "APPDIR": str(ROOT)}
        with mock.patch.dict(os.environ, env):
            self.assertEqual(core.cli_command(persistent=True), ["/x/D.AppImage", "--cli"])
            self.assertEqual(core.cli_command()[0], sys.executable)  # extracted, not mounted
            self.assertEqual(core.own_cli()[0], sys.executable)
            with mock.patch("os.path.ismount", return_value=True):
                self.assertEqual(core.cli_command(), ["/x/D.AppImage", "--cli"])


class FakeBrowser(accounts.Browser):
    def __init__(self, signed_in="", answer=None):
        self.signed_in, self.answer, self.forgotten = signed_in, answer, []

    def sign_in(self, store, name, page):
        re.compile(page.done)
        assert page.url.startswith("https://"), page.url
        self.page = page
        return self.signed_in

    def read(self, store, url, script):
        if isinstance(self.answer, Exception):
            raise self.answer
        return self.answer

    def forget(self, store):
        self.forgotten.append(store)


class AccountTests(Base):
    def setUp(self):
        super().setUp()
        self.cfg = core.load_config()

    def replies(self, answers):
        """answers: {part of an address: reply, or a list of replies for repeated requests}"""
        self.sent = []

        def send(url, headers, data=None, method=None):
            self.sent.append((url, headers, json.loads(data) if data else None))
            for part, reply in answers.items():
                if part in url:
                    reply = reply.pop(0) if isinstance(reply, list) else reply
                    if isinstance(reply, int):
                        raise urllib.error.HTTPError(url, reply, "no", {}, io.BytesIO(b'{"error": "no"}'))
                    return json.dumps(reply).encode()
            raise AssertionError(url)

        mock.patch.object(core, "http_send", send).start()

    def titles(self, store):
        return [(g["id"], g["title"]) for g in accounts.refresh_games(store, self.cfg)["games"]]

    def sign_in(self, store, value="", answer=None):
        accounts.browser = FakeBrowser(value, answer)
        accounts.sign_in(store, store, self.cfg)

    def test_epic(self):
        fake_tool("legendary", """
if args[:2] == ["auth", "--code"]:
    if args[2] == "GOOD": (HOME / ".config/legendary").mkdir(parents=True, exist_ok=True); (HOME / ".config/legendary/user.json").write_text("{}")
    sys.exit()
assert args == ["list", "--json", "--platform", "Windows"], args
print(json.dumps([{"app_name": "b", "app_title": "Zed", "metadata": {}},
    {"app_name": "a", "app_title": "Alpha\u2122", "metadata": {"keyImages": [{"type": "DieselGameBoxTall", "url": "https://x/a.jpg"}]}}]))
""")
        for wrong in ('{"authorizationCode": "BAD"}', '{"authorizationCode": null}', "<html>"):
            with self.assertRaises(RuntimeError):
                self.sign_in("egs", wrong)
        code = "0123456789abcdef" * 2
        for copied in ('{"redirectUrl":"https://localhost/launcher/authorized?code=GOOD","authorizationCode":"GOOD","sid":null}',
                       'authorizationCode\t"GOOD"', '{"authorizationCode": "GOOD"}'):
            self.sign_in("egs", copied)
            self.assertRegex(copied, accounts.browser.page.copied)
        self.assertRegex(code + "\n", accounts.browser.page.copied)
        for unrelated in ("hello", '{"authorizationCode":null}', "https://example.com/" + code):
            self.assertNotRegex(unrelated, accounts.browser.page.copied)
        games = accounts.refresh_games("egs", self.cfg)["games"]
        self.assertEqual(games, [{"id": "a", "title": "Alpha", "image": "https://x/a.jpg"}, {"id": "b", "title": "Zed", "image": ""}])
        fake_tool("legendary", "print('Login failed', file=sys.stderr); sys.exit(1)")
        with self.assertRaisesRegex(RuntimeError, "Login failed"):
            accounts.refresh_games("egs", self.cfg)
        self.assertEqual(accounts.saved_games("egs")["games"], games)  # a failure doesn't lose the list
        accounts.sign_out("egs", self.cfg)
        self.assertEqual(accounts.saved_games("egs")["games"], [])
        self.assertFalse(core.is_signed_in("egs", self.cfg))

    def test_epic_games_are_signed_in_when_launched(self):
        fake_proton("GE-Proton10-1")
        write(BIN / "umu-run", '#!/bin/sh\necho "$@" >> "$HOME/runs"\n', True)
        fake_tool("legendary", 'print(json.dumps({"game_parameters": ["-game"], "user_parameters": [], "egl_parameters": ["-AUTH_PASSWORD=tok"]}))')
        write(HOME / ".config/legendary/user.json", "{}")
        exe = write(HOME / "g/G.exe")
        self.cli("hook", "epic", str(exe), "--title", "G", "--appid", "1")
        self.assertEqual(self.cli("launch", "egs:G", "--", "-mine"), 0)
        self.assertEqual(self.runs(), [f"{exe} -mine -game -AUTH_PASSWORD=tok"])

    def test_gog_reads_every_page(self):
        core.save_json(core.GOG_AUTH_PATH, {"x": 1})
        fake_tool("gogdl", 'print(json.dumps({"access_token": "tok"}))')
        self.replies({"page=1": {"totalPages": 2, "products": [{"id": 1, "title": "B", "image": "//img/b", "worksOn": {"Windows": True}},
                                                               {"id": 3, "title": "Mac only", "worksOn": {"Windows": False}}]},
                      "page=2": {"totalPages": 2, "products": [{"id": 2, "title": "A"}]}})
        self.assertEqual(self.titles("gog"), [("2", "A"), ("1", "B")])
        self.assertEqual(self.sent[0][1]["Authorization"], "Bearer tok")

    def test_amazon(self):
        write(core.NILE_CONFIG_DIR / "current_user.json", "{}")
        fake_tool("nile", f"""
assert args == ["library", "sync"], args
Path({str(core.NILE_CONFIG_DIR / "library.json")!r}).write_text(json.dumps([{{"product": {{"id": "p1", "title": "Game"}}}}]))
""")
        self.assertEqual(self.titles("amazon"), [("p1", "Game")])

    def test_itch(self):
        self.replies({"/profile/owned-keys": [
            {"owned_keys": [{"id": 9, "game": {"id": 1, "title": "Win", "traits": ["p_windows"], "classification": "game"}},
                            {"id": 8, "game": {"id": 2, "title": "Linux", "traits": ["p_linux"]}},
                            {"id": 7, "game": {"id": 3, "title": "Book", "classification": "book"}}]},
            {"owned_keys": {}}, 401], "/profile": [401, {"user": {"id": 1}}]})
        with self.assertRaisesRegex(RuntimeError, "API key"):
            self.sign_in("itchio", "WRONG")
        self.sign_in("itchio", " KEY\n")
        self.assertEqual(stat.S_IMODE(accounts.account_path("itchio").stat().st_mode), 0o600)
        self.assertEqual(self.titles("itchio"), [("1", "Win")])
        self.assertEqual(self.sent[-1][1]["Authorization"], "Bearer KEY")
        with self.assertRaisesRegex(RuntimeError, "Sign in again"):
            accounts.refresh_games("itchio", self.cfg)

    def test_zoom(self):
        self.sign_in("zoomplatform", "https://www.zoom-platform.com/account?li_token=T%2B1")
        page = lambda n, *ids: {"current_page": n, "total_pages": 2, "games": [{"id": i, "name": f"G{i}", "operating_systems": ["windows"]} for i in ids]}
        self.replies({"page=1": page(1, 2), "page=2": page(2, 2), "/li/games": page(0, 1)})
        with mock.patch("time.sleep"):
            self.assertEqual(self.titles("zoomplatform"), [("1", "G1"), ("2", "G2")])
        self.assertEqual(self.sent[0][1]["Authorization"], "Bearer T+1")

    def test_ubisoft_renews_its_ticket(self):
        self.sign_in("ubisoft", json.dumps({"ticket": "old", "sessionId": "s", "rememberMeTicket": "rm", "userId": "u"}))
        node = lambda name, kind: {"spaceId": name, "name": name, "viewer": {"meta": {"ownedPlatformGroups": [[{"type": kind}]]}}}
        self.replies({"graphql": [401, {"data": {"viewer": {"ownedGames": {"nodes": [node("Rayman", "PC"), node("Console", "PS4")]}}}}],
                      "/v3/profiles/sessions": {"ticket": "new", "sessionId": "s2"}})
        self.assertEqual(self.titles("ubisoft"), [("Rayman", "Rayman")])
        self.assertEqual(self.sent[1][1]["Authorization"], "rm_v1 t=rm")
        self.assertEqual(self.sent[2][1]["Authorization"], "Ubi_v1 t=new")
        self.assertEqual(accounts.load_account("ubisoft")["rememberMeTicket"], "rm")
        self.replies({"": 401})
        with self.assertRaises(accounts.Expired):
            accounts.refresh_games("ubisoft", self.cfg)

    def test_ea(self):
        self.sign_in("ea", "https://www.ea.com/static-pages/auth.html", '{"access_token": "tok"}')
        item = lambda i, kind: {"originOfferId": i, "product": {"baseItem": {"gameType": kind}}}
        self.replies({"graphql": [
            {"data": {"me": {"ownedGameProducts": {"next": "2", "items": [item("o1", "BASE_GAME"), item("o2", "DLC")]}}}},
            {"data": {"me": {"ownedGameProducts": {"next": None, "items": [item("o3", "BASE_GAME"), {"originOfferId": "x", "product": None}]}}}},
            {"data": {"legacyOffers": [{"offerId": "o1", "contentId": "c1"}], "gameProducts": {"items": [
                {"originOfferId": "o1", "baseItem": {"title": "Mass Effect\u2122"}}, {"originOfferId": "o3", "baseItem": {"title": "Spore"}}]}}}]})
        self.assertEqual(self.titles("ea"), [("c1", "Mass Effect"), ("o3", "Spore")])
        self.assertEqual(self.sent[2][2]["variables"], {"offerIds": ["o1", "o3"]})
        accounts.browser.answer = '{"error": "login_required"}'
        with self.assertRaises(accounts.Expired):
            accounts.refresh_games("ea", self.cfg)

    def test_battlenet(self):
        self.sign_in("battlenet", "x", {"games": {"gameAccounts": [{"localizedGameName": "Diablo\u00ae\u00a0IV"}, {"localizedGameName": "Diablo\u00ae\u00a0IV"}]},
                                        "classic": {"classicGames": [{"localizedGameName": "StarCraft"}]}})
        self.assertEqual([t for _i, t in self.titles("battlenet")], ["Diablo IV", "StarCraft"])
        accounts.browser.answer = RuntimeError("The store's page didn't answer: signed out")
        with self.assertRaises(accounts.Expired):
            accounts.refresh_games("battlenet", self.cfg)
        accounts.sign_out("battlenet", self.cfg)
        self.assertEqual(accounts.browser.forgotten, ["battlenet"])

    def test_humble(self):
        self.sign_in("humble", "x", [{"id": "e1", "contentId": "c1", "title": "Game", "type": "download_drm_free"}, {"id": "e2", "contentId": "c2", "title": "Key", "type": "key"}])
        self.assertEqual(self.titles("humble"), [("c1", "Game")])
        accounts.browser.answer = "https://dl.humble.com/a%20b.zip?sig=1"
        with mock.patch.dict(os.environ, {downloads.URL_VARIABLE: downloads.humble_url("c1")}):
            self.assertEqual(downloads.humble_download("c1").filename, "a b.zip")

    def test_stores_without_a_list(self):
        for store in ("riot", "rockstar", "paradox"):
            with self.assertRaises(RuntimeError):
                accounts.sign_in(store, store, self.cfg)


class UninstallTests(SteamTests):
    def game(self, store, game_id, folder, title="Game", **extra):
        exe = write(Path(folder) / "Game.exe")
        entry = core.make_entry(store, game_id, title, Path(folder), exe, core.load_config(), game_id="umu-default")
        for name, value in extra.items():
            setattr(entry, name, value)
        write(Path(entry.prefix_path) / "drive_c/users/save.dat")
        core.save_entry(entry)
        return entry

    def uninstall(self, entry, **kwargs):
        return uninstall.uninstall(entry, core.load_config(), **kwargs)

    def test_files_go_and_saves_stay(self):
        other = self.game("gog", "2", HOME / "Games/GOG/2")
        entry = self.game("gog", "1", HOME / "Games/GOG/1")
        self.assertIn("saves and settings were kept", self.uninstall(entry))
        self.assertFalse((HOME / "Games/GOG/1").exists())
        self.assertTrue((Path(entry.prefix_path) / "drive_c/users/save.dat").exists())
        self.assertEqual(list(core.load_library()), ["gog:2"])
        self.uninstall(other, delete_saves=True)
        self.assertFalse(Path(other.prefix_path).exists())
        self.assertTrue(Path(entry.prefix_path).exists())

    def test_only_our_installs_can_be_deleted(self):
        outside = [self.game("none", "a", HOME / "Games/GOG/a"), self.game("gog", "b", HOME / "Other/b"), self.game("egs", "c", HOME / "Heroic/c"),
                   self.game("gog", "root", HOME / "Games/GOG")]
        for entry in outside:
            with self.assertRaisesRegex(RuntimeError, "didn't install"):
                self.uninstall(entry)
            self.assertTrue(Path(entry.executable).exists())
        self.assertIsNotNone(uninstall.game_folder(self.game("gog", "d", HOME / "Other/d", installed_here=True), core.load_config()))

    def test_never_deletes_shared_folders(self):
        for folder in (HOME, HOME / "Games", HOME / "Games/GOG", core.CONFIG_DIR):
            entry = self.game("gog", "x", folder, installed_here=True)
            with self.assertRaisesRegex(RuntimeError, "more than this game"):
                self.uninstall(entry)
            self.assertTrue(Path(entry.executable).exists())
        entry = self.game("gog", "x", HOME / "Games/GOG/x")
        inner = self.game("gog", "y", HOME / "Games/GOG/x/y", "Inner")
        with self.assertRaisesRegex(RuntimeError, "Inner uses it"):
            self.uninstall(entry)
        self.assertTrue(Path(inner.executable).exists())

    def test_link_to_elsewhere_is_not_followed(self):
        real = write(HOME / "Precious/keep").parent
        (HOME / "Games/GOG").mkdir(parents=True)
        (HOME / "Games/GOG/1").symlink_to(real)
        with self.assertRaises(RuntimeError):
            self.uninstall(self.game("gog", "1", HOME / "Games/GOG/1"))
        self.assertTrue((real / "keep").exists())

    def test_saves_in_a_prefix_that_is_not_ours(self):
        entry = self.game("gog", "1", HOME / "Games/GOG/1", prefix_path=str(HOME / "Games/Heroic/Prefixes/x"))
        with self.assertRaisesRegex(RuntimeError, "own folders"):
            self.uninstall(entry, delete_saves=True)
        self.assertTrue(Path(entry.executable).exists())  # nothing was deleted at all

    def test_game_inside_its_prefix(self):
        prefix = core.PREFIX_ROOT / "itchio_7"
        for inside, gone in (("Program Files/Tiny/bin", "Program Files/Tiny"), ("Tiny", "Tiny")):
            entry = self.game("itchio", "7", prefix / "drive_c" / inside)
            write(prefix / "drive_c/windows/notepad.exe")
            write(prefix / "drive_c/Program Files/Common Files/x")
            self.uninstall(entry)
            self.assertFalse((prefix / "drive_c" / gone).exists())
            for kept in ("windows/notepad.exe", "users/save.dat", "Program Files/Common Files/x"):
                self.assertTrue((prefix / "drive_c" / kept).exists(), kept)
        self.assertIsNone(uninstall.game_folder(self.game("itchio", "7", prefix / "drive_c/windows"), core.load_config()))

    def test_legendary_forgets_the_game(self):
        folder = HOME / "Elsewhere/Epic/G"
        entry = self.game("egs", "app", folder)
        records = write(core.LEGENDARY_CONFIG_DIR / "installed.json", json.dumps({"app": {"install_path": str(folder)}}))
        fake_tool("legendary", "print('[cli] CRITICAL: Failed to acquire installed data lock', file=sys.stderr)")
        with self.assertRaisesRegex(RuntimeError, "data lock"):
            self.uninstall(entry)
        self.assertTrue(folder.exists())
        self.assertIn("egs:app", core.load_library())
        fake_tool("legendary", f"assert args == ['uninstall', 'app', '-y'], args; Path({str(records)!r}).write_text('{{}}')")
        self.uninstall(entry)
        self.assertFalse(folder.exists())

    def test_nile_and_files_already_gone(self):
        folder = HOME / "Games/Amazon/Title"
        entry = self.game("amazon", "p1", folder)
        records = write(core.NILE_CONFIG_DIR / "installed.json", json.dumps([{"id": "p1", "path": str(folder)}]))
        fake_tool("nile", f"assert args == ['uninstall', 'p1'], args; Path({str(records)!r}).write_text('[]')")
        shutil.rmtree(folder)
        self.uninstall(entry)
        self.assertEqual(core.load_library(), {})

    def test_running_game(self):
        entry = self.game("gog", "1", HOME / "Games/GOG/1")
        proc = subprocess.Popen(["sleep", "30"], env={**os.environ, "WINEPREFIX": entry.prefix_path})
        try:
            time.sleep(0.1)
            with self.assertRaisesRegex(RuntimeError, "is running"):
                self.uninstall(entry)
        finally:
            proc.kill()
            proc.wait()
        self.uninstall(entry)

    def test_steam_shortcut_goes_too(self):
        entry = self.game("gog", "1", HOME / "Games/GOG/1")
        kept = self.game("gog", "2", HOME / "Games/GOG/2", "Kept")
        names = lambda: [steam.get_field(v, "AppName") for _k, _n, v in steam.get_field(steam.read_shortcuts(
            steam.steam_config_dir(core.load_config()) / "shortcuts.vdf"), "shortcuts")]
        with mock.patch.object(steam, "steam_running", return_value=False):
            steam.add_to_steam(entry.key)
            steam.add_to_steam(kept.key)
        with mock.patch.object(steam, "steam_running", return_value=True):
            self.assertIn("exit Steam", self.uninstall(entry))
        self.assertEqual(names(), ["Game", "Kept"])
        with mock.patch.object(steam, "steam_running", return_value=False):
            steam.flush_pending()
        self.assertEqual(names(), ["Kept"])
        self.assertEqual(steam.pending_keys(), [])


class DownloadTests(Base):
    def setUp(self):
        super().setUp()
        test = self
        self.requests, self.files, self.cut = [], {}, 0

        class Handler(http.server.BaseHTTPRequestHandler):
            def log_message(self, *args):
                pass

            def do_GET(self):
                test.requests.append((self.headers["Host"], self.path, dict(self.headers)))
                if self.path.startswith("/redirect/"):
                    self.send_response(302)
                    self.send_header("Location", f"http://localhost:{self.server.server_port}/{self.path[10:]}")
                    self.end_headers()
                    return
                body = test.files[self.path.split("?")[0].strip("/")]
                start = int(re.search(r"\d+", self.headers.get("Range") or "0").group())
                self.send_response(206 if start else 200)
                self.send_header("Content-Length", str(len(body) - start))
                self.end_headers()
                self.wfile.write(body[start:test.cut or None])

        server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        threading.Thread(target=server.serve_forever, kwargs={"poll_interval": 0.02}, daemon=True).start()
        self.addCleanup(lambda: (server.shutdown(), server.server_close()))
        self.base = f"http://127.0.0.1:{server.server_port}"
        accounts.save_account("itchio", {"key": "SECRET"})
        core.save_json(accounts.OWNED_DIR / "itchio.json", {"games": [accounts._game("7", "Tiny Game", key="k")], "updated": 1})

    def install(self, filename, body, silent=False):
        self.files["f"] = body
        source = lambda _id: downloads.Download(f"{self.base}/redirect/f", filename, {"Authorization": "Bearer SECRET"}, silent)
        with mock.patch.dict(downloads.SOURCES, itchio=source):
            return self.cli("install", "itch", "7")

    def zipped(self, *names):
        out = io.BytesIO()
        with zipfile.ZipFile(out, "w") as z:
            for name in names:
                z.writestr(name, "MZ")
        return out.getvalue()

    def test_zip(self):
        self.assertEqual(self.install("game.zip", self.zipped("Tiny.exe", "../../data/evil.exe")), 0)
        entry = core.load_library()["itchio:7"]
        self.assertEqual((entry.title, Path(entry.executable).name), ("Tiny Game", "Tiny.exe"))
        self.assertFalse((HOME / "Games/data").exists())
        self.assertFalse(list(downloads.DOWNLOADS_DIR.glob("itchio_7")))  # the archive isn't kept

    def test_token_stays_with_the_store(self):
        self.install("game.zip", self.zipped("a.exe"))
        self.assertEqual([("Authorization" in headers) for _h, _p, headers in self.requests], [True, False])

    def test_cut_off_download_continues(self):
        body = self.zipped("a.exe", "b.dll")
        self.cut = 20
        self.assertEqual(self.install("game.zip", body), 1)
        self.cut = 0
        self.assertEqual(self.install("game.zip", body), 0)
        self.assertEqual(self.requests[-1][2]["Range"], "bytes=20-")

    def test_plain_exe_is_the_game(self):
        self.assertEqual(self.install("tiny.exe", b"MZ game"), 0)
        self.assertTrue(core.load_library()["itchio:7"].executable.endswith("Itch/7/tiny.exe"))

    def test_installers_run_in_the_games_prefix(self):
        write(BIN / "umu-run", """#!/bin/sh
echo "$WINEPREFIX $@" >> "$HOME/runs"
mkdir -p "$WINEPREFIX/drive_c/Program Files/Tiny" "$WINEPREFIX/drive_c/windows"
echo xx > "$WINEPREFIX/drive_c/Program Files/Tiny/Tiny.exe"
echo xxxxxx > "$WINEPREFIX/drive_c/windows/notepad.exe"
""", True)
        self.assertEqual(self.install("tiny_win.exe", b"MZ..Inno Setup.."), 0)
        entry = core.load_library()["itchio:7"]
        self.assertTrue(entry.executable.endswith("drive_c/Program Files/Tiny/Tiny.exe"))
        self.assertTrue(entry.executable.startswith(entry.prefix_path))
        self.assertNotIn("VERYSILENT", self.runs()[0])

    def test_unknown_file(self):
        self.assertEqual(self.install("game.rar", b"x"), 1)
        self.assertIn("can't unpack", self.warn.call_args[0][0])

    def test_itch_picks_the_windows_file(self):
        upload = lambda i, name, *traits: {"id": i, "filename": name, "type": "default", "traits": list(traits)}
        reply = {"uploads": [upload(1, "g-linux.zip", "p_linux"), upload(2, "demo.zip", "p_windows", "demo"), upload(3, "g.rar", "p_windows"), upload(4, "g.zip", "p_windows")]}
        with mock.patch.object(core, "http_send", return_value=json.dumps(reply).encode()):
            found = downloads.itch_download("7")
        self.assertEqual((found.url, found.filename), ("https://api.itch.io/uploads/4/download?download_key_id=k", "g.zip"))


PE = {"x64": b"\x64\x86", "x86": b"\x4c\x01"}


def program(path, arch="x64"):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(b"MZ" + bytes(58) + (64).to_bytes(4, "little") + b"PE\0\0" + PE[arch] + bytes(100))
    return path


class ModTests(Base):
    def setUp(self):
        super().setUp()
        self.game = HOME / "Games/Valley"
        self.fetched = []

    def add(self, exe, folder=None):
        self.cli("hook", "custom", str(folder or exe), "--title", "Valley", "--appid", "umu-default")
        (self.entry,) = core.load_library().values()
        return self.entry

    def mono(self, arch="x64"):
        write(self.game / "Valley_Data/Managed/Assembly-CSharp.dll")
        return self.add(program(self.game / "Valley.exe", arch))

    def il2cpp(self):
        write(self.game / "GameAssembly.dll")
        (self.game / "Valley_Data").mkdir()
        return self.add(program(self.game / "Valley.exe"))

    def unreal(self):
        (self.game / "Valley/Content/Paks").mkdir(parents=True)
        program(self.game / "Engine/Binaries/Win64/CrashReportClient.exe")
        program(self.game / "Valley/Binaries/Win64/Valley-Win64-Shipping.exe")
        self.win64 = self.game / "Valley/Binaries/Win64"
        return self.add(program(self.game / "Valley.exe"), self.game)

    def zip(self, name, *files):
        path = HOME / "Downloads" / name
        path.parent.mkdir(exist_ok=True)
        with zipfile.ZipFile(path, "w") as z:
            for file in files:
                z.writestr(file, f"new {file}")
        return path

    def install(self):
        """With a small archive laid out like the real one, and an extra file that mustn't be installed."""
        found = mods.detect(self.entry)[0]
        loader = mods.LOADERS[found.loader]
        data = io.BytesIO()
        with zipfile.ZipFile(data, "w") as z:
            for name in (*loader.own, "changelog.txt"):
                z.writestr(name if "." in name.rsplit("/", 1)[-1][1:] else name + "/x.dll", "loader")
        data = data.getvalue()
        self.fetched.append(loader.downloads[found.arch][0])
        fake = {found.arch: ("https://example.com/x.zip", hashlib.sha256(data).hexdigest())}
        with mock.patch.dict(mods.LOADERS, {found.loader: loader._replace(downloads=fake)}), \
                mock.patch.object(core, "http_open", return_value=io.BytesIO(data)):
            mods.install(self.entry)
        self.entry = core.load_library()[self.entry.key]

    def names(self):
        return [(m["name"], m["on"]) for m in mods.status(self.entry)["mods"]]

    def overrides(self):
        return core.game_env(core.load_library()[self.entry.key], core.load_config(), None).get("WINEDLLOVERRIDES")

    def test_the_right_loader_is_chosen(self):
        self.mono("x86")
        found = mods.detect(self.entry)[0]
        self.assertEqual((found.loader, found.folder, found.arch), ("bepinex", self.game, "x86"))
        shutil.rmtree(self.game)
        self.il2cpp()
        self.assertEqual(mods.detect(self.entry)[0].loader, "melonloader")
        shutil.rmtree(self.game)
        self.unreal()
        found = mods.detect(self.entry)[0]
        self.assertEqual((found.loader, found.folder), ("ue4ss", self.win64))

    def test_other_games_are_not_supported(self):
        self.add(program(self.game / "Valley.exe"))
        self.assertEqual(mods.status(self.entry), {"supported": False})
        with self.assertRaisesRegex(RuntimeError, "aren't supported"):
            mods.install(self.entry)

    def test_anti_cheat_is_noticed(self):
        self.unreal()
        self.assertEqual(mods.status(self.entry)["anti_cheat"], "")
        write(self.game / "EasyAntiCheat/EasyAntiCheat_EOS_Setup.exe")
        self.assertEqual(mods.status(self.entry)["anti_cheat"], "Easy Anti-Cheat")

    def test_install_switch_remove(self):
        self.mono()
        write(self.game / "changelog.txt", "the game's own")
        self.assertIsNone(self.overrides())
        self.install()
        self.assertTrue((self.game / "BepInEx/core/x.dll").is_file())
        self.assertEqual((self.game / "changelog.txt").read_text(), "the game's own")
        self.assertEqual(self.overrides(), "winhttp=n,b")
        mods.switch(self.entry, False)
        self.assertEqual(self.overrides(), "winhttp=b")
        mods.add(self.entry, self.zip("Trees.zip", "Trees.dll"))
        mods.remove(self.entry)
        self.assertFalse((self.game / "winhttp.dll").exists())
        self.assertTrue((self.game / "BepInEx/plugins/Trees/Trees.dll").is_file())  # it's the user's
        self.assertIsNone(self.overrides())
        self.assertEqual(sorted(p.name for p in self.game.iterdir()), ["BepInEx", "Valley.exe", "Valley_Data", "changelog.txt"])

    def test_other_overrides_are_kept(self):
        for before, after in (("", "winhttp=n,b"), ("dxgi=n;d3d11=", "dxgi=n;d3d11=;winhttp=n,b"),
                              ("winhttp,dxgi=b", "dxgi=b;winhttp=n,b"), ("WinHTTP.dll=b", "winhttp=n,b")):
            self.assertEqual(core.dll_override(before, "winhttp", "n,b"), after)

    def test_files_of_others_are_not_overwritten(self):
        self.mono()
        write(self.game / "winhttp.dll", "another tool")
        with self.assertRaisesRegex(RuntimeError, "already there"):
            self.install()
        self.assertEqual((self.game / "winhttp.dll").read_text(), "another tool")
        self.assertFalse((self.game / "BepInEx").exists())

    def test_damaged_download(self):
        self.mono()
        with mock.patch.object(core, "http_open", return_value=io.BytesIO(b"not it")), self.assertRaisesRegex(RuntimeError, "damaged"):
            mods.install(self.entry)
        self.assertEqual(mods.status(self.entry)["installed"], False)

    def test_set_up_by_hand_or_broken(self):
        self.mono()
        self.install()
        self.cli("hook", "custom", str(self.game / "Valley.exe"), "--title", "Valley", "--appid", "umu-default")
        self.assertTrue(core.load_library()[self.entry.key].mods)  # adding it again keeps this
        with core.edit_library() as library:
            library[self.entry.key].mods = {}
        self.entry = core.load_library()[self.entry.key]
        self.assertTrue(mods.status(self.entry)["found"])
        mods.install(self.entry)  # nothing to download
        self.assertTrue(mods.status(self.entry)["installed"])
        (self.game / "winhttp.dll").unlink()
        self.assertTrue(mods.status(self.entry)["broken"])
        self.install()
        self.assertTrue(mods.status(self.entry)["installed"])

    def test_game_update_is_noticed(self):
        self.mono()
        self.install()
        self.assertFalse(mods.status(self.entry)["updated"])
        write(self.game / "Valley_Data/Managed/Assembly-CSharp.dll", "newer")
        self.assertTrue(mods.status(self.entry)["updated"])
        mods.seen_update(self.entry)
        self.assertFalse(mods.status(self.entry)["updated"])

    def test_bepinex_mods(self):
        self.mono()
        self.install()
        plugins = self.game / "BepInEx/plugins"
        mods.add(self.entry, self.zip("Ann-Trees-1.2.0.zip", "manifest.json", "icon.png", "plugins/Trees.dll", "config/trees.cfg"))
        self.assertTrue((plugins / "Ann-Trees/Trees.dll").is_file())
        write(self.game / "BepInEx/config/trees.cfg", "mine")
        mods.add(self.entry, self.zip("Ann-Trees-1.3.0.zip", "Trees2.dll", "config/trees.cfg"))  # replaces 1.2.0
        self.assertEqual([p.name for p in plugins.iterdir()], ["Ann-Trees"])
        self.assertFalse((plugins / "Ann-Trees/Trees.dll").exists())
        mods.add(self.entry, self.zip("Birds-12-1-0-1700000000.zip", "BepInEx/Plugins/birds.dll", "BepInEx/config/trees.cfg", "BepInEx/core/x.dll", "winhttp.dll"))
        self.assertEqual((self.game / "BepInEx/config/trees.cfg").read_text(), "mine")
        self.assertEqual((self.game / "BepInEx/core/x.dll").read_text(), "loader")
        self.assertEqual((self.game / "winhttp.dll").read_text(), "loader")
        mods.add(self.entry, write(HOME / "Downloads/Fish.dll"))
        self.assertEqual(self.names(), [("Ann-Trees", True), ("birds", True), ("Fish", True)])
        mods.switch_mod(self.entry, 0, "birds", False)
        self.assertFalse((plugins / "birds.dll").exists())
        self.assertIn(("birds", False), self.names())
        mods.switch_mod(self.entry, 0, "birds", True)
        self.assertTrue((plugins / "birds.dll").is_file())
        mods.delete_mod(self.entry, 0, "Ann-Trees", True)
        self.assertEqual(self.names(), [("birds", True), ("Fish", True)])

    def test_melonloader_mods(self):
        self.il2cpp()
        self.install()
        mods.add(self.entry, self.zip("Loose.zip", "readme.txt", "inner/Loose.dll"))
        mods.add(self.entry, self.zip("Laid.zip", "Mods/Laid.dll", "UserLibs/lib.dll", "MelonLoader/net6/x.dll"))
        self.assertEqual(self.names(), [("Laid", True), ("Loose", True)])
        self.assertTrue((self.game / "UserLibs/lib.dll").is_file())
        self.assertFalse((self.game / "MelonLoader/net6").exists())

    def test_ue4ss_mods(self):
        self.unreal()
        self.install()
        self.assertEqual(self.names(), [])  # not the ones that come with it
        self.assertEqual(self.overrides(), "dwmapi=n,b")
        paks = self.game / "Valley/Content/Paks"
        mods.add(self.entry, self.zip("Fly.zip", "ue4ss/Mods/Fly/Scripts/main.lua", "ue4ss/Mods/Keybinds/Scripts/main.lua"))
        self.assertTrue((self.win64 / "Mods/Fly/enabled.txt").is_file())
        self.assertEqual((self.win64 / "Mods/Keybinds/x.dll").read_text(), "loader")
        mods.add(self.entry, self.zip("Map.zip", "LogicMods/Map.pak", "LogicMods/Map.ucas"))
        for ext in ("pak", "utoc", "txt"):
            write(HOME / f"Downloads/Skin_P.{ext}")
        mods.add(self.entry, HOME / "Downloads/Skin_P.pak")
        self.assertEqual(sorted(p.name for p in (paks / "~mods").iterdir()), ["Skin_P.pak", "Skin_P.utoc"])
        self.assertEqual(self.names(), [("Fly", True), ("Map", True), ("Skin_P", True)])
        mods.switch_mod(self.entry, 2, "Map", False)
        self.assertEqual(sorted(str(p.relative_to(paks)) for p in paks.rglob("*.*")), ["~mods/Skin_P.pak", "~mods/Skin_P.utoc"])
        self.assertIn(("Map", False), self.names())

    def test_bad_files(self):
        self.mono()
        with self.assertRaisesRegex(RuntimeError, "Install mod support first"):
            mods.add(self.entry, self.zip("a.zip", "a.dll"))
        self.install()
        files = ((self.zip("b.zip", "../../evil.dll"), "unsafe"), (self.zip("c.zip", "..\\evil.dll"), "unsafe"),
                 (self.zip("d.zip", "readme.txt"), "doesn't look like"), (write(HOME / "Downloads/e.zip", "nonsense"), "Couldn't open"))
        before = sorted(HOME.rglob("*"))
        for path, problem in files:
            with self.assertRaisesRegex(RuntimeError, problem):
                mods.add(self.entry, path)
        self.assertEqual(sorted(HOME.rglob("*")), before)
        for name in ("../core/x", "../../Valley"):
            with self.assertRaisesRegex(RuntimeError, "isn't there"):
                mods.delete_mod(self.entry, 0, name, True)

    def test_not_while_the_game_runs(self):
        self.mono()
        self.install()
        with mock.patch.object(uninstall, "is_running", return_value=True), self.assertRaisesRegex(RuntimeError, "is running"):
            mods.remove(self.entry)

    def test_requests_from_the_page(self):
        self.mono()
        self.install()
        mods.add(self.entry, self.zip("Trees.zip", "Trees.dll"))
        key = self.entry.key
        reply = app.api_change_mods({"key": key, "action": "switch-mod", "place": 0, "name": "Trees", "on": False})
        self.assertEqual((reply["mods"], reply["message"]), ([{"place": 0, "name": "Trees", "on": False}], "Trees is off."))
        self.assertFalse(app.api_change_mods({"key": key, "action": "switch", "on": False})["on"])
        with self.assertRaises(ValueError):
            app.api_change_mods({"key": key, "action": "other"})
        self.assertEqual(app.api_browse({"path": str(HOME / "Downloads"), "kind": "mods"})["files"], ["Trees.zip"])


REG = """WINE REGISTRY Version 2
;; All keys relative to REGISTRY\\\\User

[Control Panel\\\\Colors] 1
"a"="b"

[Software\\\\Ann\\\\Valley] 2
"level"=dword:%s

[Software\\\\Wine\\\\Fonts] 3
"x"="%s"

"""


class SaveTests(Base):
    def setUp(self):
        super().setUp()
        self.game = HOME / "Games/Valley"
        self.cli("hook", "custom", str(write(self.game / "Valley.exe")), "--title", "Valley", "--appid", "umu-default")
        (self.entry,) = core.load_library().values()
        self.prefix = Path(self.entry.prefix_path)
        self.user = self.prefix / "drive_c/users/steamuser"

    def play_once(self, level="00000001"):
        write(self.user / "Documents/My Games/Valley/slot1.sav", f"level {level}")
        write(self.prefix / "user.reg", REG % (level, "w" + level))

    def reload(self):
        self.entry = core.load_library()[self.entry.key]
        return self.entry

    def kinds(self):
        return [b["kind"] for b in saves.status(self.entry)["backups"]]

    def newest(self):
        return saves.status(self.entry)["backups"][0]["id"]

    def files(self):
        return {str(p.relative_to(HOME)): p.read_bytes() for p in HOME.rglob("*") if p.is_file() and saves.folder(self.entry) not in p.parents and ".config" not in p.parts}

    def test_what_belongs_to_the_game(self):
        self.assertEqual(saves.status(self.entry)["includes"], [])
        self.play_once()
        write(self.user / "AppData/LocalLow/Ann/Valley/data.json")
        for junk in ("AppData/Local/Temp/x", "AppData/Local/Microsoft/x", "AppData/Local/Valley/Cache/x", "AppData/Local/Valley/run.log"):
            write(self.user / junk)
        write(HOME / "private/secret")
        (self.user / "Pictures").symlink_to(HOME / "private")
        (self.user / "link").symlink_to(HOME / "private/secret")
        data = saves.collect(self.entry)
        self.assertEqual(sorted(data.files), ["users/steamuser/AppData/LocalLow/Ann/Valley/data.json", "users/steamuser/Documents/My Games/Valley/slot1.sav"])
        self.assertTrue(data.registry.startswith("[Software") and "level" in data.registry and "Fonts" not in data.registry)
        self.assertEqual(saves.status(self.entry)["includes"], ["AppData/LocalLow/Ann/Valley", "Documents/My Games/Valley", "The game's registry settings"])

    def test_back_up_and_restore(self):
        with self.assertRaisesRegex(RuntimeError, "No saves were found"):
            saves.back_up_now(self.entry)
        self.play_once()
        write(self.user / "Downloads/other.log")  # never backed up, so never deleted
        slot = self.user / "Documents/My Games/Valley/slot1.sav"
        os.utime(slot, ns=(10**18 + 7, 10**18 + 7))
        saves.back_up_now(self.entry)
        self.assertIn("already", saves.back_up_now(self.entry))
        first, before = self.newest(), self.files()
        self.play_once("00000009")
        write(self.user / "Documents/My Games/Valley/slot2.sav", "later")
        later = self.files()
        saves.restore(self.entry, first)
        after = self.files()
        self.assertIn(b"w00000009", after.pop(str((self.prefix / "user.reg").relative_to(HOME))))  # Wine's own part stays
        before.pop(str((self.prefix / "user.reg").relative_to(HOME)))
        self.assertEqual(after, before)
        self.assertEqual(slot.stat().st_mtime_ns, 10**18 + 7)
        self.assertIn("dword:00000001", (self.prefix / "user.reg").read_text())
        self.assertEqual(self.kinds(), ["restore", "manual"])
        self.assertIsNot(saves.back_up(self.entry, "play"), True)  # same as the first
        saves.restore(self.entry, self.newest())  # and back again
        now = self.files()
        reg = str((self.prefix / "user.reg").relative_to(HOME))
        self.assertEqual(sorted(now.pop(reg).split(b"\n")), sorted(later.pop(reg).split(b"\n")))
        self.assertEqual(now, later)

    def test_playing(self):
        fake_tool("umu-run", """
import time
user = Path(os.environ["WINEPREFIX"]) / "drive_c/users/steamuser"
user.mkdir(parents=True, exist_ok=True)
n = len(list(user.glob("*.sav")))
(user / f"{n}.sav").write_text(str(n))
Path("GAME.SAV").write_text(str(n)); Path("debug.log").write_text("x"); Path("patch.pak").write_text("x")
""")
        write(self.game / "readme.txt")
        os.utime(self.game / "readme.txt", (1, 1))
        self.cli("launch", self.entry.key)
        self.assertEqual(self.kinds(), [])  # off unless asked for
        saves.configure(self.entry, True, 3)
        self.cli("launch", self.entry.key)
        self.reload()
        self.assertEqual(self.entry.backups["files"], ["game/GAME.SAV"])
        self.assertEqual(self.kinds(), ["play", "missed"])
        for _ in range(4):
            self.cli("launch", self.entry.key)
        self.assertEqual(self.kinds(), ["play"] * 3)
        saves.restore(self.entry, saves.status(self.entry)["backups"][-1]["id"])
        self.assertEqual((self.game / "GAME.SAV").read_text(), "3")
        self.assertEqual(sorted(p.name for p in self.user.iterdir()), ["0.sav", "1.sav", "2.sav", "3.sav"])
        self.assertTrue((self.game / "patch.pak").exists())

    def test_stopped_by_steam(self):
        fake_tool("umu-run", """
import time
user = Path(os.environ["WINEPREFIX"]) / "drive_c/users/steamuser"
user.mkdir(parents=True)
(user / "a.sav").write_text("x"); time.sleep(30)
""")
        saves.configure(self.entry, True, 3)
        proc = subprocess.Popen([sys.executable, str(ROOT / "dummylauncher.py"), "launch", self.entry.key])
        deadline = time.time() + 10
        while time.time() < deadline and not (self.user / "a.sav").exists():
            time.sleep(0.05)
        proc.terminate()
        proc.wait(15)
        self.assertEqual(self.kinds(), ["play"])

    def test_problems_do_not_stop_the_game(self):
        fake_tool("umu-run", '(HOME / "played").write_text("")')
        self.play_once()
        saves.configure(self.entry, True, 3)
        core.update_config({"backup_folder": str(write(HOME / "a-file") / "sub")})
        self.cli("launch", self.entry.key)
        self.assertTrue((HOME / "played").exists())
        self.assertTrue(saves.status(self.reload())["problem"])
        core.update_config({"backup_folder": ""})
        self.cli("launch", self.entry.key)
        self.assertEqual(saves.status(self.reload())["problem"], "")

    def test_shared_windows_folder(self):
        self.play_once()
        self.cli("hook", "custom", str(write(HOME / "Games/B/B.exe")), "--title", "B", "--appid", "umu-default")
        with core.edit_library() as library:
            library["none:B"].prefix_path = self.entry.prefix_path
        self.assertEqual(saves.collect(self.entry), saves.Data({}, ""))  # can't tell whose they are
        start = time.time() - 1
        write(self.user / "Documents/mine.sav")
        os.utime(self.user / "Documents/My Games/Valley/slot1.sav", (1, 1))
        saves.after_play(self.entry, start)
        self.reload()
        self.assertEqual(list(saves.collect(self.entry).files), ["users/steamuser/Documents/mine.sav"])
        write(self.user / "Documents/of-b.sav")
        saves.restore(self.entry, self.newest())
        self.assertTrue((self.user / "Documents/of-b.sav").exists())

    def test_folder_chosen_by_the_user(self):
        folder = self.game / "Save Data"
        write(folder / "one", "1")
        for bad in (HOME, HOME.parent, Path("/"), Path("/etc/ssl"), HOME / "nowhere", core.DATA_DIR):
            with self.assertRaises(RuntimeError, msg=bad):
                saves.add_folder(self.entry, str(bad))
        saves.add_folder(self.entry, str(folder))
        saves.back_up_now(self.entry)
        write(folder / "two", "2")
        write(folder / "one", "changed")
        backup = self.newest()
        saves.remove_folder(self.entry, str(folder))
        with self.assertRaisesRegex(RuntimeError, "Add that folder first"):
            saves.restore(self.entry, backup)
        saves.add_folder(self.entry, str(folder))
        saves.restore(self.entry, backup)
        self.assertEqual({p.name: p.read_text() for p in folder.iterdir()}, {"one": "1"})

    def test_bad_backups_change_nothing(self):
        self.play_once()
        saves.back_up_now(self.entry)
        good = saves._list(self.entry)[0][0]
        info = saves._info(good)
        self.play_once("00000002")

        def forge(name, files):
            with zipfile.ZipFile(good.with_name(name), "w") as z:
                z.writestr("backup.json", json.dumps({**info, "files": files}))
                for file in files:
                    z.writestr(file, "evil")
            return name[:-4]

        write(HOME / "elsewhere/x")
        (self.user / "Out").symlink_to(HOME / "elsewhere")
        before = self.files()
        for name in ("users/../../../evil", "game/../evil", "users//etc/evil", "users/steamuser/Out/x", "folder0/x", "other/x"):
            with self.assertRaises((RuntimeError, IndexError), msg=name):
                saves.restore(self.entry, forge("x.zip", {name: [4, 1]}))
        data = bytearray(good.read_bytes())
        at = data.index(b"slot1.sav", data.index(b"PK\x03\x04", 10)) + 12
        data[at] ^= 255
        good.with_name("y.zip").write_bytes(data)
        with self.assertRaisesRegex(RuntimeError, "can't be read"):
            saves.restore(self.entry, "y")
        write(good.with_name("z.zip"), "nonsense")
        for missing in ("z", "../x", "gone"):
            with self.assertRaisesRegex(RuntimeError, "isn't there"):
                saves.restore(self.entry, missing)
        self.assertEqual(self.files(), before)
        with mock.patch.object(uninstall, "is_running", return_value=True), self.assertRaisesRegex(RuntimeError, "is running"):
            saves.restore(self.entry, good.stem)

    def test_own_backups_are_not_tidied_up(self):
        for n in range(6):
            self.play_once(f"0000000{n}")
            saves.back_up(self.entry, "manual" if n < 2 else "mods")
        self.assertEqual(self.kinds(), ["mods"] * 3 + ["manual"] * 2)
        app.api_change_saves({"key": self.entry.key, "action": "delete", "id": self.newest()})
        self.assertEqual(len(self.kinds()), 4)

    def test_after_uninstalling(self):
        self.play_once()
        saves.back_up_now(self.entry)
        shutil.rmtree(self.prefix)
        self.assertEqual(self.kinds(), ["manual"])
        with self.assertRaisesRegex(RuntimeError, "Start the game once"):
            saves.restore(self.entry, self.newest())
        self.play_once("00000000")
        saves.restore(self.entry, self.newest())
        self.assertIn("00000001", (self.user / "Documents/My Games/Valley/slot1.sav").read_text())

    def test_requests_from_the_page(self):
        self.play_once()
        key = self.entry.key
        reply = app.api_change_saves({"key": key, "action": "set", "on": True, "keep": 5})
        self.assertEqual((reply["on"], reply["keep"]), (True, 5))
        self.assertEqual(len(app.api_change_saves({"key": key, "action": "now"})["backups"]), 1)
        for bad in ({"action": "set", "keep": 0}, {"action": "other"}):
            with self.assertRaises(ValueError):
                app.api_change_saves({"key": key, **bad})
        self.cli("hook", "custom", str(self.game / "Valley.exe"), "--title", "Valley", "--appid", "umu-default")
        self.assertTrue(core.load_library()[key].backups["on"])  # adding it again keeps this


class BackupTests(Base):
    def setUp(self):
        super().setUp()
        import dummylauncher_backup
        self.backup = dummylauncher_backup

    def game(self, name="Portal", root="Games", **more):
        folder = HOME / root / name
        write(folder / "game.exe")
        entry = core.GameEntry(f"none:{name}", "none", name, name, str(folder), str(folder / "game.exe"), str(HOME / "pfx" / name), **more)
        with core.edit_library() as library:
            library[entry.key] = entry
        return entry

    def test_there_and_back(self):
        core.update_config({"install_root": str(HOME / "Games"), "steamgriddb_api_key": "sgdb-secret", "post_install_hook": "touch /x"})
        core.save_override("none", None, "Portal", "umu-400")
        kept = self.game(controller={"output_mode": "xbox"}, installed_here=True, launch_args=["-windowed"], extra_env={"A": "env-secret"})
        self.game("Elsewhere", root="Other", installed_here=True)
        gone = self.game("Gone")
        path = self.backup.export(HOME / "Documents")
        for secret in ("sgdb-secret", "touch /x", "env-secret"):
            self.assertNotIn(secret, path.read_text())
        shutil.rmtree(gone.install_dir)
        core.save_user_json(core.LIBRARY_PATH, {})
        core.save_user_json(core.OVERRIDES_PATH, {"title:other": 5})
        core.save_user_json(core.CONFIG_PATH, {"steamgriddb_api_key": "mine"})
        message = self.backup.load(path)
        self.assertIn("Added 2 games", message)
        self.assertIn("1 game is not on this computer", message)
        library = core.load_library()
        self.assertEqual(set(library), {"none:Portal", "none:Elsewhere"})
        self.assertEqual((library[kept.key].controller, library[kept.key].launch_args, library[kept.key].installed_here), ({"output_mode": "xbox"}, ["-windowed"], True))
        self.assertFalse(library["none:Elsewhere"].installed_here)  # so that it can't be deleted from here
        self.assertEqual(len(core.load_user_json(core.OVERRIDES_PATH)), 2)
        self.assertEqual((core.load_config()["install_root"], core.load_config()["steamgriddb_api_key"]), (str(HOME / "Games"), "mine"))

    def test_odd_files(self):
        path = write(HOME / "x.json", "{broken")
        for content in ("{broken", "[]", '{"app": "DummyDeck"}'):
            path.write_text(content)
            with self.assertRaises(RuntimeError):
                self.backup.load(path)
        path.write_text(json.dumps({"app": "DummyLauncher", "settings": {"post_install_hook": "x", "install_root": 5}, "matches": [], "games": {
            "a": 1, "b": {"key": "b"}, "c": {"key": "other"}}}))
        self.backup.load(path)
        self.assertFalse(core.load_config()["post_install_hook"])
        self.assertEqual(core.load_library(), {})


class PageTest(Base):
    def test_the_page_knows_when_a_game_runs(self):  # it ignores the controller then
        self.assertFalse(app.api_exits({})["playing"])
        entry = core.GameEntry("none:Portal", "none", "Portal", "Portal", "/x", "/x/a.exe", "/p")
        with core.mark_running(entry):
            self.assertTrue(app.api_exits({})["playing"])
        self.assertFalse(app.api_exits({})["playing"])
        write(core.RUNNING_DIR / "1.json", json.dumps({"key": "a", "pid": 999999999, "started": None}))
        self.assertFalse(app.api_exits({})["playing"])

    def test_everything_is_filled_in(self):
        self.assertEqual(re.findall(r"__PAD_\w+__", app.APP_HTML), [])

    def test_browse(self):
        for name in ("sub/x", "game.EXE", "setup.msi", "notes.txt", ".hidden/x"):
            write(HOME / "pick" / name)
        result = app.api_browse({"path": str(HOME / "pick/game.EXE")})  # a file opens its folder
        self.assertEqual((result["path"], result["folders"], result["files"]), (str(HOME / "pick"), ["sub"], ["game.EXE", "setup.msi"]))
        self.assertIn(".hidden", app.api_browse({"path": str(HOME / "pick"), "hidden": True})["folders"])
        self.assertEqual(app.api_browse({"path": str(HOME / "gone/deeper")})["path"], str(HOME))

    def test_every_button_works(self):
        used = set(re.findall(r'data-act="(\w+)"', app.APP_HTML)) | set(re.findall(r"\b(?:act|button)\('(\w+)'", app.APP_HTML))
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
