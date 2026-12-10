"""Built-in Video Editor: timeline filmstrip, trim in/out, split & cut segments, volume, MP4/GIF export."""

from __future__ import annotations

import os
import shutil
import subprocess
import sys
import threading
from dataclasses import dataclass
from pathlib import Path

import cv2
from PyQt6.QtCore import QPointF, QRectF, Qt, QUrl, pyqtSignal
from PyQt6.QtGui import QBrush, QColor, QFont, QImage, QPainter, QPen, QPixmap
from PyQt6.QtMultimedia import QAudioOutput, QMediaPlayer
from PyQt6.QtMultimediaWidgets import QVideoWidget
from PyQt6.QtWidgets import (
    QCheckBox,
    QDialog,
    QFileDialog,
    QFrame,
    QHBoxLayout,
    QLabel,
    QMessageBox,
    QProgressBar,
    QPushButton,
    QSlider,
    QVBoxLayout,
    QWidget,
)

from core.recorder_engine import VideoInfo, export_edited_gif, export_edited_video, probe_video_info
from ui.icons import make_icon
from ui.styles import DARK_DIALOG_QSS


def format_timecode(sec: float) -> str:
    sec = max(0.0, float(sec))
    h = int(sec // 3600)
    m = int((sec % 3600) // 60)
    s = sec % 60
    if h > 0:
        return f"{h:02d}:{m:02d}:{s:04.1f}"
    return f"{m:02d}:{s:04.1f}"


@dataclass
class TimelineSegment:
    start: float
    end: float
    deleted: bool = False


class EditTimelineWidget(QWidget):
    """
    Interactive NLE-style timeline with:
    - Background video thumbnail filmstrip
    - Draggable In / Out trim handles
    - Split segments that can be toggled between Keep (teal) and Cut/Delete (red hatched)
    - Playhead scrubbing
    """

    seek_requested = pyqtSignal(float)
    segments_changed = pyqtSignal()

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setMinimumHeight(104)
        self.setMouseTracking(True)

        self._duration = 1.0
        self._position = 0.0
        self._trim_in = 0.0
        self._trim_out = 1.0
        self._segments: list[TimelineSegment] = [TimelineSegment(0.0, 1.0, False)]
        self._thumbnails: list[QPixmap] = []

        self._drag_mode: str | None = None  # "playhead", "trim_in", "trim_out"
        self._pad_x = 18

    def set_duration(self, duration: float) -> None:
        self._duration = max(0.1, float(duration))
        self._trim_in = 0.0
        self._trim_out = self._duration
        self._position = 0.0
        self._segments = [TimelineSegment(0.0, self._duration, False)]
        self.update()
        self.segments_changed.emit()

    def set_thumbnails(self, pixmaps: list[QPixmap]) -> None:
        self._thumbnails = pixmaps
        self.update()

    def set_position(self, seconds: float) -> None:
        self._position = max(0.0, min(self._duration, float(seconds)))
        self.update()

    def split_at_playhead(self) -> bool:
        t = self._position
        if t <= self._trim_in + 0.1 or t >= self._trim_out - 0.1:
            return False
        for i, seg in enumerate(self._segments):
            if seg.start + 0.1 < t < seg.end - 0.1:
                left = TimelineSegment(seg.start, t, seg.deleted)
                right = TimelineSegment(t, seg.end, seg.deleted)
                self._segments[i : i + 1] = [left, right]
                self.update()
                self.segments_changed.emit()
                return True
        return False

    def toggle_delete_at_playhead(self) -> bool:
        t = self._position
        for seg in self._segments:
            if seg.start <= t <= seg.end:
                seg.deleted = not seg.deleted
                self.update()
                self.segments_changed.emit()
                return True
        return False

    def reset_edits(self) -> None:
        self._trim_in = 0.0
        self._trim_out = self._duration
        self._segments = [TimelineSegment(0.0, self._duration, False)]
        self.update()
        self.segments_changed.emit()

    def get_keep_segments(self) -> list[tuple[float, float]]:
        kept: list[tuple[float, float]] = []
        for seg in self._segments:
            if seg.deleted:
                continue
            s = max(seg.start, self._trim_in)
            e = min(seg.end, self._trim_out)
            if e - s > 0.05:
                # Merge adjacent kept segments cleanly
                if kept and abs(kept[-1][1] - s) < 0.01:
                    kept[-1] = (kept[-1][0], e)
                else:
                    kept.append((s, e))
        return kept

    def get_deleted_ranges(self) -> list[tuple[float, float]]:
        out: list[tuple[float, float]] = []
        if self._trim_in > 0.01:
            out.append((0.0, self._trim_in))
        for seg in self._segments:
            if seg.deleted:
                out.append((seg.start, seg.end))
        if self._trim_out < self._duration - 0.01:
            out.append((self._trim_out, self._duration))
        return out

    def _track_rect(self) -> QRectF:
        return QRectF(self._pad_x, 24, max(20, self.width() - self._pad_x * 2), self.height() - 38)

    def _time_to_x(self, t: float) -> float:
        r = self._track_rect()
        ratio = max(0.0, min(1.0, t / self._duration))
        return r.left() + ratio * r.width()

    def _x_to_time(self, x: float) -> float:
        r = self._track_rect()
        ratio = max(0.0, min(1.0, (x - r.left()) / max(1.0, r.width())))
        return ratio * self._duration

    def mousePressEvent(self, event) -> None:
        if event.button() != Qt.MouseButton.LeftButton:
            return
        x = event.position().x()
        in_x = self._time_to_x(self._trim_in)
        out_x = self._time_to_x(self._trim_out)

        if abs(x - in_x) <= 10:
            self._drag_mode = "trim_in"
        elif abs(x - out_x) <= 10:
            self._drag_mode = "trim_out"
        else:
            self._drag_mode = "playhead"
            t = self._x_to_time(x)
            self._position = t
            self.seek_requested.emit(t)
            self.update()

    def mouseDoubleClickEvent(self, event) -> None:
        if event.button() != Qt.MouseButton.LeftButton:
            return
        t = self._x_to_time(event.position().x())
        for seg in self._segments:
            if seg.start <= t <= seg.end:
                seg.deleted = not seg.deleted
                self.update()
                self.segments_changed.emit()
                break

    def mouseMoveEvent(self, event) -> None:
        x = event.position().x()
        if self._drag_mode is None:
            in_x = self._time_to_x(self._trim_in)
            out_x = self._time_to_x(self._trim_out)
            if abs(x - in_x) <= 10 or abs(x - out_x) <= 10:
                self.setCursor(Qt.CursorShape.SizeHorCursor)
            else:
                self.setCursor(Qt.CursorShape.PointingHandCursor)
            return

        t = self._x_to_time(x)
        if self._drag_mode == "trim_in":
            self._trim_in = max(0.0, min(self._trim_out - 0.2, t))
            self.segments_changed.emit()
            self.seek_requested.emit(self._trim_in)
        elif self._drag_mode == "trim_out":
            self._trim_out = min(self._duration, max(self._trim_in + 0.2, t))
            self.segments_changed.emit()
            self.seek_requested.emit(self._trim_out)
        elif self._drag_mode == "playhead":
            self._position = t
            self.seek_requested.emit(t)
        self.update()

    def mouseReleaseEvent(self, event) -> None:
        self._drag_mode = None

    def paintEvent(self, event) -> None:
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        tr = self._track_rect()

        # Background container
        p.fillRect(self.rect(), QColor("#181A20"))
        p.setPen(QPen(QColor("#2F3340"), 1))
        p.setBrush(QColor("#222630"))
        p.drawRoundedRect(tr, 6, 6)

        # Ruler ticks at top
        p.setPen(QColor("#8C94A6"))
        p.setFont(QFont("Consolas", 8))
        num_ticks = 8
        for i in range(num_ticks + 1):
            t = (i / num_ticks) * self._duration
            tx = self._time_to_x(t)
            p.drawLine(QPointF(tx, 16), QPointF(tx, 23))
            p.drawText(QRectF(tx - 26, 2, 52, 14), Qt.AlignmentFlag.AlignCenter, format_timecode(t))

        # Filmstrip thumbnails
        if self._thumbnails:
            p.save()
            p.setClipRect(tr.adjusted(1, 1, -1, -1))
            tw = tr.width() / len(self._thumbnails)
            for idx, pm in enumerate(self._thumbnails):
                cell = QRectF(tr.left() + idx * tw, tr.top(), tw + 1, tr.height())
                p.drawPixmap(cell, pm, QRectF(0, 0, pm.width(), pm.height()))
            p.restore()

        # Draw segment overlays (deleted = red hatched, split dividers = yellow lines)
        for seg in self._segments:
            sx = self._time_to_x(seg.start)
            ex = self._time_to_x(seg.end)
            seg_rect = QRectF(sx, tr.top(), max(1.0, ex - sx), tr.height())
            if seg.deleted:
                p.fillRect(seg_rect, QColor(220, 38, 38, 155))
                hatch = QBrush(QColor(255, 255, 255, 90), Qt.BrushStyle.BDiagPattern)
                p.fillRect(seg_rect, hatch)
                p.setPen(QColor("#FFFFFF"))
                p.setFont(QFont("Microsoft JhengHei UI", 9, QFont.Weight.Bold))
                if seg_rect.width() > 48:
                    p.drawText(seg_rect, Qt.AlignmentFlag.AlignCenter, "已標記刪除")
            else:
                p.fillRect(seg_rect, QColor(0, 180, 240, 32))

            if seg.start > 0.05:
                p.setPen(QPen(QColor("#FACC15"), 2.0))
                p.drawLine(QPointF(sx, tr.top()), QPointF(sx, tr.bottom()))

        # Dim trimmed-out head/tail regions
        in_x = self._time_to_x(self._trim_in)
        out_x = self._time_to_x(self._trim_out)
        if in_x > tr.left():
            p.fillRect(QRectF(tr.left(), tr.top(), in_x - tr.left(), tr.height()), QColor(12, 14, 18, 190))
        if out_x < tr.right():
            p.fillRect(QRectF(out_x, tr.top(), tr.right() - out_x, tr.height()), QColor(12, 14, 18, 190))

        # Active trim selection border + grab handles
        p.setPen(QPen(QColor("#22D3EE"), 2.5))
        p.setBrush(Qt.BrushStyle.NoBrush)
        p.drawRect(QRectF(in_x, tr.top(), max(2.0, out_x - in_x), tr.height()))

        for hx in (in_x, out_x):
            handle = QRectF(hx - 6, tr.top() - 2, 12, tr.height() + 4)
            p.setPen(Qt.PenStyle.NoPen)
            p.setBrush(QColor("#22D3EE"))
            p.drawRoundedRect(handle, 4, 4)
            p.setPen(QPen(QColor("#0F172A"), 1.6))
            p.drawLine(QPointF(hx, tr.top() + 12), QPointF(hx, tr.bottom() - 12))

        # Playhead line + cap
        px = self._time_to_x(self._position)
        p.setPen(QPen(QColor("#FFFFFF"), 2.0))
        p.drawLine(QPointF(px, 18), QPointF(px, tr.bottom() + 6))
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(QColor("#EF4444"))
        p.drawRoundedRect(QRectF(px - 6, 12, 12, 10), 3, 3)

        p.end()


class VideoEditorDialog(QDialog):
    """Built-in Video Editor window for trimming, cutting segments, volume adjustment, and MP4/GIF export."""

    _thumbs_ready = pyqtSignal(list)
    _export_progress = pyqtSignal(float)
    _export_finished = pyqtSignal(bool, str)

    def __init__(self, video_path: Path, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.video_path = Path(video_path)
        self.info: VideoInfo = probe_video_info(self.video_path)
        self._exporting = False
        self._thumb_stop = threading.Event()
        self._thumb_thread: threading.Thread | None = None

        self.setWindowTitle(f"內建影片編輯器 — {self.video_path.name}")
        self.resize(980, 700)
        self.setStyleSheet(DARK_DIALOG_QSS)

        self._thumbs_ready.connect(self._on_thumbs_ready)
        self._export_progress.connect(self._on_export_progress)
        self._export_finished.connect(self._on_export_finished)

        self._build_ui()
        self._setup_player()
        self._extract_thumbnails_async()

    def _build_ui(self) -> None:
        root = QVBoxLayout(self)
        root.setContentsMargins(14, 12, 14, 12)
        root.setSpacing(10)

        # ---- Top Info Bar ----
        info_row = QHBoxLayout()
        lbl_title = QLabel(f"🎬 {self.video_path.name}")
        lbl_title.setStyleSheet("font-size: 15px; font-weight: 700; color: #FFFFFF;")
        info_row.addWidget(lbl_title)

        meta = f"{self.info.width}×{self.info.height}  |  {self.info.fps:.0f} FPS  |  長度 {format_timecode(self.info.duration)}"
        lbl_meta = QLabel(meta)
        lbl_meta.setStyleSheet("color: #9CA3AF; font-size: 12px; padding-left: 10px;")
        info_row.addWidget(lbl_meta)

        if self.info.webcam_track:
            lbl_cam = QLabel("  ● 含獨立 Webcam 分軌")
            lbl_cam.setStyleSheet("color: #22D3EE; font-size: 12px; font-weight: 600;")
            lbl_cam.setToolTip(f"獨立攝影機檔：{self.info.webcam_track.name}（可直接匯入外部剪輯軟體）")
            info_row.addWidget(lbl_cam)

        info_row.addStretch()

        btn_reveal = QPushButton(" 開啟資料夾（給外部剪輯軟體）")
        btn_reveal.setIcon(make_icon("folder", "#E5E7EB", 16))
        btn_reveal.clicked.connect(self._open_in_explorer)
        info_row.addWidget(btn_reveal)

        root.addLayout(info_row)

        # ---- Video Preview Frame ----
        preview_box = QFrame()
        preview_box.setStyleSheet("background-color: #0D0F14; border: 1px solid #2D313D; border-radius: 8px;")
        pv_lay = QVBoxLayout(preview_box)
        pv_lay.setContentsMargins(4, 4, 4, 4)

        self.video_widget = QVideoWidget()
        self.video_widget.setMinimumHeight(340)
        pv_lay.addWidget(self.video_widget)
        root.addWidget(preview_box, stretch=1)

        # ---- Playback & Cut Controls Row ----
        ctrl_row = QHBoxLayout()
        ctrl_row.setSpacing(8)

        self.btn_play = QPushButton(" 播放")
        self.btn_play.setIcon(make_icon("play", "#FFFFFF", 16))
        self.btn_play.setObjectName("PrimaryBtn")
        self.btn_play.setFixedWidth(92)
        self.btn_play.clicked.connect(self._toggle_play)
        ctrl_row.addWidget(self.btn_play)

        self.lbl_time = QLabel(f"00:00.0 / {format_timecode(self.info.duration)}")
        self.lbl_time.setStyleSheet("font-family: Consolas; font-size: 13px; color: #E5E7EB; padding: 0 8px;")
        ctrl_row.addWidget(self.lbl_time)

        btn_split = QPushButton(" 在游標處分割 (S)")
        btn_split.setIcon(make_icon("scissors", "#FACC15", 16))
        btn_split.setToolTip("將時間軸在紅色播放頭位置剪開，以刪除不需要的片段")
        btn_split.clicked.connect(self._split_segment)
        ctrl_row.addWidget(btn_split)

        btn_del = QPushButton(" 刪除／還原此片段 (D)")
        btn_del.setIcon(make_icon("trash", "#F87171", 16))
        btn_del.setToolTip("將播放頭所在片段標記為刪除（或雙擊時間軸片段切換）")
        btn_del.clicked.connect(self._toggle_delete_segment)
        ctrl_row.addWidget(btn_del)

        btn_reset = QPushButton("重設剪輯")
        btn_reset.clicked.connect(self._reset_edits)
        ctrl_row.addWidget(btn_reset)

        ctrl_row.addStretch()

        self.chk_skip_deleted = QCheckBox("預覽時自動跳過已刪除片段")
        self.chk_skip_deleted.setChecked(True)
        ctrl_row.addWidget(self.chk_skip_deleted)

        root.addLayout(ctrl_row)

        # ---- Interactive Timeline ----
        self.timeline = EditTimelineWidget()
        self.timeline.set_duration(max(0.1, self.info.duration))
        self.timeline.seek_requested.connect(self._seek_to_seconds)
        self.timeline.segments_changed.connect(self._update_output_summary)
        root.addWidget(self.timeline)

        tip = QLabel("提示：拖曳兩端藍色手把可裁切開頭與結尾；按「分割」後雙擊任意片段即可標記刪除中間不要的部分。")
        tip.setStyleSheet("color: #9CA3AF; font-size: 11px;")
        root.addWidget(tip)

        # ---- Volume & Export Row ----
        exp_row = QHBoxLayout()
        exp_row.setSpacing(10)

        exp_row.addWidget(QLabel("音量："))
        self.slider_vol = QSlider(Qt.Orientation.Horizontal)
        self.slider_vol.setRange(0, 200)
        self.slider_vol.setValue(100)
        self.slider_vol.setFixedWidth(140)
        self.slider_vol.valueChanged.connect(self._on_volume_changed)
        exp_row.addWidget(self.slider_vol)

        self.lbl_vol = QLabel("100%")
        self.lbl_vol.setFixedWidth(44)
        exp_row.addWidget(self.lbl_vol)

        self.lbl_summary = QLabel("")
        self.lbl_summary.setStyleSheet("color: #22D3EE; font-weight: 600;")
        exp_row.addWidget(self.lbl_summary)

        exp_row.addStretch()

        self.btn_export_gif = QPushButton(" 匯出 GIF")
        self.btn_export_gif.setIcon(make_icon("export", "#E5E7EB", 16))
        self.btn_export_gif.clicked.connect(self._export_gif)
        exp_row.addWidget(self.btn_export_gif)

        self.btn_export_mp4 = QPushButton(" 匯出剪輯後 MP4")
        self.btn_export_mp4.setIcon(make_icon("export", "#FFFFFF", 16))
        self.btn_export_mp4.setObjectName("PrimaryBtn")
        self.btn_export_mp4.clicked.connect(self._export_mp4)
        exp_row.addWidget(self.btn_export_mp4)

        root.addLayout(exp_row)

        self.progress = QProgressBar()
        self.progress.setRange(0, 100)
        self.progress.hide()
        root.addWidget(self.progress)

        self._update_output_summary()

    def _setup_player(self) -> None:
        self.audio_out = QAudioOutput(self)
        self.audio_out.setVolume(1.0)
        self.player = QMediaPlayer(self)
        self.player.setAudioOutput(self.audio_out)
        self.player.setVideoOutput(self.video_widget)
        self.player.positionChanged.connect(self._on_player_pos)
        self.player.durationChanged.connect(self._on_player_duration)
        self.player.playbackStateChanged.connect(self._on_playback_state)
        self.player.setSource(QUrl.fromLocalFile(str(self.video_path)))

    def _extract_thumbnails_async(self) -> None:
        def worker():
            cap = cv2.VideoCapture(str(self.video_path))
            if not cap.isOpened():
                return
            try:
                total_frames = int(cap.get(cv2.CAP_PROP_FRAME_COUNT) or 0)
                count = 14
                thumbs: list[QPixmap] = []
                if total_frames > 0:
                    for i in range(count):
                        if self._thumb_stop.is_set():
                            return
                        idx = int((i + 0.5) * total_frames / count)
                        cap.set(cv2.CAP_PROP_POS_FRAMES, idx)
                        ok, frame = cap.read()
                        if ok and frame is not None:
                            small = cv2.resize(frame, (128, 72))
                            rgb = cv2.cvtColor(small, cv2.COLOR_BGR2RGB)
                            h, w, ch = rgb.shape
                            qimg = QImage(rgb.data, w, h, ch * w, QImage.Format.Format_RGB888).copy()
                            thumbs.append(QPixmap.fromImage(qimg))
                if not self._thumb_stop.is_set():
                    self._thumbs_ready.emit(thumbs)
            finally:
                cap.release()

        self._thumb_thread = threading.Thread(target=worker, daemon=True)
        self._thumb_thread.start()

    def _on_thumbs_ready(self, thumbs: list[QPixmap]) -> None:
        self.timeline.set_thumbnails(thumbs)

    def _on_player_duration(self, ms: int) -> None:
        if ms > 0 and self.info.duration <= 0.1:
            self.info.duration = ms / 1000.0
            self.timeline.set_duration(self.info.duration)

    def _on_player_pos(self, ms: int) -> None:
        sec = ms / 1000.0
        if self.chk_skip_deleted.isChecked() and self.player.playbackState() == QMediaPlayer.PlaybackState.PlayingState:
            for d_start, d_end in self.timeline.get_deleted_ranges():
                if d_start <= sec < d_end - 0.05:
                    if d_end >= self.info.duration - 0.08:
                        self.player.pause()
                    else:
                        self.player.setPosition(int(d_end * 1000))
                    return
        self.timeline.set_position(sec)
        self.lbl_time.setText(f"{format_timecode(sec)} / {format_timecode(self.info.duration)}")

    def _on_playback_state(self, state: QMediaPlayer.PlaybackState) -> None:
        playing = state == QMediaPlayer.PlaybackState.PlayingState
        self.btn_play.setText(" 暫停" if playing else " 播放")
        self.btn_play.setIcon(make_icon("pause" if playing else "play", "#FFFFFF", 16))

    def _toggle_play(self) -> None:
        if self.player.playbackState() == QMediaPlayer.PlaybackState.PlayingState:
            self.player.pause()
        else:
            self.player.play()

    def _seek_to_seconds(self, sec: float) -> None:
        self.player.setPosition(int(sec * 1000))
        self.lbl_time.setText(f"{format_timecode(sec)} / {format_timecode(self.info.duration)}")

    def _split_segment(self) -> None:
        self.timeline.split_at_playhead()

    def _toggle_delete_segment(self) -> None:
        self.timeline.toggle_delete_at_playhead()

    def _reset_edits(self) -> None:
        self.timeline.reset_edits()
        self.slider_vol.setValue(100)

    def _on_volume_changed(self, val: int) -> None:
        self.lbl_vol.setText(f"{val}%")
        self.audio_out.setVolume(min(1.0, val / 100.0))

    def _update_output_summary(self) -> None:
        kept = self.timeline.get_keep_segments()
        total = sum(e - s for s, e in kept)
        self.lbl_summary.setText(f"保留 {len(kept)} 段，輸出長度：{format_timecode(total)}")

    def keyPressEvent(self, event) -> None:
        if event.key() == Qt.Key.Key_Space:
            self._toggle_play()
        elif event.key() == Qt.Key.Key_S:
            self._split_segment()
        elif event.key() == Qt.Key.Key_D:
            self._toggle_delete_segment()
        else:
            super().keyPressEvent(event)

    def _open_in_explorer(self) -> None:
        if sys.platform == "win32" and self.video_path.exists():
            subprocess.Popen(["explorer", "/select,", str(self.video_path)])

    def _export_mp4(self) -> None:
        if self._exporting:
            return
        kept = self.timeline.get_keep_segments()
        if not kept:
            QMessageBox.warning(self, "無法匯出", "至少需要保留一段影片內容才能匯出。")
            return

        self.player.pause()
        default_out = self.video_path.with_name(f"{self.video_path.stem}_edited.mp4")
        out_file, _ = QFileDialog.getSaveFileName(
            self,
            "匯出剪輯後影片 (MP4)",
            str(default_out),
            "MP4 影片 (*.mp4)",
            options=QFileDialog.Option.DontUseNativeDialog,
        )
        if not out_file:
            return
        if not out_file.lower().endswith(".mp4"):
            out_file += ".mp4"

        if Path(out_file).resolve() == self.video_path.resolve():
            QMessageBox.warning(self, "檔名衝突", "請選擇不同的輸出檔名，避免覆蓋目前正在編輯的原始影片。")
            return

        self._set_exporting(True, "匯出 MP4 中…")
        vol_gain = self.slider_vol.value() / 100.0

        def worker():
            ok, msg = export_edited_video(
                input_path=self.video_path,
                output_path=Path(out_file),
                keep_segments=kept,
                volume_gain=vol_gain,
                has_audio=self.info.has_audio,
                on_progress=self._export_progress.emit,
            )
            self._export_finished.emit(ok, msg)

        threading.Thread(target=worker, daemon=True).start()

    def _export_gif(self) -> None:
        if self._exporting:
            return
        kept = self.timeline.get_keep_segments()
        if not kept:
            QMessageBox.warning(self, "無法匯出", "至少需要保留一段影片內容才能匯出 GIF。")
            return

        self.player.pause()
        default_out = self.video_path.with_name(f"{self.video_path.stem}.gif")
        out_file, _ = QFileDialog.getSaveFileName(
            self,
            "匯出 GIF 動圖",
            str(default_out),
            "GIF 動圖 (*.gif)",
            options=QFileDialog.Option.DontUseNativeDialog,
        )
        if not out_file:
            return
        if not out_file.lower().endswith(".gif"):
            out_file += ".gif"

        self._set_exporting(True, "匯出 GIF 中…")

        def worker():
            ok, msg = export_edited_gif(
                input_path=self.video_path,
                output_path=Path(out_file),
                keep_segments=kept,
                on_progress=self._export_progress.emit,
            )
            self._export_finished.emit(ok, msg)

        threading.Thread(target=worker, daemon=True).start()

    def _set_exporting(self, exporting: bool, label: str = "") -> None:
        self._exporting = exporting
        self.btn_export_mp4.setEnabled(not exporting)
        self.btn_export_gif.setEnabled(not exporting)
        if exporting:
            self.btn_export_mp4.setText(f" {label or '匯出中…'}")
            self.progress.setValue(0)
            self.progress.show()
        else:
            self.btn_export_mp4.setText(" 匯出剪輯後 MP4")
            self.progress.hide()

    def _on_export_progress(self, ratio: float) -> None:
        pct = int(ratio * 100)
        self.progress.setValue(pct)
        self.btn_export_mp4.setText(f" 匯出中 {pct}%")

    def _on_export_finished(self, ok: bool, msg: str) -> None:
        self._set_exporting(False)
        if ok:
            res = QMessageBox.information(
                self,
                "匯出完成",
                f"檔案已成功匯出至：\n{msg}\n\n可直接播放或匯入 Premiere / DaVinci / 剪映等軟體繼續剪輯！",
                QMessageBox.StandardButton.Open | QMessageBox.StandardButton.Ok,
            )
            if res == QMessageBox.StandardButton.Open and sys.platform == "win32":
                subprocess.Popen(["explorer", "/select,", msg])
        else:
            QMessageBox.critical(self, "匯出失敗", f"FFmpeg 處理時發生錯誤：\n{msg}")

    def closeEvent(self, event) -> None:
        self._thumb_stop.set()
        if self._thumb_thread and self._thumb_thread.is_alive():
            self._thumb_thread.join(timeout=1.5)
        self.player.stop()
        self.player.setSource(QUrl())
        super().closeEvent(event)
