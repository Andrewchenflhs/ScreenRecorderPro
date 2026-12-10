"""ScreenRecorder Pro — Main application controller & entrypoint."""

from __future__ import annotations

import sys
import threading
from datetime import datetime
from pathlib import Path

from PyQt6.QtCore import QObject, QPoint, QRect, Qt, pyqtSignal
from PyQt6.QtWidgets import (
    QApplication,
    QFileDialog,
    QMenu,
    QMessageBox,
    QSystemTrayIcon,
)

from core.audio_engine import AudioLevelMonitor
from core.config import AppConfig
from core.recorder_engine import ScreenRecorderEngine
from core.webcam_manager import WebcamManager, list_webcams
from core.win32_utils import WindowInfo
from ui.annotation_overlay import AnnotationOverlay, AnnotationToolbar
from ui.icons import make_icon
from ui.main_bar import MainControlBar
from ui.recording_toolbar import CountdownOverlay, RecordingToolbar
from ui.recordings_dialog import RecordingsDialog
from ui.region_selector import RegionFrameOverlay
from ui.settings_dialog import SettingsDialog
from ui.video_editor import VideoEditorDialog
from ui.webcam_overlay import WebcamOverlay


class SignalBridge(QObject):
    """Thread-safe bridge to forward background callbacks into Qt's GUI thread."""

    audio_level = pyqtSignal(float)
    webcams_probed = pyqtSignal(list)


class ScreenRecorderApp(QObject):
    """Coordinates all floating overlays, capture engines, webcam PiP, annotations, and editor."""

    def __init__(self, app: QApplication) -> None:
        super().__init__()
        self.app = app
        self.config = AppConfig.load()
        self.bridge = SignalBridge()

        # Core engines
        self.recorder = ScreenRecorderEngine(self.config)
        self.webcam_mgr = WebcamManager()
        self.audio_monitor = AudioLevelMonitor(on_level=self.bridge.audio_level.emit)
        self.recorder.set_audio_level_callback(self.bridge.audio_level.emit)

        # Primary screen geometry
        screen = self.app.primaryScreen()
        sg = screen.availableGeometry() if screen else QRect(0, 0, 1920, 1040)

        # Initial region rect clamped to screen
        rx, ry, rw, rh = self.config.region_rect
        rw = min(rw, max(400, sg.width() - 80))
        rh = min(rh, max(300, sg.height() - 220))
        rx = max(sg.x() + 20, min(rx, sg.right() - rw - 20))
        ry = max(sg.y() + 20, min(ry, sg.bottom() - rh - 180))
        initial_region = QRect(rx, ry, rw, rh)

        # UI overlays
        self.region_frame = RegionFrameOverlay(initial_region)
        self.region_frame.set_exclude_from_capture(self.config.exclude_ui_from_capture)

        self.main_bar = MainControlBar(self.config)
        self._position_main_bar_below(initial_region, sg)

        self.webcam_overlay = WebcamOverlay(
            shape=self.config.webcam_shape,
            size=self.config.webcam_size,
            mirror=self.config.webcam_mirror,
            border_color=self.config.webcam_border_color,
            border_width=self.config.webcam_border_width,
        )
        wx, wy = self.config.webcam_pos
        wx = max(sg.x() + 10, min(wx, sg.right() - self.webcam_overlay.width() - 10))
        wy = max(sg.y() + 10, min(wy, sg.bottom() - self.webcam_overlay.height() - 10))
        self.webcam_overlay.move(wx, wy)

        self.rec_toolbar = RecordingToolbar(exclude_from_capture=self.config.exclude_ui_from_capture)
        self.ann_overlay = AnnotationOverlay()
        self.ann_toolbar = AnnotationToolbar(exclude_from_capture=self.config.exclude_ui_from_capture)
        self.countdown: CountdownOverlay | None = None

        self._recordings_dlg: RecordingsDialog | None = None
        self._editor_dlgs: list[VideoEditorDialog] = []
        self._active_capture_rect = QRect(initial_region)

        self._setup_tray()
        self._connect_signals()

        # Show initial state
        self.main_bar.show()
        if self.config.record_mode in ("region", "window"):
            self.region_frame.set_mode("select")
            self.region_frame.show()
        if self.config.webcam_enabled:
            self._set_webcam_enabled(True)

        # Start live VU meter & background webcam device scan
        self.audio_monitor.set_config(self.config.audio_mode, self.config.speaker_device, self.config.mic_device)
        self.audio_monitor.start()
        threading.Thread(target=self._probe_webcams_bg, daemon=True).start()

    def _position_main_bar_below(self, region: QRect, sg: QRect) -> None:
        mx = region.center().x() - self.main_bar.width() // 2
        my = region.bottom() + 16
        mx = max(sg.x() + 12, min(mx, sg.right() - self.main_bar.width() - 12))
        if my + self.main_bar.height() > sg.bottom() - 8:
            my = sg.bottom() - self.main_bar.height() - 16
        self.main_bar.move(mx, my)

    def _setup_tray(self) -> None:
        self.tray = QSystemTrayIcon(make_icon("logo", size=32), self)
        self.tray.setToolTip("ScreenRecorder Pro")
        menu = QMenu()
        act_show = menu.addAction("顯示主控列")
        act_show.triggered.connect(self._restore_main_bar)
        act_lib = menu.addAction("錄影檔案清單")
        act_lib.triggered.connect(self.open_recordings_library)
        menu.addSeparator()
        act_quit = menu.addAction("結束程式")
        act_quit.triggered.connect(self.quit_app)
        self.tray.setContextMenu(menu)
        self.tray.activated.connect(self._on_tray_activated)
        self.tray.show()

    def _on_tray_activated(self, reason) -> None:
        if reason == QSystemTrayIcon.ActivationReason.DoubleClick:
            self._restore_main_bar()

    def _restore_main_bar(self) -> None:
        if self.recorder.state == "idle":
            self.main_bar.showNormal()
            self.main_bar.raise_()
            self.main_bar.activateWindow()

    def _probe_webcams_bg(self) -> None:
        cams = list_webcams(max_probe=4)
        self.bridge.webcams_probed.emit(cams)

    def _connect_signals(self) -> None:
        # Bridge signals
        self.bridge.audio_level.connect(self.main_bar.set_audio_level)
        self.bridge.webcams_probed.connect(self.main_bar.set_webcam_devices)

        # Main control bar
        self.main_bar.mode_changed.connect(self._on_mode_changed)
        self.main_bar.region_preset_selected.connect(self._on_region_preset)
        self.main_bar.window_selected.connect(self._on_window_selected)
        self.main_bar.audio_mode_changed.connect(self._on_audio_mode_changed)
        self.main_bar.webcam_toggled.connect(self._set_webcam_enabled)
        self.main_bar.webcam_shape_changed.connect(self._on_webcam_shape_changed)
        self.main_bar.webcam_mirror_toggled.connect(self._on_webcam_mirror_toggled)
        self.main_bar.webcam_separate_track_toggled.connect(self._on_webcam_sep_toggled)
        self.main_bar.webcam_device_changed.connect(self._on_webcam_device_changed)
        self.main_bar.start_recording_clicked.connect(self.start_recording_flow)
        self.main_bar.open_recordings_clicked.connect(self.open_recordings_library)
        self.main_bar.open_editor_clicked.connect(self.open_editor_file_picker)
        self.main_bar.open_settings_clicked.connect(self.open_settings)
        self.main_bar.auto_stop_changed.connect(self._on_auto_stop_changed)
        self.main_bar.countdown_toggled.connect(self._on_countdown_toggled)
        self.main_bar.close_requested.connect(self.quit_app)

        # Region frame
        self.region_frame.region_changed.connect(self._on_region_changed)

        # Webcam manager & overlay
        self.webcam_mgr.frame_ready.connect(self.webcam_overlay.update_frame)
        self.webcam_mgr.status_changed.connect(self._on_webcam_status)
        self.webcam_overlay.shape_changed.connect(self._on_webcam_shape_changed)
        self.webcam_overlay.mirror_changed.connect(self._on_webcam_mirror_toggled)
        self.webcam_overlay.size_changed.connect(self._on_webcam_size_changed)
        self.webcam_overlay.position_changed.connect(self._on_webcam_pos_changed)
        self.webcam_overlay.border_color_changed.connect(self._on_webcam_border_changed)
        self.webcam_overlay.close_clicked.connect(lambda: self._set_webcam_enabled(False))

        # Recording mini toolbar
        self.rec_toolbar.pause_resume_clicked.connect(self._on_pause_resume)
        self.rec_toolbar.stop_clicked.connect(self.stop_recording)
        self.rec_toolbar.snapshot_clicked.connect(self.take_snapshot)
        self.rec_toolbar.annotate_toggled.connect(self._on_annotate_toggled)
        self.rec_toolbar.webcam_toggle_clicked.connect(self._toggle_webcam_during_recording)
        self.rec_toolbar.moved.connect(self._on_rec_toolbar_moved)

        # Annotation toolbar
        self.ann_toolbar.tool_changed.connect(self.ann_overlay.set_tool)
        self.ann_toolbar.color_changed.connect(self.ann_overlay.set_color)
        self.ann_toolbar.stroke_changed.connect(self.ann_overlay.set_stroke)
        self.ann_toolbar.undo_clicked.connect(self.ann_overlay.undo)
        self.ann_toolbar.clear_clicked.connect(self.ann_overlay.clear_all)
        self.ann_toolbar.close_clicked.connect(self._close_annotation_mode)

        # Recorder engine
        self.recorder.state_changed.connect(self._on_recorder_state_changed)
        self.recorder.elapsed_updated.connect(self.rec_toolbar.set_elapsed)
        self.recorder.recording_finished.connect(self._on_recording_finished)
        self.recorder.error_occurred.connect(self._on_recorder_error)

    # ---- Mode & Region Handlers ----

    def _on_mode_changed(self, mode: str) -> None:
        self.config.record_mode = mode
        self.config.save()
        self.main_bar.sync_from_config()
        if mode == "fullscreen":
            self.region_frame.hide()
            self.main_bar.set_status_text("全螢幕模式")
        else:
            self.region_frame.set_mode("select")
            self.region_frame.show()
            self.main_bar.raise_()
            cr = self.region_frame.capture_rect()
            self.main_bar.set_status_text(f"區域 {cr.width()}×{cr.height()}")

    def _on_region_preset(self, w: int, h: int) -> None:
        self.config.record_mode = "region"
        screen = self.app.primaryScreen()
        sg = screen.availableGeometry() if screen else QRect(0, 0, 1920, 1040)
        w = min(w, sg.width())
        h = min(h, sg.height())
        x = sg.center().x() - w // 2
        y = max(sg.y() + 10, sg.center().y() - h // 2 - 40)
        self.region_frame.set_capture_rect(QRect(x, y, w, h))
        self.region_frame.set_mode("select")
        self.region_frame.show()
        self.main_bar.sync_from_config()
        self.main_bar.raise_()
        self.config.save()

    def _on_window_selected(self, win: WindowInfo) -> None:
        self.config.record_mode = "window"
        # Convert physical window coordinates back to Qt logical coordinates for the overlay
        screen = self.app.primaryScreen()
        dpr = screen.devicePixelRatio() if screen else 1.0
        lx = int(round(win.left / dpr))
        ly = int(round(win.top / dpr))
        lw = int(round(win.width / dpr))
        lh = int(round(win.height / dpr))
        self.region_frame.set_capture_rect(QRect(lx, ly, lw, lh))
        self.region_frame.set_mode("select")
        self.region_frame.show()
        self.main_bar.sync_from_config()
        self.main_bar.set_status_text(f"視窗：{win.title[:18]}")
        self.main_bar.raise_()
        self.config.save()

    def _on_region_changed(self, rect: QRect) -> None:
        self.config.region_rect = [rect.x(), rect.y(), rect.width(), rect.height()]
        self.config.save()
        if self.config.record_mode in ("region", "window"):
            self.main_bar.set_status_text(f"區域 {rect.width()}×{rect.height()}")

    # ---- Audio Handlers ----

    def _on_audio_mode_changed(self, mode: str) -> None:
        self.config.audio_mode = mode
        self.config.save()
        self.main_bar.sync_from_config()
        self.audio_monitor.set_config(mode, self.config.speaker_device, self.config.mic_device)
        labels = {"both": "系統＋麥克風", "system": "僅系統聲音", "mic": "僅麥克風", "none": "已靜音"}
        self.main_bar.set_status_text(labels.get(mode, ""))

    def _on_auto_stop_changed(self, mins: int) -> None:
        self.config.auto_stop_minutes = mins
        self.config.save()
        self.main_bar.sync_from_config()

    def _on_countdown_toggled(self, enabled: bool) -> None:
        self.config.countdown_enabled = enabled
        self.config.save()
        self.main_bar.sync_from_config()

    # ---- Webcam Handlers ----

    def _set_webcam_enabled(self, enabled: bool) -> None:
        self.config.webcam_enabled = enabled
        self.config.save()
        self.main_bar.sync_from_config()
        if enabled:
            self.webcam_overlay.set_status_message("正在啟動攝影機…")
            self.webcam_overlay.show()
            self.webcam_overlay.raise_()
            self.webcam_mgr.start(self.config.webcam_device_index)
        else:
            self.webcam_mgr.stop()
            self.webcam_overlay.hide()

    def _toggle_webcam_during_recording(self) -> None:
        if self.webcam_overlay.isVisible():
            self.webcam_overlay.hide()
        else:
            if not self.webcam_mgr.is_running:
                self.webcam_mgr.start(self.config.webcam_device_index)
            self.webcam_overlay.show()
            self.webcam_overlay.raise_()

    def _on_webcam_status(self, running: bool, msg: str) -> None:
        if not running:
            self.webcam_overlay.set_status_message(msg)
        self.main_bar.set_status_text(msg[:22])

    def _on_webcam_shape_changed(self, shape: str) -> None:
        self.config.webcam_shape = shape
        self.config.save()
        self.webcam_overlay.set_shape(shape)

    def _on_webcam_mirror_toggled(self, mirror: bool) -> None:
        self.config.webcam_mirror = mirror
        self.config.save()
        self.webcam_overlay.set_mirror(mirror)

    def _on_webcam_sep_toggled(self, enabled: bool) -> None:
        self.config.record_separate_webcam = enabled
        self.config.save()

    def _on_webcam_device_changed(self, idx: int) -> None:
        self.config.webcam_device_index = idx
        self.config.save()
        if self.config.webcam_enabled:
            self.webcam_mgr.start(idx)

    def _on_webcam_size_changed(self, size: int) -> None:
        self.config.webcam_size = size
        self.config.save()

    def _on_webcam_pos_changed(self, x: int, y: int) -> None:
        self.config.webcam_pos = [x, y]
        self.config.save()

    def _on_webcam_border_changed(self, color: str) -> None:
        self.config.webcam_border_color = color
        self.config.save()

    # ---- Recording Flow ----

    def start_recording_flow(self) -> None:
        if self.recorder.state != "idle":
            return

        screen = self.app.primaryScreen()
        sg = screen.geometry() if screen else QRect(0, 0, 1920, 1080)
        dpr = screen.devicePixelRatio() if screen else 1.0

        if self.config.record_mode == "fullscreen":
            self._active_capture_rect = QRect(sg)
            phys_rect = (
                int(round(sg.x() * dpr)),
                int(round(sg.y() * dpr)),
                int(round(sg.width() * dpr)),
                int(round(sg.height() * dpr)),
            )
            self.region_frame.hide()
        else:
            self._active_capture_rect = self.region_frame.capture_rect()
            phys_rect = self.region_frame.physical_capture_rect()
            self.region_frame.set_mode("recording")
            self.region_frame.show()

        self.main_bar.hide()

        if self.config.countdown_enabled:
            self.countdown = CountdownOverlay(seconds=self.config.countdown_seconds)
            self.countdown.finished.connect(lambda: self._begin_actual_recording(phys_rect))
            self.countdown.start_in_rect(self._active_capture_rect)
        else:
            self._begin_actual_recording(phys_rect)

    def _begin_actual_recording(self, phys_rect: tuple[int, int, int, int]) -> None:
        self.audio_monitor.push_recording_level(0.0)
        ok = self.recorder.start(phys_rect, auto_stop_minutes=self.config.auto_stop_minutes)
        if not ok:
            self.audio_monitor.push_recording_level(None)
            self._restore_idle_ui()
            return

        # Optional standalone webcam track
        if (
            self.config.webcam_enabled
            and self.config.record_separate_webcam
            and self.webcam_mgr.is_running
            and self.recorder.planned_webcam_path is not None
        ):
            self.webcam_mgr.start_track_recording(
                self.recorder.planned_webcam_path,
                fps=self.config.fps,
            )

        # Position floating recording toolbar neatly below the capture region (like annotation.jpg)
        screen = self.app.primaryScreen()
        avail = screen.availableGeometry() if screen else QRect(0, 0, 1920, 1040)
        cr = self._active_capture_rect
        tx = max(avail.x() + 10, min(cr.right() - self.rec_toolbar.width(), avail.right() - self.rec_toolbar.width() - 10))
        ty = cr.bottom() + 10
        if ty + self.rec_toolbar.height() > avail.bottom() - 8:
            ty = avail.bottom() - self.rec_toolbar.height() - 12

        self.rec_toolbar.set_elapsed(0)
        self.rec_toolbar.set_paused(False)
        self.rec_toolbar.set_annotating(False)
        self.rec_toolbar.move(tx, ty)
        self.rec_toolbar.show()
        self.rec_toolbar.raise_()

        # Prepare transparent annotation canvas over recording area (click-through until Pen clicked)
        self.ann_overlay.clear_all()
        self.ann_overlay.set_region(cr)
        self.ann_overlay.set_drawing_enabled(False)
        self.ann_overlay.show()

        # Keep Webcam & Toolbar stacked ABOVE annotation overlay so Webcam stays draggable!
        if self.webcam_overlay.isVisible():
            self.webcam_overlay.raise_()
        self.rec_toolbar.raise_()

    def _on_pause_resume(self) -> None:
        if self.recorder.state == "recording":
            self.recorder.pause()
            self.webcam_mgr.set_track_paused(True)
            self.rec_toolbar.set_paused(True)
        elif self.recorder.state == "paused":
            self.recorder.resume()
            self.webcam_mgr.set_track_paused(False)
            self.rec_toolbar.set_paused(False)

    def stop_recording(self) -> None:
        if self.recorder.state not in ("recording", "paused"):
            return
        self._close_annotation_mode()
        self.ann_overlay.clear_all()
        self.ann_overlay.hide()
        self.rec_toolbar.hide()

        cam_track = self.webcam_mgr.stop_track_recording()
        self.audio_monitor.push_recording_level(None)
        self.recorder.stop(webcam_track_path=cam_track)

        self.main_bar.set_status_text("正在儲存並合併影片…")
        self.main_bar.show()
        self.main_bar.raise_()

    def take_snapshot(self) -> None:
        """Capture an instant PNG snapshot of the current recording region."""
        screen = self.app.screenAt(self._active_capture_rect.center()) or self.app.primaryScreen()
        if not screen:
            return
        cr = self._active_capture_rect
        pm = screen.grabWindow(0, cr.x(), cr.y(), cr.width(), cr.height())
        out_dir = self.config.ensure_output_dir()
        snap_path = out_dir / f"Snap_{datetime.now().strftime('%Y%m%d_%H%M%S')}.png"
        pm.save(str(snap_path), "PNG")
        self.tray.showMessage("截圖已儲存", f"已存至 {snap_path.name}", QSystemTrayIcon.MessageIcon.Information, 2200)

    def _on_annotate_toggled(self, active: bool) -> None:
        self.ann_overlay.set_drawing_enabled(active)
        if active:
            self._position_ann_toolbar()
            self.ann_toolbar.show()
            self.ann_overlay.raise_()
            if self.webcam_overlay.isVisible():
                self.webcam_overlay.raise_()
            self.rec_toolbar.raise_()
            self.ann_toolbar.raise_()
        else:
            self.ann_toolbar.hide()

    def _close_annotation_mode(self) -> None:
        self.rec_toolbar.set_annotating(False)
        self.ann_overlay.set_drawing_enabled(False)
        self.ann_toolbar.hide()

    def _position_ann_toolbar(self) -> None:
        screen = self.app.primaryScreen()
        avail = screen.availableGeometry() if screen else QRect(0, 0, 1920, 1040)
        ax = self.rec_toolbar.x() + self.rec_toolbar.width() - self.ann_toolbar.width()
        ax = max(avail.x() + 8, min(ax, avail.right() - self.ann_toolbar.width() - 8))
        ay = self.rec_toolbar.y() + self.rec_toolbar.height() + 8
        if ay + self.ann_toolbar.height() > avail.bottom() - 8:
            ay = self.rec_toolbar.y() - self.ann_toolbar.height() - 8
        self.ann_toolbar.move(ax, ay)

    def _on_rec_toolbar_moved(self, _pos: QPoint) -> None:
        if self.ann_toolbar.isVisible():
            self._position_ann_toolbar()

    def _on_recorder_state_changed(self, state: str) -> None:
        if state == "idle":
            self._restore_idle_ui()

    def _restore_idle_ui(self) -> None:
        self.rec_toolbar.hide()
        self.ann_toolbar.hide()
        self.ann_overlay.hide()
        if self.config.record_mode in ("region", "window"):
            self.region_frame.set_mode("select")
            self.region_frame.show()
        self.main_bar.show()
        self.main_bar.raise_()
        self.main_bar.set_status_text("就緒")

    def _on_recording_finished(self, mp4_path: str, webcam_path: str) -> None:
        self.main_bar.set_status_text("錄影已儲存！")
        extra = f"\n獨立 Webcam 分軌：{Path(webcam_path).name}" if webcam_path else ""
        msg = QMessageBox(self.main_bar)
        msg.setWindowTitle("錄影完成")
        msg.setText(f"影片已成功儲存至：\n{mp4_path}{extra}\n\n要立即開啟內建編輯器剪輯嗎？")
        btn_edit = msg.addButton("立即編輯影片", QMessageBox.ButtonRole.AcceptRole)
        btn_list = msg.addButton("查看錄影清單", QMessageBox.ButtonRole.ActionRole)
        msg.addButton("稍後再說", QMessageBox.ButtonRole.RejectRole)
        msg.exec()

        clicked = msg.clickedButton()
        if clicked == btn_edit:
            self.open_video_editor(Path(mp4_path))
        elif clicked == btn_list or (clicked is None and self.config.open_library_after_stop):
            self.open_recordings_library()

    def _on_recorder_error(self, message: str) -> None:
        self.audio_monitor.push_recording_level(None)
        self._restore_idle_ui()
        QMessageBox.critical(self.main_bar, "錄影錯誤", message)

    # ---- Dialogs & Editor ----

    def open_recordings_library(self) -> None:
        if self._recordings_dlg is None:
            self._recordings_dlg = RecordingsDialog(self.config)
            self._recordings_dlg.edit_requested.connect(self.open_video_editor)
        self._recordings_dlg.refresh_list()
        self._recordings_dlg.show()
        self._recordings_dlg.raise_()
        self._recordings_dlg.activateWindow()

    def open_editor_file_picker(self) -> None:
        out_dir = str(self.config.ensure_output_dir())
        file_path, _ = QFileDialog.getOpenFileName(
            self.main_bar,
            "選擇要編輯的影片檔案",
            out_dir,
            "影片檔案 (*.mp4 *.mkv *.mov *.avi)",
            options=QFileDialog.Option.DontUseNativeDialog,
        )
        if file_path:
            self.open_video_editor(Path(file_path))

    def open_video_editor(self, video_path: Path) -> None:
        # Temporarily hide the always-on-top main bar so it doesn't cover the editor's bottom Export buttons
        self.main_bar.hide()
        self.region_frame.hide()
        dlg = VideoEditorDialog(video_path)
        self._editor_dlgs.append(dlg)

        def _on_editor_closed(_code, d=dlg):
            if d in self._editor_dlgs:
                self._editor_dlgs.remove(d)
            if not self._editor_dlgs and self.recorder.state == "idle":
                self._restore_idle_ui()

        dlg.finished.connect(_on_editor_closed)
        dlg.show()
        dlg.raise_()
        dlg.activateWindow()

    def open_settings(self) -> None:
        dlg = SettingsDialog(self.config, self.main_bar)
        if dlg.exec():
            self.main_bar.sync_from_config()
            self.region_frame.set_exclude_from_capture(self.config.exclude_ui_from_capture)
            self.rec_toolbar.set_exclude_from_capture(self.config.exclude_ui_from_capture)
            self.ann_toolbar.set_exclude_from_capture(self.config.exclude_ui_from_capture)
            self.webcam_overlay.set_size_px(self.config.webcam_size)
            self.audio_monitor.set_config(
                self.config.audio_mode,
                self.config.speaker_device,
                self.config.mic_device,
            )

    def quit_app(self) -> None:
        if self.recorder.state in ("recording", "paused"):
            ans = QMessageBox.question(
                self.main_bar,
                "正在錄影中",
                "目前仍在錄影中，確定要停止並結束程式嗎？",
            )
            if ans != QMessageBox.StandardButton.Yes:
                return
            self.stop_recording()
        self.audio_monitor.stop()
        self.webcam_mgr.stop()
        self.tray.hide()
        self.app.quit()


def _run_self_test() -> int:
    """Headless verification mode used after packaging to confirm bundled FFmpeg & libraries."""
    import subprocess
    from core.audio_engine import list_audio_devices
    from core.config import CONFIG_FILE, DEFAULT_OUTPUT_DIR, IS_FROZEN, get_ffmpeg_path
    from PyQt6.QtMultimedia import QAudioOutput, QMediaPlayer

    ff = get_ffmpeg_path()
    assert ff, "Bundled ffmpeg.exe not found!"
    res = subprocess.run(
        [ff, "-y", "-hide_banner", "-loglevel", "error", "-f", "lavfi",
         "-i", "testsrc2=size=160x120:rate=24:duration=0.3",
         "-c:v", "libx264", "-pix_fmt", "yuv420p", "-fps_mode", "cfr", "-f", "matroska", "NUL"],
        capture_output=True,
        timeout=15,
    )
    assert res.returncode == 0, f"FFmpeg check failed: {res.stderr}"
    spks, mics = list_audio_devices()
    assert QMediaPlayer is not None and QAudioOutput is not None
    # Write marker report next to temp so windowed exe stdout isn't required
    report = (
        f"[SELF-TEST PASS]\n"
        f"frozen={IS_FROZEN}\n"
        f"ffmpeg={ff}\n"
        f"config={CONFIG_FILE}\n"
        f"output_dir={DEFAULT_OUTPUT_DIR}\n"
        f"speakers={len(spks)}, mics={len(mics)}\n"
    )
    out_flag = next((a.split("=", 1)[1] for a in sys.argv[1:] if a.startswith("--self-test-out=")), None)
    if out_flag:
        Path(out_flag).write_text(report, encoding="utf-8")
    else:
        print(report)
    return 0


def main() -> int:
    if "--self-test" in sys.argv:
        return _run_self_test()

    QApplication.setHighDpiScaleFactorRoundingPolicy(
        Qt.HighDpiScaleFactorRoundingPolicy.PassThrough
    )
    app = QApplication(sys.argv)
    app.setQuitOnLastWindowClosed(False)
    app.setApplicationName("ScreenRecorder Pro")
    app.setWindowIcon(make_icon("logo", size=32))

    controller = ScreenRecorderApp(app)
    # Keep reference alive
    app._controller = controller  # type: ignore[attr-defined]
    return app.exec()


if __name__ == "__main__":
    sys.exit(main())
