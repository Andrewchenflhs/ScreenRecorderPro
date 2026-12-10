"""Preferences & Settings dialog for output folder, FPS, quality, audio devices, and webcam options."""

from __future__ import annotations

from PyQt6.QtWidgets import (
    QCheckBox,
    QComboBox,
    QDialog,
    QFileDialog,
    QFormLayout,
    QGroupBox,
    QHBoxLayout,
    QLineEdit,
    QPushButton,
    QSpinBox,
    QVBoxLayout,
    QWidget,
)

from core.audio_engine import list_audio_devices
from core.config import AppConfig
from ui.styles import DARK_DIALOG_QSS


class SettingsDialog(QDialog):
    """Settings modal for configuring video, audio, webcam, and capture options."""

    def __init__(self, config: AppConfig, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.config = config
        self.setWindowTitle("偏好設定 — ScreenRecorder Pro")
        self.resize(520, 520)
        self.setStyleSheet(DARK_DIALOG_QSS)
        self._build_ui()

    def _build_ui(self) -> None:
        root = QVBoxLayout(self)
        root.setContentsMargins(16, 14, 16, 14)
        root.setSpacing(12)

        # ---- Output & Video ----
        grp_vid = QGroupBox("錄影與輸出品質")
        f_vid = QFormLayout(grp_vid)

        dir_row = QHBoxLayout()
        self.ed_dir = QLineEdit(self.config.output_dir)
        btn_browse = QPushButton("瀏覽...")
        btn_browse.clicked.connect(self._browse_dir)
        dir_row.addWidget(self.ed_dir)
        dir_row.addWidget(btn_browse)
        f_vid.addRow("儲存資料夾：", dir_row)

        self.cmb_fps = QComboBox()
        for fps in (24, 30, 60):
            self.cmb_fps.addItem(f"{fps} FPS", fps)
        idx = self.cmb_fps.findData(self.config.fps)
        if idx >= 0:
            self.cmb_fps.setCurrentIndex(idx)
        f_vid.addRow("影格率 (CFR)：", self.cmb_fps)

        self.cmb_crf = QComboBox()
        self.cmb_crf.addItem("高畫質（適合剪輯，CRF 18）", 18)
        self.cmb_crf.addItem("標準平衡（推薦，CRF 20）", 20)
        self.cmb_crf.addItem("輕量省空間（CRF 24）", 24)
        idx = self.cmb_crf.findData(self.config.video_crf)
        if idx >= 0:
            self.cmb_crf.setCurrentIndex(idx)
        f_vid.addRow("影片畫質：", self.cmb_crf)

        self.cmb_backend = QComboBox()
        self.cmb_backend.addItem("自動（優先相容多螢幕 gdigrab）", "auto")
        self.cmb_backend.addItem("GDI 桌面擷取 (gdigrab)", "gdigrab")
        self.cmb_backend.addItem("GPU 桌面複製 (ddagrab，僅主螢幕)", "ddagrab")
        idx = self.cmb_backend.findData(self.config.capture_backend)
        if idx >= 0:
            self.cmb_backend.setCurrentIndex(idx)
        f_vid.addRow("擷取引擎：", self.cmb_backend)

        root.addWidget(grp_vid)

        # ---- Audio Devices ----
        grp_aud = QGroupBox("音訊輸入與系統音效")
        f_aud = QFormLayout(grp_aud)
        speakers, mics = list_audio_devices()

        self.cmb_spk = QComboBox()
        self.cmb_spk.addItem("系統預設輸出（自動追蹤）", "")
        for s in speakers:
            self.cmb_spk.addItem(s, s)
        idx = self.cmb_spk.findData(self.config.speaker_device)
        if idx >= 0:
            self.cmb_spk.setCurrentIndex(idx)
        f_aud.addRow("系統聲音裝置：", self.cmb_spk)

        self.cmb_mic = QComboBox()
        self.cmb_mic.addItem("系統預設麥克風", "")
        for m in mics:
            self.cmb_mic.addItem(m, m)
        idx = self.cmb_mic.findData(self.config.mic_device)
        if idx >= 0:
            self.cmb_mic.setCurrentIndex(idx)
        f_aud.addRow("麥克風裝置：", self.cmb_mic)

        root.addWidget(grp_aud)

        # ---- Webcam & Behavior ----
        grp_beh = QGroupBox("攝影機與錄影行為")
        v_beh = QVBoxLayout(grp_beh)

        self.chk_sep_cam = QCheckBox("開啟攝影機錄影時，同步儲存獨立無裁切 Webcam 軌 (_webcam.mp4)")
        self.chk_sep_cam.setChecked(self.config.record_separate_webcam)
        v_beh.addWidget(self.chk_sep_cam)

        self.chk_exclude = QCheckBox("錄影時自動隱藏控制列、畫筆面板與虛線邊框（僅錄下畫面、Webcam 與畫筆標註）")
        self.chk_exclude.setChecked(self.config.exclude_ui_from_capture)
        v_beh.addWidget(self.chk_exclude)

        self.chk_countdown = QCheckBox("開始錄影前顯示 3 秒倒數提示")
        self.chk_countdown.setChecked(self.config.countdown_enabled)
        v_beh.addWidget(self.chk_countdown)

        self.chk_open_lib = QCheckBox("停止錄影並存檔後，自動開啟錄影清單（方便立即剪輯）")
        self.chk_open_lib.setChecked(self.config.open_library_after_stop)
        v_beh.addWidget(self.chk_open_lib)

        cam_sz_row = QHBoxLayout()
        cam_sz_row.addWidget(QSpinBox())
        # Replace with proper labeled spinbox
        cam_sz_row.takeAt(0).widget().deleteLater()
        self.spin_cam = QSpinBox()
        self.spin_cam.setRange(120, 500)
        self.spin_cam.setSingleStep(20)
        self.spin_cam.setSuffix(" px")
        self.spin_cam.setValue(self.config.webcam_size)
        f_cam = QFormLayout()
        f_cam.addRow("Webcam 預設大小：", self.spin_cam)
        v_beh.addLayout(f_cam)

        root.addWidget(grp_beh)

        # ---- Buttons ----
        btn_row = QHBoxLayout()
        btn_row.addStretch()
        btn_cancel = QPushButton("取消")
        btn_cancel.clicked.connect(self.reject)
        btn_ok = QPushButton("儲存設定")
        btn_ok.setObjectName("PrimaryBtn")
        btn_ok.clicked.connect(self._save_and_accept)
        btn_row.addWidget(btn_cancel)
        btn_row.addWidget(btn_ok)
        root.addLayout(btn_row)

    def _browse_dir(self) -> None:
        chosen = QFileDialog.getExistingDirectory(
            self,
            "選擇錄影檔案儲存資料夾",
            self.ed_dir.text(),
            options=QFileDialog.Option.DontUseNativeDialog,
        )
        if chosen:
            self.ed_dir.setText(chosen)

    def _save_and_accept(self) -> None:
        self.config.output_dir = self.ed_dir.text().strip() or self.config.output_dir
        self.config.fps = int(self.cmb_fps.currentData())
        self.config.video_crf = int(self.cmb_crf.currentData())
        self.config.capture_backend = str(self.cmb_backend.currentData())
        self.config.speaker_device = str(self.cmb_spk.currentData())
        self.config.mic_device = str(self.cmb_mic.currentData())
        self.config.record_separate_webcam = self.chk_sep_cam.isChecked()
        self.config.exclude_ui_from_capture = self.chk_exclude.isChecked()
        self.config.countdown_enabled = self.chk_countdown.isChecked()
        self.config.open_library_after_stop = self.chk_open_lib.isChecked()
        self.config.webcam_size = int(self.spin_cam.value())
        self.config.ensure_output_dir()
        self.config.save()
        self.accept()
