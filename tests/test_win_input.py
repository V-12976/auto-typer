"""测试 Win32 SendInput 结构体大小、Unicode 代理对与组合键事件构造。"""

import ctypes
from unittest.mock import patch

from autotyper import win_input
from autotyper.win_input import (
    INPUT,
    INPUT_KEYBOARD,
    KEYEVENTF_EXTENDEDKEY,
    KEYEVENTF_KEYUP,
    KEYEVENTF_UNICODE,
    VK_CODES,
    WindowsKeySender,
)


def test_input_struct_size_matches_win32_abi() -> None:
    expected = 40 if ctypes.sizeof(ctypes.c_void_p) == 8 else 28
    assert ctypes.sizeof(INPUT) == expected


def test_unicode_chinese_and_ascii_events() -> None:
    captured = []

    def fake_send(events):
        captured.extend(events)
        return len(events)

    sender = WindowsKeySender()
    with patch.object(win_input, "_send_inputs", side_effect=fake_send):
        sender.send_unicode_char("中")

    assert len(captured) == 2
    assert captured[0].type == INPUT_KEYBOARD
    assert captured[0].union.ki.wVk == 0
    assert captured[0].union.ki.wScan == ord("中")
    assert captured[0].union.ki.dwFlags == KEYEVENTF_UNICODE
    assert captured[1].union.ki.wScan == ord("中")
    assert captured[1].union.ki.dwFlags == (KEYEVENTF_UNICODE | KEYEVENTF_KEYUP)


def test_unicode_emoji_surrogate_pair() -> None:
    captured = []

    def fake_send(events):
        captured.extend(events)
        return len(events)

    sender = WindowsKeySender()
    with patch.object(win_input, "_send_inputs", side_effect=fake_send):
        sender.send_unicode_char("😀")

    # U+1F600 -> 0xD83D, 0xDE00
    assert len(captured) == 4
    scans = [e.union.ki.wScan for e in captured]
    flags = [e.union.ki.dwFlags for e in captured]
    assert scans == [0xD83D, 0xDE00, 0xD83D, 0xDE00]
    assert flags == [
        KEYEVENTF_UNICODE,
        KEYEVENTF_UNICODE,
        KEYEVENTF_UNICODE | KEYEVENTF_KEYUP,
        KEYEVENTF_UNICODE | KEYEVENTF_KEYUP,
    ]


def test_key_combo_presses_and_releases_in_reverse_order() -> None:
    captured = []

    def fake_send(events):
        captured.extend(events)
        return len(events)

    sender = WindowsKeySender()
    with patch.object(win_input, "_send_inputs", side_effect=fake_send):
        sender.send_key_combo((VK_CODES["CTRL"], VK_CODES["SHIFT"], VK_CODES["Z"]))

    assert len(captured) == 6
    vks = [e.union.ki.wVk for e in captured]
    is_up = [bool(e.union.ki.dwFlags & KEYEVENTF_KEYUP) for e in captured]
    assert vks == [
        VK_CODES["CTRL"],
        VK_CODES["SHIFT"],
        VK_CODES["Z"],
        VK_CODES["Z"],
        VK_CODES["SHIFT"],
        VK_CODES["CTRL"],
    ]
    assert is_up == [False, False, False, True, True, True]


def test_extended_key_flag_set_for_navigation_keys() -> None:
    captured = []

    def fake_send(events):
        captured.extend(events)
        return len(events)

    sender = WindowsKeySender()
    with patch.object(win_input, "_send_inputs", side_effect=fake_send):
        sender.send_vk(VK_CODES["RIGHT"])

    assert len(captured) == 2
    assert captured[0].union.ki.dwFlags & KEYEVENTF_EXTENDEDKEY
    assert captured[1].union.ki.dwFlags & KEYEVENTF_EXTENDEDKEY
    assert captured[1].union.ki.dwFlags & KEYEVENTF_KEYUP


def test_release_modifiers_sends_keyup_for_all_modifiers() -> None:
    captured = []

    def fake_send(events):
        captured.extend(events)
        return len(events)

    sender = WindowsKeySender()
    with patch.object(win_input, "_send_inputs", side_effect=fake_send):
        sender.release_modifiers()

    assert len(captured) == len(win_input.MODIFIER_VKS)
    assert all(e.union.ki.dwFlags & KEYEVENTF_KEYUP for e in captured)
