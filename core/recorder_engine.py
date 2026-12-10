"""FFmpeg-based screen recording, segment pause/resume, muxing, snapshot, and video export engine."""

from __future__ import annotations

import json
import re
import shutil
import subprocess
import sys
import tempfile
import threading
import time
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path
from typing import Callable

from PyQt6.QtCore import QObject, pyqtSignal

from core.audio_engine import AudioSegmentRecorder
from core.config import AppConfig, get_ffmpeg_path, get_ffprobe_path
from core.win32_utils import get_virtual_desktop_physical_bounds

CREATE_NO_WINDOW = 0x08000000 if sys.platform == "win32" else 0


@dataclass
class VideoInfo:
    path: Path
    duration: float
    width: int
    height: int
    fps: float
    has_audio: bool
    size_bytes: int
    webcam_track: Path | None = None


def _probe_with_ffmpeg(path: Path, ffmpeg_bin: str, size_bytes: int, webcam_track: Path | None) -> VideoInfo:
    """Fallback metadata probe using ffmpeg -i (works without bundling ffprobe.exe)."""
    duration = 0.0
    width, height, fps = 0, 0, 30.0
    has_audio = False
    try:
        res = subprocess.run(
            [ffmpeg_bin, "-hide_banner", "-i", str(path)],
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="ignore",
            creationflags=CREATE_NO_WINDOW,
            timeout=8,
        )
        txt = res.stderr or ""
        m_dur = re.search(r"Duration:\s*(\d+):(\d+):(\d+(?:\.\d+)?)", txt)
        if m_dur:
            duration = int(m_dur.group(1)) * 3600 + int(m_dur.group(2)) * 60 + float(m_dur.group(3))
        m_vid = re.search(r"Video:.*?,\s*(\d{2,5})x(\d{2,5})", txt)
        if m_vid:
            width, height = int(m_vid.group(1)), int(m_vid.group(2))
        m_fps = re.search(r"(\d+(?:\.\d+)?)\s*fps", txt)
        if m_fps:
            fps = float(m_fps.group(1))
        if re.search(r"Stream #\d+:\d+.*Audio:", txt):
            has_audio = True
    except Exception:
        pass
    return VideoInfo(path, duration, width, height, fps, has_audio, size_bytes, webcam_track)


def probe_video_info(path: Path) -> VideoInfo:
    """Query video metadata with ffprobe (or bundled ffmpeg -i fallback)."""
    path = Path(path)
    size_bytes = path.stat().st_size if path.exists() else 0
    webcam_candidate = path.with_name(f"{path.stem}_webcam.mp4")
    webcam_track = webcam_candidate if webcam_candidate.exists() else None

    if not path.exists():
        return VideoInfo(path, 0.0, 0, 0, 30.0, False, size_bytes, webcam_track)

    ffprobe_bin = get_ffprobe_path()
    if not ffprobe_bin:
        ffmpeg_bin = get_ffmpeg_path()
        if ffmpeg_bin:
            return _probe_with_ffmpeg(path, ffmpeg_bin, size_bytes, webcam_track)
        return VideoInfo(path, 0.0, 0, 0, 30.0, False, size_bytes, webcam_track)

    cmd = [
        ffprobe_bin,
        "-v", "quiet",
        "-print_format", "json",
        "-show_format",
        "-show_streams",
        str(path),
    ]
    try:
        out = subprocess.check_output(cmd, creationflags=CREATE_NO_WINDOW, timeout=8)
        data = json.loads(out.decode("utf-8", errors="ignore"))
        duration = float(data.get("format", {}).get("duration", 0.0) or 0.0)
        width, height, fps = 0, 0, 30.0
        has_audio = False
        for stream in data.get("streams", []):
            ctype = stream.get("codec_type")
            if ctype == "video" and width == 0:
                width = int(stream.get("width", 0) or 0)
                height = int(stream.get("height", 0) or 0)
                rate = stream.get("r_frame_rate", "30/1")
                if "/" in rate:
                    num, den = rate.split("/", 1)
                    if float(den) > 0:
                        fps = float(num) / float(den)
            elif ctype == "audio":
                has_audio = True
        return VideoInfo(path, duration, width, height, fps, has_audio, size_bytes, webcam_track)
    except Exception:
        ffmpeg_bin = get_ffmpeg_path()
        if ffmpeg_bin:
            return _probe_with_ffmpeg(path, ffmpeg_bin, size_bytes, webcam_track)
        return VideoInfo(path, 0.0, 0, 0, 30.0, False, size_bytes, webcam_track)


def _even(val: int) -> int:
    v = max(2, int(val))
    return v if v % 2 == 0 else v - 1


def _stop_ffmpeg_gracefully(proc: subprocess.Popen, timeout: float = 6.0) -> None:
    if proc.poll() is not None:
        return
    try:
        if proc.stdin:
            proc.stdin.write(b"q\n")
            proc.stdin.flush()
    except Exception:
        pass
    try:
        proc.wait(timeout=timeout)
    except subprocess.TimeoutExpired:
        try:
            proc.terminate()
            proc.wait(timeout=2.0)
        except Exception:
            try:
                proc.kill()
            except Exception:
                pass


class ScreenRecorderEngine(QObject):
    """Coordinates FFmpeg screen capture segments, WASAPI audio, pause/resume, and final MP4 output."""

    state_changed = pyqtSignal(str)  # "idle", "recording", "paused", "finalizing"
    elapsed_updated = pyqtSignal(int)  # elapsed seconds
    recording_finished = pyqtSignal(str, str)  # (main_mp4_path, webcam_mp4_path_or_empty)
    error_occurred = pyqtSignal(str)

    def __init__(self, config: AppConfig, parent: QObject | None = None) -> None:
        super().__init__(parent)
        self.config = config
        self._state = "idle"
        self._rect: tuple[int, int, int, int] = (0, 0, 1920, 1080)
        self._temp_dir: Path | None = None
        self._segments: list[tuple[Path, Path | None]] = []
        self._current_proc: subprocess.Popen | None = None
        self._current_audio: AudioSegmentRecorder | None = None
        self._current_vpath: Path | None = None
        self._session_stem: str = ""
        self._output_mp4: Path | None = None
        self._webcam_mp4: Path | None = None
        self._on_audio_level: Callable[[float], None] | None = None

        self._accumulated_sec = 0.0
        self._segment_start_ts = 0.0
        self._timer_stop = threading.Event()
        self._timer_thread: threading.Thread | None = None
        self._auto_stop_sec = 0

    @property
    def state(self) -> str:
        return self._state

    @property
    def planned_webcam_path(self) -> Path | None:
        return self._webcam_mp4

    def set_audio_level_callback(self, cb: Callable[[float], None] | None) -> None:
        self._on_audio_level = cb

    def _set_state(self, new_state: str) -> None:
        self._state = new_state
        self.state_changed.emit(new_state)

    def start(self, physical_rect: tuple[int, int, int, int], auto_stop_minutes: int = 0) -> bool:
        if self._state != "idle":
            return False

        ffmpeg_bin = get_ffmpeg_path()
        if not ffmpeg_bin:
            self.error_occurred.emit("找不到 FFmpeg，請確認程式內建的 bin\\ffmpeg.exe 完整或已安裝 FFmpeg。")
            return False

        x, y, w, h = physical_rect
        vx, vy, vw, vh = get_virtual_desktop_physical_bounds()
        if vw > 0 and vh > 0:
            x1 = max(vx, int(x))
            y1 = max(vy, int(y))
            x2 = min(vx + vw, int(x) + int(w))
            y2 = min(vy + vh, int(y) + int(h))
            w = _even(max(2, x2 - x1))
            h = _even(max(2, y2 - y1))
            if x1 + w > vx + vw:
                x1 = max(vx, vx + vw - w)
            if y1 + h > vy + vh:
                y1 = max(vy, vy + vh - h)
            x, y = x1, y1
        else:
            w = _even(w)
            h = _even(h)
        self._rect = (int(x), int(y), w, h)

        out_dir = self.config.ensure_output_dir()
        ts = datetime.now().strftime("%Y%m%d_%H%M%S")
        self._session_stem = f"Rec_{ts}"
        self._output_mp4 = out_dir / f"{self._session_stem}.mp4"
        self._webcam_mp4 = out_dir / f"{self._session_stem}_webcam.mp4"
        self._temp_dir = Path(tempfile.mkdtemp(prefix="scrrec_"))
        self._segments = []
        self._accumulated_sec = 0.0
        self._auto_stop_sec = max(0, int(auto_stop_minutes) * 60)

        ok, err = self._start_segment()
        if not ok:
            self._cleanup_temp()
            self.error_occurred.emit(err)
            return False

        self._set_state("recording")
        self._timer_stop.clear()
        self._timer_thread = threading.Thread(target=self._timer_loop, name="RecElapsedTimer", daemon=True)
        self._timer_thread.start()
        return True

    def _build_ffmpeg_capture_cmd(self, backend: str, out_mkv: Path) -> list[str]:
        ffmpeg_bin = get_ffmpeg_path() or "ffmpeg"
        x, y, w, h = self._rect
        fps = max(15, int(self.config.fps))
        crf = int(self.config.video_crf)
        preset = self.config.video_preset or "veryfast"

        if backend == "ddagrab":
            return [
                ffmpeg_bin,
                "-y",
                "-hide_banner",
                "-loglevel", "error",
                "-f", "lavfi",
                "-i", f"ddagrab=output_idx=0:framerate={fps}:offset_x={x}:offset_y={y}:video_size={w}x{h}:draw_mouse=1",
                "-vf", "hwdownload,format=bgra,format=yuv420p",
                "-r", str(fps),
                "-c:v", "libx264",
                "-preset", preset,
                "-crf", str(crf),
                "-pix_fmt", "yuv420p",
                "-fps_mode", "cfr",
                str(out_mkv),
            ]
        # Default rock-solid Windows capture: gdigrab (supports multi-monitor, negative offsets, WDA_EXCLUDEFROMCAPTURE)
        return [
            ffmpeg_bin,
            "-y",
            "-hide_banner",
            "-loglevel", "error",
            "-f", "gdigrab",
            "-framerate", str(fps),
            "-offset_x", str(x),
            "-offset_y", str(y),
            "-video_size", f"{w}x{h}",
            "-draw_mouse", "1",
            "-i", "desktop",
            "-c:v", "libx264",
            "-preset", preset,
            "-crf", str(crf),
            "-pix_fmt", "yuv420p",
            "-r", str(fps),
            "-fps_mode", "cfr",
            str(out_mkv),
        ]

    def _start_segment(self) -> tuple[bool, str]:
        assert self._temp_dir is not None
        idx = len(self._segments)
        vpath = self._temp_dir / f"seg_{idx:03d}.mkv"
        apath = self._temp_dir / f"seg_{idx:03d}.wav"

        preferred = self.config.capture_backend
        # Use gdigrab first when offsets are negative (multi-monitor) or backend == gdigrab
        x, y, _w, _h = self._rect
        if preferred == "ddagrab" and x >= 0 and y >= 0:
            backends = ["ddagrab", "gdigrab"]
        elif preferred == "auto" and x >= 0 and y >= 0:
            backends = ["gdigrab", "ddagrab"]
        else:
            backends = ["gdigrab"]

        last_err = ""
        proc = None
        for backend in backends:
            cmd = self._build_ffmpeg_capture_cmd(backend, vpath)
            err_log_path = self._temp_dir / f"seg_{idx:03d}_{backend}.err"
            try:
                err_fh = open(err_log_path, "wb")
                p = subprocess.Popen(
                    cmd,
                    stdin=subprocess.PIPE,
                    stdout=subprocess.DEVNULL,
                    stderr=err_fh,
                    creationflags=CREATE_NO_WINDOW,
                )
                err_fh.close()
            except Exception as exc:
                last_err = str(exc)
                continue

            # Brief health check to catch immediate capture init failures
            time.sleep(0.35)
            if p.poll() is not None:
                err_out = ""
                try:
                    err_out = err_log_path.read_text(encoding="utf-8", errors="ignore").strip()
                except Exception:
                    pass
                last_err = err_out or f"FFmpeg ({backend}) 無法啟動畫面擷取 (code {p.returncode})"
                continue

            proc = p
            break

        if proc is None:
            return False, f"啟動螢幕錄影失敗：{last_err}"

        audio_rec = AudioSegmentRecorder(
            wav_path=apath,
            audio_mode=self.config.audio_mode,
            speaker_name=self.config.speaker_device,
            mic_name=self.config.mic_device,
            on_level=self._on_audio_level,
        )
        audio_rec.start()

        self._current_proc = proc
        self._current_vpath = vpath
        self._current_audio = audio_rec
        self._segment_start_ts = time.perf_counter()
        return True, ""

    def _stop_current_segment(self) -> None:
        if self._current_proc is not None:
            self._accumulated_sec += max(0.0, time.perf_counter() - self._segment_start_ts)
            _stop_ffmpeg_gracefully(self._current_proc)
            self._current_proc = None

        audio_file = None
        if self._current_audio is not None:
            audio_file = self._current_audio.stop()
            self._current_audio = None

        if self._current_vpath and self._current_vpath.exists() and self._current_vpath.stat().st_size > 1024:
            self._segments.append((self._current_vpath, audio_file))
        self._current_vpath = None

    def pause(self) -> None:
        if self._state != "recording":
            return
        self._stop_current_segment()
        self._set_state("paused")

    def resume(self) -> None:
        if self._state != "paused":
            return
        ok, err = self._start_segment()
        if not ok:
            self.error_occurred.emit(err)
            return
        self._set_state("recording")

    def stop(self, webcam_track_path: Path | None = None) -> None:
        if self._state not in ("recording", "paused"):
            return
        self._timer_stop.set()
        self._set_state("finalizing")

        threading.Thread(
            target=self._finalize_worker,
            args=(webcam_track_path,),
            name="RecFinalizer",
            daemon=True,
        ).start()

    def _timer_loop(self) -> None:
        while not self._timer_stop.is_set():
            if self._state == "recording":
                total = int(self._accumulated_sec + max(0.0, time.perf_counter() - self._segment_start_ts))
                self.elapsed_updated.emit(total)
                if self._auto_stop_sec > 0 and total >= self._auto_stop_sec:
                    # Trigger auto-stop safely on next check
                    self.stop()
                    break
            elif self._state == "paused":
                self.elapsed_updated.emit(int(self._accumulated_sec))
            time.sleep(0.25)

    def _finalize_worker(self, webcam_track_path: Path | None) -> None:
        try:
            self._stop_current_segment()
            if not self._segments or self._output_mp4 is None:
                self._cleanup_temp()
                self._set_state("idle")
                self.error_occurred.emit("錄影時間過短，未產生有效影片檔案。")
                return

            ffmpeg_bin = get_ffmpeg_path() or "ffmpeg"
            assert self._temp_dir is not None

            muxed_parts: list[Path] = []
            for idx, (vpath, apath) in enumerate(self._segments):
                part_mp4 = self._temp_dir / f"part_{idx:03d}.mp4"
                if apath and apath.exists():
                    cmd = [
                        ffmpeg_bin, "-y", "-hide_banner", "-loglevel", "error",
                        "-i", str(vpath),
                        "-i", str(apath),
                        "-map", "0:v:0",
                        "-map", "1:a:0",
                        "-c:v", "copy",
                        "-c:a", "aac",
                        "-b:a", "192k",
                        "-ar", "48000",
                        "-shortest",
                        "-movflags", "+faststart",
                        str(part_mp4),
                    ]
                else:
                    cmd = [
                        ffmpeg_bin, "-y", "-hide_banner", "-loglevel", "error",
                        "-i", str(vpath),
                        "-c:v", "copy",
                        "-movflags", "+faststart",
                        str(part_mp4),
                    ]
                res = subprocess.run(cmd, creationflags=CREATE_NO_WINDOW, capture_output=True)
                if res.returncode == 0 and part_mp4.exists():
                    muxed_parts.append(part_mp4)

            if not muxed_parts:
                raise RuntimeError("合併影音軌失敗")

            if len(muxed_parts) == 1:
                shutil.move(str(muxed_parts[0]), str(self._output_mp4))
            else:
                concat_list = self._temp_dir / "concat.txt"
                lines = [f"file '{p.as_posix()}'" for p in muxed_parts]
                concat_list.write_text("\n".join(lines), encoding="utf-8")
                cmd = [
                    ffmpeg_bin, "-y", "-hide_banner", "-loglevel", "error",
                    "-f", "concat",
                    "-safe", "0",
                    "-i", str(concat_list),
                    "-c", "copy",
                    "-movflags", "+faststart",
                    str(self._output_mp4),
                ]
                res = subprocess.run(cmd, creationflags=CREATE_NO_WINDOW, capture_output=True)
                if res.returncode != 0:
                    raise RuntimeError(res.stderr.decode("utf-8", errors="ignore"))

            webcam_str = str(webcam_track_path) if (webcam_track_path and webcam_track_path.exists()) else ""
            out_str = str(self._output_mp4)
            self._cleanup_temp()
            self._set_state("idle")
            self.recording_finished.emit(out_str, webcam_str)
        except Exception as exc:
            self._cleanup_temp()
            self._set_state("idle")
            self.error_occurred.emit(f"儲存影片時發生錯誤：{exc}")

    def _cleanup_temp(self) -> None:
        if self._temp_dir and self._temp_dir.exists():
            shutil.rmtree(self._temp_dir, ignore_errors=True)
        self._temp_dir = None


def export_edited_video(
    input_path: Path,
    output_path: Path,
    keep_segments: list[tuple[float, float]],
    volume_gain: float = 1.0,
    has_audio: bool = True,
    on_progress: Callable[[float], None] | None = None,
) -> tuple[bool, str]:
    """Export trimmed / multi-cut video into editing-friendly CFR H.264 + AAC MP4."""
    ffmpeg_bin = get_ffmpeg_path()
    if not ffmpeg_bin:
        return False, "找不到 FFmpeg"

    valid_segs = [(max(0.0, s), max(0.0, e)) for s, e in keep_segments if e - s > 0.05]
    if not valid_segs:
        return False, "沒有可匯出的有效片段（請至少保留一段影片）。"

    total_out_dur = sum(e - s for s, e in valid_segs)
    filter_parts: list[str] = []
    concat_inputs: list[str] = []

    for i, (start_t, end_t) in enumerate(valid_segs):
        filter_parts.append(f"[0:v]trim=start={start_t:.3f}:end={end_t:.3f},setpts=PTS-STARTPTS[v{i}]")
        concat_inputs.append(f"[v{i}]")
        if has_audio:
            vol_filter = f",volume={volume_gain:.3f}" if abs(volume_gain - 1.0) > 0.01 else ""
            filter_parts.append(f"[0:a]atrim=start={start_t:.3f}:end={end_t:.3f},asetpts=PTS-STARTPTS{vol_filter}[a{i}]")
            concat_inputs.append(f"[a{i}]")

    n = len(valid_segs)
    if has_audio:
        filter_parts.append(f"{''.join(concat_inputs)}concat=n={n}:v=1:a=1[outv][outa]")
        map_args = ["-map", "[outv]", "-map", "[outa]", "-c:a", "aac", "-b:a", "192k", "-ar", "48000"]
    else:
        filter_parts.append(f"{''.join(concat_inputs)}concat=n={n}:v=1:a=0[outv]")
        map_args = ["-map", "[outv]"]

    cmd = [
        ffmpeg_bin,
        "-y",
        "-hide_banner",
        "-loglevel", "error",
        "-i", str(input_path),
        "-filter_complex", ";".join(filter_parts),
        *map_args,
        "-c:v", "libx264",
        "-preset", "fast",
        "-crf", "19",
        "-pix_fmt", "yuv420p",
        "-movflags", "+faststart",
        "-progress", "pipe:1",
        "-nostats",
        str(output_path),
    ]

    try:
        proc = subprocess.Popen(
            cmd,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            text=True,
            encoding="utf-8",
            errors="ignore",
            creationflags=CREATE_NO_WINDOW,
        )
        err_chunks: list[str] = []

        def _drain_stderr() -> None:
            if proc.stderr:
                err_chunks.append(proc.stderr.read())

        err_thread = threading.Thread(target=_drain_stderr, daemon=True)
        err_thread.start()

        if proc.stdout:
            for line in proc.stdout:
                line = line.strip()
                if line.startswith("out_time_us=") and total_out_dur > 0 and on_progress:
                    try:
                        us = int(line.split("=", 1)[1])
                        on_progress(min(0.99, (us / 1_000_000.0) / total_out_dur))
                    except Exception:
                        pass
        proc.wait()
        err_thread.join(timeout=2.0)
        err = "".join(err_chunks)
        if proc.returncode != 0:
            return False, err.strip() or "FFmpeg 匯出失敗"
        if on_progress:
            on_progress(1.0)
        return True, str(output_path)
    except Exception as exc:
        return False, str(exc)


def export_edited_gif(
    input_path: Path,
    output_path: Path,
    keep_segments: list[tuple[float, float]],
    fps: int = 12,
    max_width: int = 720,
    on_progress: Callable[[float], None] | None = None,
) -> tuple[bool, str]:
    """Export trimmed / multi-cut clip as a crisp palette-optimized GIF."""
    ffmpeg_bin = get_ffmpeg_path()
    if not ffmpeg_bin:
        return False, "找不到 FFmpeg"

    valid_segs = [(max(0.0, s), max(0.0, e)) for s, e in keep_segments if e - s > 0.05]
    if not valid_segs:
        return False, "沒有可匯出的有效片段。"

    filter_parts: list[str] = []
    concat_inputs: list[str] = []
    for i, (start_t, end_t) in enumerate(valid_segs):
        filter_parts.append(f"[0:v]trim=start={start_t:.3f}:end={end_t:.3f},setpts=PTS-STARTPTS[v{i}]")
        concat_inputs.append(f"[v{i}]")

    n = len(valid_segs)
    filter_parts.append(
        f"{''.join(concat_inputs)}concat=n={n}:v=1:a=0,"
        f"fps={fps},scale='min({max_width},iw)':-1:flags=lanczos,split[s0][s1];"
        f"[s0]palettegen=stats_mode=diff[p];[s1][p]paletteuse=dither=bayer"
    )

    cmd = [
        ffmpeg_bin,
        "-y",
        "-hide_banner",
        "-loglevel", "error",
        "-i", str(input_path),
        "-filter_complex", ";".join(filter_parts),
        str(output_path),
    ]
    if on_progress:
        on_progress(0.25)
    res = subprocess.run(cmd, creationflags=CREATE_NO_WINDOW, capture_output=True, text=True, encoding="utf-8", errors="ignore")
    if res.returncode != 0:
        return False, res.stderr.strip() or "匯出 GIF 失敗"
    if on_progress:
        on_progress(1.0)
    return True, str(output_path)
