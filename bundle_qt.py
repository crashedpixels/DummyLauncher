"""
bundle_qt - Used by build_appimage.sh to shrink PySide6 to what the window
needs, and to add system libraries that some distributions don't install.
Run it with the AppImage's own Python: bundle_qt.py <site-packages>
"""

import re
import shutil
import subprocess
import sys
from pathlib import Path

MODULES = {"QtCore", "QtDBus", "QtGui", "QtNetwork", "QtPrintSupport", "QtWebChannel", "QtWebEngineCore", "QtWebEngineWidgets", "QtWidgets"}
PLUGINS = {
    "platforms": {"libqxcb.so", "libqwayland.so", "libqoffscreen.so"},
    "platforminputcontexts": None,  # None: everything in the folder
    "xcbglintegrations": None,
    "wayland-decoration-client": None,
    "wayland-graphics-integration-client": None,
    "wayland-shell-integration": None,
}
RESOURCES = {"icudtl.dat", "qtwebengine_resources.pak", "qtwebengine_resources_100p.pak", "qtwebengine_resources_200p.pak", "v8_context_snapshot.bin"}
# Everything else Qt needs, such as X11, OpenGL and fontconfig, belongs to the user's system.
SYSTEM_LIBS = re.compile(r"libxcb-(cursor|icccm|image|keysyms|render-util|util|xkb)\.|libxkbcommon|libxkbfile\.|libXtst\."
                         r"|lib(nss3|nssutil3|smime3|nspr4|plc4|plds4)\.")
NSS_LOADS = ("libsoftokn3.so", "libfreebl3.so", "libfreeblpriv3.so", "libnssckbi.so")  # opened by NSS itself, so ldd can't see them


def remove(path: Path) -> None:
    if path.is_dir() and not path.is_symlink():
        shutil.rmtree(path)
    else:
        path.unlink()


def linked(files) -> dict:
    """{name: path} of every library these files load, directly or not."""
    out = subprocess.run(["ldd", *map(str, files)], capture_output=True, text=True, check=False).stdout
    missing = sorted(set(re.findall(r"(\S+) => not found", out)))
    if missing:
        raise SystemExit(f"Error: install the packages that provide {', '.join(missing)}")
    return {name: Path(path) for name, path in re.findall(r"(\S+) => (/\S+)", out)}


def main() -> None:
    packages = Path(sys.argv[1])
    pyside, qt = packages / "PySide6", packages / "PySide6" / "Qt"

    for item in pyside.iterdir():
        module = item.name.split(".")[0]
        if item.name == "Qt" or item.name == "__init__.py" or module == "_config" or re.match(r"libpyside6\.", item.name):
            continue
        if not (item.suffix == ".so" and module in MODULES):
            remove(item)
    for item in qt.iterdir():
        if item.name not in ("lib", "libexec", "plugins", "resources", "translations"):
            remove(item)
    for folder in (qt / "plugins").iterdir():
        if folder.name not in PLUGINS:
            remove(folder)
        elif PLUGINS[folder.name]:
            for item in folder.iterdir():
                if item.name not in PLUGINS[folder.name]:
                    remove(item)
    for item in (qt / "libexec").iterdir():
        if item.name not in ("QtWebEngineProcess", "qt.conf"):
            remove(item)
    for item in (qt / "resources").iterdir():
        if item.name not in RESOURCES | {"locales"}:
            remove(item)
    for item in (qt / "translations").iterdir():
        if item.name != "qtwebengine_locales":
            remove(item)
    for locales in (qt / "resources" / "locales", qt / "translations" / "qtwebengine_locales"):
        for item in locales.iterdir() if locales.is_dir() else ():
            if item.name != "en-US.pak":
                remove(item)

    roots = [*pyside.glob("*.so*"), *(packages / "shiboken6").glob("*.so*"), *(qt / "plugins").rglob("*.so"), qt / "libexec" / "QtWebEngineProcess"]
    libs = linked(roots)
    used = {p.resolve() for p in libs.values()}
    for item in (qt / "lib").iterdir():
        if item.resolve() not in used:
            remove(item)

    system = {name: path for name, path in libs.items() if qt not in path.parents and SYSTEM_LIBS.match(name)}
    nss = system["libnss3.so"].parent
    for name in NSS_LOADS:
        path = next((p for p in (nss / name, nss / "nss" / name) if p.is_file()), None)
        if not path:
            raise SystemExit(f"Error: {name} not found; install the full NSS package")
        system[name] = path
    for name, path in system.items():
        target = qt / "lib" / name
        shutil.copy(path, target)
        subprocess.run(["patchelf", "--set-rpath", "$ORIGIN", str(target)], check=True)

    rest = {name for name, path in linked([*roots, *(qt / "lib" / n for n in system)]).items() if packages not in path.parents}
    print("Bundled system libraries:", " ".join(sorted(system)))
    print("Expected on the user's system:", " ".join(sorted(rest)))


if __name__ == "__main__":
    main()
