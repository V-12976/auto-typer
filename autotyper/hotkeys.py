"""Windows 全局热键监听（基于 Win32 RegisterHotKey + 自动轮询回退）。

默认注册：
- F8：开始 / 暂停 / 继续
- F9：立即停止

如果目标热键被其他软件占用导致 RegisterHotKey 失败，自动切换为轻量化
GetAsyncKeyState 边沿检测回退，确保快捷键始终可用。
"""

from __future__ import annotations

import ctypes
from ctypes import wintypes
import threading
import time
from typing import Callable

from .win_input import VK_CODES, is_key_pressed

WM_HOTKEY = 0x0312
WM_QUIT = 0x0012
MOD_NOREPEAT = 0x4000

HOTKEY_ID_TOGGLE = 1
HOTKEY_ID_STOP = 2

_user32 = ctypes.WinDLL("user32", use_last_error=True)
_kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)

_user32.RegisterHotKey.argtypes = (
    wintypes.HWND,
    ctypes.c_int,
    wintypes.UINT,
    wintypes.UINT,
)
_user32.RegisterHotKey.restype = wintypes.BOOL

_user32.UnregisterHotKey.argtypes = (wintypes.HWND, ctypes.c_int)
_user32.UnregisterHotKey.restype = wintypes.BOOL

_user32.GetMessageW.argtypes = (
    ctypes.POINTER(wintypes.MSG),
    wintypes.HWND,
    wintypes.UINT,
    wintypes.UINT,
)
_user32.GetMessageW.restype = wintypes.BOOL

_user32.PostThreadMessageW.argtypes = (
    wintypes.DWORD,
    wintypes.UINT,
    wintypes.WPARAM,
    wintypes.LPARAM,
)
_user32.PostThreadMessageW.restype = wintypes.BOOL

_kernel32.GetCurrentThreadId.argtypes = ()
_kernel32.GetCurrentThreadId.restype = wintypes.DWORD


class GlobalHotkeyManager:
    """管理 F8（开始/暂停/继续）与 F9（停止）全局热键。"""

    def __init__(
        self,
        on_toggle: Callable[[], None],
        on_stop: Callable[[], None],
        toggle_vk: int = VK_CODES["F8"],
        stop_vk: int = VK_CODES["F9"],
    ) -> None:
        self._on_toggle = on_toggle
        self._on_stop = on_stop
        self._toggle_vk = toggle_vk
        self._stop_vk = stop_vk

        self._stop_event = threading.Event()
        self._ready_event = threading.Event()
        self._thread: threading.Thread | None = None
        self._poll_thread: threading.Thread | None = None
        self._win_thread_id: int | None = None
        self._fallback_vks: list[tuple[int, Callable[[], None]]] = []

    def start(self) -> None:
        if self._thread and self._thread.is_alive():
            return
        self._stop_event.clear()
        self._ready_event.clear()
        self._fallback_vks.clear()
        self._thread = threading.Thread(
            target=self._run_message_loop,
            name="GlobalHotkeyThread",
            daemon=True,
        )
        self._thread.start()
        self._ready_event.wait(timeout=1.5)

    def stop(self) -> None:
        self._stop_event.set()
        if self._win_thread_id:
            _user32.PostThreadMessageW(self._win_thread_id, WM_QUIT, 0, 0)
        if self._thread and self._thread.is_alive():
            self._thread.join(timeout=1.0)
        if self._poll_thread and self._poll_thread.is_alive():
            self._poll_thread.join(timeout=1.0)
        self._thread = None
        self._poll_thread = None
        self._win_thread_id = None

    def _run_message_loop(self) -> None:
        self._win_thread_id = int(_kernel32.GetCurrentThreadId())
        registered_ids: list[int] = []

        if _user32.RegisterHotKey(None, HOTKEY_ID_TOGGLE, MOD_NOREPEAT, self._toggle_vk):
            registered_ids.append(HOTKEY_ID_TOGGLE)
        else:
            self._fallback_vks.append((self._toggle_vk, self._on_toggle))

        if _user32.RegisterHotKey(None, HOTKEY_ID_STOP, MOD_NOREPEAT, self._stop_vk):
            registered_ids.append(HOTKEY_ID_STOP)
        else:
            self._fallback_vks.append((self._stop_vk, self._on_stop))

        if self._fallback_vks:
            self._poll_thread = threading.Thread(
                target=self._run_fallback_poller,
                name="HotkeyFallbackPoller",
                daemon=True,
            )
            self._poll_thread.start()

        self._ready_event.set()

        if not registered_ids:
            return

        msg = wintypes.MSG()
        try:
            while not self._stop_event.is_set():
                ret = _user32.GetMessageW(ctypes.byref(msg), None, 0, 0)
                if ret <= 0:
                    break
                if msg.message == WM_HOTKEY:
                    if msg.wParam == HOTKEY_ID_TOGGLE:
                        self._safe_invoke(self._on_toggle)
                    elif msg.wParam == HOTKEY_ID_STOP:
                        self._safe_invoke(self._on_stop)
        finally:
            for hk_id in registered_ids:
                _user32.UnregisterHotKey(None, hk_id)

    def _run_fallback_poller(self) -> None:
        prev_state: dict[int, bool] = {vk: False for vk, _ in self._fallback_vks}
        while not self._stop_event.is_set():
            for vk, callback in self._fallback_vks:
                pressed = is_key_pressed(vk)
                if pressed and not prev_state[vk]:
                    self._safe_invoke(callback)
                prev_state[vk] = pressed
            time.sleep(0.03)

    @staticmethod
    def _safe_invoke(callback: Callable[[], None]) -> None:
        try:
            callback()
        except Exception:
            pass
