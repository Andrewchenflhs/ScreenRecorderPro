"""Windows Win32 API utilities for capture exclusion, click-through overlays, and window listing."""

from __future__ import annotations

import ctypes
from ctypes import wintypes
from dataclasses import dataclass
import sys

IS_WINDOWS = sys.platform == "win32"

WDA_NONE = 0x00000000
WDA_EXCLUDEFROMCAPTURE = 0x00000011

GWL_EXSTYLE = -20
WS_EX_LAYERED = 0x00080000
WS_EX_TRANSPARENT = 0x00000020
WS_EX_TOOLWINDOW = 0x00000080

DWMWA_EXTENDED_FRAME_BOUNDS = 9
DWMWA_CLOAKED = 14


@dataclass
class WindowInfo:
    hwnd: int
    title: str
    left: int
    top: int
    width: int
    height: int


def set_window_exclude_from_capture(hwnd: int, exclude: bool = True) -> bool:
    """Hide a Qt/Win32 window from Windows screen capture (Win10 2004+ / Win11)."""
    if not IS_WINDOWS or not hwnd:
        return False
    try:
        user32 = ctypes.windll.user32
        affinity = WDA_EXCLUDEFROMCAPTURE if exclude else WDA_NONE
        return bool(user32.SetWindowDisplayAffinity(wintypes.HWND(hwnd), wintypes.DWORD(affinity)))
    except Exception:
        return False


def set_window_click_through(hwnd: int, click_through: bool) -> bool:
    """Toggle WS_EX_TRANSPARENT so mouse events pass through to underlying windows."""
    if not IS_WINDOWS or not hwnd:
        return False
    try:
        user32 = ctypes.windll.user32
        style = user32.GetWindowLongW(wintypes.HWND(hwnd), GWL_EXSTYLE)
        if click_through:
            new_style = style | WS_EX_LAYERED | WS_EX_TRANSPARENT
        else:
            new_style = style & ~WS_EX_TRANSPARENT
        user32.SetWindowLongW(wintypes.HWND(hwnd), GWL_EXSTYLE, new_style)
        return True
    except Exception:
        return False


def get_window_physical_rect(hwnd: int) -> tuple[int, int, int, int] | None:
    """Return physical (left, top, width, height) of a window in desktop pixels."""
    if not IS_WINDOWS or not hwnd:
        return None
    rect = wintypes.RECT()
    try:
        dwmapi = ctypes.windll.dwmapi
        res = dwmapi.DwmGetWindowAttribute(
            wintypes.HWND(hwnd),
            wintypes.DWORD(DWMWA_EXTENDED_FRAME_BOUNDS),
            ctypes.byref(rect),
            ctypes.sizeof(rect),
        )
        if res != 0:
            ctypes.windll.user32.GetWindowRect(wintypes.HWND(hwnd), ctypes.byref(rect))
    except Exception:
        ctypes.windll.user32.GetWindowRect(wintypes.HWND(hwnd), ctypes.byref(rect))

    w = rect.right - rect.left
    h = rect.bottom - rect.top
    if w <= 0 or h <= 0:
        return None
    return (rect.left, rect.top, w, h)


def list_visible_windows(exclude_pids: set[int] | None = None) -> list[WindowInfo]:
    """Enumerate visible top-level application windows for Window/Game recording mode."""
    if not IS_WINDOWS:
        return []

    user32 = ctypes.windll.user32
    dwmapi = ctypes.windll.dwmapi
    exclude_pids = exclude_pids or set()
    results: list[WindowInfo] = []

    EnumWindowsProc = ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HWND, wintypes.LPARAM)

    def callback(hwnd, _lparam):
        if not user32.IsWindowVisible(hwnd):
            return True
        if user32.IsIconic(hwnd):
            return True

        length = user32.GetWindowTextLengthW(hwnd)
        if length <= 0:
            return True

        buf = ctypes.create_unicode_buffer(length + 1)
        user32.GetWindowTextW(hwnd, buf, length + 1)
        title = buf.value.strip()
        if not title or title in {"Program Manager", "Windows Input Experience"}:
            return True

        # Skip cloaked UWP background windows
        cloaked = wintypes.DWORD(0)
        try:
            dwmapi.DwmGetWindowAttribute(
                wintypes.HWND(hwnd),
                wintypes.DWORD(DWMWA_CLOAKED),
                ctypes.byref(cloaked),
                ctypes.sizeof(cloaked),
            )
            if cloaked.value != 0:
                return True
        except Exception:
            pass

        # Skip our own process windows if requested
        pid = wintypes.DWORD(0)
        user32.GetWindowThreadProcessId(hwnd, ctypes.byref(pid))
        if pid.value in exclude_pids:
            return True

        # Skip tool windows
        ex_style = user32.GetWindowLongW(hwnd, GWL_EXSTYLE)
        if ex_style & WS_EX_TOOLWINDOW:
            return True

        rect = get_window_physical_rect(hwnd)
        if not rect:
            return True
        left, top, width, height = rect
        if width < 120 or height < 80:
            return True

        results.append(WindowInfo(hwnd=int(hwnd), title=title, left=left, top=top, width=width, height=height))
        return True

    user32.EnumWindows(EnumWindowsProc(callback), 0)
    return results


def get_primary_screen_physical_size() -> tuple[int, int]:
    """Return physical width, height of primary monitor."""
    if not IS_WINDOWS:
        return (1920, 1080)
    user32 = ctypes.windll.user32
    try:
        user32.SetProcessDPIAware()
    except Exception:
        pass
    return (int(user32.GetSystemMetrics(0)), int(user32.GetSystemMetrics(1)))


def get_virtual_desktop_physical_bounds() -> tuple[int, int, int, int]:
    """Return (x, y, width, height) of the full virtual screen across monitors."""
    if not IS_WINDOWS:
        return (0, 0, 1920, 1080)
    user32 = ctypes.windll.user32
    x = int(user32.GetSystemMetrics(76))   # SM_XVIRTUALSCREEN
    y = int(user32.GetSystemMetrics(77))   # SM_YVIRTUALSCREEN
    w = int(user32.GetSystemMetrics(78))   # SM_CXVIRTUALSCREEN
    h = int(user32.GetSystemMetrics(79))   # SM_CYVIRTUALSCREEN
    return (x, y, w, h)
