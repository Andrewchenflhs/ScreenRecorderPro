"""WASAPI system loopback & microphone audio capture and live VU level monitor."""

from __future__ import annotations

import ctypes
import threading
import time
import warnings
import wave
from pathlib import Path
from typing import Callable

import numpy as np

try:
    import soundcard as sc
    HAS_SOUNDCARD = True
except Exception:
    sc = None
    HAS_SOUNDCARD = False

try:
    import sounddevice as sd
    HAS_SOUNDDEVICE = True
except Exception:
    sd = None
    HAS_SOUNDDEVICE = False

SAMPLE_RATE = 48000
CHANNELS = 2
BLOCK_SIZE = 1024


def _co_init() -> None:
    try:
        ctypes.windll.ole32.CoInitializeEx(0, 0)
    except Exception:
        pass


def _co_uninit() -> None:
    try:
        ctypes.windll.ole32.CoUninitialize()
    except Exception:
        pass


def list_audio_devices() -> tuple[list[str], list[str]]:
    """Return (speaker_names, mic_names) using a helper thread to avoid touching main-thread COM."""
    speakers: list[str] = []
    mics: list[str] = []

    def _probe() -> None:
        nonlocal speakers, mics
        _co_init()
        try:
            if HAS_SOUNDCARD:
                try:
                    speakers = [s.name for s in sc.all_speakers()]
                    mics = [m.name for m in sc.all_microphones(include_loopback=False)]
                    return
                except Exception:
                    pass
            if HAS_SOUNDDEVICE:
                try:
                    for dev in sd.query_devices():
                        if dev["max_input_channels"] > 0:
                            mics.append(dev["name"])
                        if dev["max_output_channels"] > 0:
                            speakers.append(dev["name"])
                except Exception:
                    pass
        finally:
            _co_uninit()

    t = threading.Thread(target=_probe, name="AudioDeviceProbe", daemon=True)
    t.start()
    t.join(timeout=3.0)
    return speakers, mics


def _resolve_loopback_mic(speaker_name: str = ""):
    if not HAS_SOUNDCARD:
        return None
    try:
        target = None
        if speaker_name:
            for s in sc.all_speakers():
                if s.name == speaker_name:
                    target = s
                    break
        if target is None:
            target = sc.default_speaker()
        if target is None:
            return None
        return sc.get_microphone(target.name, include_loopback=True)
    except Exception:
        return None


def _resolve_input_mic(mic_name: str = ""):
    if not HAS_SOUNDCARD:
        return None
    try:
        if mic_name:
            for m in sc.all_microphones(include_loopback=False):
                if m.name == mic_name:
                    return m
        return sc.default_microphone()
    except Exception:
        return None


def _ensure_stereo(data: np.ndarray) -> np.ndarray:
    if data.ndim == 1:
        return np.column_stack([data, data]).astype(np.float32)
    if data.shape[1] == 1:
        return np.repeat(data, 2, axis=1).astype(np.float32)
    if data.shape[1] > 2:
        return data[:, :2].astype(np.float32)
    return data.astype(np.float32)


def _rms_level(data: np.ndarray) -> float:
    if data.size == 0:
        return 0.0
    rms = float(np.sqrt(np.mean(np.square(data, dtype=np.float32))))
    # Boost perceptual curve for visual VU meter
    return min(1.0, (rms * 4.2) ** 0.72)


class AudioLevelMonitor:
    """Background monitor producing live normalized VU meter levels (0.0 .. 1.0)."""

    def __init__(self, on_level: Callable[[float], None]) -> None:
        self._on_level = on_level
        self._audio_mode = "both"
        self._speaker_name = ""
        self._mic_name = ""
        self._stop_event = threading.Event()
        self._restart_event = threading.Event()
        self._thread: threading.Thread | None = None
        self._recording_override_level: float | None = None

    def set_config(self, audio_mode: str, speaker_name: str = "", mic_name: str = "") -> None:
        changed = (
            audio_mode != self._audio_mode
            or speaker_name != self._speaker_name
            or mic_name != self._mic_name
        )
        self._audio_mode = audio_mode
        self._speaker_name = speaker_name
        self._mic_name = mic_name
        if changed:
            self._restart_event.set()
            if audio_mode == "none":
                self._on_level(0.0)

    def push_recording_level(self, level: float | None) -> None:
        self._recording_override_level = level
        if level is not None:
            self._on_level(level)

    def start(self) -> None:
        if self._thread and self._thread.is_alive():
            return
        self._stop_event.clear()
        self._thread = threading.Thread(target=self._run, name="AudioLevelMonitor", daemon=True)
        self._thread.start()

    def stop(self) -> None:
        self._stop_event.set()
        self._restart_event.set()
        if self._thread and self._thread.is_alive():
            self._thread.join(timeout=1.5)

    def _run(self) -> None:
        _co_init()
        try:
            while not self._stop_event.is_set():
                self._restart_event.clear()
                if self._recording_override_level is not None:
                    time.sleep(0.08)
                    continue
                if self._audio_mode == "none" or not HAS_SOUNDCARD:
                    self._on_level(0.0)
                    time.sleep(0.15)
                    continue

                # Pick primary source to meter (mic if mic-only, loopback if system, mic+loopback if both -> prefer loopback or mic)
                src = None
                if self._audio_mode == "mic":
                    src = _resolve_input_mic(self._mic_name)
                elif self._audio_mode == "system":
                    src = _resolve_loopback_mic(self._speaker_name)
                else:
                    src = _resolve_input_mic(self._mic_name) or _resolve_loopback_mic(self._speaker_name)

                if src is None:
                    self._on_level(0.0)
                    time.sleep(0.4)
                    continue

                try:
                    with warnings.catch_warnings():
                        warnings.simplefilter("ignore")
                        with src.recorder(samplerate=SAMPLE_RATE, channels=CHANNELS, blocksize=BLOCK_SIZE) as rec:
                            while not self._stop_event.is_set() and not self._restart_event.is_set():
                                if self._recording_override_level is not None:
                                    time.sleep(0.08)
                                    continue
                                frames = rec.record(numframes=BLOCK_SIZE)
                                self._on_level(_rms_level(frames))
                except Exception:
                    self._on_level(0.0)
                    time.sleep(0.5)
        finally:
            _co_uninit()


class AudioSegmentRecorder:
    """Records system loopback and/or microphone into a clean 48kHz stereo WAV segment."""

    def __init__(
        self,
        wav_path: Path,
        audio_mode: str,
        speaker_name: str = "",
        mic_name: str = "",
        on_level: Callable[[float], None] | None = None,
    ) -> None:
        self.wav_path = Path(wav_path)
        self.audio_mode = audio_mode
        self.speaker_name = speaker_name
        self.mic_name = mic_name
        self._on_level = on_level
        self._stop_event = threading.Event()
        self._threads: list[threading.Thread] = []
        self._writer_thread: threading.Thread | None = None
        self._lock = threading.Lock()
        self._sys_buf: list[np.ndarray] = []
        self._mic_buf: list[np.ndarray] = []
        self.has_audio = False

    def start(self) -> bool:
        if self.audio_mode == "none" or not HAS_SOUNDCARD:
            return False

        want_sys = self.audio_mode in ("system", "both")
        want_mic = self.audio_mode in ("mic", "both")

        self._stop_event.clear()
        self.has_audio = True

        # Resolve soundcard COM devices strictly INSIDE worker threads (never on Qt GUI main thread!)
        if want_sys:
            t = threading.Thread(
                target=self._capture_loop,
                args=("system", self.speaker_name, self._sys_buf),
                name="AudioCaptureSystem",
                daemon=True,
            )
            self._threads.append(t)
            t.start()

        if want_mic:
            t = threading.Thread(
                target=self._capture_loop,
                args=("mic", self.mic_name, self._mic_buf),
                name="AudioCaptureMic",
                daemon=True,
            )
            self._threads.append(t)
            t.start()

        self._writer_thread = threading.Thread(
            target=self._mix_and_write,
            args=(want_sys, want_mic),
            name="AudioMixWriter",
            daemon=True,
        )
        self._writer_thread.start()
        return True

    def stop(self) -> Path | None:
        self._stop_event.set()
        for t in self._threads:
            if t.is_alive():
                t.join(timeout=2.0)
        if self._writer_thread and self._writer_thread.is_alive():
            self._writer_thread.join(timeout=2.5)
        if self.wav_path.exists() and self.wav_path.stat().st_size > 44:
            return self.wav_path
        return None

    def _capture_loop(self, kind: str, device_name: str, target_buf: list[np.ndarray]) -> None:
        _co_init()
        try:
            dev = _resolve_loopback_mic(device_name) if kind == "system" else _resolve_input_mic(device_name)
            if dev is None:
                return
            with warnings.catch_warnings():
                warnings.simplefilter("ignore")
                with dev.recorder(samplerate=SAMPLE_RATE, channels=CHANNELS, blocksize=BLOCK_SIZE) as rec:
                    while not self._stop_event.is_set():
                        chunk = _ensure_stereo(rec.record(numframes=BLOCK_SIZE))
                        with self._lock:
                            target_buf.append(chunk)
        except Exception:
            pass
        finally:
            _co_uninit()

    def _mix_and_write(self, use_sys: bool, use_mic: bool) -> None:
        block_dur = BLOCK_SIZE / float(SAMPLE_RATE)
        try:
            with wave.open(str(self.wav_path), "wb") as wf:
                wf.setnchannels(CHANNELS)
                wf.setsampwidth(2)  # 16-bit PCM
                wf.setframerate(SAMPLE_RATE)

                next_tick = time.perf_counter()
                while not self._stop_event.is_set():
                    next_tick += block_dur
                    sleep_for = next_tick - time.perf_counter()
                    if sleep_for > 0:
                        time.sleep(sleep_for)

                    sys_chunk = None
                    mic_chunk = None
                    with self._lock:
                        if use_sys and self._sys_buf:
                            sys_chunk = self._sys_buf.pop(0)
                            # Prevent lag buildup if producer runs slightly ahead
                            if len(self._sys_buf) > 8:
                                del self._sys_buf[:-2]
                        if use_mic and self._mic_buf:
                            mic_chunk = self._mic_buf.pop(0)
                            if len(self._mic_buf) > 8:
                                del self._mic_buf[:-2]

                    if sys_chunk is None and mic_chunk is None:
                        mixed = np.zeros((BLOCK_SIZE, CHANNELS), dtype=np.float32)
                    elif sys_chunk is not None and mic_chunk is not None:
                        n = min(len(sys_chunk), len(mic_chunk))
                        mixed = np.tanh(sys_chunk[:n] + mic_chunk[:n]).astype(np.float32)
                    elif sys_chunk is not None:
                        mixed = np.clip(sys_chunk, -1.0, 1.0)
                    else:
                        mixed = np.clip(mic_chunk, -1.0, 1.0)

                    if self._on_level:
                        self._on_level(_rms_level(mixed))

                    pcm16 = (np.clip(mixed, -1.0, 1.0) * 32767.0).astype(np.int16)
                    wf.writeframes(pcm16.tobytes())

                # Flush any remaining buffered frames
                with self._lock:
                    rem_sys = self._sys_buf[:]
                    rem_mic = self._mic_buf[:]
                    self._sys_buf.clear()
                    self._mic_buf.clear()
                count = max(len(rem_sys), len(rem_mic))
                for i in range(count):
                    s = rem_sys[i] if i < len(rem_sys) else None
                    m = rem_mic[i] if i < len(rem_mic) else None
                    if s is not None and m is not None:
                        n = min(len(s), len(m))
                        mixed = np.tanh(s[:n] + m[:n]).astype(np.float32)
                    elif s is not None:
                        mixed = np.clip(s, -1.0, 1.0)
                    elif m is not None:
                        mixed = np.clip(m, -1.0, 1.0)
                    else:
                        continue
                    pcm16 = (np.clip(mixed, -1.0, 1.0) * 32767.0).astype(np.int16)
                    wf.writeframes(pcm16.tobytes())
        except Exception:
            pass
