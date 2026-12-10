"""Hollow frameless region selector (red dashed L-corners) & recording border (cyan dashed)."""

from __future__ import annotations

from PyQt6.QtCore import QPoint, QRect, Qt, pyqtSignal
from PyQt6.QtGui import QColor, QFont, QPainter, QPen, QRegion
from PyQt6.QtWidgets import QApplication, QWidget

from core.win32_utils import set_window_click_through, set_window_exclude_from_capture

BORDER_HIT = 14  # Thickness of interactive hollow frame ring
CORNER_LEN = 30
MIN_W = 240
MIN_H = 160


class RegionFrameOverlay(QWidget):
    """
    A hollow always-on-top frame showing the capture region:
    - 'select' mode: Red dashed border + thick red L-corner handles (ApowerREC style).
      Because the interior is masked out via setMask(), desktop apps inside stay clickable!
    - 'recording' mode: Cyan/white dashed border (annotation.jpg style), 100% click-through
      and excluded from screen capture.
    """

    region_changed = pyqtSignal(QRect)

    def __init__(self, initial_rect: QRect, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setWindowFlags(
            Qt.WindowType.FramelessWindowHint
            | Qt.WindowType.WindowStaysOnTopHint
            | Qt.WindowType.Tool
        )
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground, True)
        self.setMouseTracking(True)

        self._mode = "select"  # "select" or "recording"
        self._exclude_from_capture = True
        self._drag_action: str | None = None
        self._drag_origin_global = QPoint()
        self._drag_origin_geom = QRect()

        # Frame outer geometry includes BORDER_HIT padding around the actual capture region
        self.set_capture_rect(initial_rect)

    def set_exclude_from_capture(self, exclude: bool) -> None:
        self._exclude_from_capture = exclude
        if self.isVisible():
            set_window_exclude_from_capture(int(self.winId()), exclude)

    def set_capture_rect(self, capture_rect: QRect) -> None:
        w = max(MIN_W, capture_rect.width())
        h = max(MIN_H, capture_rect.height())
        # Ensure even logical dimensions for cleaner scaling
        w = w - (w % 2)
        h = h - (h % 2)
        outer = QRect(
            capture_rect.x() - BORDER_HIT,
            capture_rect.y() - BORDER_HIT,
            w + BORDER_HIT * 2,
            h + BORDER_HIT * 2,
        )
        self.setGeometry(outer)
        self._update_hollow_mask()
        self.update()
        self.region_changed.emit(self.capture_rect())

    def capture_rect(self) -> QRect:
        g = self.geometry()
        return QRect(
            g.x() + BORDER_HIT,
            g.y() + BORDER_HIT,
            max(MIN_W, g.width() - BORDER_HIT * 2),
            max(MIN_H, g.height() - BORDER_HIT * 2),
        )

    def physical_capture_rect(self) -> tuple[int, int, int, int]:
        """Convert logical Qt coordinates to Windows physical pixels for FFmpeg."""
        r = self.capture_rect()
        screen = QApplication.screenAt(r.center()) or QApplication.primaryScreen()
        dpr = screen.devicePixelRatio() if screen else 1.0
        # Qt screen geometry origin + offset scaled by DPR
        sg = screen.geometry() if screen else QRect(0, 0, 1920, 1080)
        px = int(round(sg.x() * dpr + (r.x() - sg.x()) * dpr))
        py = int(round(sg.y() * dpr + (r.y() - sg.y()) * dpr))
        pw = int(round(r.width() * dpr))
        ph = int(round(r.height() * dpr))
        pw = pw - (pw % 2)
        ph = ph - (ph % 2)
        return (px, py, max(2, pw), max(2, ph))

    def set_mode(self, mode: str) -> None:
        self._mode = mode
        self._update_hollow_mask()
        if self.isVisible():
            set_window_click_through(int(self.winId()), mode == "recording")
            set_window_exclude_from_capture(int(self.winId()), self._exclude_from_capture)
        self.update()

    def showEvent(self, event) -> None:
        super().showEvent(event)
        self._update_hollow_mask()
        set_window_click_through(int(self.winId()), self._mode == "recording")
        set_window_exclude_from_capture(int(self.winId()), self._exclude_from_capture)

    def resizeEvent(self, event) -> None:
        super().resizeEvent(event)
        self._update_hollow_mask()

    def _update_hollow_mask(self) -> None:
        outer = QRegion(self.rect())
        inner_rect = self.rect().adjusted(BORDER_HIT, BORDER_HIT, -BORDER_HIT, -BORDER_HIT)
        if inner_rect.isValid():
            ring = outer.subtracted(QRegion(inner_rect))
            # Also keep top dimension badge area clickable for dragging in select mode
            if self._mode == "select":
                badge = QRect(BORDER_HIT + 12, BORDER_HIT, 130, 26)
                ring = ring.united(QRegion(badge))
            self.setMask(ring)
        else:
            self.clearMask()

    def _hit_test(self, pos: QPoint) -> str | None:
        if self._mode != "select":
            return None
        w, h = self.width(), self.height()
        x, y = pos.x(), pos.y()
        m = BORDER_HIT + 14

        left = x <= m
        right = x >= w - m
        top = y <= m
        bottom = y >= h - m

        if top and left:
            return "tl"
        if top and right:
            return "tr"
        if bottom and left:
            return "bl"
        if bottom and right:
            return "br"
        if top:
            return "t"
        if bottom:
            return "b"
        if left:
            return "l"
        if right:
            return "r"
        return "move"

    def _cursor_for_hit(self, hit: str | None) -> Qt.CursorShape:
        mapping = {
            "tl": Qt.CursorShape.SizeFDiagCursor,
            "br": Qt.CursorShape.SizeFDiagCursor,
            "tr": Qt.CursorShape.SizeBDiagCursor,
            "bl": Qt.CursorShape.SizeBDiagCursor,
            "t": Qt.CursorShape.SizeVerCursor,
            "b": Qt.CursorShape.SizeVerCursor,
            "l": Qt.CursorShape.SizeHorCursor,
            "r": Qt.CursorShape.SizeHorCursor,
            "move": Qt.CursorShape.SizeAllCursor,
        }
        return mapping.get(hit or "", Qt.CursorShape.ArrowCursor)

    def mousePressEvent(self, event) -> None:
        if self._mode != "select" or event.button() != Qt.MouseButton.LeftButton:
            return
        pos = event.position().toPoint()
        # Check if clicking the top dimension pill -> move whole frame
        if QRect(BORDER_HIT + 10, 0, 140, BORDER_HIT + 28).contains(pos):
            self._drag_action = "move"
        else:
            self._drag_action = self._hit_test(pos)
        self._drag_origin_global = event.globalPosition().toPoint()
        self._drag_origin_geom = self.geometry()

    def mouseMoveEvent(self, event) -> None:
        if self._mode != "select":
            return
        if self._drag_action is None:
            pos = event.position().toPoint()
            if QRect(BORDER_HIT + 10, 0, 140, BORDER_HIT + 28).contains(pos):
                self.setCursor(Qt.CursorShape.SizeAllCursor)
            else:
                self.setCursor(self._cursor_for_hit(self._hit_test(pos)))
            return

        delta = event.globalPosition().toPoint() - self._drag_origin_global
        g = QRect(self._drag_origin_geom)
        act = self._drag_action
        min_outer_w = MIN_W + BORDER_HIT * 2
        min_outer_h = MIN_H + BORDER_HIT * 2

        if act == "move":
            g.translate(delta)
        else:
            if "l" in act:
                new_left = min(g.right() - min_outer_w + 1, g.left() + delta.x())
                g.setLeft(new_left)
            if "r" in act:
                new_right = max(g.left() + min_outer_w - 1, g.right() + delta.x())
                g.setRight(new_right)
            if "t" in act:
                new_top = min(g.bottom() - min_outer_h + 1, g.top() + delta.y())
                g.setTop(new_top)
            if "b" in act:
                new_bottom = max(g.top() + min_outer_h - 1, g.bottom() + delta.y())
                g.setBottom(new_bottom)

        self.setGeometry(g)
        self.region_changed.emit(self.capture_rect())
        self.update()

    def mouseReleaseEvent(self, event) -> None:
        if self._drag_action is not None:
            self._drag_action = None
            # Snap to even capture size
            self.set_capture_rect(self.capture_rect())

    def paintEvent(self, event) -> None:
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing, True)

        # Frame sits just outside the exact capture rect
        r = QRect(
            BORDER_HIT - 2,
            BORDER_HIT - 2,
            self.width() - (BORDER_HIT - 2) * 2,
            self.height() - (BORDER_HIT - 2) * 2,
        )

        if self._mode == "select":
            # Red dashed outline matching how-to-use-apowerrec.jpg
            dash_pen = QPen(QColor("#F43F5E"), 2.0, Qt.PenStyle.DashLine)
            dash_pen.setDashPattern([6, 5])
            p.setPen(dash_pen)
            p.setBrush(Qt.BrushStyle.NoBrush)
            p.drawRect(r)

            # Thick red L-corner brackets
            corner_pen = QPen(QColor("#EF4444"), 4.5, Qt.PenStyle.SolidLine, Qt.PenCapStyle.SquareCap)
            p.setPen(corner_pen)
            x1, y1, x2, y2 = r.left(), r.top(), r.right(), r.bottom()
            L = min(CORNER_LEN, r.width() // 4, r.height() // 4)
            # Top-Left
            p.drawLine(x1, y1, x1 + L, y1)
            p.drawLine(x1, y1, x1, y1 + L)
            # Top-Right
            p.drawLine(x2 - L, y1, x2, y1)
            p.drawLine(x2, y1, x2, y1 + L)
            # Bottom-Left
            p.drawLine(x1, y2 - L, x1, y2)
            p.drawLine(x1, y2, x1 + L, y2)
            # Bottom-Right
            p.drawLine(x2 - L, y2, x2, y2)
            p.drawLine(x2, y2 - L, x2, y2)

            # Draggable dimension badge inside top-left
            cr = self.capture_rect()
            badge = QRect(BORDER_HIT + 12, BORDER_HIT + 1, 126, 24)
            p.setPen(Qt.PenStyle.NoPen)
            p.setBrush(QColor(24, 26, 32, 220))
            p.drawRoundedRect(badge, 5, 5)
            p.setPen(QColor("#F8FAFC"))
            p.setFont(QFont("Segoe UI", 9, QFont.Weight.DemiBold))
            p.drawText(badge, Qt.AlignmentFlag.AlignCenter, f"✥ {cr.width()} × {cr.height()}")
        else:
            # Cyan/white alternating dashed border matching annotation.jpg
            base_pen = QPen(QColor("#FFFFFF"), 3.0, Qt.PenStyle.SolidLine)
            p.setPen(base_pen)
            p.setBrush(Qt.BrushStyle.NoBrush)
            p.drawRect(r)

            cyan_dash = QPen(QColor("#22D3EE"), 3.0, Qt.PenStyle.DashLine)
            cyan_dash.setDashPattern([8, 6])
            p.setPen(cyan_dash)
            p.drawRect(r)

        p.end()
