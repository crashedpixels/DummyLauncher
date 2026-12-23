#!/usr/bin/env bash
# build_appimage.sh — Package DummyLauncher into a universal Linux AppImage.
#
# It includes Python and Qt, so users don't need to install anything.
#
# Usage:
#   ./build_appimage.sh                    # Builds DummyLauncher-<this machine's type>.AppImage
#   APPDIR_ONLY=1 ./build_appimage.sh      # Stage AppDir without running appimagetool
#
# Requirements on the build machine:
#   - bash, curl, patchelf
#   - the libraries Qt uses; on Ubuntu, see .github/workflows/build.yml
# Build on an older distribution: the result needs a glibc at least as new as
# the build machine's libraries do.

set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
APP_NAME="DummyLauncher"
APP_ID="dummylauncher"
ARCH="$(uname -m)"
BUILD_DIR="${BUILD_DIR:-${SCRIPT_DIR}/build_appimage}"
APPDIR="${BUILD_DIR}/${APP_NAME}.AppDir"
OUT_APPIMAGE="${SCRIPT_DIR}/${APP_NAME}-${ARCH}.AppImage"
SOURCES=(dummylauncher_app.py dummylauncher.py dummylauncher_core.py dummylauncher_steam.py dummylauncher_art.py dummylauncher_accounts.py dummylauncher_controller.py dummylauncher_downloads.py dummylauncher_jobs.py dummylauncher_uninstall.py dummylauncher_ui.py dummylauncher_window.py)
GOGDL_VERSION=1.4.1
GOGDL_SHA256=685d550ee0ccc509e368da375822a44226206ffe39c5ed1bb8967014aab3dd2c
NILE_VERSION=1.2.0
NILE_SHA256=a06dd595248f0b4bf8fccf2b14a534391c94b810f725b6bbeaca92bc3ac2673d
UMU_VERSION=1.4.4
UMU_SHA256=eb590691841f7fad3fc3ad8fd5db4ccb87849fe7948e62b28ece7a4ee48cc851
PYTHON_RELEASE=20260718
PYTHON_VERSION=3.13.14
case "${ARCH}" in
  x86_64) PYTHON_SHA256=571a710c62520b26dbadbd16e8850e24565c01dea94440223bc16caa21614021 ;;
  *) echo "Error: can't build on ${ARCH}" >&2; exit 1 ;;
esac

for src in "${SOURCES[@]}"; do
  if [[ ! -f "${SCRIPT_DIR}/${src}" ]]; then
    echo "Error: ${src} not found next to build_appimage.sh" >&2
    exit 1
  fi
done

# get <file name> <sha256> <address>: download once, and check it
get() {
  if [[ ! -f "${BUILD_DIR}/$1" ]]; then
    curl -fL --retry 3 -o "${BUILD_DIR}/$1.part" "$3"
    echo "$2  ${BUILD_DIR}/$1.part" | sha256sum -c - >/dev/null
    mv "${BUILD_DIR}/$1.part" "${BUILD_DIR}/$1"
  fi
}

echo "==> Staging ${APPDIR} ..."
rm -rf "${APPDIR}"
mkdir -p "${APPDIR}/usr/bin" "${APPDIR}/usr/share/applications" "${APPDIR}/usr/share/icons/hicolor/scalable/apps"

for src in "${SOURCES[@]}"; do
  cp "${SCRIPT_DIR}/${src}" "${APPDIR}/usr/bin/${src}"
done
chmod 755 "${APPDIR}/usr/bin/dummylauncher_app.py" "${APPDIR}/usr/bin/dummylauncher.py"

echo "==> Adding Python and Qt ..."
PYTHON_TAR="${BUILD_DIR}/python-${PYTHON_VERSION}-${PYTHON_RELEASE}-${ARCH}.tar.gz"
get "$(basename "${PYTHON_TAR}")" "${PYTHON_SHA256}" "https://github.com/astral-sh/python-build-standalone/releases/download/${PYTHON_RELEASE}/cpython-${PYTHON_VERSION}%2B${PYTHON_RELEASE}-${ARCH}-unknown-linux-gnu-install_only_stripped.tar.gz"
tar -xzf "${PYTHON_TAR}" -C "${APPDIR}/usr"
PYTHON="${APPDIR}/usr/python/bin/python3"
"${PYTHON}" -m pip install -q --no-compile --disable-pip-version-check --root-user-action=ignore \
  --only-binary=:all: --require-hashes -r "${SCRIPT_DIR}/requirements.txt"
PYTHON_LIB="$(echo "${APPDIR}"/usr/python/lib/python3.*)"

echo "==> Adding the store tools and umu-run ..."
# Each has its own folder, as they need different versions of the same packages.
TOOLS="${APPDIR}/usr/bin/tools"
mkdir -p "${TOOLS}/lib/gogdl"
"${PYTHON}" -m pip install -q --no-compile --disable-pip-version-check --root-user-action=ignore \
  --only-binary=:all: --require-hashes --target "${TOOLS}/lib/python" -r "${SCRIPT_DIR}/tools-requirements.txt"
get "nile-${NILE_VERSION}.tar.gz" "${NILE_SHA256}" "https://github.com/imLinguin/nile/archive/refs/tags/v${NILE_VERSION}.tar.gz"
tar -xzf "${BUILD_DIR}/nile-${NILE_VERSION}.tar.gz" -C "${TOOLS}/lib/python" --strip-components=1 "nile-${NILE_VERSION}/nile"
get "gogdl-${GOGDL_VERSION}" "${GOGDL_SHA256}" "https://github.com/Heroic-Games-Launcher/heroic-gogdl/releases/download/v${GOGDL_VERSION}/gogdl_linux_x86_64"
"${PYTHON}" -m zipfile -e "${BUILD_DIR}/gogdl-${GOGDL_VERSION}" "${TOOLS}/lib/gogdl"
rm -rf "${TOOLS}/lib/gogdl/"{lib.*,temp.*,bdist.*} "${TOOLS}/lib/python/bin"
get "umu-${UMU_VERSION}.tar" "${UMU_SHA256}" "https://github.com/Open-Wine-Components/umu-launcher/releases/download/${UMU_VERSION}/umu-launcher-${UMU_VERSION}-zipapp.tar"
tar -xf "${BUILD_DIR}/umu-${UMU_VERSION}.tar" -C "${TOOLS}/lib" --strip-components=1 umu/umu-run
for tool in legendary:python:legendary.cli gogdl:gogdl:gogdl.cli nile:python:nile.cli; do
  IFS=: read -r name folder module <<< "${tool}"
  cat > "${TOOLS}/${name}" <<EOF
#!/bin/sh
here="\$(dirname "\$(readlink -f "\$0")")"
exec "\${here}/../../python/bin/python3" -BEsc 'import sys; sys.path.insert(0, sys.argv.pop(1)); sys.argv[0] = "${name}"; from ${module} import main; sys.exit(main())' "\${here}/lib/${folder}" "\$@"
EOF
done
cat > "${TOOLS}/umu-run" <<'EOF'
#!/bin/sh
here="$(dirname "$(readlink -f "$0")")"
exec "${here}/../../python/bin/python3" -BEs "${here}/lib/umu-run" "$@"
EOF
chmod 755 "${TOOLS}"/{legendary,gogdl,nile,umu-run}

echo "==> Adding the sign-in window ..."
gcc -O2 -Wall -o "${BUILD_DIR}/signin-window" "${SCRIPT_DIR}/signin_window.c" $(pkg-config --cflags --libs webkit2gtk-4.1)
"${PYTHON}" -B "${SCRIPT_DIR}/bundle_webkit.py" "${BUILD_DIR}/signin-window" "${TOOLS}/signin"
cp "${TOOLS}/lib/python/certifi/cacert.pem" "${TOOLS}/signin/"

"${PYTHON}" -B "${SCRIPT_DIR}/bundle_qt.py" "${PYTHON_LIB}/site-packages"
# Parts of Python the app doesn't use
rm -rf "${PYTHON_LIB}"/{ensurepip,idlelib,tkinter,turtledemo,test,pydoc_data,lib2to3} "${PYTHON_LIB}"/site-packages/pip* \
  "${PYTHON_LIB}"/config-* "${APPDIR}"/usr/python/{include,share} "${APPDIR}"/usr/python/lib/{tcl*,tk*,libtcl*,libtk*,itcl*,thread*,pkgconfig}
"${PYTHON}" -m compileall -q --invalidation-mode unchecked-hash "${PYTHON_LIB}" "${APPDIR}/usr/bin" >/dev/null 2>&1 || true

# Desktop entry (required at both root of AppDir and usr/share/applications)
cat > "${APPDIR}/${APP_ID}.desktop" <<'EOF'
[Desktop Entry]
Type=Application
Name=DummyLauncher
GenericName=Linux Game Launcher
Comment=Install and play Windows games from Epic, GOG, Amazon and other stores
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
PYTHONPATH="${SCRIPT_DIR}" "${PYTHON}" -B -c \
  'import sys, dummylauncher_steam as s; sys.stdout.buffer.write(s.make_placeholder("_icon", "DummyLauncher"))' \
  > "${APPDIR}/.DirIcon"

# AppRun entrypoint
# "--cli ..." runs the command-line tool; exported game shortcuts use it.
cat > "${APPDIR}/AppRun" <<'EOF'
#!/usr/bin/env bash
set -euo pipefail
HERE="$(dirname "$(readlink -f "$0")")"
PYTHON="${HERE}/usr/python/bin/python3"
# Flags rather than variables, so games and tools don't inherit them:
# -B writes no .pyc files, -E and -s ignore the user's own Python set-up.
if [[ "${1:-}" == "--cli" ]]; then
  shift
  exec "${PYTHON}" -BEs "${HERE}/usr/bin/dummylauncher.py" "$@"
fi
exec "${PYTHON}" -BEs "${HERE}/usr/bin/dummylauncher_app.py" "$@"
EOF
chmod 755 "${APPDIR}/AppRun"

if [[ "${APPDIR_ONLY:-0}" == "1" ]]; then
  echo "==> AppDir staged successfully at: ${APPDIR}"
  exit 0
fi

# Locate or download appimagetool
APPIMAGETOOL="$(command -v appimagetool || true)"
if [[ -z "${APPIMAGETOOL}" ]]; then
  APPIMAGETOOL="${BUILD_DIR}/appimagetool-${ARCH}.AppImage"
  if [[ ! -f "${APPIMAGETOOL}" ]]; then
    URL="https://github.com/AppImage/appimagetool/releases/download/continuous/appimagetool-${ARCH}.AppImage"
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
