"""Crisp QPainter-rendered vector icons for all recorder, annotation, webcam, and editor controls."""

from __future__ import annotations

import math
from PyQt6.QtCore import QPointF, QRectF, Qt
from PyQt6.QtGui import QBrush, QColor, QFont, QIcon, QPainter, QPainterPath, QPen, QPixmap


def _make_canvas(size: int) -> tuple[QPixmap, QPainter]:
    pm = QPixmap(size, size)
    pm.fill(Qt.GlobalColor.transparent)
    p = QPainter(pm)
    p.setRenderHint(QPainter.RenderHint.Antialiasing, True)
    return pm, p


def make_icon(name: str, color: str = "#E6E8EE", size: int = 24, accent: str = "#FF4D4F") -> QIcon:
    pm, p = _make_canvas(size)
    c = QColor(color)
    pen = QPen(c, max(1.6, size * 0.08), Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap, Qt.PenJoinStyle.RoundJoin)
    p.setPen(pen)
    p.setBrush(Qt.BrushStyle.NoBrush)
    s = float(size)

    if name == "logo":
        p.setPen(QPen(QColor("#EF4444"), s * 0.1))
        p.drawEllipse(QRectF(s * 0.14, s * 0.14, s * 0.72, s * 0.72))
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(QColor("#EF4444"))
        p.drawEllipse(QRectF(s * 0.30, s * 0.30, s * 0.40, s * 0.40))

    elif name == "fullscreen":
        p.drawRoundedRect(QRectF(s * 0.14, s * 0.18, s * 0.72, s * 0.50), s * 0.08, s * 0.08)
        p.drawLine(QPointF(s * 0.34, s * 0.80), QPointF(s * 0.66, s * 0.80))
        p.drawLine(QPointF(s * 0.50, s * 0.68), QPointF(s * 0.50, s * 0.80))

    elif name == "region":
        # Crop icon matching ApowerREC screenshot
        p.drawLine(QPointF(s * 0.28, s * 0.14), QPointF(s * 0.28, s * 0.72))
        p.drawLine(QPointF(s * 0.28, s * 0.72), QPointF(s * 0.86, s * 0.72))
        p.drawLine(QPointF(s * 0.14, s * 0.28), QPointF(s * 0.72, s * 0.28))
        p.drawLine(QPointF(s * 0.72, s * 0.28), QPointF(s * 0.72, s * 0.86))

    elif name == "window":
        # Gamepad / app window icon
        p.drawRoundedRect(QRectF(s * 0.14, s * 0.28, s * 0.72, s * 0.44), s * 0.20, s * 0.20)
        # D-pad left
        p.drawLine(QPointF(s * 0.27, s * 0.50), QPointF(s * 0.41, s * 0.50))
        p.drawLine(QPointF(s * 0.34, s * 0.43), QPointF(s * 0.34, s * 0.57))
        # Buttons right
        p.setBrush(c)
        p.setPen(Qt.PenStyle.NoPen)
        p.drawEllipse(QPointF(s * 0.64, s * 0.46), s * 0.045, s * 0.045)
        p.drawEllipse(QPointF(s * 0.72, s * 0.54), s * 0.045, s * 0.045)

    elif name in ("audio_both", "audio_system", "audio_mic", "audio_none"):
        # Speaker cone
        path = QPainterPath()
        path.moveTo(s * 0.16, s * 0.39)
        path.lineTo(s * 0.32, s * 0.39)
        path.lineTo(s * 0.50, s * 0.23)
        path.lineTo(s * 0.50, s * 0.77)
        path.lineTo(s * 0.32, s * 0.61)
        path.lineTo(s * 0.16, s * 0.61)
        path.closeSubpath()
        p.setBrush(c)
        p.setPen(Qt.PenStyle.NoPen)
        p.drawPath(path)

        p.setBrush(Qt.BrushStyle.NoBrush)
        p.setPen(pen)
        if name == "audio_none":
            p.setPen(QPen(QColor(accent), max(1.8, s * 0.09), Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap))
            p.drawLine(QPointF(s * 0.62, s * 0.38), QPointF(s * 0.84, s * 0.62))
            p.drawLine(QPointF(s * 0.84, s * 0.38), QPointF(s * 0.62, s * 0.62))
        elif name == "audio_mic":
            # Small mic badge on right
            p.drawRoundedRect(QRectF(s * 0.64, s * 0.28, s * 0.18, s * 0.28), s * 0.09, s * 0.09)
            p.drawArc(QRectF(s * 0.59, s * 0.36, s * 0.28, s * 0.28), 200 * 16, 140 * 16)
            p.drawLine(QPointF(s * 0.73, s * 0.64), QPointF(s * 0.73, s * 0.76))
        else:
            p.drawArc(QRectF(s * 0.46, s * 0.32, s * 0.24, s * 0.36), -50 * 16, 100 * 16)
            if name == "audio_both":
                p.drawArc(QRectF(s * 0.52, s * 0.20, s * 0.34, s * 0.60), -50 * 16, 100 * 16)

    elif name in ("webcam_on", "webcam_off"):
        # Webcam dome & base
        p.drawEllipse(QRectF(s * 0.24, s * 0.16, s * 0.52, s * 0.52))
        p.drawEllipse(QRectF(s * 0.40, s * 0.32, s * 0.20, s * 0.20))
        p.drawLine(QPointF(s * 0.32, s * 0.82), QPointF(s * 0.68, s * 0.82))
        p.drawLine(QPointF(s * 0.50, s * 0.68), QPointF(s * 0.50, s * 0.82))
        if name == "webcam_off":
            p.setPen(Qt.PenStyle.NoPen)
            p.setBrush(QColor(accent))
            p.drawEllipse(QRectF(s * 0.58, s * 0.52, s * 0.30, s * 0.30))
            p.setPen(QPen(QColor("#FFFFFF"), max(1.4, s * 0.07), Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap))
            p.drawLine(QPointF(s * 0.67, s * 0.61), QPointF(s * 0.79, s * 0.73))
            p.drawLine(QPointF(s * 0.79, s * 0.61), QPointF(s * 0.67, s * 0.73))

    elif name == "pause":
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(c)
        p.drawRoundedRect(QRectF(s * 0.24, s * 0.20, s * 0.19, s * 0.60), s * 0.05, s * 0.05)
        p.drawRoundedRect(QRectF(s * 0.57, s * 0.20, s * 0.19, s * 0.60), s * 0.05, s * 0.05)

    elif name == "play":
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(c)
        path = QPainterPath()
        path.moveTo(s * 0.28, s * 0.20)
        path.lineTo(s * 0.80, s * 0.50)
        path.lineTo(s * 0.28, s * 0.80)
        path.closeSubpath()
        p.drawPath(path)

    elif name == "stop":
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(QColor(accent))
        p.drawRoundedRect(QRectF(s * 0.20, s * 0.20, s * 0.60, s * 0.60), s * 0.14, s * 0.14)

    elif name == "camera":
        p.drawRoundedRect(QRectF(s * 0.14, s * 0.28, s * 0.72, s * 0.52), s * 0.10, s * 0.10)
        p.drawLine(QPointF(s * 0.34, s * 0.28), QPointF(s * 0.40, s * 0.18))
        p.drawLine(QPointF(s * 0.40, s * 0.18), QPointF(s * 0.60, s * 0.18))
        p.drawLine(QPointF(s * 0.60, s * 0.18), QPointF(s * 0.66, s * 0.28))
        p.drawEllipse(QRectF(s * 0.38, s * 0.42, s * 0.24, s * 0.24))

    elif name == "annotate":
        # Pen with underline matching annotation.jpg
        p.drawLine(QPointF(s * 0.22, s * 0.68), QPointF(s * 0.68, s * 0.22))
        p.drawLine(QPointF(s * 0.60, s * 0.16), QPointF(s * 0.78, s * 0.34))
        p.drawLine(QPointF(s * 0.22, s * 0.68), QPointF(s * 0.18, s * 0.78))
        p.drawLine(QPointF(s * 0.18, s * 0.78), QPointF(s * 0.30, s * 0.74))
        p.drawLine(QPointF(s * 0.20, s * 0.86), QPointF(s * 0.82, s * 0.86))

    elif name == "pip":
        p.drawRoundedRect(QRectF(s * 0.16, s * 0.20, s * 0.56, s * 0.44), s * 0.06, s * 0.06)
        p.setBrush(QColor("#22242A"))
        p.drawRoundedRect(QRectF(s * 0.44, s * 0.42, s * 0.40, s * 0.34), s * 0.06, s * 0.06)

    elif name == "rect":
        p.drawRect(QRectF(s * 0.18, s * 0.26, s * 0.64, s * 0.48))

    elif name == "ellipse":
        p.drawEllipse(QRectF(s * 0.18, s * 0.24, s * 0.64, s * 0.52))

    elif name == "line":
        p.drawLine(QPointF(s * 0.22, s * 0.78), QPointF(s * 0.78, s * 0.22))

    elif name == "arrow":
        p.drawLine(QPointF(s * 0.20, s * 0.80), QPointF(s * 0.78, s * 0.22))
        p.drawLine(QPointF(s * 0.78, s * 0.22), QPointF(s * 0.46, s * 0.22))
        p.drawLine(QPointF(s * 0.78, s * 0.22), QPointF(s * 0.78, s * 0.54))

    elif name == "brush":
        path = QPainterPath()
        path.moveTo(s * 0.20, s * 0.74)
        path.cubicTo(s * 0.34, s * 0.42, s * 0.58, s * 0.62, s * 0.78, s * 0.24)
        p.drawPath(path)

    elif name == "highlighter":
        pen2 = QPen(c, max(3.2, s * 0.18), Qt.PenStyle.SolidLine, Qt.PenCapStyle.FlatCap)
        p.setPen(pen2)
        p.drawLine(QPointF(s * 0.26, s * 0.70), QPointF(s * 0.74, s * 0.24))
        p.setPen(pen)
        p.drawLine(QPointF(s * 0.18, s * 0.82), QPointF(s * 0.54, s * 0.82))

    elif name == "text":
        # Crisp vector 'A' shape (independent of system font metrics)
        p.drawLine(QPointF(s * 0.24, s * 0.78), QPointF(s * 0.50, s * 0.20))
        p.drawLine(QPointF(s * 0.76, s * 0.78), QPointF(s * 0.50, s * 0.20))
        p.drawLine(QPointF(s * 0.33, s * 0.58), QPointF(s * 0.67, s * 0.58))

    elif name == "chevron_down":
        p.drawLine(QPointF(s * 0.25, s * 0.38), QPointF(s * 0.50, s * 0.64))
        p.drawLine(QPointF(s * 0.50, s * 0.64), QPointF(s * 0.75, s * 0.38))

    elif name in ("dot_sm", "dot_md", "dot_lg"):
        rad_map = {"dot_sm": 0.12, "dot_md": 0.21, "dot_lg": 0.32}
        r = s * rad_map[name]
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(c)
        p.drawEllipse(QPointF(s * 0.50, s * 0.50), r, r)

    elif name == "undo":
        p.drawArc(QRectF(s * 0.24, s * 0.34, s * 0.52, s * 0.44), 0, 160 * 16)
        p.drawLine(QPointF(s * 0.24, s * 0.44), QPointF(s * 0.20, s * 0.24))
        p.drawLine(QPointF(s * 0.24, s * 0.44), QPointF(s * 0.44, s * 0.44))

    elif name == "clear":
        # Eraser / trash
        p.drawRoundedRect(QRectF(s * 0.22, s * 0.36, s * 0.56, s * 0.36), s * 0.08, s * 0.08)
        p.drawLine(QPointF(s * 0.46, s * 0.36), QPointF(s * 0.46, s * 0.72))
        p.drawLine(QPointF(s * 0.18, s * 0.82), QPointF(s * 0.82, s * 0.82))

    elif name == "close":
        p.drawLine(QPointF(s * 0.26, s * 0.26), QPointF(s * 0.74, s * 0.74))
        p.drawLine(QPointF(s * 0.74, s * 0.26), QPointF(s * 0.26, s * 0.74))

    elif name == "minimize":
        p.drawLine(QPointF(s * 0.22, s * 0.54), QPointF(s * 0.78, s * 0.54))

    elif name == "menu":
        for y in (0.28, 0.50, 0.72):
            p.drawLine(QPointF(s * 0.20, s * y), QPointF(s * 0.80, s * y))

    elif name == "list":
        for y in (0.28, 0.50, 0.72):
            p.drawLine(QPointF(s * 0.32, s * y), QPointF(s * 0.82, s * y))
            p.setBrush(c)
            p.drawEllipse(QPointF(s * 0.20, s * y), s * 0.045, s * 0.045)
            p.setBrush(Qt.BrushStyle.NoBrush)

    elif name == "clock":
        p.drawEllipse(QRectF(s * 0.18, s * 0.18, s * 0.64, s * 0.64))
        p.drawLine(QPointF(s * 0.50, s * 0.50), QPointF(s * 0.50, s * 0.30))
        p.drawLine(QPointF(s * 0.50, s * 0.50), QPointF(s * 0.66, s * 0.56))

    elif name == "alarm":
        p.drawEllipse(QRectF(s * 0.20, s * 0.24, s * 0.60, s * 0.60))
        p.drawLine(QPointF(s * 0.20, s * 0.24), QPointF(s * 0.32, s * 0.14))
        p.drawLine(QPointF(s * 0.80, s * 0.24), QPointF(s * 0.68, s * 0.14))
        p.drawLine(QPointF(s * 0.50, s * 0.54), QPointF(s * 0.50, s * 0.36))
        p.drawLine(QPointF(s * 0.50, s * 0.54), QPointF(s * 0.64, s * 0.58))

    elif name == "circle_shape":
        p.drawEllipse(QRectF(s * 0.20, s * 0.20, s * 0.60, s * 0.60))

    elif name == "square_shape":
        p.drawRoundedRect(QRectF(s * 0.20, s * 0.20, s * 0.60, s * 0.60), s * 0.10, s * 0.10)

    elif name == "mirror":
        p.drawLine(QPointF(s * 0.50, s * 0.16), QPointF(s * 0.50, s * 0.84))
        p.drawLine(QPointF(s * 0.18, s * 0.50), QPointF(s * 0.38, s * 0.30))
        p.drawLine(QPointF(s * 0.18, s * 0.50), QPointF(s * 0.38, s * 0.70))
        p.drawLine(QPointF(s * 0.82, s * 0.50), QPointF(s * 0.62, s * 0.30))
        p.drawLine(QPointF(s * 0.82, s * 0.50), QPointF(s * 0.62, s * 0.70))

    elif name == "scissors":
        p.drawEllipse(QRectF(s * 0.18, s * 0.58, s * 0.20, s * 0.20))
        p.drawEllipse(QRectF(s * 0.62, s * 0.58, s * 0.20, s * 0.20))
        p.drawLine(QPointF(s * 0.34, s * 0.60), QPointF(s * 0.72, s * 0.20))
        p.drawLine(QPointF(s * 0.66, s * 0.60), QPointF(s * 0.28, s * 0.20))

    elif name == "folder":
        path = QPainterPath()
        path.moveTo(s * 0.14, s * 0.28)
        path.lineTo(s * 0.40, s * 0.28)
        path.lineTo(s * 0.48, s * 0.36)
        path.lineTo(s * 0.86, s * 0.36)
        path.lineTo(s * 0.86, s * 0.76)
        path.lineTo(s * 0.14, s * 0.76)
        path.closeSubpath()
        p.drawPath(path)

    elif name == "export":
        p.drawLine(QPointF(s * 0.50, s * 0.64), QPointF(s * 0.50, s * 0.18))
        p.drawLine(QPointF(s * 0.50, s * 0.18), QPointF(s * 0.32, s * 0.36))
        p.drawLine(QPointF(s * 0.50, s * 0.18), QPointF(s * 0.68, s * 0.36))
        p.drawLine(QPointF(s * 0.20, s * 0.58), QPointF(s * 0.20, s * 0.80))
        p.drawLine(QPointF(s * 0.20, s * 0.80), QPointF(s * 0.80, s * 0.80))
        p.drawLine(QPointF(s * 0.80, s * 0.80), QPointF(s * 0.80, s * 0.58))

    elif name == "trash":
        p.drawLine(QPointF(s * 0.20, s * 0.28), QPointF(s * 0.80, s * 0.28))
        p.drawLine(QPointF(s * 0.40, s * 0.18), QPointF(s * 0.60, s * 0.18))
        p.drawRoundedRect(QRectF(s * 0.28, s * 0.28, s * 0.44, s * 0.54), s * 0.06, s * 0.06)
        p.drawLine(QPointF(s * 0.42, s * 0.42), QPointF(s * 0.42, s * 0.68))
        p.drawLine(QPointF(s * 0.58, s * 0.42), QPointF(s * 0.58, s * 0.68))

    p.end()
    return QIcon(pm)
