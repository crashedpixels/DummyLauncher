"""
bundle_webkit - Used by build_appimage.sh to add the sign-in window and its own
copy of WebKitGTK: bundle_webkit.py <signin-window program> <target folder>
"""

import re
import shutil
import subprocess
import sys
from pathlib import Path

from bundle_qt import linked

LIBDIR = Path("/usr/lib/x86_64-linux-gnu")
# These have to match the user's graphics driver, display server or C library.
SYSTEM_LIBS = re.compile(r"lib(c|m|dl|rt|pthread|resolv|stdc\+\+|gcc_s|z|expat|drm|gbm|EGL|GL|GLX|GLESv2|GLdispatch|OpenGL|X11|X11-xcb|Xau|Xdmcp|xcb|xcb-(?!render\.|shm\.)\w+"
                         r"|wayland-\w+|asound|udev|dbus-1)\.so|ld-linux")
# WebKit and GnuTLS have these built in. The replacements are as long, and are found from the folder
# the window is started in, which dummylauncher_window sets up.
PATHS = {
    "libwebkit2gtk-4.1.so.0": (b"/usr/lib/x86_64-linux-gnu/webkit2gtk-4.1", b"././/lib/x86_64-linux-gnu/webkit2gtk-4.1"),
    "libgnutls.so.30": (b"/etc/ssl/certs/ca-certificates.crt", b"././/ssl/certs/ca-certificates.crt"),
}


def main() -> None:
    program, target = Path(sys.argv[1]), Path(sys.argv[2])
    lib = target / "lib" / "x86_64-linux-gnu"
    files = {program: target / "signin-window"}
    for name in ("webkit2gtk-4.1/WebKitNetworkProcess", "webkit2gtk-4.1/WebKitWebProcess", "webkit2gtk-4.1/WebKitGPUProcess",
                 "webkit2gtk-4.1/injected-bundle/libwebkit2gtkinjectedbundle.so", "gio/modules/libgiognutls.so"):
        if (LIBDIR / name).exists():
            files[LIBDIR / name] = lib / name
    libs = linked(files)
    files.update({path: lib / name for name, path in libs.items() if not SYSTEM_LIBS.match(name)})
    for source, copy in files.items():
        copy.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy(source, copy)
        up = "/".join([".."] * (len(copy.parent.relative_to(lib).parts))) if lib in copy.parents else "lib/x86_64-linux-gnu"
        subprocess.run(["patchelf", "--set-rpath", f"$ORIGIN/{up}".rstrip("/"), str(copy)], check=True)
    # Not every desktop has this one. It's only used if the system has none, as graphics drivers can need a newer one.
    (target / "fallback").mkdir(parents=True, exist_ok=True)
    shutil.copy(libs["libwayland-server.so.0"], target / "fallback" / "libwayland-server.so.0")
    for name, (old, new) in PATHS.items():
        data = (lib / name).read_bytes()
        if len(old) != len(new) or old not in data:
            raise SystemExit(f"Error: {name} doesn't contain {old.decode()}, so the sign-in window wouldn't work")
        (lib / name).write_bytes(data.replace(old, new))
    print("Sign-in window expects on the user's system:", " ".join(sorted(n for n in libs if SYSTEM_LIBS.match(n))))


if __name__ == "__main__":
    main()
