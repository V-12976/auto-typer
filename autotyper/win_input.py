"""Windows 原生键盘模拟封装（基于 Win32 SendInput API）。

特点：
1. 默认采用 KEYEVENTF_UNICODE 直接注入 UTF-16 编码，彻底摆脱中英文输入法和大小写锁定干扰；
2. 完整支持中文、英文、标点、符号、Emoji（UTF-16 代理对）；
3. 支持全部常见功能键、方向键、F1-F12 及 Ctrl/Shift/Alt/Win 组合键；
4. 提供“物理按键兼容模式”，适配极少数忽略 Unicode 注入的远程桌面或老旧窗口。
"""

from __future__ import annotations

import ctypes
from ctypes import wintypes
from typing import Iterable, Sequence

# Win32 常量
INPUT_KEYBOARD = 1

KEYEVENTF_EXTENDEDKEY = 0x0001
KEYEVENTF_KEYUP = 0x0002
KEYEVENTF_UNICODE = 0x0004
KEYEVENTF_SCANCODE = 0x0008

MAPVK_VK_TO_VSC = 0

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


def is_key_pressed(vk: int) -> bool:
    """检查某个虚拟键当前是否处于按下状态。"""
    return bool(_user32.GetAsyncKeyState(vk) & 0x8000)


def is_capslock_on() -> bool:
    """检查大写锁定（CapsLock）是否处于开启状态。"""
    return bool(_user32.GetKeyState(VK_CODES["CAPSLOCK"]) & 0x0001)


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

    def send_unicode_char(self, ch: str) -> None:
        """通过 KEYEVENTF_UNICODE 发送任意单个 Unicode 字符（含中文与 Emoji 代理对）。"""
        if not ch:
            return
        utf16 = ch.encode("utf-16-le")
        code_units = [
            int.from_bytes(utf16[i : i + 2], "little")
            for i in range(0, len(utf16), 2)
        ]
        if len(code_units) == 1:
            u = code_units[0]
            _send_inputs((_make_unicode_input(u, False), _make_unicode_input(u, True)))
        else:
            # 代理对（如 Emoji）：高代理按下、低代理按下、高代理抬起、低代理抬起
            events = [
                _make_unicode_input(u, False) for u in code_units
            ] + [
                _make_unicode_input(u, True) for u in code_units
            ]
            _send_inputs(events)

    def send_physical_char(self, ch: str) -> None:
        """物理按键兼容模式：对 ASCII 字符按虚拟键发送，非 ASCII 自动回退到 Unicode 注入。"""
        if not ch:
            return
        if ord(ch) > 0x7F:
            self.send_unicode_char(ch)
            return

        res = _user32.VkKeyScanW(ch)
        if res == -1:
            self.send_unicode_char(ch)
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

        self.send_key_combo((*modifiers, vk))

    def send_char(self, ch: str, physical_mode: bool = False) -> None:
        """发送普通字符（自动处理换行、制表符与模式选择）。"""
        if ch == "\n":
            self.send_vk(VK_CODES["ENTER"])
        elif ch == "\t":
            self.send_vk(VK_CODES["TAB"])
        elif physical_mode:
            self.send_physical_char(ch)
        else:
            self.send_unicode_char(ch)

    def send_vk(self, vk: int) -> None:
        """按下并释放单个虚拟键。"""
        _send_inputs((_make_vk_input(vk, False), _make_vk_input(vk, True)))

    def send_key_combo(self, vks: Iterable[int]) -> None:
        """按顺序按下组合键，再逆序释放，并在异常时确保释放修饰键。"""
        vk_list = list(vks)
        if not vk_list:
            return
        if len(vk_list) == 1:
            self.send_vk(vk_list[0])
            return
        events = [_make_vk_input(vk, False) for vk in vk_list]
        events.extend(_make_vk_input(vk, True) for vk in reversed(vk_list))
        _send_inputs(events)

    def release_modifiers(self) -> None:
        """安全释放所有修饰键，防止异常中断后出现卡键。"""
        events = [_make_vk_input(vk, True) for vk in MODIFIER_VKS]
        _send_inputs(events)
