"""Recordings library dialog: browse, play, open in built-in editor, export/save as, or reveal in Explorer."""

from __future__ import annotations

import os
import shutil
import subprocess
import sys
from datetime import datetime
from pathlib import Path

from PyQt6.QtCore import Qt, pyqtSignal
from PyQt6.QtWidgets import (
    QAbstractItemView,
    QDialog,
    QFileDialog,
    QHBoxLayout,
    QHeaderView,
    QLabel,
    QMessageBox,
    QPushButton,
    QTableWidget,
    QTableWidgetItem,
    QVBoxLayout,
    QWidget,
)

from core.config import AppConfig
from core.recorder_engine import VideoInfo, probe_video_info
from ui.icons import make_icon
from ui.styles import DARK_DIALOG_QSS
from ui.video_editor import format_timecode


def _fmt_size(n: int) -> str:
    if n < 1024 * 1024:
        return f"{n / 1024:.1f} KB"
    return f"{n / (1024 * 1024):.1f} MB"


class RecordingsDialog(QDialog):
    """Displays recorded MP4 files with one-click Edit, Play, Save As, Reveal Folder, and Delete."""

    edit_requested = pyqtSignal(Path)

    def __init__(self, config: AppConfig, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.config = config
        self._items: list[VideoInfo] = []

        self.setWindowTitle("錄影檔案清單與管理")
        self.resize(840, 500)
        self.setStyleSheet(DARK_DIALOG_QSS)

        self._build_ui()
        self.refresh_list()

    def _build_ui(self) -> None:
        root = QVBoxLayout(self)
        root.setContentsMargins(16, 14, 16, 14)
        root.setSpacing(10)

        top = QHBoxLayout()
        lbl = QLabel("已錄製影片清單（所有 MP4 皆為剪輯友善 H.264 / AAC 恆定幀率格式）")
        lbl.setStyleSheet("font-size: 14px; font-weight: 700; color: #FFFFFF;")
        top.addWidget(lbl)
        top.addStretch()

        btn_folder = QPushButton(" 開啟儲存資料夾")
        btn_folder.setIcon(make_icon("folder", "#E5E7EB", 16))
        btn_folder.clicked.connect(self._open_output_dir)
        top.addWidget(btn_folder)

        btn_refresh = QPushButton("重新整理")
        btn_refresh.clicked.connect(self.refresh_list)
        top.addWidget(btn_refresh)
        root.addLayout(top)

        self.table = QTableWidget(0, 5)
        self.table.setHorizontalHeaderLabels(["檔案名稱", "長度", "解析度", "檔案大小", "錄製時間"])
        self.table.horizontalHeader().setSectionResizeMode(0, QHeaderView.ResizeMode.Stretch)
        for col in (1, 2, 3, 4):
            self.table.horizontalHeader().setSectionResizeMode(col, QHeaderView.ResizeMode.ResizeToContents)
        self.table.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
        self.table.setSelectionMode(QAbstractItemView.SelectionMode.SingleSelection)
        self.table.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        self.table.verticalHeader().setVisible(False)
        self.table.doubleClicked.connect(self._on_edit_clicked)
        root.addWidget(self.table, stretch=1)

        # Action bar
        bot = QHBoxLayout()
        bot.setSpacing(8)

        self.btn_edit = QPushButton(" 在內建編輯器中剪輯")
        self.btn_edit.setIcon(make_icon("scissors", "#FFFFFF", 16))
        self.btn_edit.setObjectName("PrimaryBtn")
        self.btn_edit.clicked.connect(self._on_edit_clicked)
        bot.addWidget(self.btn_edit)

        self.btn_play = QPushButton(" 系統播放器開啟")
        self.btn_play.setIcon(make_icon("play", "#E5E7EB", 16))
        self.btn_play.clicked.connect(self._on_play_clicked)
        bot.addWidget(self.btn_play)

        self.btn_save_as = QPushButton(" 匯出／另存給外部軟體")
        self.btn_save_as.setIcon(make_icon("export", "#E5E7EB", 16))
        self.btn_save_as.clicked.connect(self._on_save_as_clicked)
        bot.addWidget(self.btn_save_as)

        self.btn_reveal = QPushButton(" 在資料夾顯示")
        self.btn_reveal.setIcon(make_icon("folder", "#E5E7EB", 16))
        self.btn_reveal.clicked.connect(self._on_reveal_clicked)
        bot.addWidget(self.btn_reveal)

        bot.addStretch()

        self.btn_delete = QPushButton(" 刪除")
        self.btn_delete.setIcon(make_icon("trash", "#FFFFFF", 16))
        self.btn_delete.setObjectName("DangerBtn")
        self.btn_delete.clicked.connect(self._on_delete_clicked)
        bot.addWidget(self.btn_delete)

        root.addLayout(bot)

    def refresh_list(self) -> None:
        out_dir = self.config.ensure_output_dir()
        files = sorted(
            [p for p in out_dir.glob("*.mp4") if not p.stem.endswith("_webcam")],
            key=lambda p: p.stat().st_mtime,
            reverse=True,
        )
        self._items = [probe_video_info(p) for p in files]
        self.table.setRowCount(len(self._items))

        for row, info in enumerate(self._items):
            name = info.path.name
            if info.webcam_track:
                name += "   [+獨立Webcam軌]"
            t_str = datetime.fromtimestamp(info.path.stat().st_mtime).strftime("%Y-%m-%d %H:%M")
            res_str = f"{info.width}×{info.height}" if info.width else "-"

            vals = [name, format_timecode(info.duration), res_str, _fmt_size(info.size_bytes), t_str]
            for col, text in enumerate(vals):
                it = QTableWidgetItem(text)
                if col in (1, 2, 3, 4):
                    it.setTextAlignment(Qt.AlignmentFlag.AlignCenter)
                self.table.setItem(row, col, it)

        if self._items:
            self.table.selectRow(0)

    def _selected_info(self) -> VideoInfo | None:
        row = self.table.currentRow()
        if 0 <= row < len(self._items):
            return self._items[row]
        return None

    def _open_output_dir(self) -> None:
        out_dir = self.config.ensure_output_dir()
        if sys.platform == "win32":
            os.startfile(str(out_dir))

    def _on_edit_clicked(self) -> None:
        info = self._selected_info()
        if info:
            self.edit_requested.emit(info.path)

    def _on_play_clicked(self) -> None:
        info = self._selected_info()
        if info and info.path.exists() and sys.platform == "win32":
            os.startfile(str(info.path))

    def _on_reveal_clicked(self) -> None:
        info = self._selected_info()
        if info and info.path.exists() and sys.platform == "win32":
            subprocess.Popen(["explorer", "/select,", str(info.path)])

    def _on_save_as_clicked(self) -> None:
        info = self._selected_info()
        if not info:
            return
        dest, _ = QFileDialog.getSaveFileName(
            self,
            "另存影片副本",
            str(Path.home() / "Desktop" / info.path.name),
            "MP4 影片 (*.mp4)",
            options=QFileDialog.Option.DontUseNativeDialog,
        )
        if not dest:
            return
        try:
            dest_p = Path(dest)
            shutil.copy2(info.path, dest_p)
            extra_msg = ""
            if info.webcam_track and info.webcam_track.exists():
                cam_dest = dest_p.with_name(f"{dest_p.stem}_webcam.mp4")
                shutil.copy2(info.webcam_track, cam_dest)
                extra_msg = f"\n獨立 Webcam 分軌也已同步另存至：\n{cam_dest}"
            QMessageBox.information(self, "另存完成", f"影片已儲存至：\n{dest_p}{extra_msg}")
        except Exception as exc:
            QMessageBox.critical(self, "另存失敗", str(exc))

    def _on_delete_clicked(self) -> None:
        info = self._selected_info()
        if not info:
            return
        ans = QMessageBox.question(
            self,
            "確認刪除",
            f"確定要刪除「{info.path.name}」"
            + ("（含獨立 Webcam 分軌）" if info.webcam_track else "")
            + "嗎？",
        )
        if ans != QMessageBox.StandardButton.Yes:
            return
        try:
            if info.path.exists():
                info.path.unlink()
            if info.webcam_track and info.webcam_track.exists():
                info.webcam_track.unlink()
        except Exception as exc:
            QMessageBox.critical(self, "刪除失敗", str(exc))
        self.refresh_list()
