"""Floating mini recording control bar (annotation.jpg style) and 3-2-1 countdown overlay."""

from __future__ import annotations

from PyQt6.QtCore import QPoint, QRect, QSize, Qt, QTimer, pyqtSignal
from PyQt6.QtGui import QColor, QFont, QPainter, QPen
from PyQt6.QtWidgets import QFrame, QHBoxLayout, QLabel, QToolButton, QWidget

from core.win32_utils import set_window_exclude_from_capture
from ui.icons import make_icon


class CountdownOverlay(QWidget):
    """Centered translucent 3-2-1 countdown overlay before recording begins."""

    finished = pyqtSignal()

    def __init__(self, seconds: int = 3, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._remaining = max(1, seconds)
        self.setWindowFlags(
            Qt.WindowType.FramelessWindowHint
            | Qt.WindowType.WindowStaysOnTopHint
            | Qt.WindowType.Tool
        )
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground, True)
        self.setFixedSize(160, 160)

        self._timer = QTimer(self)
        self._timer.setInterval(1000)
        self._timer.timeout.connect(self._tick)

    def start_in_rect(self, target_rect: QRect) -> None:
        cx = target_rect.center().x() - self.width() // 2
        cy = target_rect.center().y() - self.height() // 2
        self.move(cx, cy)
        self.show()
        self.raise_()
        self._timer.start()

    def _tick(self) -> None:
        self._remaining -= 1
        if self._remaining <= 0:
            self._timer.stop()
            self.hide()
            self.finished.emit()
        else:
            self.update()

    def paintEvent(self, event) -> None:
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        p.setBrush(QColor(20, 22, 28, 220))
        p.setPen(QPen(QColor("#22D3EE"), 4))
        p.drawEllipse(self.rect().adjusted(6, 6, -6, -6))
        p.setPen(QColor("#FFFFFF"))
        p.setFont(QFont("Segoe UI", 64, QFont.Weight.Bold))
        p.drawText(self.rect(), Qt.AlignmentFlag.AlignCenter, str(self._remaining))
        p.end()


class RecordingToolbar(QWidget):
    """
    Compact dark floating bar shown during recording (matches annotation.jpg):
    [ Pause/Resume ] [ Stop ] | 00:00:05 | [ Snapshot ] [ Annotate Pen ] [ Webcam Toggle ]
    """

    pause_resume_clicked = pyqtSignal()
    stop_clicked = pyqtSignal()
    snapshot_clicked = pyqtSignal()
    annotate_toggled = pyqtSignal(bool)
    webcam_toggle_clicked = pyqtSignal()
    moved = pyqtSignal(QPoint)

    def __init__(self, exclude_from_capture: bool = True, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._exclude = exclude_from_capture
        self._paused = False
        self._annotating = False
        self._drag_offset: QPoint | None = None

        self.setWindowFlags(
            Qt.WindowType.FramelessWindowHint
            | Qt.WindowType.WindowStaysOnTopHint
            | Qt.WindowType.Tool
        )
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground, True)
        self.setFixedSize(336, 46)

        self._build_ui()

    def _build_ui(self) -> None:
        lay = QHBoxLayout(self)
        lay.setContentsMargins(12, 6, 12, 6)
        lay.setSpacing(8)

        btn_style = """
            QToolButton {
                background: transparent;
                border: none;
                border-radius: 6px;
                padding: 3px;
            }
            QToolButton:hover {
                background: rgba(255, 255, 255, 28);
            }
        """

        self.btn_pause = QToolButton()
        self.btn_pause.setFixedSize(30, 30)
        self.btn_pause.setIconSize(QSize(20, 20))
        self.btn_pause.setIcon(make_icon("pause", "#F3F4F6", 20))
        self.btn_pause.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_pause.setToolTip("暫停／繼續錄影")
        self.btn_pause.setStyleSheet(btn_style)
        self.btn_pause.clicked.connect(self.pause_resume_clicked.emit)
        lay.addWidget(self.btn_pause)

        self.btn_stop = QToolButton()
        self.btn_stop.setFixedSize(30, 30)
        self.btn_stop.setIconSize(QSize(20, 20))
        self.btn_stop.setIcon(make_icon("stop", "#EF4444", 20, accent="#EF4444"))
        self.btn_stop.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_stop.setToolTip("停止並儲存錄影")
        self.btn_stop.setStyleSheet(btn_style)
        self.btn_stop.clicked.connect(self.stop_clicked.emit)
        lay.addWidget(self.btn_stop)

        lay.addWidget(self._divider())

        self.lbl_timer = QLabel("00:00:00")
        self.lbl_timer.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.lbl_timer.setFixedWidth(104)
        self.lbl_timer.setStyleSheet(
            """
            QLabel {
                color: #FFFFFF;
                font-family: "Consolas", "Courier New", monospace;
                font-size: 19px;
                font-weight: 700;
                letter-spacing: 1px;
                background: transparent;
            }
            """
        )
        lay.addWidget(self.lbl_timer)

        lay.addWidget(self._divider())

        self.btn_snap = QToolButton()
        self.btn_snap.setFixedSize(30, 30)
        self.btn_snap.setIconSize(QSize(20, 20))
        self.btn_snap.setIcon(make_icon("camera", "#F3F4F6", 20))
        self.btn_snap.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_snap.setToolTip("即時截圖（存至錄影資料夾）")
        self.btn_snap.setStyleSheet(btn_style)
        self.btn_snap.clicked.connect(self.snapshot_clicked.emit)
        lay.addWidget(self.btn_snap)

        self.btn_annotate = QToolButton()
        self.btn_annotate.setFixedSize(30, 30)
        self.btn_annotate.setIconSize(QSize(20, 20))
        self.btn_annotate.setIcon(make_icon("annotate", "#F3F4F6", 20))
        self.btn_annotate.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_annotate.setToolTip("開啟／關閉即時螢幕畫筆標註")
        self.btn_annotate.setStyleSheet(btn_style)
        self.btn_annotate.clicked.connect(self._on_annotate_clicked)
        lay.addWidget(self.btn_annotate)

        self.btn_pip = QToolButton()
        self.btn_pip.setFixedSize(30, 30)
        self.btn_pip.setIconSize(QSize(20, 20))
        self.btn_pip.setIcon(make_icon("pip", "#F3F4F6", 20))
        self.btn_pip.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_pip.setToolTip("顯示／隱藏攝影機子母畫面")
        self.btn_pip.setStyleSheet(btn_style)
        self.btn_pip.clicked.connect(self.webcam_toggle_clicked.emit)
        lay.addWidget(self.btn_pip)

    def _divider(self) -> QFrame:
        f = QFrame()
        f.setFrameShape(QFrame.Shape.VLine)
        f.setFixedHeight(22)
        f.setStyleSheet("background-color: #454956; max-width: 1px; border: none;")
        return f

    def set_exclude_from_capture(self, exclude: bool) -> None:
        self._exclude = exclude
        if self.isVisible():
            set_window_exclude_from_capture(int(self.winId()), exclude)

    def set_elapsed(self, seconds: int) -> None:
        h = seconds // 3600
        m = (seconds % 3600) // 60
        s = seconds % 60
        self.lbl_timer.setText(f"{h:02d}:{m:02d}:{s:02d}")

    def set_paused(self, paused: bool) -> None:
        self._paused = paused
        self.btn_pause.setIcon(make_icon("play" if paused else "pause", "#FACC15" if paused else "#F3F4F6", 20))
        self.lbl_timer.setStyleSheet(
            f"""
            QLabel {{
                color: {'#FACC15' if paused else '#FFFFFF'};
                font-family: "Consolas", "Courier New", monospace;
                font-size: 19px;
                font-weight: 700;
                letter-spacing: 1px;
                background: transparent;
            }}
            """
        )

    def set_annotating(self, active: bool) -> None:
        self._annotating = active
        color = "#22D3EE" if active else "#F3F4F6"
        bg = "rgba(34, 211, 238, 45)" if active else "transparent"
        self.btn_annotate.setIcon(make_icon("annotate", color, 20))
        self.btn_annotate.setStyleSheet(
            f"""
            QToolButton {{
                background: {bg};
                border: none;
                border-radius: 6px;
                padding: 3px;
            }}
            QToolButton:hover {{
                background: rgba(255, 255, 255, 36);
            }}
            """
        )

    def _on_annotate_clicked(self) -> None:
        self.set_annotating(not self._annotating)
        self.annotate_toggled.emit(self._annotating)

    def showEvent(self, event) -> None:
        super().showEvent(event)
        set_window_exclude_from_capture(int(self.winId()), self._exclude)

    def paintEvent(self, event) -> None:
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        p.setBrush(QColor(22, 24, 29, 240))
        p.setPen(QPen(QColor(72, 76, 88, 220), 1.2))
        p.drawRoundedRect(self.rect().adjusted(1, 1, -1, -1), 11, 11)
        p.end()

    def mousePressEvent(self, event) -> None:
        if event.button() == Qt.MouseButton.LeftButton:
            self._drag_offset = event.globalPosition().toPoint() - self.frameGeometry().topLeft()

    def mouseMoveEvent(self, event) -> None:
        if self._drag_offset is not None and (event.buttons() & Qt.MouseButton.LeftButton):
            new_pos = event.globalPosition().toPoint() - self._drag_offset
            self.move(new_pos)
            self.moved.emit(new_pos)

    def mouseReleaseEvent(self, event) -> None:
        self._drag_offset = None
