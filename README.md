# ScreenRecorder Pro — 桌面螢幕錄影、可移動 Webcam 與內建影片編輯器

一款專為 Windows 打造的深色懸浮式螢幕錄影軟體（Python + PyQt6 + FFmpeg），整合 **區域框選**、**可即時拖曳的圓形／方形 Webcam 畫面**、**錄影中即時桌面畫筆標註** 與 **內建影片編輯器**。

> 📖 **完整圖文操作手冊**：請見 [USER_GUIDE.md](USER_GUIDE.md)（含主控列、紅框選取、圓形／方形 Webcam、即時標註畫筆、內建影片編輯器與設定畫面截圖與教學）。

![ScreenRecorder Pro 主控列預覽](docs/images/01_main_bar.png)

---

## 核心功能
- **多元錄影模式**：全螢幕、自訂區域（紅色虛線中空可拉動邊框＋1080p / 720p / 4:3 / 1:1 / 9:16 預設比例）、指定視窗／遊戲錄製。
- **可移動圓形／方形 Webcam**：
  - 錄影前與**錄影過程中隨時拖曳移動位置**、滾輪或右下角縮放大小。
  - 滑鼠懸停或右鍵即時切換 **圓形 / 方形 / 圓角方形**、水平鏡像翻轉與邊框顏色。
  - 支援**同步儲存獨立未裁切 Webcam 軌 (`*_webcam.mp4`)**，匯入外部剪輯軟體可自由重新排版。
- **系統聲音 ＋ 麥克風**：透過 Windows WASAPI Loopback 錄製電腦內部聲音與麥克風，搭配主控列即時音量電平條（VU Meter）。
- **錄影中迷你控制列與即時桌面標註**：
  - 暫停／繼續（無縫分段合併）、數位計時器、即時 PNG 截圖、攝影機快捷開關。
  - 24 色即時畫筆標註（矩形、橢圓、直線、箭頭、畫筆、螢光筆、文字、復原 `Ctrl+Z`、清除、3 段粗細），關閉畫筆即切換穿透模式不擋操作。
  - 支援自動從錄影畫面排除控制列、畫筆面板與虛線邊框（僅保留螢幕、Webcam 與畫筆標註）。
- **剪輯友善格式 ＋ 內建影片編輯器**：
  - 輸出標準 **MP4（H.264 + AAC、恆定影格率 CFR、`+faststart`）**，可直接匯入 Premiere Pro、DaVinci Resolve、剪映／CapCut 等外部剪輯軟體。
  - 內建編輯器支援時間軸縮圖預覽、裁切開頭與結尾、分割（`S`）並刪除不要的中間片段（`D` 或雙擊片段）、音量調整（0–200%）、匯出 MP4 與 GIF 動圖。

---

## 快速安裝（推薦）：直接下載 Windows 安裝檔（免裝 Python 與 FFmpeg）

如果你只想在另一台 Windows 電腦直接使用，**完全不需要安裝 Python、Git 或 FFmpeg**：
1. 前往本儲存庫的 **[GitHub Releases 頁面](https://github.com/Andrewchenflhs/ScreenRecorderPro/releases/latest)**（私人 Repo 需先登入你的 GitHub 帳號）。
2. 下載最新版 **`ScreenRecorderPro_Setup_v1.0.0.exe`**。
3. 雙擊執行安裝精靈（支援繁體中文／簡體中文／English，預設自動建立桌面與開始功能表捷徑）。
   > 若 Windows SmartScreen 顯示「Windows 已保護您的電腦」，點選「**其他資訊 → 仍要執行**」即可（自製軟體未購買商業憑證屬正常現象）。
4. 安裝完成後，錄影檔預設會儲存在系統的 `影片\ScreenRecorderPro\`，設定檔儲存在 `%APPDATA%\ScreenRecorderPro\`。

---

## 系統與相依環境需求（從原始碼開發／執行時才需要）

| 項目 | 建議版本 | 說明 |
| :--- | :--- | :--- |
| **作業系統** | Windows 10 (2004+) / Windows 11 (64-bit) | 使用 Win32 API（`WDA_EXCLUDEFROMCAPTURE`）、WASAPI Loopback 與 DirectShow 攝影機擷取 |
| **Python** | Python 3.10 ～ 3.13（64-bit，已於 3.13.3 驗證） | 需包含 `pip` 與 `venv` 模組 |
| **FFmpeg & FFprobe** | **FFmpeg 5.1 以上**（建議最新 7.x / 8.x 完整版） | 程式碼使用 `-fps_mode cfr`、H.264 (`libx264`)、AAC、`gdigrab`／`ddagrab`，兩支執行檔需在系統 `PATH` 中 |
| **Git / GitHub CLI** | Git 2.x ＋ `gh` CLI（下載私人 Repo 用） | 若用 HTTPS 搭配 `gh auth login` 可直接下載私人儲存庫 |

### Python 套件清單（`requirements.txt`）

| 套件名稱 | 最低版本 | 用途 |
| :--- | :--- | :--- |
| `PyQt6` | `>=6.7.0` | 桌面浮動視窗、透明覆蓋層、畫筆標註與內建影片播放器（含 `PyQt6.QtMultimedia`） |
| `opencv-python` | `>=4.10.0` | Webcam 畫面擷取（DirectShow）與內建編輯器時間軸縮圖抽取 |
| `numpy` | `>=2.0.0` | 即時音訊混音、音量 RMS 計算與影像矩陣處理 |
| `soundcard` | `>=0.4.3` | Windows WASAPI 系統內部聲音（Loopback）與麥克風錄音 |
| `sounddevice` | `>=0.5.0` | 音訊裝置備援查詢 |
| `pillow` | `>=10.4.0` | 影像輔助處理 |

---

## 在新電腦下載與完整安裝指南（含給 Antigravity AI 代理執行步驟）

> **給另一台電腦的 Antigravity**：請依序在 PowerShell 執行以下步驟 1～5，完成後執行步驟 5 的驗證指令確認所有相依工具與套件皆正常，即可交由使用者啟動。

### 步驟 1：下載私人 GitHub 儲存庫
先確認已登入 GitHub（支援私人儲存庫下載）：
```powershell
gh auth status
# 若尚未登入，請先執行：
# gh auth login
```
在目標資料夾下載專案：
```powershell
gh repo clone Andrewchenflhs/ScreenRecorderPro
cd ScreenRecorderPro
```
（或使用一般 Git：`git clone https://github.com/Andrewchenflhs/ScreenRecorderPro.git && cd ScreenRecorderPro`）

### 步驟 2：檢查並安裝系統前置工具（Python 與 FFmpeg）
先檢查目前電腦是否已有 Python 與 FFmpeg：
```powershell
python --version
ffmpeg -version | Select-Object -First 1
ffprobe -version | Select-Object -First 1
```
若缺少其中任一項，可直接透過 Windows 內建 `winget` 安裝：
```powershell
# 若沒有 Python 3.10~3.13：
winget install --id Python.Python.3.13 -e --source winget

# 若沒有 FFmpeg（會同時安裝 ffmpeg 與 ffprobe）：
winget install --id Gyan.FFmpeg -e --source winget
```
> **注意**：使用 `winget` 安裝完 Python 或 FFmpeg 後，請**重新開啟 PowerShell 視窗**（或重新載入環境變數 `PATH`），再確認 `python --version`、`ffmpeg -version` 與 `ffprobe -version` 都能正常輸出。

### 步驟 3：建立虛擬環境並安裝所有 Python 套件
在專案根目錄（`ScreenRecorderPro`）執行：
```powershell
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install --upgrade pip
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
```

### 步驟 4：驗證安裝是否成功（自我檢測指令）
執行以下單行檢查，確認 **FFmpeg 參數（`-fps_mode cfr`）**、**PyQt6（含 QtMultimedia）**、**OpenCV**、**WASAPI 系統音訊** 與 **專案語法** 全數通過：
```powershell
ffmpeg -y -hide_banner -loglevel error -f lavfi -i testsrc2=size=320x180:rate=30:duration=0.5 -c:v libx264 -pix_fmt yuv420p -r 30 -fps_mode cfr -f matroska NUL
.\.venv\Scripts\python.exe -c "import PyQt6, cv2, numpy, sounddevice, soundcard, PIL; from PyQt6.QtMultimedia import QMediaPlayer, QAudioOutput; from core.audio_engine import list_audio_devices; s, m = list_audio_devices(); print('[OK] All packages ready! Speakers:', len(s), 'Mics:', len(m))"
```
看到 `[OK] All packages ready!` 即代表環境建置完成！

### 步驟 5：啟動應用程式
- **圖形化一鍵啟動**：直接雙擊專案資料夾中的 `啟動螢幕錄影.bat`（無黑框背景啟動）。
- **指令列啟動（除錯用）**：
  ```powershell
  .\.venv\Scripts\python.exe main.py
  ```

---

## 專案目錄結構
```text
ScreenRecorderPro/
├── main.py                  # 主程式進入點、視窗協調器與系統匣整合
├── requirements.txt         # Python 套件清單
├── 啟動螢幕錄影.bat          # Windows 無終端機一鍵啟動腳本
├── core/
│   ├── config.py            # 本機偏好設定管理（執行後自動產生 settings.json）
│   ├── recorder_engine.py   # FFmpeg 螢幕錄影、分段合併與影片剪輯匯出引擎
│   ├── audio_engine.py      # WASAPI 系統音效／麥克風錄製與即時 VU 監測
│   ├── webcam_manager.py    # OpenCV 攝影機擷取與獨立 _webcam.mp4 分軌寫入
│   └── win32_utils.py       # Win32 排除錄影、滑鼠穿透與桌面視窗列舉
└── ui/
    ├── main_bar.py          # 深色懸浮主控列
    ├── region_selector.py   # 中空可拉動紅框／錄影中藍白虛線框
    ├── webcam_overlay.py    # 可即時拖曳縮放之圓形／方形 Webcam 視窗
    ├── recording_toolbar.py # 錄影中迷你控制列與 3 秒倒數
    ├── annotation_overlay.py# 透明桌面畫布與 24 色即時標註工具列
    ├── video_editor.py      # 內建影片編輯器（時間軸剪裁、分段刪除、匯出 MP4/GIF）
    ├── recordings_dialog.py # 錄影檔案清單與另存管理
    ├── settings_dialog.py   # 偏好設定視窗
    ├── icons.py             # QPainter 向量圖示
    └── styles.py            # 深色介面樣式表
```

---

## 常見問題排解（新電腦環境）
1. **找不到 `ffmpeg` 或 `ffprobe`**：安裝完 `Gyan.FFmpeg` 後需重開終端機；若仍找不到，請確認 FFmpeg 的 `bin` 資料夾已加入 Windows 系統環境變數 `Path`。
2. **無法開啟攝影機或麥克風**：請至 Windows `設定 > 隱私權與安全性 > 相機 / 麥克風`，確認已允許「桌面應用程式」存取相機與麥克風，且未被 Zoom / Teams / OBS 佔用。
3. **跨電腦同步更新程式碼**：
   ```powershell
   git pull origin main
   .\.venv\Scripts\python.exe -m pip install -r requirements.txt
   ```
   （本機的 `Recordings/` 錄影檔、`settings.json` 與 `.venv/` 均已列在 `.gitignore` 中，同步程式碼不會影響個人錄影與本機設定。）
