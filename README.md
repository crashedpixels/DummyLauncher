# DummyLauncher

A Linux launcher for Windows games from Epic, GOG, Amazon, itch.io and other stores. It runs them with Valve Proton or GE-Proton, applies known fixes automatically, and adds them to Steam with artwork.

![Library](screenshots/1-library.png)

![Install Games](screenshots/2-install.png)

The screenshots use sample games with placeholder art.

## Files
- `dummylauncher_app.py` — the app: library, store logins and installs, Windows clients in their own prefixes, cover art, Heroic import.
- `dummylauncher.py` — command-line tool using the same library.
- `dummylauncher_core.py` — code shared by both. Keep all the `.py` files together.
- `dummylauncher_steam.py` — adds shortcuts and art to Steam.
- `dummylauncher_art.py` — finds and caches game art.
- `dummylauncher_owned.py` — lists the games you own on Epic, GOG and Amazon.
- `dummylauncher_ui.py` — the web page, in the colours of SteamOS's Vapor theme.
- `build_appimage.sh` — builds `DummyLauncher-x86_64.AppImage`.
- `tests/` — offline tests.

- `dummylauncher_window.py` — the app's window (Qt).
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

## Installing games
Sign in under **Stores**, then pick a game under **Install Games**. The list is saved; use **Refresh list** after buying something. itch.io games, and GOG with only `lgogdownloader`, need **Install by ID**.

## Steam shortcuts
Games installed through DummyLauncher are added to Steam automatically. **Add DummyLauncher to Steam** in the sidebar does the same for the app itself.

- Steam must be closed while its shortcut list is changed. If it's open, the shortcut waits and is added when you exit Steam with DummyLauncher running.
- Cover, banner, background, logo and icon use the game's art (see below), with a generated placeholder for anything missing. Art you set yourself in Steam is never replaced.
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

## Optional tools
- `umu-launcher` (`umu-run`) — recommended for running games with GE-Proton and protonfixes
- `legendary` — Epic
- `gogdl` — GOG. `lgogdownloader` also works, but only downloads the offline installer
- `nile` — Amazon Games
- `butler` — itch.io

## Where things are
| What | Where |
|---|---|
| Settings, library, overrides (each with a `.bak`) | `~/.config/dummylauncher/` |
| Game prefixes | `~/.local/share/dummylauncher/prefixes/` |
| Windows client prefixes | `~/.local/share/dummylauncher/launcher_prefixes/` |
| Logs from the last run of each game | `~/.cache/dummylauncher/logs/` |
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
On GitHub, open **Releases > Draft a new release**, create a tag such as `v1.0.0` and publish it. GitHub builds the AppImage and adds it to the release a few minutes later. Pushing a `v*` tag does the same.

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
