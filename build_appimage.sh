#!/usr/bin/env bash
# build_appimage.sh — Package DummyLauncher into a universal Linux AppImage.
#
# Usage:
#   ./build_appimage.sh                    # Builds DummyLauncher-x86_64.AppImage
#   ARCH=aarch64 ./build_appimage.sh       # Builds DummyLauncher-aarch64.AppImage
#   APPDIR_ONLY=1 ./build_appimage.sh      # Stage AppDir without running appimagetool
#
# Requirements on the build machine:
#   - bash, python3
#   - appimagetool (auto-downloaded if missing, requires curl/wget)
#   - FUSE2 (libfuse2) OR run the resulting AppImage with --appimage-extract-and-run

set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
APP_NAME="DummyLauncher"
APP_ID="dummylauncher"
ARCH="${ARCH:-x86_64}"
BUILD_DIR="${BUILD_DIR:-${SCRIPT_DIR}/build_appimage}"
APPDIR="${BUILD_DIR}/${APP_NAME}.AppDir"
OUT_APPIMAGE="${SCRIPT_DIR}/${APP_NAME}-${ARCH}.AppImage"
SOURCES=(dummylauncher_app.py dummylauncher.py dummylauncher_core.py dummylauncher_steam.py dummylauncher_art.py dummylauncher_owned.py dummylauncher_ui.py)
# DummyLauncher is plain Python, so ARCH only selects the AppImage runtime. The
# build tool itself has to match the machine doing the building.
HOST_ARCH="$(uname -m)"

for src in "${SOURCES[@]}"; do
  if [[ ! -f "${SCRIPT_DIR}/${src}" ]]; then
    echo "Error: ${src} not found next to build_appimage.sh" >&2
    exit 1
  fi
done

echo "==> Staging ${APPDIR} ..."
rm -rf "${APPDIR}"
mkdir -p "${APPDIR}/usr/bin" "${APPDIR}/usr/share/applications" "${APPDIR}/usr/share/icons/hicolor/scalable/apps"

for src in "${SOURCES[@]}"; do
  cp "${SCRIPT_DIR}/${src}" "${APPDIR}/usr/bin/${src}"
done
chmod 755 "${APPDIR}/usr/bin/dummylauncher_app.py" "${APPDIR}/usr/bin/dummylauncher.py"

# Desktop entry (required at both root of AppDir and usr/share/applications)
cat > "${APPDIR}/${APP_ID}.desktop" <<'EOF'
[Desktop Entry]
Type=Application
Name=DummyLauncher
GenericName=Linux Game Launcher
Comment=Multi-store Linux game launcher with SteamID/UMU_ID Proton & GE-Proton fixes
Exec=dummylauncher_app.py
Icon=dummylauncher
Terminal=false
Categories=Game;Utility;
StartupNotify=true
EOF
cp "${APPDIR}/${APP_ID}.desktop" "${APPDIR}/usr/share/applications/${APP_ID}.desktop"

# Scalable vector icon
cat > "${APPDIR}/${APP_ID}.svg" <<'EOF'
<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 256 256" width="256" height="256">
  <defs>
    <linearGradient id="bg" x1="0" y1="0" x2="1" y2="1">
      <stop offset="0%" stop-color="#151c23"/>
      <stop offset="100%" stop-color="#24272c"/>
    </linearGradient>
    <linearGradient id="ring" x1="0" y1="0" x2="1" y2="1">
      <stop offset="0%" stop-color="#55a1cd"/>
      <stop offset="100%" stop-color="#346c92"/>
    </linearGradient>
  </defs>
  <rect width="256" height="256" rx="56" fill="url(#bg)"/>
  <circle cx="128" cy="128" r="76" fill="none" stroke="url(#ring)" stroke-width="18"/>
  <path d="M108 92 L168 128 L108 164 Z" fill="url(#ring)"/>
</svg>
EOF
cp "${APPDIR}/${APP_ID}.svg" "${APPDIR}/usr/share/icons/hicolor/scalable/apps/${APP_ID}.svg"
# .DirIcon has to be a PNG; draw it with the app's own icon code.
PYTHONDONTWRITEBYTECODE=1 PYTHONPATH="${SCRIPT_DIR}" python3 -c \
  'import sys, dummylauncher_steam as s; sys.stdout.buffer.write(s.make_placeholder("_icon", "DummyLauncher"))' \
  > "${APPDIR}/.DirIcon"

# AppRun entrypoint (uses the system python3; DummyLauncher is stdlib-only).
# "--cli ..." runs the command-line tool; exported game shortcuts use it.
cat > "${APPDIR}/AppRun" <<'EOF'
#!/usr/bin/env bash
set -euo pipefail
HERE="$(dirname "$(readlink -f "$0")")"
PYTHON_BIN="$(command -v python3 || true)"
if [[ -z "${PYTHON_BIN}" ]]; then
  echo "DummyLauncher requires python3 to be installed on your system." >&2
  exit 1
fi
export PYTHONDONTWRITEBYTECODE=1
if [[ "${1:-}" == "--cli" ]]; then
  shift
  exec "${PYTHON_BIN}" "${HERE}/usr/bin/dummylauncher.py" "$@"
fi
exec "${PYTHON_BIN}" "${HERE}/usr/bin/dummylauncher_app.py" "$@"
EOF
chmod 755 "${APPDIR}/AppRun"

if [[ "${APPDIR_ONLY:-0}" == "1" ]]; then
  echo "==> AppDir staged successfully at: ${APPDIR}"
  exit 0
fi

# Locate or download appimagetool
APPIMAGETOOL="$(command -v appimagetool || true)"
if [[ -z "${APPIMAGETOOL}" ]]; then
  APPIMAGETOOL="${BUILD_DIR}/appimagetool-${HOST_ARCH}.AppImage"
  if [[ ! -f "${APPIMAGETOOL}" ]]; then
    URL="https://github.com/AppImage/appimagetool/releases/download/continuous/appimagetool-${HOST_ARCH}.AppImage"
    echo "==> Downloading appimagetool from ${URL} ..."
    if command -v curl >/dev/null 2>&1; then
      curl -fL "${URL}" -o "${APPIMAGETOOL}.part"
    elif command -v wget >/dev/null 2>&1; then
      wget -O "${APPIMAGETOOL}.part" "${URL}"
    else
      echo "Error: Neither curl nor wget found to download appimagetool." >&2
      exit 1
    fi
    mv "${APPIMAGETOOL}.part" "${APPIMAGETOOL}"
    chmod +x "${APPIMAGETOOL}"
  fi
fi

echo "==> Building ${OUT_APPIMAGE} ..."
# Use --appimage-extract-and-run when FUSE isn't available inside containers/build hosts
if [[ "${APPIMAGETOOL}" == *.AppImage ]]; then
  ARCH="${ARCH}" "${APPIMAGETOOL}" --appimage-extract-and-run "${APPDIR}" "${OUT_APPIMAGE}"
else
  ARCH="${ARCH}" "${APPIMAGETOOL}" "${APPDIR}" "${OUT_APPIMAGE}"
fi

chmod +x "${OUT_APPIMAGE}"
echo "==> Done! Run: ${OUT_APPIMAGE}"
echo "    (If your distro lacks libfuse2, run: ${OUT_APPIMAGE} --appimage-extract-and-run)"
