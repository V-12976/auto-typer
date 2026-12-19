"""测试自动打字引擎状态机、暂停/续打、急停与修饰键释放。"""

import threading
import time

from autotyper.engine import EngineState, TypingConfig, TypingEngine
from autotyper.win_input import VK_CODES


class FakeSender:
    def __init__(self) -> None:
        self.events: list[tuple[str, object]] = []
        self.released_count = 0

    def send_char(
        self, ch: str, physical_mode: bool = False, sync_window: bool = True
    ) -> None:
        self.events.append(("char", ch, physical_mode))

    def send_key_combo(
        self, vks: tuple[int, ...], *, sync_window: bool = True
    ) -> None:
        self.events.append(("combo", vks))

    def release_modifiers(self) -> None:
        self.released_count += 1


def test_engine_types_mixed_text_and_completes() -> None:
    sender = FakeSender()
    done_event = threading.Event()
    result = {}

    def on_complete(completed: bool, typed: int, total: int) -> None:
        result["completed"] = completed
        result["typed"] = typed
        result["total"] = total
        done_event.set()

    engine = TypingEngine(
        sender=sender,
        on_complete=on_complete,
        esc_checker=lambda: False,
    )
    cfg = TypingConfig(
        interval_ms=0,
        jitter_percent=0,
        newline_extra_ms=0,
        countdown_seconds=0,
        enable_key_tags=True,
    )
    assert engine.start("你好{CTRL+A}OK", cfg)
    assert done_event.wait(timeout=2.0)

    assert result == {"completed": True, "typed": 5, "total": 5}
    assert engine.state == EngineState.IDLE
    assert sender.released_count == 1
    assert sender.events == [
        ("char", "你", False),
        ("char", "好", False),
        ("combo", (VK_CODES["CTRL"], VK_CODES["A"])),
        ("char", "O", False),
        ("char", "K", False),
    ]


def test_engine_pause_and_resume() -> None:
    sender = FakeSender()
    done_event = threading.Event()
    result = {}

    engine = TypingEngine(
        sender=sender,
        on_complete=lambda c, t, total: (
            result.update(completed=c, typed=t, total=total),
            done_event.set(),
        ),
        esc_checker=lambda: False,
    )
    cfg = TypingConfig(
        interval_ms=25,
        jitter_percent=0,
        newline_extra_ms=0,
        countdown_seconds=0,
    )
    assert engine.start("abcdefghij", cfg)
    time.sleep(0.06)
    assert engine.pause()
    assert engine.state == EngineState.PAUSED

    paused_count = len(sender.events)
    time.sleep(0.08)
    assert len(sender.events) == paused_count  # 暂停期间不再输出

    assert engine.resume(countdown_seconds=0)
    assert done_event.wait(timeout=3.0)
    assert result["completed"] is True
    assert "".join(e[1] for e in sender.events) == "abcdefghij"


def test_engine_esc_emergency_stop_interrupts_wait_action() -> None:
    sender = FakeSender()
    done_event = threading.Event()
    esc_flag = {"pressed": False}
    result = {}

    engine = TypingEngine(
        sender=sender,
        on_complete=lambda c, t, total: (
            result.update(completed=c, typed=t, total=total),
            done_event.set(),
        ),
        esc_checker=lambda: esc_flag["pressed"],
    )
    cfg = TypingConfig(
        interval_ms=0,
        jitter_percent=0,
        newline_extra_ms=0,
        countdown_seconds=0,
        enable_key_tags=True,
        esc_emergency_stop=True,
    )
    assert engine.start("A{WAIT:5000}B", cfg)
    time.sleep(0.05)
    esc_flag["pressed"] = True
    assert done_event.wait(timeout=1.0)

    assert result["completed"] is False
    assert sender.events == [("char", "A", False)]
    assert sender.released_count == 1
