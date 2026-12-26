"""Mouse output (pydirectinput + wheel) and abort on F12 or real mouse input. Windows only."""
from __future__ import annotations

import ctypes
import logging
import threading
import time
from ctypes import wintypes

from .capture import GameWindow

log = logging.getLogger(__name__)

VK_F12 = 0x7B
WHEEL = 120
MOUSEEVENTF_WHEEL = 0x0800
WM_QUIT, WM_INPUT = 0x0012, 0x00FF
RIDEV_INPUTSINK, RID_INPUT = 0x0100, 0x10000003
MOUSE_MOVE_ABSOLUTE = 0x01
HWND_MESSAGE = -3
LRESULT = ctypes.c_ssize_t
WNDPROC = ctypes.WINFUNCTYPE(LRESULT, wintypes.HWND, wintypes.UINT, wintypes.WPARAM, wintypes.LPARAM)


class Aborted(Exception):
    """The user stopped the scan."""


class _WndClass(ctypes.Structure):
    _fields_ = [("style", wintypes.UINT), ("proc", WNDPROC), ("cls_extra", ctypes.c_int),
                ("wnd_extra", ctypes.c_int), ("instance", wintypes.HINSTANCE),
                ("icon", wintypes.HANDLE), ("cursor", wintypes.HANDLE),
                ("background", wintypes.HANDLE), ("menu", wintypes.LPCWSTR),
                ("name", wintypes.LPCWSTR)]


class _RawDevice(ctypes.Structure):
    _fields_ = [("page", wintypes.USHORT), ("usage", wintypes.USHORT),
                ("flags", wintypes.DWORD), ("target", wintypes.HWND)]


class _RawHeader(ctypes.Structure):
    _fields_ = [("type", wintypes.DWORD), ("size", wintypes.DWORD),
                ("device", wintypes.HANDLE), ("wparam", wintypes.WPARAM)]


class _RawMouse(ctypes.Structure):
    _fields_ = [("header", _RawHeader), ("flags", wintypes.USHORT), ("_pad", wintypes.USHORT),
                ("button_flags", wintypes.USHORT), ("button_data", wintypes.USHORT),
                ("raw_buttons", wintypes.ULONG), ("dx", wintypes.LONG), ("dy", wintypes.LONG),
                ("extra", wintypes.ULONG)]


class RealMouseWatcher:
    """Listens to raw mouse input. Input made by programs has no device handle, so only the
    physical mouse counts. This only listens; it cannot slow down or block the mouse."""
    JITTER = 15  # ignore less movement than this within half a second

    def __init__(self) -> None:
        self.touched = threading.Event()
        self.injected_seen = 0
        self.reason = ""  # what the last real input was, for the log
        self.error: str | None = None
        self._moved, self._since = 0, 0.0
        self._ready = threading.Event()
        self._thread = threading.Thread(target=self._run, daemon=True)
        self._thread_id = 0

    def start(self) -> None:
        self._thread.start()
        self._ready.wait(3)

    def stop(self) -> None:
        if self._thread_id:
            ctypes.windll.user32.PostThreadMessageW(self._thread_id, WM_QUIT, 0, 0)
            self._thread.join(1)

    def _on_input(self, raw: _RawMouse) -> None:
        # Our own moves have no device and use absolute coordinates; real mice send relative ones.
        if not raw.header.device or (raw.flags & MOUSE_MOVE_ABSOLUTE and not raw.button_flags):
            self.injected_seen += 1
            return
        now = time.monotonic()
        if now - self._since > 0.5:
            self._moved, self._since = 0, now
        self._moved += abs(raw.dx) + abs(raw.dy)
        if raw.button_flags or self._moved > self.JITTER:
            if not self.touched.is_set():
                self.reason = (f"device {raw.header.device:#x}, flags {raw.flags:#x}, "
                               f"buttons {raw.button_flags:#x}, moved {self._moved}")
            self.touched.set()

    def _run(self) -> None:
        user32 = ctypes.WinDLL("user32", use_last_error=True)
        kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
        kernel32.GetModuleHandleW.restype = wintypes.HMODULE
        kernel32.GetModuleHandleW.argtypes = (wintypes.LPCWSTR,)
        user32.DefWindowProcW.restype = LRESULT
        user32.DefWindowProcW.argtypes = (wintypes.HWND, wintypes.UINT, wintypes.WPARAM, wintypes.LPARAM)
        user32.CreateWindowExW.restype = wintypes.HWND
        user32.CreateWindowExW.argtypes = (
            wintypes.DWORD, wintypes.LPCWSTR, wintypes.LPCWSTR, wintypes.DWORD, ctypes.c_int,
            ctypes.c_int, ctypes.c_int, ctypes.c_int, wintypes.HWND, wintypes.HMENU,
            wintypes.HINSTANCE, wintypes.LPVOID)
        user32.DestroyWindow.argtypes = (wintypes.HWND,)
        user32.UnregisterClassW.argtypes = (wintypes.LPCWSTR, wintypes.HINSTANCE)
        user32.GetRawInputData.argtypes = (wintypes.HANDLE, wintypes.UINT, wintypes.LPVOID,
                                           ctypes.POINTER(wintypes.UINT), wintypes.UINT)

        def proc(hwnd, message, wparam, lparam):
            if message == WM_INPUT:
                raw, size = _RawMouse(), wintypes.UINT(ctypes.sizeof(_RawMouse))
                got = user32.GetRawInputData(lparam, RID_INPUT, ctypes.byref(raw),
                                             ctypes.byref(size), ctypes.sizeof(_RawHeader))
                if 0 < got <= ctypes.sizeof(_RawMouse) and raw.header.type == 0:
                    self._on_input(raw)
            return user32.DefWindowProcW(hwnd, message, wparam, lparam)

        callback = WNDPROC(proc)  # must stay referenced while the window exists
        name = f"OscannerInput{id(self)}"
        module = kernel32.GetModuleHandleW(None)
        window_class = _WndClass(proc=callback, instance=module, name=name)
        user32.RegisterClassW(ctypes.byref(window_class))
        window = user32.CreateWindowExW(0, name, None, 0, 0, 0, 0, 0,
                                        wintypes.HWND(HWND_MESSAGE), None, module, None)
        device = _RawDevice(1, 2, RIDEV_INPUTSINK, window)
        if not window or not user32.RegisterRawInputDevices(
                ctypes.byref(device), 1, ctypes.sizeof(device)):
            self.error = f"raw mouse input unavailable (error {ctypes.get_last_error()})"
        self._thread_id = kernel32.GetCurrentThreadId()
        self._ready.set()
        message = wintypes.MSG()
        while not self.error and user32.GetMessageW(ctypes.byref(message), None, 0, 0) > 0:
            user32.DispatchMessageW(ctypes.byref(message))
        user32.DestroyWindow(window)
        user32.UnregisterClassW(name, module)


def f12_pressed() -> bool:
    """True if F12 is down or was pressed since the last call."""
    return bool(ctypes.windll.user32.GetAsyncKeyState(VK_F12) & 0x8001)


class Mouse:
    """Moves, clicks and scrolls in window coordinates. check() raises Aborted."""
    cancelled = staticmethod(lambda: False)  # replaced by the window's Stop button

    def __init__(self, window: GameWindow) -> None:
        import pydirectinput
        pydirectinput.PAUSE = 0  # the default pauses 0.1 s after every call
        pydirectinput.FAILSAFE = False  # replaced by our own abort handling
        self._input = pydirectinput
        self._window = window
        self._watcher = RealMouseWatcher()
        self._expected: tuple[int, int] | None = None

    def start(self) -> None:
        self._watcher.start()
        if self._watcher.error:
            log.warning("%s; still stopping if the cursor is moved away", self._watcher.error)
        f12_pressed()  # forget presses from before the scan

    def wait_until_idle(self, quiet: float = 1.0, timeout: float = 60) -> None:
        """Wait until nobody has touched the mouse for a moment."""
        log.info("Let go of the mouse. The scan starts when it has been still for a second.")
        self._expected = None  # the user may have moved it since our last click
        last, since = self._input.position(), time.monotonic()
        end = since + timeout
        while time.monotonic() - since < quiet:
            position = self._input.position()
            if self._watcher.touched.is_set() or position != last or not self._window.is_focused():
                self._watcher.touched.clear()
                last, since = position, time.monotonic()
            if f12_pressed():
                raise Aborted("F12 pressed")
            if self.cancelled():
                raise Aborted("Stop pressed")
            if time.monotonic() > end:
                raise Aborted("the mouse kept moving or the game was not in front")
            time.sleep(0.02)
        log.info("Scanning. F12 or moving the mouse stops it.")

    def stop(self) -> None:
        self._watcher.stop()

    def check(self) -> None:
        if self.cancelled():
            raise Aborted("Stop pressed")
        if f12_pressed():
            raise Aborted("F12 pressed")
        if self._watcher.touched.is_set():
            log.info("Stopped by mouse input: %s; own inputs seen: %d",
                     self._watcher.reason, self._watcher.injected_seen)
            raise Aborted("mouse used")
        if self._expected:
            x, y = self._input.position()
            if max(abs(x - self._expected[0]), abs(y - self._expected[1])) > 5:
                log.info("Stopped: cursor at %d,%d instead of %s", x, y, self._expected)
                raise Aborted("mouse moved")
        if not self._window.is_focused():
            raise Aborted("the game lost focus")

    def move(self, x: int, y: int) -> None:
        self.check()
        target = (self._window.left + x, self._window.top + y)
        self._expected = None
        self._input.moveTo(*target)
        end = time.monotonic() + 0.5
        while max(abs(a - b) for a, b in zip(self._input.position(), target)) > 2:
            if time.monotonic() > end:
                raise Aborted("the cursor could not be moved")
            time.sleep(0.001)
        self._expected = target

    def click(self, x: int, y: int) -> None:
        self.move(x, y)
        self._input.mouseDown()
        time.sleep(0.02)  # held for one game frame, or the press can be missed
        self._input.mouseUp()

    def scroll_down(self, ticks: int) -> None:
        """Wheel ticks at the cursor; negative scrolls up. pydirectinput has no wheel support."""
        for _ in range(abs(ticks)):
            self.check()
            send_wheel(-WHEEL if ticks > 0 else WHEEL)
            time.sleep(0.002)


def send_wheel(delta: int) -> int:
    from pydirectinput import Input, Input_I, MouseInput
    data = Input_I()
    extra = ctypes.c_ulong(0)
    data.mi = MouseInput(0, 0, delta & 0xFFFFFFFF, MOUSEEVENTF_WHEEL, 0, ctypes.pointer(extra))
    command = Input(ctypes.c_ulong(0), data)
    return ctypes.windll.user32.SendInput(1, ctypes.pointer(command), ctypes.sizeof(command))
