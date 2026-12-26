"""Finds the game window and captures small parts of it. Windows only."""
from __future__ import annotations

import ctypes
import logging
import time
from ctypes import wintypes

import numpy as np

log = logging.getLogger(__name__)

WINDOW_CLASS = "UnityWndClass"
WINDOW_TITLES = ("Genshin Impact", "原神")
SW_RESTORE = 9


class GameError(RuntimeError):
    """A problem the user can fix; the message is shown as is."""


def _user32():
    user32 = ctypes.WinDLL("user32", use_last_error=True)
    user32.FindWindowW.restype = wintypes.HWND
    user32.FindWindowW.argtypes = (wintypes.LPCWSTR, wintypes.LPCWSTR)
    user32.GetForegroundWindow.restype = wintypes.HWND
    for name in ("SetForegroundWindow", "IsIconic"):
        getattr(user32, name).argtypes = (wintypes.HWND,)
    user32.ShowWindow.argtypes = (wintypes.HWND, ctypes.c_int)
    user32.GetClientRect.argtypes = (wintypes.HWND, ctypes.POINTER(wintypes.RECT))
    user32.ClientToScreen.argtypes = (wintypes.HWND, ctypes.POINTER(wintypes.POINT))
    return user32


def use_real_pixels() -> None:
    """Without this, Windows display scaling (125% etc.) gives wrong coordinates."""
    try:
        ctypes.windll.shcore.SetProcessDpiAwareness(2)
    except OSError:
        pass  # already set


class GameWindow:
    """Client area of the game. All coordinates are pixels from its top-left corner."""

    cancelled = staticmethod(lambda: False)  # replaced by the window's Stop button

    def __init__(self) -> None:
        import mss
        use_real_pixels()
        self._user32 = _user32()
        self._mss = mss.mss()
        self.handle = next(filter(None, (self._user32.FindWindowW(WINDOW_CLASS, title)
                                         for title in WINDOW_TITLES)), None)
        if not self.handle:
            raise GameError("Genshin Impact window not found. Start the game first.")
        self.refresh()

    def refresh(self) -> None:
        rect, origin = wintypes.RECT(), wintypes.POINT(0, 0)
        self._user32.GetClientRect(self.handle, ctypes.byref(rect))
        self._user32.ClientToScreen(self.handle, ctypes.byref(origin))
        self.left, self.top = origin.x, origin.y
        self.width, self.height = rect.right, rect.bottom

    def focus(self, timeout: float = 1.5, ask: float = 30) -> None:
        """Bring the game to the front, or ask the user to: Windows may refuse to do it for us."""
        if self._user32.IsIconic(self.handle):
            self._user32.ShowWindow(self.handle, SW_RESTORE)
        self._user32.SetForegroundWindow(self.handle)
        if not self._wait_focus(timeout):
            log.info("Click the game window once to start (waiting %d s)...", ask,
                     extra={"attention": True})
            if not self._wait_focus(ask):
                raise GameError("The game was not brought to the front.")
        self.refresh()
        screen_w, screen_h = (self._user32.GetSystemMetrics(i) for i in (0, 1))
        if not (0 <= self.left and self.left + self.width <= screen_w
                and 0 <= self.top and self.top + self.height <= screen_h):
            raise GameError("The game window must be fully visible on your main monitor.")

    def _wait_focus(self, timeout: float) -> bool:
        end = time.monotonic() + timeout
        while not self.is_focused():
            if self.cancelled():
                raise GameError("Stopped before the scan started.")
            if time.monotonic() > end:
                return False
            time.sleep(0.01)
        return True

    def is_focused(self) -> bool:
        return self._user32.GetForegroundWindow() == self.handle

    def grab(self, x: int, y: int, width: int, height: int) -> np.ndarray:
        """BGR pixels of one region."""
        shot = self._mss.grab({"left": self.left + x, "top": self.top + y,
                               "width": width, "height": height})
        return np.frombuffer(shot.bgra, np.uint8).reshape(shot.height, shot.width, 4)[:, :, :3].copy()
