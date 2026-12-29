# DummyLauncher

A Linux launcher for Windows games from Epic, GOG, Amazon, itch.io and other stores. It runs them with Valve Proton or GE-Proton, applies known fixes automatically, and adds them to Steam with artwork.

![Library](screenshots/1-library.png)

![Setup](screenshots/2-stores.png)

The screenshots use sample games with placeholder art.

## Files
- `dummylauncher_app.py` — the app: library, store accounts, stores' Windows apps in their own prefixes, cover art, Heroic import.
- `dummylauncher.py` — command-line tool using the same library.
- `dummylauncher_core.py` — code shared by both. Keep all the `.py` files together.
- `dummylauncher_steam.py` — adds shortcuts and art to Steam.
- `dummylauncher_art.py` — finds and caches game art.
- `dummylauncher_accounts.py` — signs in to stores and lists your games.
- `dummylauncher_downloads.py` — installs from stores that offer plain downloads, and sets up stores' own apps.
- `dummylauncher_uninstall.py` — deletes games it installed.
- `dummylauncher_mods.py` — installs mod loaders and mods.
- `dummylauncher_saves.py` — backs up and restores saves.
- `dummylauncher_jobs.py` — the download queue.
- `dummylauncher_backup.py` — saves your settings to a file and loads them.
- `dummylauncher_ui.py` — the web page, in the colors of SteamOS's Vapor theme.
- `dummylauncher_pad.py` — using that page with a controller.
- `build_appimage.sh` — builds `DummyLauncher-x86_64.AppImage`.
- `tests/` — offline tests.

- `dummylauncher_window.py` — the app's window, and the stores' pages (Qt).
- `bundle_qt.py` — trims Qt for the AppImage.

The AppImage includes everything it needs. From source, the command line needs only Python 3.9+; the window also needs PySide6, and Python 3.10+.

## Running from source
```bash
python3 -m venv .venv && .venv/bin/pip install -r requirements.txt
.venv/bin/python dummylauncher_app.py
```
The interface is a local page shown in the app's own window, and closing the window stops it. Running games are not affected. `--no-window` starts only the local server, for development.

## Command line
```bash
python3 dummylauncher.py doctor
python3 dummylauncher.py login gog
python3 dummylauncher.py install gog 1207658883
python3 dummylauncher.py hook custom ~/Games/Portal --title "Portal"
python3 dummylauncher.py launch none:Portal --dry-run
python3 dummylauncher.py launch none:Portal -- -windowed     # game arguments go after --
python3 dummylauncher.py override none MyGame umu-starcitizen
```

## With a controller
Works in Steam's Game Mode and on the desktop. Move with the D-pad or left stick, scroll with the right stick.

| Button | What it does |
|---|---|
| A | Chooses. On a game: plays or installs it. On a list of choices: goes to the next one |
| B | Goes back, and leaves a store's website |
| X | Opens the menu of the game you're on |
| Y | Goes to the search box. In Game Mode, Steam + X opens the keyboard |
| LB, RB | Switch between Library, Setup and Settings |

DummyLauncher ignores the controller while a game runs. The stores' own websites and sign-in pages still need a mouse, trackpad or touchscreen.

## Backup
**Settings > Backup** saves your settings, game matches and library list to a file, and loads them again. Loading adds the games that are on this computer and leaves the ones already in your library alone. Sign-ins, the SteamGridDB key, saves and mods aren't in the file.

## DummyController
With [DummyController](https://github.com/crashedpixels/DummyPSC) open, each game can use its own controller settings: choose **⋯ → Controller settings** on the game to show it a PlayStation or Xbox controller, or to set a lightbar color. They're set before the game starts and put back when it ends, unless you changed them yourself meanwhile. DummyPSC must use its normal port, 8741.

## DummyDeck
[DummyDeck](https://github.com/crashedpixels/DummyDeck) can start your games from a pad on your phone. Open DummyLauncher once, then turn on **DummyLauncher** in DummyDeck's Integrations. DummyDeck reads `library.json` and `cli.json` (how to run the command line) in `~/.config/dummylauncher`. If you move DummyLauncher, open it once more to update `cli.json`.

While a game runs, however you started it, there is a small file for it in `~/.config/dummylauncher/running`. DummyDeck uses it to light up the game's pad, and to switch page or press a pad when the game starts and ends.

## Stores
Choose a store in the sidebar to browse its website right there. If a store doesn't work inside DummyLauncher, click **Open in web browser**.

Sign in under **Setup > Stores and Accounts**. The store's own page opens in a window, and DummyLauncher keeps only the code, token or session it gets back, never your password. Your games from every store then appear together in the **Library**.

| Store | Shows your games | Installing and playing |
|---|---|---|
| Epic, GOG, Amazon | Yes | In DummyLauncher |
| itch.io, ZOOM Platform, Humble (DRM-free) | Yes | In DummyLauncher. Some games open their own installer |
| Ubisoft Connect, EA, Battle.net | Yes | In the store's own Windows app, which DummyLauncher sets up |
| Rockstar, Riot, Paradox | No, they offer no way to list them | In the store's own Windows app |

Epic's bot check is stricter than most, so its sign-in window uses a second browser engine, WebKitGTK, which is included. If Epic still refuses it, the window offers to sign in with your web browser instead. Because of that separate window, Epic's website under **Stores** has its own sign-in. The other stores share one.

To delete a game, use **⋯ > Uninstall**. Its saves and settings are kept unless you tick the box. Games you added yourself can only be removed from the library; their files stay.

These stores have no official public API for this, so a change on their side can break signing in or listing games until DummyLauncher is updated. How each one works comes from legendary, gogdl, nile, [Heroic](https://github.com/Heroic-Games-Launcher/HeroicGamesLauncher), [Lutris](https://github.com/lutris/lutris) and [Playnite](https://github.com/JosefNemec/PlayniteExtensions).

## Save backups

Off unless you turn them on, when installing a game or later under **⋯ > Saves**. Saves are then backed up each time you stop playing, if they changed.

- **What's included:** the game's files in its Windows user folders, its own registry settings, and small files beside the game that changed while you played with backups on. **What's included** lists them, and you can add a folder.
- **Restoring** puts all of that back as it was, after backing up what's there now.
- Automatic backups are deleted once there are more than you chose to keep. Ones you make yourself stay. Uninstalling a game keeps its backups.
- If a game shares its Windows folder with another, as some imported from Heroic do, only files that changed while you played are included.
- Backups happen only when the game is started by DummyLauncher or its Steam shortcut. They stay on this computer; they aren't synced.

## Mods

**⋯ > Mods** on a game installs the mod loader that fits it, then adds mods and turns them on or off. You download the mods yourself.

| Game made with | Loader | Mods go in |
|---|---|---|
| Unity (Mono) | [BepInEx](https://github.com/BepInEx/BepInEx) 5.4.23.6 | `BepInEx/plugins` |
| Unity (IL2CPP) | [MelonLoader](https://github.com/LavaGang/MelonLoader) 0.7.4 | `Mods` |
| Unreal Engine 4 and 5 | [UE4SS](https://github.com/UE4SS-RE/RE-UE4SS) 3.0.1 | `Mods` beside the game's real program, and `Content/Paks/~mods` or `LogicMods` for `.pak` files |

- Loaders are downloaded from their own GitHub releases when needed and checked against a known SHA-256.
- Mods can be `.zip`, `.dll` or `.pak` files. `.7z` and `.rar` need `bsdtar`.
- Mods that are off are moved to a folder ending in `-off`, or to `Content/Mods-off` for `.pak` files.
- Mods only load when the game is started by DummyLauncher or its Steam shortcut.
- Don't use mods in online games with anti-cheat. You could be banned.

## Steam shortcuts
Games installed through DummyLauncher are added to Steam automatically. **Add DummyLauncher to Steam** in the sidebar does the same for the app itself.

- Steam must be closed while its shortcut list is changed. If it's open, the shortcut waits and is added when you exit Steam with DummyLauncher running.
- Cover, banner, background, logo and icon use the game's art (see below), with a drawn placeholder showing the title for anything missing, the same one as in the library. Art you set yourself in Steam is never replaced.
- **⋯ > Update art** on a game also replaces placeholders on a game that's already in Steam. Restart Steam to see the change.
- They go to the account that last signed in to Steam. The previous list is kept as `shortcuts.vdf.dummylauncher.bak`.
- Shortcuts point at DummyLauncher's current location. If you move it, click the button or install again to update them.
- The Flatpak version of Steam runs in a sandbox and may not be able to start DummyLauncher.

## Game art
Art works without any account or key. For each image, DummyLauncher tries:
1. Steam, if the game is matched to a Steam AppID.
2. The launcher it came from: Epic and Amazon art links saved by `legendary`, `nile` or Heroic.
3. GOG's art database, which covers games from several stores and has icons. This looks games up by their store ID.

Optional: if you prefer SteamGridDB's community art, add a free key under **Settings** (get one at steamgriddb.com, under Preferences > API) and it is tried first. The key is stored in `~/.config/dummylauncher/config.json`; don't share that file.

## What's included
The AppImage needs no other software. It includes these open-source tools:
- [legendary](https://github.com/derrod/legendary) (Epic), [gogdl](https://github.com/Heroic-Games-Launcher/heroic-gogdl) (GOG) and [nile](https://github.com/imLinguin/nile) (Amazon)
- [umu-launcher](https://github.com/Open-Wine-Components/umu-launcher), which runs games with their fixes. It downloads Proton the first time you play a game, unless you already have GE-Proton or Steam's Proton.
- [Barlow](https://github.com/jpt/barlow), the font on placeholder art, under the SIL Open Font License (`fonts/OFL.txt`)
- [WebKitGTK](https://webkitgtk.org), which shows Epic's sign-in page

From source, install the first four yourself; Epic sign-in then uses your web browser. To use a different copy, set its path under `binaries` in `config.json`.

## Where things are
| What | Where |
|---|---|
| Settings, library, overrides (each with a `.bak`) | `~/.config/dummylauncher/` |
| Game prefixes | `~/.local/share/dummylauncher/prefixes/` |
| Windows client prefixes | `~/.local/share/dummylauncher/launcher_prefixes/` |
| Save backups (`.zip` files; you can change this in Settings) | `~/.local/share/dummylauncher/backups/` |
| Logs from the last run and install of each game | `~/.cache/dummylauncher/logs/` |
| Store sign-ins (don't share these) | `~/.config/dummylauncher/accounts/`, `~/.local/share/dummylauncher/sessions/`, `~/.config/legendary/`, `~/.config/nile/` |
| Custom fix files | `~/.config/protonfixes/localfixes/umu-<id>.py` |

`post_install_hook` in `config.json` runs a command of yours after each game is added. For safety it can't be set from the web page.

## Upgrading from ProtonHook
DummyLauncher used to be called ProtonHook. The first time it starts, it moves your library, settings and game folders to the new names and leaves links at the old ones. Steam shortcuts are updated the next time Steam is closed with DummyLauncher open, so keep the old app until then. Menu entries made with `export-desktop` need exporting again.

Older versions didn't pass the game's prefix to `umu-run`, so games shared one prefix per store, such as `~/Games/egs` or `~/Games/none`. Each game now gets its own, which starts empty. Saves without cloud sync are still in the old folder, under `drive_c/users/`; copy them into the game's new prefix after its first launch. Windows clients may need installing again.

## Download
Get the AppImage from the [latest release](https://github.com/crashedpixels/DummyLauncher/releases/latest), then make it executable and run it:
```bash
chmod +x DummyLauncher-x86_64.AppImage
./DummyLauncher-x86_64.AppImage
```

## Making a release
On GitHub, open **Releases > Draft a new release**, create a tag such as `v1.0.0` and publish it. GitHub builds the AppImage and adds it to the release a few minutes later.

Release notes come from `release-notes/<tag>.md`, such as `release-notes/v1.0.0-beta7.md`. Commit the file before publishing and leave the release's description empty; the build fills it in. A description you write yourself is kept. Pushing a `v*` tag does the same.

## Building the AppImage
This needs `curl`, `patchelf` and the libraries listed in `.github/workflows/build.yml`.
```bash
./build_appimage.sh
./DummyLauncher-x86_64.AppImage              # the app
./DummyLauncher-x86_64.AppImage --cli list   # the command line
```
If your system lacks FUSE, add `--appimage-extract-and-run`.

## Tests
```bash
python3 dummylauncher.py --selftest
```
