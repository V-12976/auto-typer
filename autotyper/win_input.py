"""Windows 原生键盘模拟封装（基于 Win32 SendInput API）。

特点：
1. 默认采用 KEYEVENTF_UNICODE 直接注入 UTF-16 编码，彻底摆脱中英文输入法和大小写锁定干扰；
2. 拆分按下（KEYDOWN）与抬起（KEYUP），并在每次注入后通过 WM_NULL 与目标窗口消息循环同步，
   彻底避免 Windows VK_PACKET 单槽缓存被下一字符覆盖导致的重复字/乱码/丢字问题；
3. 完整支持中文、英文、标点、符号、Emoji（UTF-16 代理对）；
4. 支持全部常见功能键、方向键、F1-F12 及 Ctrl/Shift/Alt/Win 组合键；
5. 提供“物理按键兼容模式”，适配极少数忽略 Unicode 注入的远程桌面或老旧窗口。
"""

from __future__ import annotations

import ctypes
from ctypes import wintypes
import time
from typing import Iterable, Sequence

# Win32 常量
INPUT_KEYBOARD = 1

KEYEVENTF_EXTENDEDKEY = 0x0001
KEYEVENTF_KEYUP = 0x0002
KEYEVENTF_UNICODE = 0x0004
KEYEVENTF_SCANCODE = 0x0008

MAPVK_VK_TO_VSC = 0

WM_NULL = 0x0000
SMTO_NORMAL = 0x0000
SMTO_ABORTIFHUNG = 0x0002

# 常用虚拟键码（Virtual-Key Codes）
VK_CODES: dict[str, int] = {
    "BACKSPACE": 0x08,
    "BS": 0x08,
    "TAB": 0x09,
    "ENTER": 0x0D,
    "RETURN": 0x0D,
    "SHIFT": 0x10,
    "LSHIFT": 0xA0,
    "RSHIFT": 0xA1,
    "CTRL": 0x11,
    "CONTROL": 0x11,
    "LCTRL": 0xA2,
    "RCTRL": 0xA3,
    "ALT": 0x12,
    "MENU": 0x12,
    "LALT": 0xA4,
    "RALT": 0xA5,
    "PAUSE": 0x13,
    "CAPSLOCK": 0x14,
    "CAPS": 0x14,
    "ESC": 0x1B,
    "ESCAPE": 0x1B,
    "SPACE": 0x20,
    "PGUP": 0x21,
    "PAGEUP": 0x21,
    "PGDN": 0x22,
    "PAGEDOWN": 0x22,
    "END": 0x23,
    "HOME": 0x24,
    "LEFT": 0x25,
    "UP": 0x26,
    "RIGHT": 0x27,
    "DOWN": 0x28,
    "PRINTSCREEN": 0x2C,
    "PRTSC": 0x2C,
    "INSERT": 0x2D,
    "INS": 0x2D,
    "DELETE": 0x2E,
    "DEL": 0x2E,
    "WIN": 0x5B,
    "LWIN": 0x5B,
    "RWIN": 0x5C,
    "APPS": 0x5D,
    "NUMLOCK": 0x90,
    "SCROLLLOCK": 0x91,
    # 字母 A-Z
    **{chr(c): c for c in range(ord("A"), ord("Z") + 1)},
    # 数字 0-9
    **{chr(c): c for c in range(ord("0"), ord("9") + 1)},
    # 功能键 F1-F12
    **{f"F{i}": 0x6F + i for i in range(1, 13)},
    # OEM 符号键（便于组合键如 CTRL+- / CTRL+=）
    "-": 0xBD,
    "=": 0xBB,
    "[": 0xDB,
    "]": 0xDD,
    "\\": 0xDC,
    ";": 0xBA,
    "'": 0xDE,
    ",": 0xBC,
    ".": 0xBE,
    "/": 0xBF,
    "`": 0xC0,
}

# 需要 KEYEVENTF_EXTENDEDKEY 标志的扩展键
EXTENDED_VKS: frozenset[int] = frozenset({
    0x21,  # PGUP
    0x22,  # PGDN
    0x23,  # END
    0x24,  # HOME
    0x25,  # LEFT
    0x26,  # UP
    0x27,  # RIGHT
    0x28,  # DOWN
    0x2C,  # PRINTSCREEN
    0x2D,  # INSERT
    0x2E,  # DELETE
    0x5B,  # LWIN
    0x5C,  # RWIN
    0x5D,  # APPS
    0xA3,  # RCTRL
    0xA5,  # RALT
})

MODIFIER_VKS: tuple[int, ...] = (
    VK_CODES["SHIFT"],
    VK_CODES["CTRL"],
    VK_CODES["ALT"],
    VK_CODES["LWIN"],
    VK_CODES["RWIN"],
)

ULONG_PTR = ctypes.c_uint64 if ctypes.sizeof(ctypes.c_void_p) == 8 else ctypes.c_uint32
DWORD_PTR = ULONG_PTR


class MOUSEINPUT(ctypes.Structure):
    _fields_ = [
        ("dx", wintypes.LONG),
        ("dy", wintypes.LONG),
        ("mouseData", wintypes.DWORD),
        ("dwFlags", wintypes.DWORD),
        ("time", wintypes.DWORD),
        ("dwExtraInfo", ULONG_PTR),
    ]


class KEYBDINPUT(ctypes.Structure):
    _fields_ = [
        ("wVk", wintypes.WORD),
        ("wScan", wintypes.WORD),
        ("dwFlags", wintypes.DWORD),
        ("time", wintypes.DWORD),
        ("dwExtraInfo", ULONG_PTR),
    ]


class HARDWAREINPUT(ctypes.Structure):
    _fields_ = [
        ("uMsg", wintypes.DWORD),
        ("wParamL", wintypes.WORD),
        ("wParamH", wintypes.WORD),
    ]


class _INPUT_UNION(ctypes.Union):
    _fields_ = [
        ("mi", MOUSEINPUT),
        ("ki", KEYBDINPUT),
        ("hi", HARDWAREINPUT),
    ]


class INPUT(ctypes.Structure):
    _fields_ = [
        ("type", wintypes.DWORD),
        ("union", _INPUT_UNION),
    ]


class GUITHREADINFO(ctypes.Structure):
    _fields_ = [
        ("cbSize", wintypes.DWORD),
        ("flags", wintypes.DWORD),
        ("hwndActive", wintypes.HWND),
        ("hwndFocus", wintypes.HWND),
        ("hwndCapture", wintypes.HWND),
        ("hwndMenuOwner", wintypes.HWND),
        ("hwndMoveSize", wintypes.HWND),
        ("hwndCaret", wintypes.HWND),
        ("rcCaret", wintypes.RECT),
    ]


_user32 = ctypes.WinDLL("user32", use_last_error=True)

_user32.SendInput.argtypes = (wintypes.UINT, ctypes.POINTER(INPUT), ctypes.c_int)
_user32.SendInput.restype = wintypes.UINT

_user32.MapVirtualKeyW.argtypes = (wintypes.UINT, wintypes.UINT)
_user32.MapVirtualKeyW.restype = wintypes.UINT

_user32.VkKeyScanW.argtypes = (wintypes.WCHAR,)
_user32.VkKeyScanW.restype = ctypes.c_short

_user32.GetKeyState.argtypes = (ctypes.c_int,)
_user32.GetKeyState.restype = ctypes.c_short

_user32.GetAsyncKeyState.argtypes = (ctypes.c_int,)
_user32.GetAsyncKeyState.restype = ctypes.c_short

_user32.GetForegroundWindow.argtypes = ()
_user32.GetForegroundWindow.restype = wintypes.HWND

_user32.GetWindowThreadProcessId.argtypes = (wintypes.HWND, ctypes.POINTER(wintypes.DWORD))
_user32.GetWindowThreadProcessId.restype = wintypes.DWORD

_user32.GetGUIThreadInfo.argtypes = (wintypes.DWORD, ctypes.POINTER(GUITHREADINFO))
_user32.GetGUIThreadInfo.restype = wintypes.BOOL

_user32.SendMessageTimeoutW.argtypes = (
    wintypes.HWND,
    wintypes.UINT,
    wintypes.WPARAM,
    wintypes.LPARAM,
    wintypes.UINT,
    wintypes.UINT,
    ctypes.POINTER(DWORD_PTR),
)
_user32.SendMessageTimeoutW.restype = ctypes.c_ssize_t


def is_key_pressed(vk: int) -> bool:
    """检查某个虚拟键当前是否处于按下状态。"""
    return bool(_user32.GetAsyncKeyState(vk) & 0x8000)


def is_capslock_on() -> bool:
    """检查大写锁定（CapsLock）是否处于开启状态。"""
    return bool(_user32.GetKeyState(VK_CODES["CAPSLOCK"]) & 0x0001)


def get_target_hwnd() -> int:
    """获取当前前台焦点的目标窗口句柄，用于消息队列同步。"""
    fg = _user32.GetForegroundWindow()
    if not fg:
        return 0
    pid = wintypes.DWORD(0)
    tid = _user32.GetWindowThreadProcessId(fg, ctypes.byref(pid))
    if tid:
        info = GUITHREADINFO()
        info.cbSize = ctypes.sizeof(GUITHREADINFO)
        if _user32.GetGUIThreadInfo(tid, ctypes.byref(info)):
            if info.hwndFocus:
                return int(info.hwndFocus)
            if info.hwndActive:
                return int(info.hwndActive)
    return int(fg)


def sync_target_window(timeout_ms: int = 300) -> bool:
    """向前台目标窗口发送 WM_NULL 同步屏障，等待其消息循环响应完成。"""
    hwnd = get_target_hwnd()
    if not hwnd:
        return False
    result = DWORD_PTR(0)
    ret = _user32.SendMessageTimeoutW(
        hwnd,
        WM_NULL,
        0,
        0,
        SMTO_ABORTIFHUNG | SMTO_NORMAL,
        timeout_ms,
        ctypes.byref(result),
    )
    return bool(ret)


def _make_vk_input(vk: int, key_up: bool = False) -> INPUT:
    scan = _user32.MapVirtualKeyW(vk, MAPVK_VK_TO_VSC)
    flags = 0
    if vk in EXTENDED_VKS:
        flags |= KEYEVENTF_EXTENDEDKEY
    if key_up:
        flags |= KEYEVENTF_KEYUP
    return INPUT(
        type=INPUT_KEYBOARD,
        union=_INPUT_UNION(
            ki=KEYBDINPUT(
                wVk=vk,
                wScan=scan,
                dwFlags=flags,
                time=0,
                dwExtraInfo=0,
            )
        ),
    )


def _make_unicode_input(code_unit: int, key_up: bool = False) -> INPUT:
    flags = KEYEVENTF_UNICODE
    if key_up:
        flags |= KEYEVENTF_KEYUP
    return INPUT(
        type=INPUT_KEYBOARD,
        union=_INPUT_UNION(
            ki=KEYBDINPUT(
                wVk=0,
                wScan=code_unit,
                dwFlags=flags,
                time=0,
                dwExtraInfo=0,
            )
        ),
    )


def _send_inputs(events: Sequence[INPUT]) -> int:
    if not events:
        return 0
    arr_type = INPUT * len(events)
    arr = arr_type(*events)
    return int(_user32.SendInput(len(events), arr, ctypes.sizeof(INPUT)))


class WindowsKeySender:
    """Windows 键盘输入执行器。"""

    def __init__(self, *, key_hold_ms: int = 12, sync_timeout_ms: int = 300) -> None:
        self._key_hold_s = max(0.0, key_hold_ms / 1000.0)
        self._sync_timeout_ms = max(50, sync_timeout_ms)

    def _sync(self, enabled: bool) -> None:
        if enabled:
            sync_target_window(self._sync_timeout_ms)

    def _send_unicode_unit(self, code_unit: int, *, sync_window: bool) -> None:
        """发送单个 UTF-16 码元：分离按下/抬起并同步目标窗口消息队列，避免 VK_PACKET 覆盖或丢字。"""
        _send_inputs((_make_unicode_input(code_unit, False),))
        if sync_window:
            self._sync(True)
            if self._key_hold_s > 0:
                time.sleep(self._key_hold_s)
            self._sync(True)
        elif self._key_hold_s > 0:
            time.sleep(self._key_hold_s)

        _send_inputs((_make_unicode_input(code_unit, True),))
        if sync_window:
            self._sync(True)

    def send_unicode_char(self, ch: str, *, sync_window: bool = True) -> None:
        """通过 KEYEVENTF_UNICODE 发送任意单个 Unicode 字符（含中文与 Emoji 代理对）。"""
        if not ch:
            return
        utf16 = ch.encode("utf-16-le")
        code_units = [
            int.from_bytes(utf16[i : i + 2], "little")
            for i in range(0, len(utf16), 2)
        ]
        for u in code_units:
            self._send_unicode_unit(u, sync_window=sync_window)

    def send_physical_char(self, ch: str, *, sync_window: bool = True) -> None:
        """物理按键兼容模式：对 ASCII 字符按虚拟键发送，非 ASCII 自动回退到 Unicode 注入。"""
        if not ch:
            return
        if ord(ch) > 0x7F:
            self.send_unicode_char(ch, sync_window=sync_window)
            return

        res = _user32.VkKeyScanW(ch)
        if res == -1:
            self.send_unicode_char(ch, sync_window=sync_window)
            return

        vk = res & 0xFF
        shift_state = (res >> 8) & 0xFF

        # 若 CapsLock 开启，对英文字母翻转 Shift 状态以确保大小写正确
        if ch.isalpha() and is_capslock_on():
            shift_state ^= 0x01

        modifiers: list[int] = []
        if shift_state & 0x01:
            modifiers.append(VK_CODES["SHIFT"])
        if shift_state & 0x02:
            modifiers.append(VK_CODES["CTRL"])
        if shift_state & 0x04:
            modifiers.append(VK_CODES["ALT"])

        self.send_key_combo((*modifiers, vk), sync_window=sync_window)

    def send_char(
        self,
        ch: str,
        physical_mode: bool = False,
        sync_window: bool = True,
    ) -> None:
        """发送普通字符（自动处理换行、制表符与模式选择）。"""
        if ch == "\n":
            self.send_vk(VK_CODES["ENTER"], sync_window=sync_window)
        elif ch == "\t":
            self.send_vk(VK_CODES["TAB"], sync_window=sync_window)
        elif physical_mode:
            self.send_physical_char(ch, sync_window=sync_window)
        else:
            self.send_unicode_char(ch, sync_window=sync_window)

    def send_vk(self, vk: int, *, sync_window: bool = True) -> None:
        """按下并释放单个虚拟键。"""
        _send_inputs((_make_vk_input(vk, False),))
        if self._key_hold_s > 0:
            time.sleep(min(self._key_hold_s, 0.010))
        _send_inputs((_make_vk_input(vk, True),))
        self._sync(sync_window)

    def send_key_combo(
        self, vks: Iterable[int], *, sync_window: bool = True
    ) -> None:
        """按顺序按下组合键，保持极短时间后逆序释放。"""
        vk_list = list(vks)
        if not vk_list:
            return
        if len(vk_list) == 1:
            self.send_vk(vk_list[0], sync_window=sync_window)
            return

        modifiers = vk_list[:-1]
        main_key = vk_list[-1]

        _send_inputs([_make_vk_input(vk, False) for vk in modifiers])
        if self._key_hold_s > 0:
            time.sleep(min(self._key_hold_s * 0.5, 0.006))
        _send_inputs((_make_vk_input(main_key, False),))
        if self._key_hold_s > 0:
            time.sleep(min(self._key_hold_s, 0.010))
        _send_inputs((_make_vk_input(main_key, True),))
        if self._key_hold_s > 0:
            time.sleep(min(self._key_hold_s * 0.5, 0.006))
        _send_inputs([_make_vk_input(vk, True) for vk in reversed(modifiers)])
        self._sync(sync_window)

    def release_modifiers(self) -> None:
        """安全释放所有修饰键，防止异常中断后出现卡键。"""
        events = [_make_vk_input(vk, True) for vk in MODIFIER_VKS]
        _send_inputs(events)
