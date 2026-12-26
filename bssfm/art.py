"""Scalable interface glyphs and locally generated cover art."""
from __future__ import annotations

from functools import lru_cache
from math import exp, hypot
from pathlib import Path

from PySide6.QtCore import QBuffer, QByteArray, QIODevice, QPointF, QRect, QRectF, Qt
from PySide6.QtGui import (
    QColor, QConicalGradient, QFont, QFontDatabase, QFontMetricsF, QIcon, QImage,
    QImageReader, QLinearGradient, QPainter, QPainterPath, QPen, QPixmap, QPolygonF,
    QRadialGradient, QTextLayout, QTextOption,
)
from PySide6.QtWidgets import QApplication

MINT = "#66E6C4"
INK = "#111722"


def font(size: int, bold: bool = False, latin: bool = False) -> QFont:
    result = QFont("Segoe UI" if latin else "Microsoft YaHei UI")
    result.setPixelSize(size)
    result.setWeight(QFont.Weight.Bold if bold else QFont.Weight.Normal)
    return result


def init_fonts(app: QApplication) -> None:
    # The headless Qt test platform on Windows starts without a font database.
    if not QFontDatabase.families():
        for filename in ("msyh.ttc", "msyhbd.ttc", "segoeui.ttf", "segoeuib.ttf"):
            QFontDatabase.addApplicationFont("C:/Windows/Fonts/" + filename)
    app.setFont(font(14))


def _canvas(size: int) -> QImage:
    result = QImage(size, size, QImage.Format.Format_ARGB32_Premultiplied)
    result.fill(Qt.GlobalColor.transparent)
    return result


def _stroke(color: str, width: float) -> QPen:
    return QPen(QColor(color), width, Qt.PenStyle.SolidLine,
                Qt.PenCapStyle.RoundCap, Qt.PenJoinStyle.RoundJoin)


def _line(p: QPainter, *points: tuple[float, float]) -> None:
    p.drawPolyline(QPolygonF([QPointF(x, y) for x, y in points]))


def glyph(key: str, color: str) -> QIcon:
    img = _canvas(72)
    p = QPainter(img)
    p.setRenderHint(QPainter.RenderHint.Antialiasing)
    p.scale(3, 3)
    p.setPen(_stroke(color, 1.8))
    if key == "plus":
        _line(p, (5, 12), (19, 12))
        _line(p, (12, 5), (12, 19))
    elif key == "folder":
        _line(p, (2, 7), (2, 19), (22, 19), (22, 7), (11, 7), (9, 4), (2, 4), (2, 7))
        _line(p, (3, 10), (21, 10))
    elif key == "export":
        _line(p, (12, 3), (12, 15))
        _line(p, (7, 10), (12, 15), (17, 10))
        _line(p, (3, 15), (3, 20), (21, 20), (21, 15))
    elif key == "save":
        _line(p, (3, 3), (17, 3), (21, 7), (21, 21), (3, 21), (3, 3))
        _line(p, (8, 3), (8, 9), (16, 9), (16, 3))
        _line(p, (8, 21), (8, 14), (16, 14), (16, 21))
    elif key == "favorite":
        curve = QPainterPath(QPointF(12, 20.5))
        curve.cubicTo(8, 17, 2, 13, 2, 8.6)
        curve.cubicTo(2, 3.2, 8.3, 1, 12, 6.3)
        curve.cubicTo(15.7, 1, 22, 3.2, 22, 8.6)
        curve.cubicTo(22, 13, 16, 17, 12, 20.5)
        p.drawPath(curve)
    elif key == "remove":
        _line(p, (3, 6), (21, 6))
        _line(p, (9, 5), (9, 3), (15, 3), (15, 5))
        _line(p, (5, 6), (6, 21), (18, 21), (19, 6))
        for x in (10, 14):
            _line(p, (x, 10), (x, 17))
    elif key in ("up", "down"):
        if key == "down":
            p.translate(24, 24)
            p.rotate(180)
        _line(p, (6, 11), (12, 5), (18, 11))
        _line(p, (12, 5), (12, 19))
    elif key == "search":
        p.drawEllipse(QRectF(3, 3, 13, 13))
        _line(p, (15, 15), (21, 21))
    elif key == "monitor":
        p.drawRoundedRect(QRectF(2, 3, 20, 14), 2, 2)
        _line(p, (12, 17), (12, 21))
        _line(p, (8, 21), (16, 21))
    elif key == "refresh":
        p.drawArc(QRectF(4, 4, 16, 16), 45 * 16, 290 * 16)
        _line(p, (19, 3), (19, 9), (13, 9))
    elif key == "help":
        p.drawEllipse(QRectF(2, 2, 20, 20))
        curve = QPainterPath(QPointF(9, 9))
        curve.cubicTo(9, 4, 18, 6, 14, 11)
        curve.quadTo(12, 12, 12, 13)
        p.drawPath(curve)
        p.drawPoint(QPointF(12, 17))
    elif key == "note":
        _line(p, (8, 17), (8, 6), (20, 3), (20, 14))
        p.drawEllipse(QRectF(2, 15, 6, 5))
        p.drawEllipse(QRectF(14, 12, 6, 5))
    p.end()
    return QIcon(QPixmap.fromImage(img))


def logo(size: int = 256) -> QImage:
    img = _canvas(size)
    p = QPainter(img)
    p.setRenderHint(QPainter.RenderHint.Antialiasing)
    p.scale(size / 64, size / 64)
    gradient = QLinearGradient(8, 5, 55, 62)
    gradient.setColorAt(0, QColor("#A7F9D4"))
    gradient.setColorAt(1, QColor("#28CDBC"))
    p.setBrush(gradient)
    p.setPen(Qt.PenStyle.NoPen)
    p.drawRoundedRect(QRectF(1, 1, 62, 62), 17, 17)
    p.setPen(_stroke(INK, 5.3))
    for x, h in zip((14, 23, 32, 41, 50), (10, 26, 38, 19, 8)):
        _line(p, (x, 32 - h / 2), (x, 32 + h / 2))
    p.end()
    return img


def _vinyl(p: QPainter, x: float, y: float, r: float, color: str) -> None:
    p.save()
    p.translate(x, y)
    p.scale(r / 200, r / 200)
    shine = QConicalGradient(0, 0, 35)
    for index, c in enumerate(("#101421", "#3B4155", "#151926", "#0B101A") * 2 + ("#101421",)):
        shine.setColorAt(index / 8, QColor(c))
    p.setBrush(shine)
    p.setPen(Qt.PenStyle.NoPen)
    origin = QPointF(0, 0)
    p.drawEllipse(origin, 200, 200)
    p.setBrush(Qt.BrushStyle.NoBrush)
    p.setPen(_stroke("#343A475F", 1.2))
    for ring in range(86, 198, 6):
        p.drawEllipse(origin, ring, ring)
    p.setBrush(QColor(color))
    p.setPen(Qt.PenStyle.NoPen)
    p.drawEllipse(origin, 73, 73)
    p.setBrush(QColor(INK))
    p.drawEllipse(origin, 13, 13)
    p.setBrush(Qt.BrushStyle.NoBrush)
    p.setPen(_stroke(INK, 2.2))
    p.drawArc(QRectF(-56, -56, 112, 112), 48 * 16, 160 * 16)
    p.restore()


def _glow(p: QPainter, color: str, x: float, y: float,
          sx: float, sy: float, strength: float = 1.0) -> None:
    """An elliptical light with Gaussian falloff. sx and sy are standard deviations."""
    gradient = QRadialGradient(0, 0, 4)
    tint = QColor(color)
    for i in range(65):
        radius = i / 16
        tint.setAlphaF(strength * exp(-0.5 * radius * radius))
        gradient.setColorAt(i / 64, tint)
    p.save()
    p.translate(x, y)
    p.scale(sx, sy)
    p.fillRect(QRectF(-4, -4, 8, 8), gradient)
    p.restore()


@lru_cache(maxsize=1)
def _cover_background() -> QImage:
    """Style E, softened and dimmed before the white title is drawn."""
    layers = (
        ("#4B1421", 256, 18, 510, 123),
        ("#22132B", 295, 122, 187, 103),
        ("#08122B", 123, 299, 185, 95),
        ("#0A3052", 256, 485, 391, 128),
        ("#0A2E47", 257, 419, 143, 94),
    )
    image = QImage(512, 512, QImage.Format.Format_RGBA64_Premultiplied)
    image.fill(QColor("#050B19"))
    p = QPainter(image)
    p.setCompositionMode(QPainter.CompositionMode.CompositionMode_Plus)
    # Gaussian blur adds variances. Adjust each peak for its expanded area.
    blur, intensity = 48, 0.90
    for color, x, y, sx, sy in layers:
        rx, ry = hypot(sx, blur), hypot(sy, blur)
        _glow(p, color, x, y, rx, ry, intensity * sx * sy / (rx * ry))
    p.end()
    return image.convertToFormat(QImage.Format.Format_ARGB32_Premultiplied)


def _title_layout(title: str, size: int, width: float) -> QTextLayout:
    layout = QTextLayout(title, font(size))
    option = QTextOption()
    option.setWrapMode(QTextOption.WrapMode.WrapAtWordBoundaryOrAnywhere)
    layout.setTextOption(option)
    layout.beginLayout()
    y = 0.0
    while (line := layout.createLine()).isValid():
        line.setLineWidth(width)
        line.setPosition(QPointF((512 - line.naturalTextWidth()) / 2, y))
        y += line.height()
    layout.endLayout()
    return layout


def _centered_title(title: str) -> tuple[QTextLayout, float]:
    width = 462
    # Preserve one line for short titles. Give longer names room to wrap evenly.
    relative_width = QFontMetricsF(font(54)).horizontalAdvance(title) / width
    low, high = 12, 112 if relative_width <= 1 else 82
    max_height = 270 if relative_width < 3 else 354
    max_lines = 1 if relative_width <= 1 else 2
    while low < high:
        mid = (low + high + 1) // 2
        layout = _title_layout(title, mid, width)
        too_many_lines = relative_width <= 1.75 and layout.lineCount() > max_lines
        if layout.boundingRect().height() > max_height or too_many_lines:
            high = mid - 1
        else:
            low = mid
    layout = _title_layout(title, low, width)
    if layout.lineCount() > 1:
        # Reduce the line width until another break would be necessary.
        for limit in range(width - 10, width // 2, -10):
            trial = _title_layout(title, low, limit)
            if trial.lineCount() > layout.lineCount():
                break
            layout = trial
    top = (512 - layout.boundingRect().height()) / 2
    if layout.lineCount() == 1:
        ink = QFontMetricsF(layout.font()).tightBoundingRect(title)
        top = 258 - layout.lineAt(0).ascent() - ink.center().y()
    return layout, top


@lru_cache(maxsize=40)
def cover_art(title: str) -> QImage:
    title = title.strip() or "未命名曲包"
    if len(title) > 240:
        title = title[:239] + "…"
    image = _cover_background().copy()
    layout, top = _centered_title(title)
    p = QPainter(image)
    p.setRenderHint(QPainter.RenderHint.TextAntialiasing)
    p.setPen(QColor("#FFFFFF"))
    layout.draw(p, QPointF(0, top))
    p.end()
    return image


def read_cover(path: Path) -> QImage:
    reader = QImageReader(str(path))
    reader.setAutoTransform(True)
    size = reader.size()
    if not size.isValid() or size.width() * size.height() > 64_000_000:
        raise ValueError(f"封面不存在、过大或格式无效。\n{path}")
    if max(size.width(), size.height()) > 2048:
        reader.setScaledSize(size.scaled(2048, 2048, Qt.AspectRatioMode.KeepAspectRatio))
    img = reader.read()
    if img.isNull():
        raise ValueError(f"无法打开封面。\n{path}")
    side = min(img.width(), img.height())
    return img.copy((img.width()-side)//2, (img.height()-side)//2, side, side).scaled(
        512, 512, Qt.AspectRatioMode.IgnoreAspectRatio, Qt.TransformationMode.SmoothTransformation)


def png(img: QImage) -> bytes:
    data = QByteArray()
    buffer = QBuffer(data)
    buffer.open(QIODevice.OpenModeFlag.WriteOnly)
    if not img.save(buffer, "PNG"):
        raise OSError("生成 PNG 封面失败")
    return bytes(data)


def rounded(img: QImage, side: int, radius: int) -> QPixmap:
    result = _canvas(side * 2)
    result.setDevicePixelRatio(2)
    p = QPainter(result)
    p.setRenderHints(QPainter.RenderHint.Antialiasing | QPainter.RenderHint.SmoothPixmapTransform)
    path = QPainterPath()
    path.addRoundedRect(QRectF(0, 0, side, side), radius, radius)
    p.setClipPath(path)
    p.drawImage(QRect(0, 0, side, side), img)
    p.end()
    return QPixmap.fromImage(result)


def empty_art() -> QPixmap:
    img = QImage(520, 318, QImage.Format.Format_ARGB32_Premultiplied)
    img.fill(Qt.GlobalColor.transparent)
    img.setDevicePixelRatio(2)
    p = QPainter(img)
    p.setRenderHint(QPainter.RenderHint.Antialiasing)
    for x, y, length in [(25, 92, 4), (208, 23, 6), (40, 35, 8), (234, 86, 5), (213, 132, 3)]:
        p.setPen(_stroke("#8A92C4" if x % 2 else MINT, 2))
        _line(p, (x-length, y), (x+length, y))
        _line(p, (x, y-length), (x, y+length))
    p.setPen(Qt.PenStyle.NoPen)
    p.setBrush(QColor("#308D86"))
    p.drawRoundedRect(QRectF(59, 51, 142, 89), 12, 12)
    p.drawRoundedRect(QRectF(59, 39, 70, 43), 12, 12)
    _vinyl(p, 146, 65, 56, "#BBA5FF")
    p.setPen(Qt.PenStyle.NoPen)
    brush = QLinearGradient(60, 71, 190, 146)
    brush.setColorAt(0, QColor("#A0F4D2"))
    brush.setColorAt(1, QColor("#45D4BE"))
    p.setBrush(brush)
    p.drawRoundedRect(QRectF(54, 70, 152, 74), 12, 12)
    p.setPen(_stroke("#193B40", 5))
    for i, h in enumerate((8, 18, 30, 18, 38, 24, 12, 18, 6)):
        _line(p, (94 + 9 * i, 107 - h/2), (94 + 9 * i, 107 + h/2))
    p.end()
    return QPixmap.fromImage(img)
