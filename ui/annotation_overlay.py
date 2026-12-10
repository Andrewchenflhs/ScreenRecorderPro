"""Real-time desktop annotation canvas & 2-row floating toolbar matching annotation.jpg."""

from __future__ import annotations

import math
from dataclasses import dataclass, field
from PyQt6.QtCore import QPoint, QPointF, QRect, QRectF, QSize, Qt, pyqtSignal
from PyQt6.QtGui import QColor, QFont, QPainter, QPainterPath, QPen, QPolygonF
from PyQt6.QtWidgets import (
    QFrame,
    QGridLayout,
    QHBoxLayout,
    QLineEdit,
    QToolButton,
    QVBoxLayout,
    QWidget,
)

from core.win32_utils import set_window_click_through, set_window_exclude_from_capture
from ui.icons import make_icon

# 2x12 = 24-color palette faithfully inspired by annotation.jpg
PALETTE_24 = [
    "#000000", "#1E293B", "#15803D", "#2563EB", "#10B981", "#7F1D1D",
    "#7C3AED", "#818CF8", "#86EFAC", "#EF4444", "#E879F9", "#FACC15",
    "#FFFFFF", "#3B82F6", "#22C55E", "#22D3EE", "#06B6D4", "#9333EA",
    "#A16207", "#84CC16", "#67E8F9", "#EC4899", "#F97316", "#FEF08A",
]

STROKE_SIZES = [3, 6, 11]


@dataclass
class DrawItem:
    tool: str  # "rect", "ellipse", "line", "arrow", "brush", "highlighter", "text"
    color: str
    width: int
    start: QPointF = field(default_factory=QPointF)
    end: QPointF = field(default_factory=QPointF)
    points: list[QPointF] = field(default_factory=list)
    text: str = ""


class AnnotationToolbar(QWidget):
    """
    2-row dark floating annotation panel matching annotation.jpg:
    Row 1: Rect, Ellipse, Line, Arrow, Brush, Highlighter, Text | Undo, Clear, Close
    Row 2: 3 stroke sizes | Active Color Swatch | 2x12 color grid
    """

    tool_changed = pyqtSignal(str)
    color_changed = pyqtSignal(str)
    stroke_changed = pyqtSignal(int)
    undo_clicked = pyqtSignal()
    clear_clicked = pyqtSignal()
    close_clicked = pyqtSignal()

    def __init__(self, exclude_from_capture: bool = True, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._exclude = exclude_from_capture
        self._active_tool = "arrow"
        self._active_color = "#EF4444"
        self._active_stroke = STROKE_SIZES[1]
        self._drag_offset: QPoint | None = None

        self.setWindowFlags(
            Qt.WindowType.FramelessWindowHint
            | Qt.WindowType.WindowStaysOnTopHint
            | Qt.WindowType.Tool
        )
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground, True)
        self.setFixedSize(412, 96)

        self._tool_btns: dict[str, QToolButton] = {}
        self._size_btns: dict[int, QToolButton] = {}
        self._build_ui()
        self._refresh_selections()

    def _build_ui(self) -> None:
        root = QVBoxLayout(self)
        root.setContentsMargins(12, 8, 12, 8)
        root.setSpacing(8)

        # ---- Row 1: Drawing Tools ----
        row1 = QHBoxLayout()
        row1.setSpacing(6)

        tools = [
            ("rect", "矩形"),
            ("ellipse", "橢圓 / 圓形"),
            ("line", "直線"),
            ("arrow", "箭頭"),
            ("brush", "畫筆"),
            ("highlighter", "螢光筆"),
            ("text", "文字標註"),
        ]
        for key, tip in tools:
            b = QToolButton()
            b.setFixedSize(32, 30)
            b.setIconSize(QSize(20, 20))
            b.setToolTip(tip)
            b.setCursor(Qt.CursorShape.PointingHandCursor)
            b.clicked.connect(lambda _checked=False, k=key: self._select_tool(k))
            self._tool_btns[key] = b
            row1.addWidget(b)

        row1.addWidget(self._vdiv(22))

        for icon_name, tip, sig in [
            ("undo", "復原上一筆 (Ctrl+Z)", self.undo_clicked),
            ("clear", "清除所有標註", self.clear_clicked),
            ("close", "關閉畫筆模式（恢復桌面點擊）", self.close_clicked),
        ]:
            b = QToolButton()
            b.setFixedSize(32, 30)
            b.setIconSize(QSize(19, 19))
            b.setIcon(make_icon(icon_name, "#E5E7EB", 19))
            b.setToolTip(tip)
            b.setCursor(Qt.CursorShape.PointingHandCursor)
            b.setStyleSheet(
                """
                QToolButton { background: transparent; border: none; border-radius: 5px; }
                QToolButton:hover { background: rgba(255,255,255,32); }
                """
            )
            b.clicked.connect(sig.emit)
            row1.addWidget(b)

        row1.addStretch()
        root.addLayout(row1)

        # ---- Row 2: Stroke Sizes + Active Swatch + 2x12 Palette ----
        row2 = QHBoxLayout()
        row2.setSpacing(8)

        for sz, dot_icon in zip(STROKE_SIZES, ("dot_sm", "dot_md", "dot_lg")):
            b = QToolButton()
            b.setFixedSize(28, 28)
            b.setIconSize(QSize(20, 20))
            b.setCursor(Qt.CursorShape.PointingHandCursor)
            b.setToolTip(f"筆畫粗細 {sz}px")
            b.setProperty("dot_icon", dot_icon)
            b.clicked.connect(lambda _checked=False, s=sz: self._select_stroke(s))
            self._size_btns[sz] = b
            row2.addWidget(b)

        row2.addWidget(self._vdiv(26))

        self.active_color_box = QFrame()
        self.active_color_box.setFixedSize(30, 30)
        row2.addWidget(self.active_color_box)

        grid = QGridLayout()
        grid.setContentsMargins(0, 0, 0, 0)
        grid.setHorizontalSpacing(3)
        grid.setVerticalSpacing(3)
        for i, hex_c in enumerate(PALETTE_24):
            cb = QToolButton()
            cb.setFixedSize(16, 14)
            cb.setCursor(Qt.CursorShape.PointingHandCursor)
            cb.setStyleSheet(
                f"""
                QToolButton {{
                    background-color: {hex_c};
                    border: 1px solid #6B7280;
                    border-radius: 2px;
                }}
                QToolButton:hover {{
                    border: 1px solid #FFFFFF;
                }}
                """
            )
            cb.clicked.connect(lambda _checked=False, c=hex_c: self._select_color(c))
            grid.addWidget(cb, i // 12, i % 12)
        row2.addLayout(grid)
        row2.addStretch()

        root.addLayout(row2)

    def _vdiv(self, height: int) -> QFrame:
        f = QFrame()
        f.setFrameShape(QFrame.Shape.VLine)
        f.setFixedHeight(height)
        f.setStyleSheet("background-color: #525766; max-width: 1px; border: none;")
        return f

    def set_exclude_from_capture(self, exclude: bool) -> None:
        self._exclude = exclude
        if self.isVisible():
            set_window_exclude_from_capture(int(self.winId()), exclude)

    def _select_tool(self, tool: str) -> None:
        self._active_tool = tool
        self._refresh_selections()
        self.tool_changed.emit(tool)

    def _select_color(self, color: str) -> None:
        self._active_color = color
        self._refresh_selections()
        self.color_changed.emit(color)

    def _select_stroke(self, stroke: int) -> None:
        self._active_stroke = stroke
        self._refresh_selections()
        self.stroke_changed.emit(stroke)

    def _refresh_selections(self) -> None:
        for key, btn in self._tool_btns.items():
            active = key == self._active_tool
            btn.setIcon(make_icon(key, "#22D3EE" if active else "#E5E7EB", 20))
            btn.setStyleSheet(
                f"""
                QToolButton {{
                    background: {'rgba(34, 211, 238, 45)' if active else 'transparent'};
                    border: {'1px solid #22D3EE' if active else 'none'};
                    border-radius: 5px;
                }}
                QToolButton:hover {{ background: rgba(255,255,255,34); }}
                """
            )
        for sz, btn in self._size_btns.items():
            active = sz == self._active_stroke
            dot_icon = str(btn.property("dot_icon"))
            btn.setIcon(make_icon(dot_icon, "#22D3EE" if active else "#E5E7EB", 20))
            btn.setStyleSheet(
                f"""
                QToolButton {{
                    background: {'rgba(34, 211, 238, 45)' if active else 'transparent'};
                    border: {'1px solid #22D3EE' if active else 'none'};
                    border-radius: 5px;
                }}
                QToolButton:hover {{ background: rgba(255,255,255,30); }}
                """
            )
        self.active_color_box.setStyleSheet(
            f"background-color: {self._active_color}; border: 2px solid #E5E7EB; border-radius: 4px;"
        )

    def showEvent(self, event) -> None:
        super().showEvent(event)
        set_window_exclude_from_capture(int(self.winId()), self._exclude)

    def paintEvent(self, event) -> None:
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        p.setBrush(QColor(46, 49, 58, 240))
        p.setPen(QPen(QColor(86, 92, 108, 220), 1.2))
        p.drawRoundedRect(self.rect().adjusted(1, 1, -1, -1), 10, 10)
        p.end()

    def mousePressEvent(self, event) -> None:
        if event.button() == Qt.MouseButton.LeftButton:
            self._drag_offset = event.globalPosition().toPoint() - self.frameGeometry().topLeft()

    def mouseMoveEvent(self, event) -> None:
        if self._drag_offset is not None and (event.buttons() & Qt.MouseButton.LeftButton):
            self.move(event.globalPosition().toPoint() - self._drag_offset)

    def mouseReleaseEvent(self, event) -> None:
        self._drag_offset = None


class AnnotationOverlay(QWidget):
    """
    Transparent fullscreen/region drawing canvas.
    - When drawing_enabled=True: intercepts mouse to draw shapes/arrows/brush/highlighter/text.
    - When drawing_enabled=False: switches to click-through so desktop apps remain usable while
      preserving existing drawings until cleared.
    - Never excluded from screen capture so annotations appear cleanly in the recorded video!
    """

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setWindowFlags(
            Qt.WindowType.FramelessWindowHint
            | Qt.WindowType.WindowStaysOnTopHint
            | Qt.WindowType.Tool
        )
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground, True)

        self._drawing_enabled = False
        self._tool = "arrow"
        self._color = "#EF4444"
        self._stroke = STROKE_SIZES[1]
        self._items: list[DrawItem] = []
        self._current: DrawItem | None = None
        self._text_editor: QLineEdit | None = None
        self._text_pos = QPointF()

    def set_region(self, rect: QRect) -> None:
        self.setGeometry(rect)

    def set_tool(self, tool: str) -> None:
        self._commit_text_editor()
        self._tool = tool

    def set_color(self, color: str) -> None:
        self._color = color

    def set_stroke(self, stroke: int) -> None:
        self._stroke = stroke

    def set_drawing_enabled(self, enabled: bool) -> None:
        self._commit_text_editor()
        self._drawing_enabled = enabled
        if self.isVisible():
            set_window_click_through(int(self.winId()), not enabled)
        self.setCursor(Qt.CursorShape.CrossCursor if enabled else Qt.CursorShape.ArrowCursor)
        self.update()

    def undo(self) -> None:
        self._commit_text_editor()
        if self._items:
            self._items.pop()
            self.update()

    def clear_all(self) -> None:
        self._commit_text_editor()
        self._items.clear()
        self._current = None
        self.update()

    def showEvent(self, event) -> None:
        super().showEvent(event)
        set_window_click_through(int(self.winId()), not self._drawing_enabled)

    def _spawn_text_editor(self, pos: QPoint) -> None:
        self._commit_text_editor()
        ed = QLineEdit(self)
        ed.setPlaceholderText("輸入標註文字後按 Enter")
        ed.setStyleSheet(
            f"""
            QLineEdit {{
                background: rgba(20, 22, 28, 210);
                color: {self._color};
                border: 1px dashed {self._color};
                border-radius: 4px;
                padding: 3px 6px;
                font-size: {14 + self._stroke * 2}px;
                font-weight: 700;
            }}
            """
        )
        ed.setFixedWidth(240)
        ed.move(max(4, min(self.width() - 250, pos.x())), max(4, min(self.height() - 40, pos.y())))
        ed.returnPressed.connect(self._commit_text_editor)
        ed.show()
        ed.setFocus()
        self._text_editor = ed
        self._text_pos = QPointF(pos)

    def _commit_text_editor(self) -> None:
        if self._text_editor is None:
            return
        txt = self._text_editor.text().strip()
        pos = self._text_pos
        ed = self._text_editor
        self._text_editor = None
        ed.deleteLater()
        if txt:
            self._items.append(
                DrawItem(tool="text", color=self._color, width=self._stroke, start=pos, text=txt)
            )
            self.update()

    def mousePressEvent(self, event) -> None:
        if not self._drawing_enabled or event.button() != Qt.MouseButton.LeftButton:
            return
        pt = event.position()
        if self._tool == "text":
            self._spawn_text_editor(pt.toPoint())
            return
        self._commit_text_editor()
        self._current = DrawItem(
            tool=self._tool,
            color=self._color,
            width=self._stroke,
            start=pt,
            end=pt,
            points=[pt],
        )
        self.update()

    def mouseMoveEvent(self, event) -> None:
        if not self._drawing_enabled or self._current is None:
            return
        pt = event.position()
        self._current.end = pt
        if self._current.tool in ("brush", "highlighter"):
            self._current.points.append(pt)
        self.update()

    def mouseReleaseEvent(self, event) -> None:
        if not self._drawing_enabled or self._current is None:
            return
        self._items.append(self._current)
        self._current = None
        self.update()

    def keyPressEvent(self, event) -> None:
        if event.modifiers() & Qt.KeyboardModifier.ControlModifier and event.key() == Qt.Key.Key_Z:
            self.undo()

    def paintEvent(self, event) -> None:
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        # Subtle near-invisible alpha (1/255) when drawing is enabled so Windows hit-tests the canvas!
        if self._drawing_enabled:
            p.fillRect(self.rect(), QColor(0, 0, 0, 2))

        for item in self._items:
            self._draw_item(p, item)
        if self._current is not None:
            self._draw_item(p, self._current)
        p.end()

    def _draw_item(self, p: QPainter, item: DrawItem) -> None:
        c = QColor(item.color)
        if item.tool == "highlighter":
            c.setAlpha(105)
            pen = QPen(c, float(item.width * 3.4), Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap, Qt.PenJoinStyle.RoundJoin)
            p.setPen(pen)
            p.setBrush(Qt.BrushStyle.NoBrush)
            if len(item.points) >= 2:
                path = QPainterPath(item.points[0])
                for pt in item.points[1:]:
                    path.lineTo(pt)
                p.drawPath(path)
            return

        pen = QPen(c, float(item.width), Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap, Qt.PenJoinStyle.RoundJoin)
        p.setPen(pen)
        p.setBrush(Qt.BrushStyle.NoBrush)

        if item.tool == "rect":
            p.drawRect(QRectF(item.start, item.end).normalized())
        elif item.tool == "ellipse":
            p.drawEllipse(QRectF(item.start, item.end).normalized())
        elif item.tool == "line":
            p.drawLine(item.start, item.end)
        elif item.tool == "arrow":
            self._draw_arrow(p, item.start, item.end, c, item.width)
        elif item.tool == "brush":
            if len(item.points) >= 2:
                path = QPainterPath(item.points[0])
                for pt in item.points[1:]:
                    path.lineTo(pt)
                p.drawPath(path)
        elif item.tool == "text":
            font = QFont("Microsoft JhengHei UI", 14 + item.width * 2, QFont.Weight.Bold)
            p.setFont(font)
            # Subtle dark shadow for contrast on light desktops
            p.setPen(QColor(0, 0, 0, 170))
            p.drawText(item.start + QPointF(1.5, 1.5), item.text)
            p.setPen(c)
            p.drawText(item.start, item.text)

    def _draw_arrow(self, p: QPainter, start: QPointF, end: QPointF, color: QColor, width: int) -> None:
        dx = end.x() - start.x()
        dy = end.y() - start.y()
        dist = math.hypot(dx, dy)
        if dist < 4:
            return
        angle = math.atan2(dy, dx)
        head_len = max(14.0, width * 3.8)
        head_angle = math.radians(26)

        # Tapered shaft + sharp triangular arrowhead (just like annotation.jpg!)
        tip = end
        left = QPointF(
            tip.x() - head_len * math.cos(angle - head_angle),
            tip.y() - head_len * math.sin(angle - head_angle),
        )
        right = QPointF(
            tip.x() - head_len * math.cos(angle + head_angle),
            tip.y() - head_len * math.sin(angle + head_angle),
        )
        shaft_end = QPointF(
            tip.x() - (head_len * 0.72) * math.cos(angle),
            tip.y() - (head_len * 0.72) * math.sin(angle),
        )

        p.setPen(QPen(color, float(width), Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap))
        p.drawLine(start, shaft_end)

        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(color)
        p.drawPolygon(QPolygonF([tip, left, right]))
