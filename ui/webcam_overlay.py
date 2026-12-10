"""Always-on-top draggable & resizable Webcam overlay supporting Circle, Square, and Rounded Square."""

from __future__ import annotations

import cv2
import numpy as np
from PyQt6.QtCore import QPoint, QRect, QRectF, QSize, Qt, pyqtSignal
from PyQt6.QtGui import QColor, QFont, QImage, QPainter, QPainterPath, QPen, QPixmap
from PyQt6.QtWidgets import QHBoxLayout, QMenu, QToolButton, QWidget

from ui.icons import make_icon
from ui.styles import DARK_DIALOG_QSS

MIN_CAM_SIZE = 120
MAX_CAM_SIZE = 500
RESIZE_GRIP = 22


class WebcamOverlay(QWidget):
    """
    Frameless transparent always-on-top webcam window.
    Can be dragged anywhere and resized even DURING screen recording.
    Supports switching seamlessly between Circle, Square, and Rounded Square.
    """

    shape_changed = pyqtSignal(str)
    mirror_changed = pyqtSignal(bool)
    size_changed = pyqtSignal(int)
    position_changed = pyqtSignal(int, int)
    border_color_changed = pyqtSignal(str)
    close_clicked = pyqtSignal()

    def __init__(
        self,
        shape: str = "circle",
        size: int = 220,
        mirror: bool = True,
        border_color: str = "#00D4FF",
        border_width: int = 4,
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(parent)
        self.setWindowFlags(
            Qt.WindowType.FramelessWindowHint
            | Qt.WindowType.WindowStaysOnTopHint
            | Qt.WindowType.Tool
        )
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground, True)
        self.setMouseTracking(True)

        self._shape = shape  # "circle", "square", "rounded"
        self._size = max(MIN_CAM_SIZE, min(MAX_CAM_SIZE, int(size)))
        self._mirror = mirror
        self._border_color = border_color
        self._border_width = border_width
        self._frame_pixmap: QPixmap | None = None
        self._status_msg = "正在開啟攝影機…"

        self._hovered = False
        self._dragging = False
        self._resizing = False
        self._drag_offset = QPoint()
        self._resize_origin_global = QPoint()
        self._resize_origin_size = self._size

        self._build_hover_bar()
        self._apply_geometry_for_shape()

    def _build_hover_bar(self) -> None:
        self._hover_bar = QWidget(self)
        self._hover_bar.setStyleSheet(
            """
            QWidget {
                background-color: rgba(24, 26, 32, 215);
                border: 1px solid rgba(255, 255, 255, 45);
                border-radius: 14px;
            }
            QToolButton {
                background: transparent;
                border: none;
                border-radius: 10px;
                padding: 3px;
            }
            QToolButton:hover {
                background-color: rgba(255, 255, 255, 36);
            }
            """
        )
        lay = QHBoxLayout(self._hover_bar)
        lay.setContentsMargins(6, 3, 6, 3)
        lay.setSpacing(4)

        self.btn_shape = QToolButton()
        self.btn_shape.setFixedSize(24, 24)
        self.btn_shape.setIconSize(QSize(16, 16))
        self.btn_shape.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_shape.setToolTip("切換形狀（圓形 / 方形 / 圓角方形）")
        self.btn_shape.clicked.connect(self._cycle_shape)
        lay.addWidget(self.btn_shape)

        self.btn_mirror = QToolButton()
        self.btn_mirror.setFixedSize(24, 24)
        self.btn_mirror.setIconSize(QSize(16, 16))
        self.btn_mirror.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_mirror.setToolTip("水平鏡像翻轉")
        self.btn_mirror.clicked.connect(self._toggle_mirror)
        lay.addWidget(self.btn_mirror)

        self.btn_close = QToolButton()
        self.btn_close.setFixedSize(24, 24)
        self.btn_close.setIconSize(QSize(14, 14))
        self.btn_close.setIcon(make_icon("close", "#F87171", 14))
        self.btn_close.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_close.setToolTip("隱藏攝影機視窗")
        self.btn_close.clicked.connect(self.close_clicked.emit)
        lay.addWidget(self.btn_close)

        self._hover_bar.adjustSize()
        self._hover_bar.hide()
        self._refresh_hover_icons()

    def _refresh_hover_icons(self) -> None:
        shape_icon = "square_shape" if self._shape == "circle" else "circle_shape"
        self.btn_shape.setIcon(make_icon(shape_icon, "#22D3EE", 16))
        self.btn_mirror.setIcon(make_icon("mirror", "#22D3EE" if self._mirror else "#D1D5DB", 16))

    def _apply_geometry_for_shape(self) -> None:
        center = self.geometry().center() if self.width() > 0 else None
        if self._shape == "circle":
            w, h = self._size, self._size
        else:
            # 4:3 pleasing rectangle for square / rounded mode
            w = int(round(self._size * 1.25))
            h = self._size
        self.setFixedSize(w, h)
        if center is not None and self.isVisible():
            self.move(center.x() - w // 2, center.y() - h // 2)
        self._reposition_hover_bar()
        self.update()

    def _reposition_hover_bar(self) -> None:
        bw = self._hover_bar.width()
        bh = self._hover_bar.height()
        self._hover_bar.move((self.width() - bw) // 2, self.height() - bh - 12)

    def set_shape(self, shape: str) -> None:
        if shape in ("circle", "square", "rounded"):
            self._shape = shape
            self._refresh_hover_icons()
            self._apply_geometry_for_shape()

    def set_mirror(self, mirror: bool) -> None:
        self._mirror = bool(mirror)
        self._refresh_hover_icons()
        self.update()

    def set_border_color(self, color: str) -> None:
        self._border_color = color
        self.update()

    def set_size_px(self, size: int) -> None:
        self._size = max(MIN_CAM_SIZE, min(MAX_CAM_SIZE, int(size)))
        self._apply_geometry_for_shape()

    def set_status_message(self, msg: str) -> None:
        self._status_msg = msg
        self.update()

    def update_frame(self, bgr_frame: np.ndarray) -> None:
        if bgr_frame is None:
            return
        frame = cv2.flip(bgr_frame, 1) if self._mirror else bgr_frame
        rgb = cv2.cvtColor(frame, cv2.COLOR_BGR2RGB)
        h, w, ch = rgb.shape
        qimg = QImage(rgb.data, w, h, ch * w, QImage.Format.Format_RGB888).copy()
        self._frame_pixmap = QPixmap.fromImage(qimg)
        self.update()

    def _cycle_shape(self) -> None:
        order = ["circle", "square", "rounded"]
        nxt = order[(order.index(self._shape) + 1) % len(order)]
        self.set_shape(nxt)
        self.shape_changed.emit(nxt)

    def _toggle_mirror(self) -> None:
        self.set_mirror(not self._mirror)
        self.mirror_changed.emit(self._mirror)

    def _in_resize_zone(self, pos: QPoint) -> bool:
        return pos.x() >= self.width() - RESIZE_GRIP and pos.y() >= self.height() - RESIZE_GRIP

    def enterEvent(self, event) -> None:
        self._hovered = True
        self._reposition_hover_bar()
        self._hover_bar.show()
        self.update()

    def leaveEvent(self, event) -> None:
        self._hovered = False
        if not self._dragging and not self._resizing:
            self._hover_bar.hide()
        self.update()

    def wheelEvent(self, event) -> None:
        delta = event.angleDelta().y()
        step = 14 if delta > 0 else -14
        new_size = max(MIN_CAM_SIZE, min(MAX_CAM_SIZE, self._size + step))
        if new_size != self._size:
            self.set_size_px(new_size)
            self.size_changed.emit(self._size)

    def contextMenuEvent(self, event) -> None:
        menu = QMenu(self)
        menu.setStyleSheet(DARK_DIALOG_QSS)

        shapes = {}
        for k, label in [("circle", "圓形 (Circle)"), ("square", "方形 (Square)"), ("rounded", "圓角方形 (Rounded)")]:
            a = menu.addAction(label)
            a.setCheckable(True)
            a.setChecked(self._shape == k)
            shapes[a] = k

        menu.addSeparator()
        act_mirror = menu.addAction("水平鏡像翻轉")
        act_mirror.setCheckable(True)
        act_mirror.setChecked(self._mirror)

        border_menu = menu.addMenu("邊框顏色")
        borders = {}
        for color_hex, label in [
            ("#00D4FF", "科技藍"),
            ("#FFFFFF", "純白"),
            ("#EF4444", "錄影紅"),
            ("#22C55E", "翠綠"),
            ("none", "無邊框"),
        ]:
            a = border_menu.addAction(label)
            a.setCheckable(True)
            a.setChecked(self._border_color == color_hex)
            borders[a] = color_hex

        menu.addSeparator()
        act_close = menu.addAction("隱藏攝影機")

        chosen = menu.exec(event.globalPos())
        if chosen in shapes:
            self.set_shape(shapes[chosen])
            self.shape_changed.emit(shapes[chosen])
        elif chosen == act_mirror:
            self._toggle_mirror()
        elif chosen in borders:
            self.set_border_color(borders[chosen])
            self.border_color_changed.emit(borders[chosen])
        elif chosen == act_close:
            self.close_clicked.emit()

    def mousePressEvent(self, event) -> None:
        if event.button() == Qt.MouseButton.LeftButton:
            pos = event.position().toPoint()
            if self._in_resize_zone(pos):
                self._resizing = True
                self._resize_origin_global = event.globalPosition().toPoint()
                self._resize_origin_size = self._size
            else:
                self._dragging = True
                self._drag_offset = event.globalPosition().toPoint() - self.frameGeometry().topLeft()

    def mouseMoveEvent(self, event) -> None:
        pos = event.position().toPoint()
        if self._resizing:
            delta = event.globalPosition().toPoint() - self._resize_origin_global
            d = max(delta.x(), delta.y())
            new_size = max(MIN_CAM_SIZE, min(MAX_CAM_SIZE, self._resize_origin_size + d))
            if new_size != self._size:
                self._size = new_size
                w = new_size if self._shape == "circle" else int(round(new_size * 1.25))
                self.setFixedSize(w, new_size)
                self._reposition_hover_bar()
                self.update()
        elif self._dragging:
            self.move(event.globalPosition().toPoint() - self._drag_offset)
        else:
            if self._in_resize_zone(pos):
                self.setCursor(Qt.CursorShape.SizeFDiagCursor)
            else:
                self.setCursor(Qt.CursorShape.OpenHandCursor)

    def mouseReleaseEvent(self, event) -> None:
        if self._dragging:
            self._dragging = False
            self.position_changed.emit(self.x(), self.y())
        if self._resizing:
            self._resizing = False
            self.size_changed.emit(self._size)
        if not self._hovered:
            self._hover_bar.hide()

    def paintEvent(self, event) -> None:
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        p.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform, True)

        pad = max(4, self._border_width)
        rect = QRectF(pad, pad, self.width() - pad * 2, self.height() - pad * 2)

        clip_path = QPainterPath()
        if self._shape == "circle":
            clip_path.addEllipse(rect)
        elif self._shape == "rounded":
            clip_path.addRoundedRect(rect, 22.0, 22.0)
        else:
            clip_path.addRoundedRect(rect, 6.0, 6.0)

        p.save()
        p.setClipPath(clip_path)

        if self._frame_pixmap is not None and not self._frame_pixmap.isNull():
            # Center-crop (cover) the pixmap into rect without distortion
            pm = self._frame_pixmap
            pw, ph = pm.width(), pm.height()
            rw, rh = rect.width(), rect.height()
            scale = max(rw / max(1, pw), rh / max(1, ph))
            sw, sh = pw * scale, ph * scale
            dx = rect.x() + (rw - sw) / 2.0
            dy = rect.y() + (rh - sh) / 2.0
            p.drawPixmap(QRectF(dx, dy, sw, sh), pm, QRectF(0, 0, pw, ph))
        else:
            p.fillPath(clip_path, QColor(24, 27, 34, 235))
            p.setPen(QColor("#CBD5E1"))
            p.setFont(QFont("Microsoft JhengHei UI", 10))
            p.drawText(rect, Qt.AlignmentFlag.AlignCenter, self._status_msg)

        p.restore()

        # Crisp border ring
        if self._border_color and self._border_color != "none":
            pen = QPen(QColor(self._border_color), float(self._border_width))
            p.setPen(pen)
            p.setBrush(Qt.BrushStyle.NoBrush)
            p.drawPath(clip_path)

        # Subtle resize grip indicator on hover
        if self._hovered:
            p.setPen(QPen(QColor(255, 255, 255, 190), 2.0, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap))
            rx, ry = self.width() - 8, self.height() - 8
            p.drawLine(rx - 8, ry, rx, ry - 8)
            p.drawLine(rx - 4, ry, rx, ry - 4)

        p.end()
