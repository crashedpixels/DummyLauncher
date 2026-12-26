"""
dummylauncher_window - Shows the interface in the app's own window, with stores'
websites beside the sidebar and their sign-in pages in windows of their own.

Needs PySide6 (Qt), which is included in the AppImage.
"""

from __future__ import annotations

import ctypes
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import threading
from pathlib import Path
from concurrent.futures import Future
from typing import Any, Callable, Dict, List, Optional, Set

import shiboken6
from PySide6.QtCore import QLocale, QObject, QPointF, QRectF, Qt, QTimer, QUrl, Signal
from PySide6.QtGui import QColor, QDesktopServices, QIcon, QPainter, QPainterPath, QPen, QPixmap
from PySide6.QtNetwork import QLocalServer, QLocalSocket
from PySide6.QtWebEngineCore import QWebEngineDownloadRequest, QWebEnginePage, QWebEngineProfile, QWebEngineScript
from PySide6.QtWebEngineWidgets import QWebEngineView
from PySide6.QtWidgets import QApplication, QHBoxLayout, QLabel, QLineEdit, QMessageBox, QProgressBar, QPushButton, QToolButton, QVBoxLayout, QWidget

import dummylauncher_accounts as accounts
import dummylauncher_core as core
import dummylauncher_jobs as jobs
import dummylauncher_steam as steam

SOCKET = str(Path(os.environ.get("XDG_RUNTIME_DIR") or tempfile.gettempdir()) / f"dummylauncher-{os.getuid()}.sock")
SESSIONS_DIR = core.DATA_DIR / "sessions"  # like a browser's profile folder: holds sign-ins
READ_TIMEOUT = 180
SIGNIN_WINDOW = core.TOOLS_DIR / "signin" / "signin-window"  # only in the AppImage
SIDEBAR = 256  # as wide as the page's own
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


class StorePage(QWebEnginePage):
    """A store's website. It has no access to our own page or its token."""


    def __init__(self, profile, parent, windows, tabs_here: bool = False) -> None:
        super().__init__(profile, parent)
        self.windows = windows
        self.tabs_here = tabs_here  # links that ask for a new tab open in this page instead
        self.setBackgroundColor(QColor(255, 255, 255))

    def acceptNavigationRequest(self, url, _type, is_main_frame) -> bool:
        if is_main_frame and url.scheme() == "http":  # an old link: every store has https
            secure = QUrl(url)
            secure.setScheme("https")
            QTimer.singleShot(0, self, lambda: self.load(secure))
            return False
        return url.scheme() == "https" or (not is_main_frame and url.scheme() in ("about", "data", "blob")) or url.toString() == "about:blank"

    def createWindow(self, kind):
        if self.tabs_here and kind != QWebEnginePage.WebWindowType.WebDialog:
            return NewTab(self)
        # such as "Sign in with Google"
        window = StoreWindow(self.windows, self.profile(), self.windows.main)
        window.show()
        return window.page

    def javaScriptConsoleMessage(self, *_args) -> None:  # stores' own noise
        return


class NewTab(QWebEnginePage):
    """Stands in for a new tab, and sends its address to the page that asked for it."""

    def __init__(self, page: StorePage) -> None:
        super().__init__(page.profile(), page)
        self.page = page

    def acceptNavigationRequest(self, url, _type, _is_main_frame) -> bool:
        if url.scheme() not in ("http", "https"):  # some sites open an empty tab first
            return True
        QTimer.singleShot(0, self.page, lambda: self.page.load(url))
        self.deleteLater()
        return False


class StoreWindow(QWidget):
    """Shows a store's page under its real address, so people can see where they are."""

    closed = Signal()

    def __init__(self, windows, profile, parent=None) -> None:
        super().__init__(parent, Qt.WindowType.Window)
        self.setAttribute(Qt.WidgetAttribute.WA_DeleteOnClose)
        self.setWindowTitle("DummyLauncher")
        self.view = QWebEngineView(self)
        self.page = StorePage(profile, self.view, windows)
        self.view.setPage(self.page)
        self.address = QLabel(self)
        self.address.setMargin(8)
        self.address.setTextFormat(Qt.TextFormat.PlainText)
        self.box = QVBoxLayout(self)
        self.box.setContentsMargins(0, 0, 0, 0)
        self.box.setSpacing(0)
        self.box.addWidget(self.address)
        self.box.addWidget(self.view, 1)
        self.page.urlChanged.connect(lambda url: self.address.setText(f"{url.scheme()}://{url.host()}" if url.host() else ""))
        self.page.windowCloseRequested.connect(self.close)
        self.resize(560, 800)
        windows.open.append(self)

    def add_hint(self, text: str) -> None:
        label = QLabel(text, self)
        label.setWordWrap(True)
        label.setMargin(8)
        self.box.insertWidget(1, label)

    def closeEvent(self, event) -> None:
        self.closed.emit()
        super().closeEvent(event)


class Windows(QObject, accounts.Browser):
    """Opens stores' pages for the rest of the app, which calls from other threads."""

    todo = Signal(object)

    def __init__(self) -> None:
        super().__init__()
        self.main: Optional[MainWindow] = None
        self.open: List[StoreWindow] = []
        self.pages: List[StorePage] = []
        self.forgotten: Set[str] = set()
        self.helpers: List[subprocess.Popen] = []
        self.closing = False
        self.profiles: Dict[str, QWebEngineProfile] = {}
        self.todo.connect(lambda task: task(), Qt.ConnectionType.QueuedConnection)

    def _ask(self, start: Callable[[Future], None], timeout: Optional[int] = None) -> Any:
        """Run start on the window's thread and wait here for it to settle the future."""
        future: Future = Future()

        def task() -> None:
            try:
                start(future)
            except Exception as exc:  # hand it to the caller instead of losing it
                if not future.done():
                    future.set_exception(exc)

        self.todo.emit(task)
        try:
            return future.result(timeout)
        except TimeoutError as exc:
            raise RuntimeError("The store's page took too long to answer. Try again.") from exc

    def profile(self, store: str) -> QWebEngineProfile:
        """The store's saved session, shared by its sign-in page and its website, so one sign-in covers both."""
        self.forgotten.discard(store)
        if store in self.profiles:
            return self.profiles[store]
        # Some sign-in pages refuse embedded browsers by name. This is an ordinary Chromium.
        agent = re.sub(r" ?QtWebEngine/\S+", "", QWebEngineProfile.defaultProfile().httpUserAgent())
        SESSIONS_DIR.mkdir(parents=True, exist_ok=True)
        SESSIONS_DIR.chmod(0o700)
        self.profiles[store] = profile = QWebEngineProfile(f"store-{store}", self)
        profile.setPersistentStoragePath(str(SESSIONS_DIR / store))
        profile.setCachePath(str(core.CACHE_DIR / "sessions" / store))
        profile.setPersistentCookiesPolicy(QWebEngineProfile.PersistentCookiesPolicy.ForcePersistentCookies)
        profile.downloadRequested.connect(lambda item: self.download(store, item))
        profile.setHttpUserAgent(agent)
        # Qt sends no language at all, unlike any real browser, which also puts bot checks off.
        languages = [name for name in QLocale.system().uiLanguages() if re.fullmatch(r"[a-z]{2,3}(-[A-Z]{2})?", name)]
        languages = list(dict.fromkeys([*languages, "en-US", "en"]))[:6]
        profile.setHttpAcceptLanguage(",".join(n if not i else f"{n};q={1 - i / 10:.1f}" for i, n in enumerate(languages)))
        return profile

    def sign_in(self, store: str, name: str, page: accounts.SignInPage) -> str:
        if page.webkit and SIGNIN_WINDOW.is_file():
            answer = self._webkit_sign_in(store, name, page)
            if answer:
                return answer  # otherwise, carry on with the user's web browser

        def start(future: Future) -> None:
            window = StoreWindow(self, self.profile(store), self.main)
            window.setWindowTitle(f"Sign in to {name}")
            done = re.compile(page.done)

            def finish(value: Any) -> None:
                if isinstance(value, str) and value.strip() and not future.done():
                    future.set_result(value)
                    window.close()

            timer = QTimer(window)  # some pages fill in the result a moment after they open

            def check() -> None:
                if done.search(window.page.url().toString()):
                    window.page.runJavaScript(page.result, QWebEngineScript.ScriptWorldId.ApplicationWorld, finish)

            def moved(url: QUrl) -> None:
                if done.search(url.toString()):
                    if page.result:
                        timer.start(500)
                    else:
                        finish(url.toString())

            timer.timeout.connect(check)
            window.page.urlChanged.connect(moved)
            window.closed.connect(lambda: future.done() or future.set_exception(RuntimeError("Sign-in was cancelled.")))
            if page.hint:
                window.add_hint(page.hint)

            def add_paste_box() -> None:
                row, box, button = QHBoxLayout(), QLineEdit(window), QPushButton("Use", window)
                box.setPlaceholderText(page.paste)
                box.setEchoMode(QLineEdit.EchoMode.Password)
                button.clicked.connect(lambda: finish(box.text()))
                box.returnPressed.connect(lambda: finish(box.text()))
                row.setContentsMargins(8, 0, 8, 8)
                row.addWidget(box, 1)
                row.addWidget(button)
                window.box.insertLayout(2, row)
                box.setFocus()

            if page.copied:
                window.view.hide()
                window.address.hide()
                window.box.addStretch(1)
                window.resize(480, 380)
                if not QDesktopServices.openUrl(QUrl(page.url)):
                    window.add_hint("No web browser could be opened. Open one yourself and go to " + page.url)
                again = QPushButton("Open the browser again", window)
                again.clicked.connect(lambda: QDesktopServices.openUrl(QUrl(page.url)))
                window.box.addWidget(again)
                clipboard, before = QApplication.clipboard(), QApplication.clipboard().text()

                def look() -> None:  # some desktops only show us the clipboard while this window is in front
                    text = clipboard.text()
                    if text != before and re.search(page.copied, text):
                        finish(text)

                timer.timeout.connect(look)
                timer.start(500)
            else:
                window.page.load(QUrl(page.url))
            if page.paste:
                add_paste_box()
            window.show()
            window.activateWindow()

        return self._ask(start)

    def _webkit_sign_in(self, store: str, name: str, page: accounts.SignInPage) -> str:
        """Run the separate sign-in window. Returns what the store handed back, or "" to use the web browser instead."""
        data = SESSIONS_DIR / f"{store}-webkit"
        data.mkdir(parents=True, exist_ok=True)
        SESSIONS_DIR.chmod(0o700)
        core.LOG_DIR.mkdir(parents=True, exist_ok=True)
        cmd = [str(SIGNIN_WINDOW), f"Sign in to {name}", str(data), *(part for attempt in page.webkit for part in attempt)]
        # Its libraries are found from its working folder: see bundle_webkit.py.
        with tempfile.TemporaryDirectory(prefix="dummylauncher-") as folder, (core.LOG_DIR / f"signin-{store}.log").open("wb") as log:
            os.symlink(SIGNIN_WINDOW.parent / "lib", Path(folder, "lib"))
            Path(folder, "ssl/certs").mkdir(parents=True)
            os.symlink(core.certificates() or SIGNIN_WINDOW.parent / "cacert.pem", Path(folder, "ssl/certs/ca-certificates.crt"))
            env = {k: v for k, v in os.environ.items() if not k.startswith(("QT", "LD_", "GTK_", "GDK_", "GIO_", "GST_", "WEBKIT_"))}
            env.update(  # keep the system's own GTK add-ons out, as they're made for its GTK rather than ours
                GIO_MODULE_DIR=str(SIGNIN_WINDOW.parent / "lib/x86_64-linux-gnu/gio/modules"), GTK_IM_MODULE="gtk-im-context-simple",
                GTK_THEME="Adwaita:dark", GDK_PIXBUF_MODULE_FILE="/dev/null", GSETTINGS_BACKEND="memory", GDK_BACKEND="x11,wayland",
                NO_AT_BRIDGE="1", WEBKIT_DISABLE_DMABUF_RENDERER="1", WEBKIT_DISABLE_COMPOSITING_MODE="1",
            )
            try:
                ctypes.CDLL("libwayland-server.so.0")
            except OSError:
                env["LD_LIBRARY_PATH"] = str(SIGNIN_WINDOW.parent / "fallback")
            try:
                proc = subprocess.Popen(cmd, cwd=folder, env=env, stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=log)
            except OSError as exc:
                core.warn(f"The sign-in window didn't start: {exc}")
                return ""
            self.helpers.append(proc)
            answer = proc.communicate()[0].decode(errors="replace").strip()
            self.helpers.remove(proc)
        if proc.returncode == 0 and answer:
            return answer
        if proc.returncode == 4 or self.closing:
            raise RuntimeError("Sign-in was cancelled.")
        if proc.returncode != 5:  # 5: the user asked for their web browser
            core.warn(f"The sign-in window stopped (code {proc.returncode}). Log: {core.LOG_DIR / f'signin-{store}.log'}")
        return ""

    def read(self, store: str, url: str, script: str) -> Any:
        # Runs apart from the page's own scripts. The answer is collected from a variable, as Qt can't wait for promises.
        begin = f"""window.dlAnswer = null; (async () => {{ {script} }})().then(
            value => {{ window.dlAnswer = JSON.stringify({{ value }}); }},
            error => {{ window.dlAnswer = JSON.stringify({{ error: error.message }}); }}); true"""
        world = QWebEngineScript.ScriptWorldId.ApplicationWorld

        def start(future: Future) -> None:
            page = StorePage(self.profile(store), self, self)
            self.pages.append(page)
            timer, limit = QTimer(page), QTimer(page)

            def finish(answer: Any = None, problem: str = "") -> None:
                if (not answer and not problem) or page not in self.pages:
                    return
                self.pages.remove(page)
                page.deleteLater()
                if future.done():
                    return
                reply = json.loads(answer) if answer else {"error": problem}
                if "error" in reply:
                    future.set_exception(RuntimeError(f"The store's page didn't answer: {reply['error']}"))
                else:
                    future.set_result(reply.get("value"))

            def loaded(ok: bool) -> None:
                page.loadFinished.disconnect(loaded)
                if not ok:
                    finish(problem="it couldn't be opened")
                    return
                page.runJavaScript(begin, world, lambda _: None)
                timer.start(250)

            timer.timeout.connect(lambda: page.runJavaScript("window.dlAnswer", world, finish))
            limit.setSingleShot(True)
            limit.timeout.connect(lambda: finish(problem="it took too long"))
            limit.start(READ_TIMEOUT * 1000)
            page.loadFinished.connect(loaded)
            page.load(QUrl(url))

        return self._ask(start, READ_TIMEOUT + 10)

    def forget(self, store: str) -> None:
        shutil.rmtree(SESSIONS_DIR / f"{store}-webkit", ignore_errors=True)

        def start(future: Future) -> None:
            profile = self.profiles.get(store)
            self.forgotten.add(store)
            if profile:
                profile.cookieStore().deleteAllCookies()
                profile.clearHttpCache()
            elif (SESSIONS_DIR / store).is_dir():
                shutil.rmtree(SESSIONS_DIR / store, ignore_errors=True)
            future.set_result(None)

        self._ask(start, 30)

    def show_site(self, store: str, url: str, home: bool) -> None:
        def start(future: Future) -> None:
            if not self.main:
                raise RuntimeError("This needs the app's own window.")
            self.main.pane.open(store, self.profile(store), QUrl(url), home)
            self.main.browse(True)
            future.set_result(None)

        self._ask(start, 30)

    def hide_site(self) -> None:
        def start(future: Future) -> None:
            if self.main:
                self.main.browse(False)
            future.set_result(None)

        self._ask(start, 30)

    def download(self, store: str, item: QWebEngineDownloadRequest) -> None:
        import dummylauncher_app as app

        folder = Path.home() / "Downloads"
        folder.mkdir(exist_ok=True)
        item.setDownloadDirectory(str(folder))
        path = folder / item.downloadFileName()
        item.accept()

        def say(text: str) -> None:
            if self.main and not self.closing:
                self.main.pane.say(text)

        def changed() -> None:
            if item.state() == QWebEngineDownloadRequest.DownloadState.DownloadCompleted:
                sf = app.STOREFRONT_MAP.get(store)
                if sf and sf["kind"] == "client" and path.suffix.lower() in (".exe", ".msi"):
                    app.set_client(sf, path)
                    say(f"{path.name} is ready. Open Setup and click Set up app.")
                else:
                    say(f"Saved {path.name} in Downloads.")
            elif item.isFinished():
                say(f"{path.name} didn't download: {item.interruptReasonString()}")

        item.stateChanged.connect(changed)
        say(f"Downloading {path.name}…")

    def shut(self) -> None:
        """Close everything in the order Qt wants: pages before their profiles."""
        self.closing = True
        for proc in list(self.helpers):
            proc.terminate()
        for window in self.open:
            if shiboken6.isValid(window):
                window.blockSignals(True)
                shiboken6.delete(window)
        if self.main:
            self.main.pane.clear()
        for page in self.pages:
            if shiboken6.isValid(page):
                shiboken6.delete(page)
        for profile in self.profiles.values():
            shiboken6.delete(profile)
        for store in self.forgotten:  # signed out, and not used since
            shutil.rmtree(SESSIONS_DIR / store, ignore_errors=True)


def make_app() -> QApplication:
    app = QApplication(sys.argv[:1])
    app.setApplicationName("DummyLauncher")
    app.setDesktopFileName("dummylauncher")
    app.setStyleSheet("QWidget { background: rgb(36,39,44); color: rgb(239,240,241); } "
                      "QLineEdit, QPushButton { background: rgb(21,28,35); border: 1px solid rgb(59,64,69); border-radius: 4px; padding: 6px 12px; }")
    icon = QPixmap()
    icon.loadFromData(steam.app_icon())
    app.setWindowIcon(QIcon(icon))
    return app


def sign_in_once(work: Callable[[], None]) -> None:
    """For the command line: show just the sign-in window while work runs."""
    if not sandbox_works():
        os.environ["QTWEBENGINE_DISABLE_SANDBOX"] = "1"
    app = make_app()
    app.setQuitOnLastWindowClosed(False)
    accounts.browser = windows = Windows()
    problem: List[Exception] = []

    def run_work() -> None:
        try:
            work()
        except Exception as exc:
            problem.append(exc)
        windows.todo.emit(app.quit)

    threading.Thread(target=run_work, daemon=True).start()
    app.exec()
    windows.shut()
    if problem:
        raise problem[0]


def line_icon(*lines: List[tuple], arc: bool = False) -> QIcon:
    """A toolbar icon from lines on a 24 by 24 grid."""
    pixmap = QPixmap(72, 72)
    pixmap.fill(Qt.GlobalColor.transparent)
    path = QPainterPath()
    if arc:
        path.arcMoveTo(QRectF(5, 5, 14, 14), 40)
        path.arcTo(QRectF(5, 5, 14, 14), 40, 290)
    for line in lines:
        path.moveTo(QPointF(*line[0]))
        for point in line[1:]:
            path.lineTo(QPointF(*point))
    painter = QPainter(pixmap)
    painter.setRenderHint(QPainter.RenderHint.Antialiasing)
    painter.scale(3, 3)
    painter.setPen(QPen(QColor(239, 240, 241), 2, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap, Qt.PenJoinStyle.RoundJoin))
    painter.drawPath(path)
    painter.end()
    return QIcon(pixmap)


class StorePane(QWidget):
    """A store's website with a small toolbar, shown beside the sidebar. One store at a time, to save memory."""

    def __init__(self, windows: Windows, parent: QWidget) -> None:
        super().__init__(parent)
        self.windows = windows
        self.page: Optional[StorePage] = None
        self.store, self.home = "", QUrl()
        self.places: Dict[str, QUrl] = {}  # where each store was left
        self.setStyleSheet(
            "QToolButton { background: transparent; border: 0; border-radius: 4px; padding: 7px; } QToolButton:hover { background: rgb(49,54,59); } "
            "QToolButton:disabled { background: transparent; } "
            "#address { background: rgb(21,28,35); border: 1px solid rgb(59,64,69); border-radius: 4px; padding: 6px 12px; color: rgb(189,195,199); } "
            "#note { background: rgb(52,108,146); padding: 8px 14px; } "
            "QProgressBar { border: 0; background: rgb(59,64,69); } QProgressBar::chunk { background: rgb(86,159,204); }")
        self.back = self.button("Back", line_icon([(14, 6), (8, 12), (14, 18)]), lambda: self.page and self.page.triggerAction(QWebEnginePage.WebAction.Back))
        self.forward = self.button("Forward", line_icon([(10, 6), (16, 12), (10, 18)]), lambda: self.page and self.page.triggerAction(QWebEnginePage.WebAction.Forward))
        reload = self.button("Reload", line_icon([(18, 4), (18, 8), (14, 8)], arc=True), lambda: self.page and self.page.triggerAction(QWebEnginePage.WebAction.Reload))
        home = self.button("Store front page", line_icon([(4, 12), (12, 5), (20, 12)], [(7, 11), (7, 19), (17, 19), (17, 11)]), lambda: self.page and self.page.load(self.home))
        self.address = QLabel(self)
        self.address.setObjectName("address")
        self.address.setTextFormat(Qt.TextFormat.PlainText)
        self.address.setMinimumWidth(0)
        outside = QPushButton("Open in web browser", self)
        outside.setToolTip("If the store doesn't work here")
        outside.clicked.connect(lambda: self.page and QDesktopServices.openUrl(self.page.url()))
        bar = QHBoxLayout()
        bar.setContentsMargins(8, 7, 8, 7)
        bar.setSpacing(4)
        for widget in (self.back, self.forward, reload, home):
            bar.addWidget(widget)
        bar.addWidget(self.address, 1)
        bar.addWidget(outside)
        self.progress = QProgressBar(self)
        self.progress.setFixedHeight(2)
        self.progress.setTextVisible(False)
        self.note = QLabel(self)
        self.note.setObjectName("note")
        self.note.setTextFormat(Qt.TextFormat.PlainText)
        self.note.setWordWrap(True)
        self.note.hide()
        self.view = QWebEngineView(self)
        box = QVBoxLayout(self)
        box.setContentsMargins(0, 0, 0, 0)
        box.setSpacing(0)
        box.addLayout(bar)
        box.addWidget(self.progress)
        box.addWidget(self.note)
        box.addWidget(self.view, 1)

    def button(self, name: str, icon: QIcon, action: Callable[[], Any]) -> QToolButton:
        button = QToolButton(self)
        button.setIcon(icon)
        button.setToolTip(name)
        button.setAccessibleName(name)
        button.clicked.connect(action)
        return button

    def open(self, store: str, profile: QWebEngineProfile, url: QUrl, home: bool) -> None:
        if store == self.store and self.page:
            if not home or self.isVisible():  # clicking the open store again goes to its front page
                self.page.load(url)
        else:
            self.clear()
            self.store, self.page = store, StorePage(profile, self, self.windows, tabs_here=True)
            self.view.setPage(self.page)
            self.page.urlChanged.connect(self.moved)
            self.page.loadStarted.connect(lambda: self.progress.setValue(5))
            self.page.loadProgress.connect(lambda percent: self.progress.setValue(max(5, percent)))
            self.page.loadFinished.connect(self.loaded)
            self.page.load(self.places.get(store, url) if home else url)
        if home:
            self.home = url
        self.page.setAudioMuted(False)

    def moved(self, url: QUrl) -> None:
        if url.scheme() == "https":
            self.places[self.store] = url
        self.address.setText(url.host())
        self.address.setToolTip(url.toString())
        self.update_arrows()

    def loaded(self, _ok: bool) -> None:
        self.progress.setValue(0)
        self.update_arrows()

    def update_arrows(self) -> None:
        history = self.page.history()
        self.back.setEnabled(history.canGoBack())
        self.forward.setEnabled(history.canGoForward())

    def say(self, text: str) -> None:
        self.note.setText(text)
        self.note.show()
        QTimer.singleShot(12000, self, lambda: self.note.hide() if self.note.text() == text and not text.startswith("Downloading") else None)

    def clear(self) -> None:
        if self.page:
            shiboken6.delete(self.page)
        self.page, self.store = None, ""


class MainWindow(QWidget):
    """Our own page, and the store beside it when one is open."""

    def __init__(self, windows: Windows) -> None:
        super().__init__()
        self.view = QWebEngineView(self)
        self.pane = StorePane(windows, self)
        self.pane.hide()
        box = QHBoxLayout(self)
        box.setContentsMargins(0, 0, 0, 0)
        box.setSpacing(0)
        box.addWidget(self.view, 1)
        box.addWidget(self.pane, 1)

    def browse(self, on: bool) -> None:
        self.view.setMinimumWidth(SIDEBAR if on else 0)
        self.view.setMaximumWidth(SIDEBAR if on else 16777215)
        self.pane.setVisible(on)
        if not on and self.pane.page:
            self.pane.page.setAudioMuted(True)  # the store stays as it was

    def closeEvent(self, event) -> None:
        if jobs.queue.active() and QMessageBox.question(
            self, "DummyLauncher", "A game is still installing. Close DummyLauncher and stop it?\n\nYou can continue it later."
        ) != QMessageBox.StandardButton.Yes:
            event.ignore()
            return
        event.accept()
        QApplication.quit()  # sign-in windows close too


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
    app = make_app()
    if show_running_copy():
        return 0
    try:
        server = make_server()
    except (RuntimeError, OSError) as exc:
        QMessageBox.critical(None, "DummyLauncher", str(exc))
        return 1

    if not sandbox:
        os.environ["QTWEBENGINE_DISABLE_SANDBOX"] = "1"
    accounts.browser = windows = Windows()
    windows.main = window = MainWindow(windows)
    view = window.view
    profile = QWebEngineProfile(view)  # keeps nothing on disk
    page = Page(profile, view)
    page.home = QUrl(f"http://127.0.0.1:{server.server_port}/")
    page.setBackgroundColor(QColor(21, 28, 35))
    page.renderProcessTerminated.connect(lambda *_: view.reload())
    view.setPage(page)
    os.environ.pop("QTWEBENGINE_DISABLE_SANDBOX", None)  # games shouldn't inherit it
    view.setContextMenuPolicy(Qt.ContextMenuPolicy.NoContextMenu)
    window.setWindowTitle("DummyLauncher")
    window.setMinimumSize(640, 400)

    QLocalServer.removeServer(SOCKET)  # left over from a crash
    others = QLocalServer(app)
    others.setSocketOptions(QLocalServer.SocketOption.UserAccessOption)

    def come_to_front() -> None:
        others.nextPendingConnection().deleteLater()
        window.setWindowState(window.windowState() & ~Qt.WindowState.WindowMinimized)
        window.show()
        window.raise_()
        window.activateWindow()

    others.newConnection.connect(come_to_front)
    others.listen(SOCKET)

    serving = ServerThread(server)
    serving.stopped.connect(app.quit)
    page.load(page.home)
    screen = app.primaryScreen().availableGeometry()
    window.resize(1280, 800)
    if screen.width() <= 1280 or screen.height() <= 800:
        window.showMaximized()  # such as the Steam Deck
    else:
        window.show()
    code = app.exec()
    server.shutdown()
    serving.thread.join(2)
    jobs.queue.close()
    windows.shut()
    shiboken6.delete(page)  # Qt wants the page gone before its profile
    return code
