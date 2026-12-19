"""测试 Win32 SendInput 结构体大小、拆分按下/抬起同步、Unicode 代理对与组合键事件构造。"""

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


def test_unicode_char_splits_keydown_and_keyup_with_window_sync() -> None:
    batches = []
    sync_calls = 0

    def fake_send(events):
        batches.append(list(events))
        return len(events)

    def fake_sync(_timeout_ms=300):
        nonlocal sync_calls
        sync_calls += 1
        return True

    sender = WindowsKeySender(key_hold_ms=0)
    with (
        patch.object(win_input, "_send_inputs", side_effect=fake_send),
        patch.object(win_input, "sync_target_window", side_effect=fake_sync),
    ):
        sender.send_unicode_char("中", sync_window=True)

    # 必须拆分为两次独立的 SendInput（先按下再抬起），绝不能合并为单次批处理
    assert len(batches) == 2
    assert len(batches[0]) == 1
    assert len(batches[1]) == 1
    assert sync_calls == 3

    down = batches[0][0]
    up = batches[1][0]
    assert down.type == INPUT_KEYBOARD
    assert down.union.ki.wVk == 0
    assert down.union.ki.wScan == ord("中")
    assert down.union.ki.dwFlags == KEYEVENTF_UNICODE
    assert up.union.ki.wScan == ord("中")
    assert up.union.ki.dwFlags == (KEYEVENTF_UNICODE | KEYEVENTF_KEYUP)


def test_unicode_emoji_surrogate_pair_sent_sequentially() -> None:
    captured = []

    def fake_send(events):
        captured.extend(events)
        return len(events)

    sender = WindowsKeySender(key_hold_ms=0)
    with (
        patch.object(win_input, "_send_inputs", side_effect=fake_send),
        patch.object(win_input, "sync_target_window", return_value=True),
    ):
        sender.send_unicode_char("😀", sync_window=True)

    # U+1F600 -> 高代理 0xD83D (down/up), 低代理 0xDE00 (down/up)
    assert len(captured) == 4
    scans = [e.union.ki.wScan for e in captured]
    flags = [e.union.ki.dwFlags for e in captured]
    assert scans == [0xD83D, 0xD83D, 0xDE00, 0xDE00]
    assert flags == [
        KEYEVENTF_UNICODE,
        KEYEVENTF_UNICODE | KEYEVENTF_KEYUP,
        KEYEVENTF_UNICODE,
        KEYEVENTF_UNICODE | KEYEVENTF_KEYUP,
    ]


def test_key_combo_presses_and_releases_in_reverse_order() -> None:
    captured = []

    def fake_send(events):
        captured.extend(events)
        return len(events)

    sender = WindowsKeySender(key_hold_ms=0)
    with (
        patch.object(win_input, "_send_inputs", side_effect=fake_send),
        patch.object(win_input, "sync_target_window", return_value=True),
    ):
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

    sender = WindowsKeySender(key_hold_ms=0)
    with (
        patch.object(win_input, "_send_inputs", side_effect=fake_send),
        patch.object(win_input, "sync_target_window", return_value=True),
    ):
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

    sender = WindowsKeySender(key_hold_ms=0)
    with patch.object(win_input, "_send_inputs", side_effect=fake_send):
        sender.release_modifiers()

    assert len(captured) == len(win_input.MODIFIER_VKS)
    assert all(e.union.ki.dwFlags & KEYEVENTF_KEYUP for e in captured)
