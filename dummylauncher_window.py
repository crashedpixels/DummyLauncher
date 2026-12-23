"""
dummylauncher_window - Shows the interface in the app's own window.

Needs PySide6 (Qt), which is included in the AppImage.
"""

from __future__ import annotations

import ctypes
import os
import sys
import tempfile
import threading
from pathlib import Path
from typing import Callable

import shiboken6
from PySide6.QtCore import QObject, Qt, QUrl, Signal
from PySide6.QtGui import QColor, QIcon, QPixmap
from PySide6.QtNetwork import QLocalServer, QLocalSocket
from PySide6.QtWebEngineCore import QWebEnginePage, QWebEngineProfile
from PySide6.QtWebEngineWidgets import QWebEngineView
from PySide6.QtWidgets import QApplication, QMessageBox

import dummylauncher_steam as steam

SOCKET = str(Path(os.environ.get("XDG_RUNTIME_DIR") or tempfile.gettempdir()) / f"dummylauncher-{os.getuid()}.sock")
CLONE_NEWUSER, CLONE_NEWPID = 0x10000000, 0x20000000


def sandbox_works() -> bool:
    """
    Qt's page sandbox needs user namespaces. Some systems, such as Ubuntu 24.04,
    block them, and Qt then refuses to start unless the sandbox is turned off.
    """
    if os.getuid() == 0:
        return False
    pid = os.fork()
    if pid == 0:
        unshare = ctypes.CDLL(None).unshare
        os._exit(0 if unshare(CLONE_NEWUSER) == 0 and unshare(CLONE_NEWPID) == 0 else 1)
    return os.waitstatus_to_exitcode(os.waitpid(pid, 0)[1]) == 0


class Page(QWebEnginePage):
    """Only ever shows our own page."""

    home = QUrl()

    def acceptNavigationRequest(self, url, _type, _is_main_frame) -> bool:
        return url.scheme() == "http" and url.authority() == self.home.authority()


class ServerThread(QObject):
    stopped = Signal()

    def __init__(self, server) -> None:
        super().__init__()
        self.server = server
        self.thread = threading.Thread(target=self.run, daemon=True)
        self.thread.start()

    def run(self) -> None:
        self.server.serve_forever()
        self.stopped.emit()  # Quit was clicked in the page


def show_running_copy() -> bool:
    """Bring an already open window to the front. False if there isn't one."""
    socket = QLocalSocket()
    socket.connectToServer(SOCKET)
    if not socket.waitForConnected(1000):
        return False
    socket.disconnectFromServer()
    return True


def run(make_server: Callable) -> int:
    """make_server prepares the user's data and returns the server for the page."""
    sandbox = sandbox_works()  # forks, so it has to come before Qt starts any threads
    app = QApplication(sys.argv[:1])
    app.setApplicationName("DummyLauncher")
    app.setDesktopFileName("dummylauncher")
    icon = QPixmap()
    icon.loadFromData(steam.make_placeholder("_icon", "DummyLauncher"))
    app.setWindowIcon(QIcon(icon))
    if show_running_copy():
        return 0
    try:
        server = make_server()
    except (RuntimeError, OSError) as exc:
        QMessageBox.critical(None, "DummyLauncher", str(exc))
        return 1

    if not sandbox:
        os.environ["QTWEBENGINE_DISABLE_SANDBOX"] = "1"
    view = QWebEngineView()
    profile = QWebEngineProfile(view)  # keeps nothing on disk
    page = Page(profile, view)
    page.home = QUrl(f"http://127.0.0.1:{server.server_port}/")
    page.setBackgroundColor(QColor(21, 28, 35))
    page.renderProcessTerminated.connect(lambda *_: view.reload())
    view.setPage(page)
    os.environ.pop("QTWEBENGINE_DISABLE_SANDBOX", None)  # games shouldn't inherit it
    view.setContextMenuPolicy(Qt.ContextMenuPolicy.NoContextMenu)
    view.setWindowTitle("DummyLauncher")
    view.setMinimumSize(480, 400)

    QLocalServer.removeServer(SOCKET)  # left over from a crash
    others = QLocalServer(app)
    others.setSocketOptions(QLocalServer.SocketOption.UserAccessOption)

    def come_to_front() -> None:
        others.nextPendingConnection().deleteLater()
        view.setWindowState(view.windowState() & ~Qt.WindowState.WindowMinimized)
        view.show()
        view.raise_()
        view.activateWindow()

    others.newConnection.connect(come_to_front)
    others.listen(SOCKET)

    serving = ServerThread(server)
    serving.stopped.connect(app.quit)
    page.load(page.home)
    screen = app.primaryScreen().availableGeometry()
    view.resize(1280, 800)
    if screen.width() <= 1280 or screen.height() <= 800:
        view.showMaximized()  # such as the Steam Deck
    else:
        view.show()
    code = app.exec()
    server.shutdown()
    serving.thread.join(2)
    shiboken6.delete(page)  # Qt wants the page gone before its profile
    return code
