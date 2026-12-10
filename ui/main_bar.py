"""Dark floating main control bar inspired by how-to-use-apowerrec.jpg."""

from __future__ import annotations

import os
from PyQt6.QtCore import QPoint, QRect, QSize, Qt, pyqtSignal
from PyQt6.QtGui import QAction, QColor, QFont, QPainter, QPen
from PyQt6.QtWidgets import (
    QFrame,
    QHBoxLayout,
    QLabel,
    QMenu,
    QPushButton,
    QToolButton,
    QVBoxLayout,
    QWidget,
)

from core.config import AppConfig
from core.win32_utils import WindowInfo, list_visible_windows, set_window_exclude_from_capture
from ui.icons import make_icon
from ui.styles import DARK_DIALOG_QSS


class VerticalVUMeter(QWidget):
    """Segmented dotted vertical audio level meter matching how-to-use-apowerrec.jpg."""

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setFixedSize(16, 54)
        self._level = 0.0

    def set_level(self, level: float) -> None:
        lvl = max(0.0, min(1.0, float(level)))
        if abs(lvl - self._level) > 0.02:
            self._level = lvl
            self.update()

    def paintEvent(self, event) -> None:
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        rows = 11
        cols = 3
        active_rows = int(round(self._level * rows))
        dot_r = 1.6
        dy = (self.height() - 6) / max(1, rows - 1)
        for r in range(rows):
            row_from_bottom = rows - 1 - r
            is_active = row_from_bottom < active_rows
            if is_active:
                if row_from_bottom >= 9:
                    color = QColor("#EF4444")
                elif row_from_bottom >= 6:
                    color = QColor("#FACC15")
                else:
                    color = QColor("#22C55E")
            else:
                color = QColor("#4A4F5C")
            p.setPen(Qt.PenStyle.NoPen)
            p.setBrush(color)
            y = 3 + r * dy
            for c in range(cols):
                x = 3 + c * 5
                p.drawEllipse(QPoint(int(x), int(y)), int(dot_r), int(dot_r))
        p.end()


class CircleModeButton(QWidget):
    """Circular dark icon button with optional integrated dropdown chevron."""

    clicked = pyqtSignal()
    dropdown_clicked = pyqtSignal()

    def __init__(
        self,
        icon_name: str,
        tooltip: str,
        has_dropdown: bool = False,
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(parent)
        self._icon_name = icon_name
        self._active = False
        self._has_dropdown = has_dropdown
        self.setToolTip(tooltip)
        self.setFixedSize(76 if has_dropdown else 64, 64)

        lay = QHBoxLayout(self)
        lay.setContentsMargins(2, 2, 2, 2)
        lay.setSpacing(0)

        self.btn = QToolButton()
        self.btn.setFixedSize(58, 58)
        self.btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn.setIconSize(QSize(28, 28))
        self.btn.clicked.connect(self.clicked.emit)
        lay.addWidget(self.btn)

        if has_dropdown:
            self.arrow_btn = QToolButton()
            self.arrow_btn.setIcon(make_icon("chevron_down", "#9CA3AF", 12))
            self.arrow_btn.setIconSize(QSize(12, 12))
            self.arrow_btn.setFixedSize(16, 44)
            self.arrow_btn.setCursor(Qt.CursorShape.PointingHandCursor)
            self.arrow_btn.setStyleSheet(
                """
                QToolButton {
                    background: transparent;
                    border: none;
                    border-radius: 4px;
                    padding: 0;
                }
                QToolButton:hover { background: rgba(255, 255, 255, 22); }
                """
            )
            self.arrow_btn.clicked.connect(self.dropdown_clicked.emit)
            lay.addWidget(self.arrow_btn)
        else:
            self.arrow_btn = None

        self._refresh_style()

    def set_icon_name(self, icon_name: str) -> None:
        self._icon_name = icon_name
        self._refresh_style()

    def set_active(self, active: bool) -> None:
        self._active = active
        self._refresh_style()

    def _refresh_style(self) -> None:
        icon_color = "#22D3EE" if self._active else "#D8DCE5"
        self.btn.setIcon(make_icon(self._icon_name, color=icon_color, size=30))
        border = "2px solid #22D3EE" if self._active else "1px solid #353944"
        bg = "#25303A" if self._active else "#272A32"
        self.btn.setStyleSheet(
            f"""
            QToolButton {{
                background-color: {bg};
                border: {border};
                border-radius: 29px;
            }}
            QToolButton:hover {{
                background-color: #323642;
                border-color: #4D5566;
            }}
            """
        )


class MainControlBar(QWidget):
    """Floating ApowerREC-style main recording control bar."""

    mode_changed = pyqtSignal(str)  # "fullscreen", "region", "window"
    region_preset_selected = pyqtSignal(int, int)  # (width, height)
    window_selected = pyqtSignal(object)  # WindowInfo
    audio_mode_changed = pyqtSignal(str)  # "both", "system", "mic", "none"
    webcam_toggled = pyqtSignal(bool)
    webcam_shape_changed = pyqtSignal(str)  # "circle", "square", "rounded"
    webcam_mirror_toggled = pyqtSignal(bool)
    webcam_separate_track_toggled = pyqtSignal(bool)
    webcam_device_changed = pyqtSignal(int)
    start_recording_clicked = pyqtSignal()
    open_recordings_clicked = pyqtSignal()
    open_editor_clicked = pyqtSignal()
    open_settings_clicked = pyqtSignal()
    auto_stop_changed = pyqtSignal(int)
    countdown_toggled = pyqtSignal(bool)
    close_requested = pyqtSignal()

    def __init__(self, config: AppConfig, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.config = config
        self._drag_pos: QPoint | None = None
        self._webcam_devices: list[tuple[int, str]] = [(0, "預設攝影機 (Device #0)")]

        self.setWindowFlags(
            Qt.WindowType.FramelessWindowHint
            | Qt.WindowType.WindowStaysOnTopHint
        )
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground, True)
        self.setFixedSize(640, 152)
        self.setStyleSheet(DARK_DIALOG_QSS)

        self._build_ui()
        self.sync_from_config()

    def _build_ui(self) -> None:
        root = QVBoxLayout(self)
        root.setContentsMargins(14, 8, 14, 8)
        root.setSpacing(6)

        # ---- Top Title Row ----
        top_row = QHBoxLayout()
        top_row.setSpacing(10)

        logo_lbl = QLabel()
        logo_lbl.setPixmap(make_icon("logo", size=22).pixmap(22, 22))
        top_row.addWidget(logo_lbl)

        tab_rec = QLabel("錄製")
        tab_rec.setStyleSheet("color: #FFFFFF; font-size: 13px; font-weight: 700;")
        top_row.addWidget(tab_rec)

        self.btn_tools = QPushButton("工具 ▾")
        self.btn_tools.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_tools.setStyleSheet(
            """
            QPushButton {
                background: transparent;
                border: none;
                color: #9CA3AF;
                font-size: 13px;
                padding: 2px 6px;
            }
            QPushButton:hover { color: #FFFFFF; }
            """
        )
        self.btn_tools.clicked.connect(self._show_tools_menu)
        top_row.addWidget(self.btn_tools)

        self.lbl_status = QLabel("就緒")
        self.lbl_status.setStyleSheet("color: #6B7280; font-size: 11px; padding-left: 8px;")
        top_row.addWidget(self.lbl_status)

        top_row.addStretch()

        for icon_name, tip, slot in [
            ("menu", "設定", self.open_settings_clicked.emit),
            ("minimize", "最小化", self.showMinimized),
            ("close", "關閉程式", self.close_requested.emit),
        ]:
            b = QToolButton()
            b.setIcon(make_icon(icon_name, "#B0B7C3", 16))
            b.setFixedSize(26, 24)
            b.setToolTip(tip)
            b.setCursor(Qt.CursorShape.PointingHandCursor)
            b.setStyleSheet(
                """
                QToolButton { background: transparent; border: none; border-radius: 4px; }
                QToolButton:hover { background: #343844; }
                """
            )
            b.clicked.connect(slot)
            top_row.addWidget(b)

        root.addLayout(top_row)

        # Thin header separator
        sep_h = QFrame()
        sep_h.setFrameShape(QFrame.Shape.HLine)
        sep_h.setStyleSheet("background-color: #2E313B; max-height: 1px; border: none;")
        root.addWidget(sep_h)

        # ---- Main Circular Controls Row ----
        mid_row = QHBoxLayout()
        mid_row.setContentsMargins(6, 4, 6, 2)
        mid_row.setSpacing(10)

        self.btn_fullscreen = CircleModeButton("fullscreen", "全螢幕錄製")
        self.btn_fullscreen.clicked.connect(lambda: self.mode_changed.emit("fullscreen"))
        mid_row.addWidget(self.btn_fullscreen)

        self.btn_region = CircleModeButton("region", "自訂區域錄製（點右方箭頭選預設比例）", has_dropdown=True)
        self.btn_region.clicked.connect(lambda: self.mode_changed.emit("region"))
        self.btn_region.dropdown_clicked.connect(self._show_region_menu)
        mid_row.addWidget(self.btn_region)

        self.btn_window = CircleModeButton("window", "視窗 / 遊戲錄製", has_dropdown=True)
        self.btn_window.clicked.connect(self._show_window_menu)
        self.btn_window.dropdown_clicked.connect(self._show_window_menu)
        mid_row.addWidget(self.btn_window)

        mid_row.addWidget(self._make_vdivider())

        self.btn_audio = CircleModeButton("audio_both", "音訊設定（系統聲／麥克風）", has_dropdown=True)
        self.btn_audio.clicked.connect(self._cycle_audio_mode)
        self.btn_audio.dropdown_clicked.connect(self._show_audio_menu)
        mid_row.addWidget(self.btn_audio)

        self.vu_meter = VerticalVUMeter()
        mid_row.addWidget(self.vu_meter)

        self.btn_webcam = CircleModeButton("webcam_off", "開啟／關閉攝影機（點右方箭頭切換圓形／方形與分軌）", has_dropdown=True)
        self.btn_webcam.clicked.connect(self._toggle_webcam)
        self.btn_webcam.dropdown_clicked.connect(self._show_webcam_menu)
        mid_row.addWidget(self.btn_webcam)

        mid_row.addWidget(self._make_vdivider())

        # Big Red REC Button matching how-to-use-apowerrec.jpg
        self.btn_rec = QPushButton("REC")
        self.btn_rec.setFixedSize(64, 64)
        self.btn_rec.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_rec.setToolTip("開始錄製螢幕 (Ctrl+Shift+R)")
        self.btn_rec.setStyleSheet(
            """
            QPushButton {
                background-color: #EF4444;
                color: #FFFFFF;
                border: 4px solid #3A2529;
                border-radius: 32px;
                font-size: 16px;
                font-weight: 800;
                letter-spacing: 1px;
            }
            QPushButton:hover {
                background-color: #F85555;
                border-color: #5C2B32;
            }
            QPushButton:pressed {
                background-color: #DC2626;
            }
            """
        )
        self.btn_rec.clicked.connect(self.start_recording_clicked.emit)
        mid_row.addWidget(self.btn_rec)

        root.addLayout(mid_row)

        # ---- Bottom Utility Row ----
        bot_row = QHBoxLayout()
        bot_row.setContentsMargins(4, 0, 4, 0)

        self.btn_list = QPushButton(" 錄影清單 / 剪輯")
        self.btn_list.setIcon(make_icon("list", "#C5CBD6", 15))
        self.btn_list.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_list.setStyleSheet(
            """
            QPushButton {
                background: transparent;
                border: none;
                color: #B4BBC8;
                font-size: 12px;
                padding: 2px 6px;
            }
            QPushButton:hover { color: #FFFFFF; }
            """
        )
        self.btn_list.clicked.connect(self.open_recordings_clicked.emit)
        bot_row.addWidget(self.btn_list)

        bot_row.addStretch()

        self.btn_countdown = QToolButton()
        self.btn_countdown.setIcon(make_icon("clock", "#C5CBD6", 16))
        self.btn_countdown.setFixedSize(26, 22)
        self.btn_countdown.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_countdown.setToolTip("錄影前 3 秒倒數開關")
        self.btn_countdown.setStyleSheet("QToolButton { background: transparent; border: none; border-radius: 4px; } QToolButton:hover { background: #323642; }")
        self.btn_countdown.clicked.connect(self._toggle_countdown)
        bot_row.addWidget(self.btn_countdown)

        self.btn_timer = QToolButton()
        self.btn_timer.setIcon(make_icon("alarm", "#C5CBD6", 16))
        self.btn_timer.setFixedSize(26, 22)
        self.btn_timer.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_timer.setToolTip("排程自動停止錄影")
        self.btn_timer.setStyleSheet("QToolButton { background: transparent; border: none; border-radius: 4px; } QToolButton:hover { background: #323642; }")
        self.btn_timer.clicked.connect(self._show_timer_menu)
        bot_row.addWidget(self.btn_timer)

        root.addLayout(bot_row)

    def _make_vdivider(self) -> QFrame:
        d = QFrame()
        d.setFrameShape(QFrame.Shape.VLine)
        d.setFixedHeight(44)
        d.setStyleSheet("background-color: #343844; max-width: 1px; border: none;")
        return d

    def set_webcam_devices(self, devices: list[tuple[int, str]]) -> None:
        self._webcam_devices = devices or [(0, "預設攝影機 (Device #0)")]

    def set_status_text(self, text: str) -> None:
        self.lbl_status.setText(text)

    def set_audio_level(self, level: float) -> None:
        self.vu_meter.set_level(level)

    def sync_from_config(self) -> None:
        self.btn_fullscreen.set_active(self.config.record_mode == "fullscreen")
        self.btn_region.set_active(self.config.record_mode == "region")
        self.btn_window.set_active(self.config.record_mode == "window")

        audio_icon = f"audio_{self.config.audio_mode}"
        self.btn_audio.set_icon_name(audio_icon)
        self.btn_audio.set_active(self.config.audio_mode != "none")

        self.btn_webcam.set_icon_name("webcam_on" if self.config.webcam_enabled else "webcam_off")
        self.btn_webcam.set_active(self.config.webcam_enabled)

        cd_color = "#22D3EE" if self.config.countdown_enabled else "#6B7280"
        self.btn_countdown.setIcon(make_icon("clock", cd_color, 16))
        self.btn_countdown.setToolTip(
            f"錄影前倒數：{'開啟 (3 秒)' if self.config.countdown_enabled else '關閉'}"
        )

        tm_color = "#22D3EE" if self.config.auto_stop_minutes > 0 else "#9CA3AF"
        self.btn_timer.setIcon(make_icon("alarm", tm_color, 16))
        self.btn_timer.setToolTip(
            f"自動停止：{self.config.auto_stop_minutes} 分鐘" if self.config.auto_stop_minutes > 0 else "排程自動停止：未啟用"
        )

    def _toggle_webcam(self) -> None:
        self.webcam_toggled.emit(not self.config.webcam_enabled)

    def _toggle_countdown(self) -> None:
        self.countdown_toggled.emit(not self.config.countdown_enabled)

    def _cycle_audio_mode(self) -> None:
        order = ["both", "system", "mic", "none"]
        cur = self.config.audio_mode if self.config.audio_mode in order else "both"
        nxt = order[(order.index(cur) + 1) % len(order)]
        self.audio_mode_changed.emit(nxt)

    def _show_tools_menu(self) -> None:
        menu = QMenu(self)
        menu.setStyleSheet(DARK_DIALOG_QSS)
        act_lib = menu.addAction("錄影檔案清單")
        act_ed = menu.addAction("開啟內建影片編輯器...")
        menu.addSeparator()
        act_set = menu.addAction("偏好設定（畫質／FPS／儲存路徑）")

        chosen = menu.exec(self.btn_tools.mapToGlobal(QPoint(0, self.btn_tools.height())))
        if chosen == act_lib:
            self.open_recordings_clicked.emit()
        elif chosen == act_ed:
            self.open_editor_clicked.emit()
        elif chosen == act_set:
            self.open_settings_clicked.emit()

    def _show_region_menu(self) -> None:
        menu = QMenu(self)
        menu.setStyleSheet(DARK_DIALOG_QSS)
        presets = [
            ("1920 × 1080 (Full HD 16:9)", 1920, 1080),
            ("1280 × 720 (HD 16:9)", 1280, 720),
            ("1024 × 768 (4:3)", 1024, 768),
            ("1080 × 1080 (方形 1:1)", 1080, 1080),
            ("720 × 1280 (直式短影音 9:16)", 720, 1280),
        ]
        actions = {}
        for label, w, h in presets:
            a = menu.addAction(label)
            actions[a] = (w, h)
        chosen = menu.exec(self.btn_region.mapToGlobal(QPoint(0, self.btn_region.height())))
        if chosen in actions:
            w, h = actions[chosen]
            self.region_preset_selected.emit(w, h)

    def _show_window_menu(self) -> None:
        menu = QMenu(self)
        menu.setStyleSheet(DARK_DIALOG_QSS)
        wins = list_visible_windows(exclude_pids={os.getpid()})
        if not wins:
            a = menu.addAction("（未偵測到其他可錄製視窗）")
            a.setEnabled(False)
        else:
            actions: dict[QAction, WindowInfo] = {}
            for w in wins[:18]:
                title = w.title if len(w.title) <= 42 else w.title[:40] + "…"
                a = menu.addAction(f"{title}  ({w.width}×{w.height})")
                actions[a] = w
            chosen = menu.exec(self.btn_window.mapToGlobal(QPoint(0, self.btn_window.height())))
            if chosen in actions:
                self.window_selected.emit(actions[chosen])
            return
        menu.exec(self.btn_window.mapToGlobal(QPoint(0, self.btn_window.height())))

    def _show_audio_menu(self) -> None:
        menu = QMenu(self)
        menu.setStyleSheet(DARK_DIALOG_QSS)
        modes = [
            ("both", "系統聲音 ＋ 麥克風"),
            ("system", "僅系統聲音（電腦內部音效）"),
            ("mic", "僅麥克風"),
            ("none", "不錄製聲音（靜音）"),
        ]
        actions = {}
        for key, label in modes:
            a = menu.addAction(label)
            a.setCheckable(True)
            a.setChecked(self.config.audio_mode == key)
            actions[a] = key
        chosen = menu.exec(self.btn_audio.mapToGlobal(QPoint(0, self.btn_audio.height())))
        if chosen in actions:
            self.audio_mode_changed.emit(actions[chosen])

    def _show_webcam_menu(self) -> None:
        menu = QMenu(self)
        menu.setStyleSheet(DARK_DIALOG_QSS)

        act_toggle = menu.addAction("關閉攝影機畫面" if self.config.webcam_enabled else "開啟攝影機畫面")
        menu.addSeparator()

        shape_actions = {}
        for key, label in [
            ("circle", "形狀：圓形 (Circle)"),
            ("square", "形狀：方形 (Square)"),
            ("rounded", "形狀：圓角方形 (Rounded)"),
        ]:
            a = menu.addAction(label)
            a.setCheckable(True)
            a.setChecked(self.config.webcam_shape == key)
            shape_actions[a] = key

        menu.addSeparator()
        act_mirror = menu.addAction("水平鏡像翻轉")
        act_mirror.setCheckable(True)
        act_mirror.setChecked(self.config.webcam_mirror)

        act_sep = menu.addAction("同時儲存獨立 Webcam 軌 (_webcam.mp4)")
        act_sep.setCheckable(True)
        act_sep.setChecked(self.config.record_separate_webcam)

        menu.addSeparator()
        dev_actions = {}
        for idx, name in self._webcam_devices:
            a = menu.addAction(f"裝置：{name}")
            a.setCheckable(True)
            a.setChecked(self.config.webcam_device_index == idx)
            dev_actions[a] = idx

        chosen = menu.exec(self.btn_webcam.mapToGlobal(QPoint(0, self.btn_webcam.height())))
        if chosen == act_toggle:
            self._toggle_webcam()
        elif chosen in shape_actions:
            self.webcam_shape_changed.emit(shape_actions[chosen])
        elif chosen == act_mirror:
            self.webcam_mirror_toggled.emit(not self.config.webcam_mirror)
        elif chosen == act_sep:
            self.webcam_separate_track_toggled.emit(not self.config.record_separate_webcam)
        elif chosen in dev_actions:
            self.webcam_device_changed.emit(dev_actions[chosen])

    def _show_timer_menu(self) -> None:
        menu = QMenu(self)
        menu.setStyleSheet(DARK_DIALOG_QSS)
        opts = [
            (0, "不自動停止"),
            (5, "5 分鐘後自動停止"),
            (15, "15 分鐘後自動停止"),
            (30, "30 分鐘後自動停止"),
            (60, "60 分鐘後自動停止"),
        ]
        actions = {}
        for mins, label in opts:
            a = menu.addAction(label)
            a.setCheckable(True)
            a.setChecked(self.config.auto_stop_minutes == mins)
            actions[a] = mins
        chosen = menu.exec(self.btn_timer.mapToGlobal(QPoint(0, self.btn_timer.height())))
        if chosen in actions:
            self.auto_stop_changed.emit(actions[chosen])

    def showEvent(self, event) -> None:
        super().showEvent(event)
        set_window_exclude_from_capture(int(self.winId()), self.config.exclude_ui_from_capture)

    def paintEvent(self, event) -> None:
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        rect = self.rect().adjusted(2, 2, -2, -2)
        p.setBrush(QColor(30, 32, 38, 246))
        p.setPen(QPen(QColor(68, 73, 86, 230), 1.4))
        p.drawRoundedRect(rect, 12, 12)
        p.end()

    def mousePressEvent(self, event) -> None:
        if event.button() == Qt.MouseButton.LeftButton:
            self._drag_pos = event.globalPosition().toPoint() - self.frameGeometry().topLeft()

    def mouseMoveEvent(self, event) -> None:
        if self._drag_pos is not None and (event.buttons() & Qt.MouseButton.LeftButton):
            self.move(event.globalPosition().toPoint() - self._drag_pos)

    def mouseReleaseEvent(self, event) -> None:
        self._drag_pos = None
