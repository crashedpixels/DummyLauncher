#!/usr/bin/env python3
"""
dummylauncher - Install, hook and launch storefront games on Linux with the right
Proton / GE-Proton fixes. Command-line companion to dummylauncher_app.py; both
share dummylauncher_core.py and the same library.
"""

from __future__ import annotations

import argparse
import json
import signal
import subprocess
import sys
import time
from pathlib import Path
from typing import List, Optional

import dummylauncher_art as art
import dummylauncher_accounts as accounts
import dummylauncher_controller as controller
import dummylauncher_core as core
import dummylauncher_downloads as downloads
import dummylauncher_saves as saves
import dummylauncher_steam as steam
import dummylauncher_uninstall as uninstall

SHOWN_ENV = (
    "WINEPREFIX", "STEAM_COMPAT_DATA_PATH", "GAMEID", "UMU_ID", "SteamAppId", "STEAM_COMPAT_APP_ID",
    "STEAM_COMPAT_CLIENT_INSTALL_PATH", "STORE", "PROTONPATH", "PROTONFIXES_DISABLE",
)


def print_run(run: core.RunSpec) -> None:
    print("[dry-run] env:", json.dumps({k: run.env[k] for k in SHOWN_ENV if k in run.env}, indent=2))
    print(f"[dry-run] cmd: {core.quote_cmd(run.cmd)}")


def prompt_candidate(candidates: List[core.MatchCandidate]) -> Optional[core.MatchCandidate]:
    if not candidates:
        return None
    print("\nSteamID match candidates:")
    for idx, c in enumerate(candidates, start=1):
        print(f"  [{idx}] {c.name}  ({c.umu_id}, score {c.score:.2f}, {c.source})")
    print("  [0] Leave unmatched")
    default = "1" if core.auto_choose(candidates) else "0"
    while True:
        choice = input(f"Select candidate [{default}]: ").strip() or default
        if choice.isdigit() and int(choice) <= len(candidates):
            return candidates[int(choice) - 1] if int(choice) else None
        print(f"Enter a number from 0 to {len(candidates)}.")


def find_entry(key: str) -> core.GameEntry:
    library = core.load_library()
    if key in library:
        return library[key]
    matches = [e for e in library.values() if e.store_id == key or e.title.lower() == key.lower()]
    if len(matches) == 1:
        return matches[0]
    if matches:
        raise RuntimeError(f"'{key}' matches several games: {', '.join(e.key for e in matches)}")
    raise RuntimeError(f"Game '{key}' not found. Run 'dummylauncher.py list' to see registered games.")


def register(args: argparse.Namespace, cfg: dict, store: str, store_id: str, title: str,
             install_dir: Path, exe: Path, matcher: Optional[core.SteamIDMatcher] = None) -> None:
    entry = core.make_entry(
        store, store_id, title, install_dir, exe, cfg,
        game_id=getattr(args, "appid", None),
        requested_proton=getattr(args, "proton", None),
        allow_network=not args.offline,
        choose=prompt_candidate if getattr(args, "interactive", False) else core.auto_choose,
        matcher=matcher,
    )
    if args.dry_run:
        if args.init_prefix:
            print_run(core.prefix_init_run(entry, cfg))
        if core.post_install_hook_cmd(cfg):
            print(f"[dry-run] post-install hook: {core.quote_cmd(core.post_install_hook_cmd(cfg))}")
    else:
        core.save_entry(entry)
        if args.init_prefix:
            print(f"Initializing Proton prefix {entry.prefix_path} ...")
            try:
                if not core.initialize_prefix(entry, cfg):
                    core.warn("prefix initialization reported an error; see the output above")
            except (RuntimeError, OSError) as exc:
                core.warn(f"prefix not initialized: {exc}")
        core.run_post_install_hook(entry, cfg)
    print(
        f"{'Would register' if args.dry_run else 'Registered'} '{entry.title}' [{entry.key}] -> "
        f"UMU_ID={entry.umu_id or 'unmatched'}, source={entry.match_source or 'none'}, "
        f"proton={Path(entry.proton_path).name if entry.proton_path else 'auto'}"
    )


# ---------------------------------------------------------------------------
# Commands
# ---------------------------------------------------------------------------

def cmd_doctor(args: argparse.Namespace) -> int:
    cfg = core.load_config()
    print("Storefront & runtime tools:")
    for name in cfg["binaries"]:
        print(f"  {name:16s}: {core.find_tool(cfg, name)[1] or 'NOT FOUND'}")
    print("\nSigned in:")
    for store in accounts.ACCOUNTS:
        print(f"  {store:16s}: {'yes' if core.is_signed_in(store, cfg) else 'no'}")
    steam_path = core.find_steam_path(cfg.get("steam_path"))
    print(f"\nSteam path      : {steam_path or 'NOT FOUND'}")
    print(f"UMU DB cache    : {'present' if core.UMU_DB_CACHE.exists() else 'missing - run update-umu-db'}")
    protons = core.discover_protons(steam_path)
    print(f"\nDetected Proton builds ({len(protons)}), preferred first:")
    for p in protons:
        print(f"  [{p['kind']}] {p['name']} -> {p['path']}")
    return 0


def cmd_login(args: argparse.Namespace) -> int:
    import dummylauncher_app as app
    try:
        import dummylauncher_window as window
    except ImportError as exc:
        raise RuntimeError(f"Signing in needs PySide6 ({exc}). Use the AppImage, or run: pip install -r requirements.txt") from exc
    store = core.canonical_store(args.store)
    name = app.STOREFRONT_MAP[store]["name"]
    window.sign_in_once(lambda: accounts.sign_in(store, name, core.load_config()))
    print(f"Signed in to {name}.")
    return 0


def cmd_client(args: argparse.Namespace) -> int:
    import dummylauncher_app as app
    return app.run_client(app.STOREFRONT_MAP[core.canonical_store(args.store)], args.extra_args)


def cmd_setup_client(args: argparse.Namespace) -> int:
    import dummylauncher_app as app
    app.set_up_client(app.STOREFRONT_MAP[core.canonical_store(args.store)])
    return 0


def cmd_match(args: argparse.Namespace) -> int:
    candidates = core.SteamIDMatcher().match(
        args.title, store=args.store, store_id=args.store_id, allow_network=not args.offline
    )
    if not candidates:
        print(f"No match found for '{args.title}'.")
        return 1
    if args.interactive:
        chosen = prompt_candidate(candidates)
        if chosen:
            key, umu_id = core.save_override(args.store, args.store_id, args.title, chosen.umu_id)
            print(f"Saved override {key} -> {umu_id}")
        return 0
    for idx, c in enumerate(candidates, start=1):
        note = "" if c.score >= core.MIN_AUTO_SCORE else "  (too weak to apply automatically)"
        print(f"  [{idx}] {c.name} | {c.umu_id} | score={c.score:.2f} | {c.source}{note}")
    return 0


def cmd_update_umu_db(args: argparse.Namespace) -> int:
    print(f"Updated {core.UMU_DB_CACHE} ({core.SteamIDMatcher().update_umu_db()} entries).")
    return 0


def cmd_install(args: argparse.Namespace) -> int:
    cfg = core.load_config()
    store = core.canonical_store(args.store)
    root = Path(args.install_root or cfg["install_root"]).expanduser().absolute()
    if args.dry_run:
        if store in core.DIRECT_STORES:
            target = root
            print(f"[dry-run] would download {args.app_id} from {store}")
        else:
            cmd, target = core.install_command(store, args.app_id, root, cfg)
            print(f"[dry-run] {core.quote_cmd(cmd)}")
        result = core.Installed(target, target / "game.exe", None)
    else:
        install = downloads.install if store in core.DIRECT_STORES else core.install_game
        result = install(store, args.app_id, root, cfg)
    if not result.exe:
        print(f"Installed to {result.install_dir}, but the game's .exe wasn't found. Use Add a Game to choose it.")
        return 1
    register(args, cfg, store, args.app_id, args.title or result.title or args.app_id, result.install_dir, result.exe)
    if args.dry_run:
        print("[dry-run] would add the game to Steam")
    else:
        key = core.game_key(store, args.app_id)
        with core.edit_library() as library:
            library[key].installed_here = True
            if args.backups:
                library[key].backups = {**library[key].backups, "on": True, "keep": saves.check_keep(args.backups)}
        if not args.offline:
            print("Getting art...")
            art.pull_and_save(core.load_library()[key], cfg)
        try:
            print(steam.add_to_steam(key))
        except (RuntimeError, OSError) as exc:
            core.warn(f"installed, but not added to Steam: {exc}")
    return 0


def cmd_uninstall(args: argparse.Namespace) -> int:
    print(uninstall.uninstall(find_entry(args.key), core.load_config(), args.delete_saves))
    return 0


def cmd_hook(args: argparse.Namespace) -> int:
    install_dir, exe = core.resolve_target(args.target)
    register(args, core.load_config(), args.store, args.store_id or core.safe_slug(args.title),
             args.title, install_dir, exe)
    return 0


def cmd_launch(args: argparse.Namespace) -> int:
    entry = find_entry(args.key)
    cfg = core.load_config()
    signed = core.epic_launch_args(entry.store_id, cfg) if entry.store == "egs" and not args.dry_run else []
    run = core.game_run(entry, cfg, [*args.extra_args, *signed], disable_fixes=args.disable_fixes)
    if args.dry_run:
        print_run(run)
        return 0
    Path(entry.prefix_path).mkdir(parents=True, exist_ok=True)
    if not entry.backups.get("on"):
        with core.mark_running(entry), controller.settings_for(entry):
            return subprocess.run(run.cmd, env=run.env, cwd=run.cwd, check=False).returncode
    saves.before_play(entry)
    start = time.time()
    with core.mark_running(entry), controller.settings_for(entry):
        code = run_until_closed(run)
    saves.after_play(entry, start)
    return code


def run_until_closed(run: core.RunSpec) -> int:
    """Run a game. If Steam asks us to stop, the game is stopped, and we live on to back up its saves."""
    proc = subprocess.Popen(run.cmd, env=run.env, cwd=run.cwd)
    old = signal.signal(signal.SIGTERM, lambda *_: proc.terminate())
    try:
        return proc.wait()
    finally:
        signal.signal(signal.SIGTERM, old)


def cmd_list(args: argparse.Namespace) -> int:
    library = core.load_library()
    if not library:
        print("No hooked games registered yet.")
    for e in library.values():
        proton = Path(e.proton_path).name if e.proton_path else "auto"
        print(f"{e.key:30s} | {e.title:30s} | {e.umu_id or 'unmatched':18s} | {proton}")
    return 0


def cmd_scan_heroic(args: argparse.Namespace) -> int:
    cfg = core.load_config()
    found = core.scan_heroic_installed()
    if not found:
        print("No installed Heroic Games Launcher titles found.")
        return 0
    known = core.load_library()
    matcher = core.SteamIDMatcher()
    for item in found:
        if core.game_key(item["store"], item["store_id"]) in known:
            print(f"  Already registered: {item['title']}")
        elif not item["executable"]:
            print(f"  Skipping '{item['title']}' ({item['store']}): no Windows executable found.")
        else:
            register(args, cfg, item["store"], item["store_id"], item["title"],
                     Path(item["install_dir"]), Path(item["executable"]), matcher)
    return 0


def cmd_override(args: argparse.Namespace) -> int:
    key, umu_id = core.save_override(args.store, args.store_id, "", args.game_id)
    print(f"Saved override {key} -> {umu_id}")
    return 0


def cmd_init_fix(args: argparse.Namespace) -> int:
    print(f"Local ProtonFixes stub ready at: {core.write_localfix_stub(find_entry(args.key))}")
    return 0


def cmd_export_desktop(args: argparse.Namespace) -> int:
    print(f"Exported desktop entry: {core.export_desktop_entry(find_entry(args.key))}")
    return 0


# ---------------------------------------------------------------------------
# Argument parser
# ---------------------------------------------------------------------------

def add_register_options(p: argparse.ArgumentParser) -> None:
    p.add_argument("--appid", default=None, help="Steam AppID or UMU_ID to use (skips matching).")
    p.add_argument("--proton", default=None, help="Path or name fragment of Proton / GE-Proton.")
    p.add_argument("--interactive", action="store_true", help="Pick the match yourself.")
    add_common_options(p)


def add_common_options(p: argparse.ArgumentParser) -> None:
    p.add_argument("--init-prefix", action="store_true", help="Create the prefix and run its fixes now.")
    p.add_argument("--offline", action="store_true", help="Don't use the network for matching.")
    p.add_argument("--dry-run", action="store_true", help="Show what would happen without doing it.")


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="dummylauncher.py",
        description="Install and launch Epic/GOG/Amazon/itch.io and other games with Proton & GE-Proton fixes.",
    )
    parser.add_argument("--selftest", action="store_true", help="Run the offline test suite and exit.")
    sub = parser.add_subparsers(dest="command")

    def command(name, func, help_text):
        p = sub.add_parser(name, help=help_text)
        p.set_defaults(func=func)
        return p

    command("doctor", cmd_doctor, "Check store tools, logins, umu-run, Steam and Proton builds.")
    command("update-umu-db", cmd_update_umu_db, "Refresh the cached umu-database.csv.")

    p = command("login", cmd_login, "Sign in to a store.")
    p.add_argument("store", choices=sorted(a for a, store in core.STORE_ALIASES.items() if store in accounts.ACCOUNTS))

    p = command("match", cmd_match, "Match a title to a Steam AppID / UMU_ID.")
    p.add_argument("title")
    p.add_argument("--store", default="none", help="Storefront (egs, gog, amazon, itchio, ...).")
    p.add_argument("--store-id", default=None, help="Store-specific codename or app ID.")
    p.add_argument("--interactive", action="store_true", help="Pick a match and save it as an override.")
    p.add_argument("--offline", action="store_true", help="Don't use the network.")

    p = command("install", cmd_install, "Install a game with its store's tool and hook it.")
    p.add_argument("store", choices=sorted(a for a, store in core.STORE_ALIASES.items() if store in core.INSTALLABLE))
    p.add_argument("app_id", help="Store app ID (Epic app name, GOG ID, Amazon product ID, itch.io game number).")
    p.add_argument("--title", default=None, help="Game title used for matching.")
    p.add_argument("--install-root", default=None, help="Override the base install folder.")
    p.add_argument("--backups", type=int, default=0, metavar="N", help="Back up its saves after playing, and keep the last N.")
    add_register_options(p)

    p = command("hook", cmd_hook, "Add an already-installed game.")
    p.add_argument("store", help="Store name (egs, gog, ea, ubisoft, battlenet, custom, ...).")
    p.add_argument("target", help="Path to the game's .exe or install folder.")
    p.add_argument("--title", required=True)
    p.add_argument("--store-id", default=None, help="Store-specific ID or codename.")
    add_register_options(p)

    p = command("launch", cmd_launch, "Launch a hooked game.")
    p.add_argument("key", help="Game key (e.g. egs:borderlands2), store ID, or exact title.")
    p.add_argument("--disable-fixes", action="store_true", help="Set PROTONFIXES_DISABLE=1 for testing.")
    p.add_argument("--dry-run", action="store_true", help="Show the environment and command without launching.")
    p.add_argument("extra_args", nargs="*", help="Arguments for the game, after '--' (launch KEY -- -windowed).")

    clients = sorted(a for a, store in core.STORE_ALIASES.items() if store not in ("none", "itchio", "zoomplatform", "humble"))
    p = command("client", cmd_client, "Open a store's own Windows app.")
    p.add_argument("store", choices=clients)
    p.add_argument("extra_args", nargs="*")
    p = command("setup-client", cmd_setup_client, "Download and install a store's own Windows app.")
    p.add_argument("store", choices=clients)

    p = command("uninstall", cmd_uninstall, "Delete a game installed with this launcher.")
    p.add_argument("key")
    p.add_argument("--delete-saves", action="store_true", help="Also delete its Windows folder, which holds saves and settings.")

    command("list", cmd_list, "List hooked games.")

    p = command("scan-heroic", cmd_scan_heroic, "Import Epic/GOG/Amazon games installed by Heroic.")
    add_common_options(p)

    p = command("override", cmd_override, "Pin a store game ID to a Steam AppID or UMU_ID.")
    p.add_argument("store")
    p.add_argument("store_id")
    p.add_argument("game_id", help="Steam AppID (400) or UMU_ID (umu-starcitizen).")

    p = command("init-fix", cmd_init_fix, "Create a local ProtonFixes file for a game.")
    p.add_argument("key")
    p = command("export-desktop", cmd_export_desktop, "Create an application-menu entry for a game.")
    p.add_argument("key")
    return parser


def run_selftest() -> int:
    tests = Path(__file__).resolve().parent / "tests"
    if not tests.is_dir():
        print("The tests folder isn't included here; run --selftest from the source folder.", file=sys.stderr)
        return 1
    # A separate process, because this one already points at the user's real library.
    return subprocess.run([sys.executable, "-m", "unittest", "discover", "-s", str(tests)], check=False).returncode


def main(argv: Optional[List[str]] = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    if args.selftest:
        return run_selftest()
    if not hasattr(args, "func"):
        parser.print_help()
        return 0
    try:
        steam.move_old_data()
        return args.func(args)
    except subprocess.CalledProcessError as exc:
        core.warn(f"{Path(exc.cmd[0]).name} failed (exit code {exc.returncode})")
    except (RuntimeError, ValueError, OSError, EOFError) as exc:
        core.warn(str(exc) or type(exc).__name__)
    except KeyboardInterrupt:
        return 130
    return 1


if __name__ == "__main__":
    raise SystemExit(main())
