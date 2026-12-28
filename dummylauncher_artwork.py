"""
dummylauncher_artwork - Draws the Steam art for DummyLauncher itself, and
stand-ins for games whose real art wasn't found. Everything is built on the
crash-test marker from DummyLauncher's logo.

Needs PySide6 (Qt). Without it, dummylauncher_steam draws something simpler.
"""

from __future__ import annotations

import hashlib
import threading
from pathlib import Path
from typing import List, Tuple

from PySide6.QtCore import QBuffer, QByteArray, QIODevice, QPointF, QRectF, Qt
from PySide6.QtGui import QColor, QFont, QFontDatabase, QFontMetricsF, QGuiApplication, QImage, QPainter, QPainterPath

FONT_FILE = Path(__file__).resolve().parent / "fonts" / "BarlowSemiCondensed-ExtraBold.ttf"
BLACK, GOLD, WHITE = QColor(17, 18, 20), QColor(242, 194, 27), QColor(244, 243, 238)
# Each game gets one of these: (background, marker). Gold is DummyLauncher's own.
GAME_COLORS = [("#1d3a4f", "#2b5674"), ("#23423a", "#336155"), ("#57301f", "#7f472e"), ("#402b52", "#5d4077"),
               ("#5a2430", "#853648"), ("#2b3566", "#404e93"), ("#1f4a52", "#2f6b75"), ("#37424c", "#516270")]

_family: List[str] = []
_lock = threading.Lock()


def available() -> bool:
    """Text needs a Qt application. The window has one; the command line makes one that uses no display."""
    if QGuiApplication.instance():
        return True
    if threading.current_thread() is not threading.main_thread():
        return False
    available.app = QGuiApplication(["dummylauncher", "-platform", "offscreen"])  # type: ignore[attr-defined]
    return True


def font(size: float) -> QFont:
    with _lock:
        if not _family:
            _family.extend(QFontDatabase.applicationFontFamilies(QFontDatabase.addApplicationFont(str(FONT_FILE))) or ["sans-serif"])
    result = QFont(_family[0])  # characters it lacks, such as Japanese, come from the system's fonts
    result.setPixelSize(max(1, round(size)))
    result.setWeight(QFont.Weight.ExtraBold)
    return result


def marker(p: QPainter, x: float, y: float, r: float, light: QColor, dark: QColor) -> None:
    """The crash-test marker: a disc with two opposite quarters cut out."""
    p.setPen(Qt.PenStyle.NoPen)
    p.setBrush(light)
    p.drawEllipse(QPointF(x, y), r, r)
    p.setBrush(dark)
    inner = r * 0.902
    box = QRectF(x - inner, y - inner, inner * 2, inner * 2)
    p.drawPie(box, 90 * 16, 90 * 16)
    p.drawPie(box, 270 * 16, 90 * 16)


def scale(p: QPainter, x: float, y: float, width: float, step: float, color: QColor) -> None:
    """A measuring strip, like the ones beside a crash test."""
    p.setPen(Qt.PenStyle.NoPen)
    p.setBrush(color)
    for i in range(int(width // step) + 1):
        height = step * (1.5 if i % 5 == 0 else 0.8)
        p.drawRect(QRectF(x + i * step, y - height, step * 0.16, height))


def lines_for(title: str, metrics: QFontMetricsF, width: float) -> List[str]:
    lines = [""]
    for word in title.split():
        joined = f"{lines[-1]} {word}".strip()
        if not lines[-1] or metrics.horizontalAdvance(joined) <= width:
            lines[-1] = joined
        else:
            lines.append(word)
    return lines


def fit(title: str, width: float, height: float, largest: int) -> Tuple[QFont, List[str], float]:
    """The largest lettering at which the title fits, as (font, lines, line height)."""
    title = " ".join(title.split())
    if not title[:1].strip():
        title = "?"
    for size in range(largest, 11, -2):
        face = font(size)
        metrics = QFontMetricsF(face)
        lines, step = lines_for(title, metrics, width), size * 1.0
        if len(lines) * step <= height and all(metrics.horizontalAdvance(line) <= width for line in lines):
            return face, lines, step
    return face, [metrics.elidedText(line, Qt.TextElideMode.ElideRight, width) for line in lines[:max(1, int(height // step))]], step


def lettering(title: str, x: float, y: float, width: float, height: float, largest: int, align: str = "bottom") -> Tuple[QPainterPath, QRectF]:
    """The title as an outline, left-aligned in a box, sitting at its bottom or centred in it."""
    face, lines, step = fit(title, width, height, largest)
    cap = QFontMetricsF(face).capHeight()
    block = (len(lines) - 1) * step + cap
    top = y + height - block if align == "bottom" else y + (height - block) / 2
    path = QPainterPath()
    for n, line in enumerate(lines):
        path.addText(QPointF(x, top + cap + n * step), face, line)
    path.setFillRule(Qt.FillRule.WindingFill)
    return path, path.boundingRect()


def app_art(p: QPainter, slot: str, w: int, h: int) -> None:
    """DummyLauncher's own art."""
    if slot != "_logo":
        p.fillRect(0, 0, w, h, BLACK)
    if slot == "p":
        marker(p, w / 2, 236, 380, GOLD, BLACK)
        p.fillPath(lettering("Dummy Launcher", 44, 630, w - 88, 212, 156)[0], WHITE)
        scale(p, 0, h, w, 20, GOLD)
    elif slot == "":
        marker(p, 118, h / 2, 262, GOLD, BLACK)
        p.fillPath(lettering("Dummy Launcher", 430, 60, 450, h - 120, 118, "middle")[0], WHITE)
    elif slot == "_hero":
        marker(p, w * 0.74, h / 2, 520, GOLD, BLACK)


def game_art(p: QPainter, slot: str, w: int, h: int, title: str) -> None:
    ground, shape = map(QColor, GAME_COLORS[hashlib.md5(title.encode("utf-8", "replace")).digest()[0] % len(GAME_COLORS)])
    p.fillRect(0, 0, w, h, ground)
    if slot == "p":
        marker(p, w * 0.78, 200, 400, shape, ground)
        p.fillPath(lettering(title, 44, 330, w - 88, h - 330 - 60, 124)[0], WHITE)
    elif slot == "":
        marker(p, w - 90, 60, 330, shape, ground)
        p.fillPath(lettering(title, 44, 44, w - 200, h - 88, 112)[0], WHITE)
    elif slot == "_hero":  # Steam puts the logo on top, at the bottom left
        marker(p, w * 0.76, h * 0.42, 500, shape, ground)
    elif slot == "_icon":
        marker(p, w / 2, h / 2, w * 0.4, WHITE, ground)


def draw(slot: str, size: Tuple[int, int], title: str, is_app: bool) -> bytes:
    """A PNG for one of Steam's art slots."""
    w, h = size
    path = QPainterPath()
    if slot == "_logo":  # just the lettering, trimmed, as Steam lines up the image's edges
        name = "DummyLauncher" if is_app else title
        path, box = lettering(name, 0, 0, w, h, 140)
        w, h = max(1, round(box.width()) + 8), max(1, round(box.height()) + 8)
        path.translate(4 - box.x(), 4 - box.y())
    image = QImage(w, h, QImage.Format.Format_ARGB32_Premultiplied)
    image.fill(Qt.GlobalColor.transparent)
    p = QPainter(image)
    p.setRenderHint(QPainter.RenderHint.Antialiasing)
    if slot == "_logo":
        p.fillPath(path, WHITE)
    elif is_app:
        app_art(p, slot, w, h)
    else:
        game_art(p, slot, w, h, title)
    p.end()
    data = QByteArray()
    buffer = QBuffer(data)
    buffer.open(QIODevice.OpenModeFlag.WriteOnly)
    image.save(buffer, "PNG")
    return bytes(data.data())
