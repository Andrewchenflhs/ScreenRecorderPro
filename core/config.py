"""Persistent application settings & bundled FFmpeg discovery for source and frozen builds."""

from __future__ import annotations

import json
import os
import shutil
import sys
from dataclasses import asdict, dataclass, field
from pathlib import Path

IS_FROZEN = getattr(sys, "frozen", False)

if IS_FROZEN:
    APP_ROOT = Path(sys.executable).resolve().parent
    _APPDATA_BASE = Path(os.environ.get("APPDATA", str(Path.home())))
    USER_DATA_DIR = _APPDATA_BASE / "ScreenRecorderPro"
    DEFAULT_OUTPUT_DIR = Path.home() / "Videos" / "ScreenRecorderPro"
    CONFIG_FILE = USER_DATA_DIR / "settings.json"
else:
    APP_ROOT = Path(__file__).resolve().parent.parent
    USER_DATA_DIR = APP_ROOT
    DEFAULT_OUTPUT_DIR = APP_ROOT / "Recordings"
    CONFIG_FILE = APP_ROOT / "settings.json"


def _find_bundled_tool(name: str) -> str | None:
    exe_name = f"{name}.exe" if sys.platform == "win32" else name
    candidates: list[Path] = []
    if IS_FROZEN:
        exe_dir = Path(sys.executable).resolve().parent
        candidates.append(exe_dir / "bin" / exe_name)
        candidates.append(exe_dir / exe_name)
        meipass = getattr(sys, "_MEIPASS", None)
        if meipass:
            candidates.append(Path(meipass) / "bin" / exe_name)
            candidates.append(Path(meipass) / exe_name)
    candidates.append(APP_ROOT / "bin" / exe_name)
    for cand in candidates:
        if cand.is_file():
            return str(cand)
    return shutil.which(name)


def get_ffmpeg_path() -> str | None:
    """Locate bundled ffmpeg.exe first, falling back to system PATH."""
    return _find_bundled_tool("ffmpeg")


def get_ffprobe_path() -> str | None:
    """Locate bundled ffprobe.exe first, falling back to system PATH."""
    return _find_bundled_tool("ffprobe")


@dataclass
class AppConfig:
    # Output
    output_dir: str = str(DEFAULT_OUTPUT_DIR)
    fps: int = 30
    video_crf: int = 20  # Lower = higher quality (18-23 is editing-friendly sweet spot)
    video_preset: str = "veryfast"
    capture_backend: str = "auto"  # "auto", "ddagrab", "gdigrab"

    # Recording mode: "fullscreen", "region", "window"
    record_mode: str = "region"
    region_rect: list[int] = field(default_factory=lambda: [200, 120, 1280, 720])
    countdown_enabled: bool = True
    countdown_seconds: int = 3
    exclude_ui_from_capture: bool = True
    auto_stop_minutes: int = 0  # 0 = disabled

    # Audio mode: "both", "system", "mic", "none"
    audio_mode: str = "both"
    mic_device: str = ""  # empty = default
    speaker_device: str = ""  # empty = default loopback

    # Webcam
    webcam_enabled: bool = False
    webcam_device_index: int = 0
    webcam_shape: str = "circle"  # "circle", "square", "rounded"
    webcam_size: int = 220
    webcam_mirror: bool = True
    webcam_border_color: str = "#00D4FF"
    webcam_border_width: int = 4
    webcam_pos: list[int] = field(default_factory=lambda: [1100, 560])
    record_separate_webcam: bool = True

    # Editor / post-recording behavior
    open_library_after_stop: bool = True

    def ensure_output_dir(self) -> Path:
        path = Path(self.output_dir)
        path.mkdir(parents=True, exist_ok=True)
        return path

    def save(self) -> None:
        try:
            CONFIG_FILE.parent.mkdir(parents=True, exist_ok=True)
            CONFIG_FILE.write_text(
                json.dumps(asdict(self), ensure_ascii=False, indent=2),
                encoding="utf-8",
            )
        except Exception:
            pass

    @classmethod
    def load(cls) -> "AppConfig":
        cfg = cls()
        if CONFIG_FILE.exists():
            try:
                data = json.loads(CONFIG_FILE.read_text(encoding="utf-8"))
                valid_fields = {f.name for f in cls.__dataclass_fields__.values()}
                for key, value in data.items():
                    if key in valid_fields:
                        setattr(cfg, key, value)
            except Exception:
                pass
        cfg.ensure_output_dir()
        return cfg
