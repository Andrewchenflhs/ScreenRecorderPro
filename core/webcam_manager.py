"""Threaded OpenCV webcam capture with optional standalone MP4 track recording."""

from __future__ import annotations

import subprocess
import sys
import threading
import time
from pathlib import Path

import cv2
import numpy as np
from PyQt6.QtCore import QObject, pyqtSignal

from core.config import get_ffmpeg_path

CREATE_NO_WINDOW = 0x08000000 if sys.platform == "win32" else 0


def list_webcams(max_probe: int = 4) -> list[tuple[int, str]]:
    """Probe available webcam device indices on Windows via DirectShow."""
    found: list[tuple[int, str]] = []
    backend = cv2.CAP_DSHOW if sys.platform == "win32" else cv2.CAP_ANY
    for idx in range(max_probe):
        cap = cv2.VideoCapture(idx, backend)
        if cap is not None and cap.isOpened():
            ok, _ = cap.read()
            cap.release()
            if ok:
                found.append((idx, f"攝影機 {idx + 1} (Device #{idx})"))
        elif cap is not None:
            cap.release()
    return found


class WebcamManager(QObject):
    """Manages live webcam stream and optional independent MP4 track recording."""

    frame_ready = pyqtSignal(object)  # np.ndarray (BGR)
    status_changed = pyqtSignal(bool, str)  # (is_running, message)

    def __init__(self, parent: QObject | None = None) -> None:
        super().__init__(parent)
        self._device_index = 0
        self._running = False
        self._stop_event = threading.Event()
        self._thread: threading.Thread | None = None

        # Standalone track writer state
        self._track_lock = threading.Lock()
        self._track_proc: subprocess.Popen | None = None
        self._track_path: Path | None = None
        self._track_size: tuple[int, int] = (640, 480)
        self._track_paused = False
        self._track_fps = 30
        self._last_frame: np.ndarray | None = None
        self._track_writer_thread: threading.Thread | None = None
        self._track_stop_event = threading.Event()

    @property
    def is_running(self) -> bool:
        return self._running

    @property
    def track_output_path(self) -> Path | None:
        return self._track_path

    def start(self, device_index: int = 0) -> None:
        if self._running and self._device_index == device_index:
            return
        self.stop()
        self._device_index = device_index
        self._stop_event.clear()
        self._running = True
        self._thread = threading.Thread(target=self._capture_loop, name="WebcamCapture", daemon=True)
        self._thread.start()

    def stop(self) -> None:
        self.stop_track_recording()
        self._stop_event.set()
        self._running = False
        if self._thread and self._thread.is_alive():
            self._thread.join(timeout=2.0)
        self._thread = None
        self.status_changed.emit(False, "攝影機已關閉")

    def _capture_loop(self) -> None:
        backend = cv2.CAP_DSHOW if sys.platform == "win32" else cv2.CAP_ANY
        cap = cv2.VideoCapture(self._device_index, backend)
        if not cap or not cap.isOpened():
            self._running = False
            self.status_changed.emit(False, f"無法開啟攝影機 #{self._device_index}（可能未連接或被其他程式佔用）")
            return

        # Request smooth HD resolution
        cap.set(cv2.CAP_PROP_FRAME_WIDTH, 1280)
        cap.set(cv2.CAP_PROP_FRAME_HEIGHT, 720)
        cap.set(cv2.CAP_PROP_FPS, 30)

        self.status_changed.emit(True, f"攝影機 #{self._device_index} 已啟動")
        try:
            while not self._stop_event.is_set():
                ok, frame = cap.read()
                if not ok or frame is None:
                    time.sleep(0.03)
                    continue
                self._last_frame = frame
                self.frame_ready.emit(frame)
                time.sleep(0.005)
        finally:
            cap.release()
            self._running = False

    def start_track_recording(self, output_path: Path, fps: int = 30) -> bool:
        """Start recording the uncropped webcam feed to an independent CFR MP4 file."""
        if not self._running:
            return False
        ffmpeg_bin = get_ffmpeg_path()
        if not ffmpeg_bin:
            return False

        # Wait briefly for a frame to determine dimensions
        deadline = time.perf_counter() + 1.5
        while self._last_frame is None and time.perf_counter() < deadline:
            time.sleep(0.02)

        if self._last_frame is None:
            return False

        h, w = self._last_frame.shape[:2]
        w = w - (w % 2)
        h = h - (h % 2)
        self._track_size = (w, h)
        self._track_fps = max(15, int(fps))
        self._track_path = Path(output_path)
        self._track_paused = False
        self._track_stop_event.clear()

        cmd = [
            ffmpeg_bin,
            "-y",
            "-hide_banner",
            "-loglevel", "error",
            "-f", "rawvideo",
            "-pix_fmt", "bgr24",
            "-s", f"{w}x{h}",
            "-r", str(self._track_fps),
            "-i", "pipe:0",
            "-c:v", "libx264",
            "-preset", "veryfast",
            "-crf", "20",
            "-pix_fmt", "yuv420p",
            "-movflags", "+faststart",
            str(self._track_path),
        ]

        try:
            proc = subprocess.Popen(
                cmd,
                stdin=subprocess.PIPE,
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
                creationflags=CREATE_NO_WINDOW,
            )
        except Exception:
            return False

        with self._track_lock:
            self._track_proc = proc

        self._track_writer_thread = threading.Thread(
            target=self._track_feed_loop,
            name="WebcamTrackWriter",
            daemon=True,
        )
        self._track_writer_thread.start()
        return True

    def _track_feed_loop(self) -> None:
        frame_interval = 1.0 / float(self._track_fps)
        w, h = self._track_size
        next_tick = time.perf_counter()
        while not self._track_stop_event.is_set():
            next_tick += frame_interval
            sleep_for = next_tick - time.perf_counter()
            if sleep_for > 0:
                time.sleep(sleep_for)
            else:
                next_tick = time.perf_counter()

            if self._track_paused:
                continue

            frame = self._last_frame
            if frame is None:
                continue

            if frame.shape[1] != w or frame.shape[0] != h:
                frame = cv2.resize(frame, (w, h))

            with self._track_lock:
                proc = self._track_proc
                if proc is None or proc.stdin is None or proc.poll() is not None:
                    break
                try:
                    proc.stdin.write(frame.tobytes())
                except Exception:
                    break

    def set_track_paused(self, paused: bool) -> None:
        self._track_paused = paused

    def stop_track_recording(self) -> Path | None:
        self._track_stop_event.set()
        if self._track_writer_thread and self._track_writer_thread.is_alive():
            self._track_writer_thread.join(timeout=2.5)
        self._track_writer_thread = None

        with self._track_lock:
            proc = self._track_proc
            self._track_proc = None

        if proc is not None:
            try:
                if proc.stdin:
                    proc.stdin.close()
                proc.wait(timeout=6.0)
            except Exception:
                try:
                    proc.kill()
                except Exception:
                    pass

        out = self._track_path
        self._track_path = None
        if out and out.exists() and out.stat().st_size > 1024:
            return out
        return None
