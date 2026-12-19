"""自动打字核心状态机与调度引擎。"""

from __future__ import annotations

from dataclasses import dataclass
from enum import Enum
import random
import threading
import time
from typing import Callable, Protocol

from .parser import Action, CharAction, KeyComboAction, WaitAction, parse_actions
from .win_input import VK_CODES, WindowsKeySender, is_key_pressed


class EngineState(str, Enum):
    IDLE = "idle"
    COUNTDOWN = "countdown"
    RUNNING = "running"
    PAUSED = "paused"


class KeySenderProtocol(Protocol):
    def send_char(
        self, ch: str, physical_mode: bool = False, sync_window: bool = True
    ) -> None: ...
    def send_key_combo(
        self, vks: tuple[int, ...], *, sync_window: bool = True
    ) -> None: ...
    def release_modifiers(self) -> None: ...


@dataclass(frozen=True)
class TypingConfig:
    """单次自动输入任务配置。"""

    interval_ms: int = 45
    jitter_percent: int = 20
    newline_extra_ms: int = 80
    countdown_seconds: int = 3
    enable_key_tags: bool = False
    strip_leading_indent: bool = False
    shift_enter_for_newline: bool = False
    physical_mode: bool = False
    sync_window: bool = True
    esc_emergency_stop: bool = True


class TypingEngine:
    """线程安全的自动打字引擎，支持倒计时、暂停/续打、急停与进度回调。"""

    def __init__(
        self,
        sender: KeySenderProtocol | None = None,
        *,
        on_state_change: Callable[[EngineState, str], None] | None = None,
        on_progress: Callable[[int, int, str], None] | None = None,
        on_countdown: Callable[[int], None] | None = None,
        on_complete: Callable[[bool, int, int], None] | None = None,
        esc_checker: Callable[[], bool] | None = None,
    ) -> None:
        self._sender: KeySenderProtocol = sender or WindowsKeySender()
        self._on_state_change = on_state_change
        self._on_progress = on_progress
        self._on_countdown = on_countdown
        self._on_complete = on_complete
        self._esc_checker = esc_checker or (lambda: is_key_pressed(VK_CODES["ESC"]))

        self._lock = threading.Lock()
        self._state = EngineState.IDLE
        self._stop_event = threading.Event()
        self._resume_event = threading.Event()
        self._resume_event.set()
        self._worker: threading.Thread | None = None

        self._actions: list[Action] = []
        self._index = 0
        self._config = TypingConfig()

    @property
    def state(self) -> EngineState:
        with self._lock:
            return self._state

    @property
    def progress(self) -> tuple[int, int]:
        with self._lock:
            return self._index, len(self._actions)

    def start(self, text: str, config: TypingConfig) -> bool:
        """启动新的输入任务。若当前未处于空闲状态则返回 False。"""
        actions = parse_actions(
            text,
            enable_key_tags=config.enable_key_tags,
            strip_leading_indent=config.strip_leading_indent,
            shift_enter_for_newline=config.shift_enter_for_newline,
        )
        if not actions:
            return False

        with self._lock:
            if self._state != EngineState.IDLE:
                return False
            self._actions = actions
            self._index = 0
            self._config = config
            self._stop_event.clear()
            self._resume_event.set()
            self._state = (
                EngineState.COUNTDOWN
                if config.countdown_seconds > 0
                else EngineState.RUNNING
            )
            self._worker = threading.Thread(
                target=self._run_worker,
                name="TypingWorkerThread",
                daemon=True,
            )
            self._worker.start()

        self._emit_progress(0, len(actions), "")
        return True

    def pause(self) -> bool:
        """暂停正在进行的输入。"""
        with self._lock:
            if self._state != EngineState.RUNNING:
                return False
            self._resume_event.clear()
            self._state = EngineState.PAUSED
        self._emit_state(EngineState.PAUSED, "已暂停（按 F8 继续，F9 停止）")
        return True

    def resume(self, countdown_seconds: int = 0) -> bool:
        """从暂停位置继续输入。"""
        with self._lock:
            if self._state != EngineState.PAUSED:
                return False
            self._resume_countdown = max(0, countdown_seconds)
            self._state = (
                EngineState.COUNTDOWN if self._resume_countdown > 0 else EngineState.RUNNING
            )
            self._resume_event.set()
        if self._resume_countdown > 0:
            self._emit_state(
                EngineState.COUNTDOWN,
                f"准备继续，{self._resume_countdown} 秒后恢复输入...",
            )
        else:
            self._emit_state(EngineState.RUNNING, "正在输入...")
        return True

    def stop(self) -> None:
        """立即终止当前任务并回到空闲状态。"""
        self._stop_event.set()
        self._resume_event.set()
        worker = self._worker
        if worker and worker.is_alive() and worker is not threading.current_thread():
            worker.join(timeout=1.5)

    def _run_worker(self) -> None:
        completed = False
        stopped_by_esc = False
        total = len(self._actions)
        self._resume_countdown = 0

        try:
            # 1. 启动前倒计时
            if self._config.countdown_seconds > 0:
                if not self._run_countdown(self._config.countdown_seconds):
                    stopped_by_esc = self._is_esc_triggered()
                    return

            # 2. 进入输入循环
            self._set_state(EngineState.RUNNING, "正在输入...（F8 暂停 / F9 或 Esc 停止）")

            while self._index < total:
                if self._stop_event.is_set():
                    return
                if self._config.esc_emergency_stop and self._esc_checker():
                    stopped_by_esc = True
                    self._stop_event.set()
                    return

                # 处理暂停等待
                if not self._resume_event.is_set():
                    while not self._resume_event.is_set():
                        if self._stop_event.is_set():
                            return
                        time.sleep(0.02)
                    if self._stop_event.is_set():
                        return
                    if self._resume_countdown > 0:
                        secs = self._resume_countdown
                        self._resume_countdown = 0
                        if not self._run_countdown(secs):
                            stopped_by_esc = self._is_esc_triggered()
                            return
                        self._set_state(
                            EngineState.RUNNING,
                            "正在输入...（F8 暂停 / F9 或 Esc 停止）",
                        )

                action = self._actions[self._index]
                action_start = time.perf_counter()
                if not self._execute_action(action):
                    stopped_by_esc = self._is_esc_triggered()
                    return
                action_elapsed = time.perf_counter() - action_start

                with self._lock:
                    self._index += 1
                    current = self._index

                preview = self._build_preview(current)
                self._emit_progress(current, total, preview)

                # 若已到达最后一个动作，不再等待字符间隔
                if current >= total:
                    break

                # WaitAction 本身已完成延时，无需再额外叠加强制间隔
                if not isinstance(action, WaitAction):
                    target_delay = self._compute_delay_seconds(action)
                    remaining_delay = max(0.0, target_delay - action_elapsed)
                    if not self._interruptible_sleep(
                        remaining_delay,
                        allow_esc=self._config.esc_emergency_stop
                        and not self._is_esc_action(action),
                    ):
                        stopped_by_esc = self._is_esc_triggered()
                        return

            completed = True
        finally:
            try:
                self._sender.release_modifiers()
            except Exception:
                pass
            typed = self._index
            if completed:
                msg = f"输入完成（共 {typed} 步）"
            elif stopped_by_esc:
                msg = f"已通过 Esc 紧急停止（已完成 {typed}/{total}）"
            else:
                msg = f"已停止（已完成 {typed}/{total}）"
            self._set_state(EngineState.IDLE, msg)
            self._emit_complete(completed, typed, total)

    def _run_countdown(self, seconds: int) -> bool:
        for remaining in range(seconds, 0, -1):
            if self._stop_event.is_set():
                return False
            self._emit_countdown(remaining)
            self._set_state(
                EngineState.COUNTDOWN,
                f"请点击目标输入框，{remaining} 秒后开始...（按 F9 或 Esc 取消）",
            )
            if not self._interruptible_sleep(
                1.0, allow_esc=self._config.esc_emergency_stop
            ):
                return False
        self._emit_countdown(0)
        return not self._stop_event.is_set()

    def _execute_action(self, action: Action) -> bool:
        if isinstance(action, CharAction):
            self._sender.send_char(
                action.char,
                physical_mode=self._config.physical_mode,
                sync_window=self._config.sync_window,
            )
            return True
        if isinstance(action, KeyComboAction):
            self._sender.send_key_combo(
                action.vks,
                sync_window=self._config.sync_window,
            )
            return True
        if isinstance(action, WaitAction):
            return self._interruptible_sleep(
                action.ms / 1000.0,
                allow_esc=self._config.esc_emergency_stop,
            )
        return True

    def _compute_delay_seconds(self, action: Action) -> float:
        base_ms = max(0, self._config.interval_ms)
        jitter = max(0, min(self._config.jitter_percent, 80))
        if base_ms > 0 and jitter > 0:
            factor = random.uniform(1.0 - jitter / 100.0, 1.0 + jitter / 100.0)
            delay_ms = base_ms * factor
        else:
            delay_ms = float(base_ms)

        if self._is_newline_action(action):
            delay_ms += max(0, self._config.newline_extra_ms)

        return max(0.0, delay_ms / 1000.0)

    @staticmethod
    def _is_newline_action(action: Action) -> bool:
        if isinstance(action, CharAction) and action.char == "\n":
            return True
        if isinstance(action, KeyComboAction) and VK_CODES["ENTER"] in action.vks:
            return True
        return False

    @staticmethod
    def _is_esc_action(action: Action) -> bool:
        return isinstance(action, KeyComboAction) and VK_CODES["ESC"] in action.vks

    def _is_esc_triggered(self) -> bool:
        return self._config.esc_emergency_stop and self._esc_checker()

    def _interruptible_sleep(self, seconds: float, allow_esc: bool = True) -> bool:
        """可被 stop() 或 Esc 键及时打断的睡眠，返回 True 表示完整睡完。"""
        if seconds <= 0:
            return not self._stop_event.is_set()
        deadline = time.perf_counter() + seconds
        while True:
            if self._stop_event.is_set():
                return False
            if allow_esc and self._esc_checker():
                self._stop_event.set()
                return False
            remaining = deadline - time.perf_counter()
            if remaining <= 0:
                return True
            time.sleep(min(0.015, remaining))

    def _build_preview(self, current_index: int) -> str:
        start = max(0, current_index - 12)
        end = min(len(self._actions), current_index + 12)
        left = "".join(a.display for a in self._actions[start:current_index])
        right = "".join(a.display for a in self._actions[current_index:end])
        return f"{left}│{right}"

    def _set_state(self, state: EngineState, message: str) -> None:
        with self._lock:
            self._state = state
        self._emit_state(state, message)

    def _emit_state(self, state: EngineState, message: str) -> None:
        if self._on_state_change:
            try:
                self._on_state_change(state, message)
            except Exception:
                pass

    def _emit_progress(self, current: int, total: int, preview: str) -> None:
        if self._on_progress:
            try:
                self._on_progress(current, total, preview)
            except Exception:
                pass

    def _emit_countdown(self, remaining: int) -> None:
        if self._on_countdown:
            try:
                self._on_countdown(remaining)
            except Exception:
                pass

    def _emit_complete(self, completed: bool, typed: int, total: int) -> None:
        if self._on_complete:
            try:
                self._on_complete(completed, typed, total)
            except Exception:
                pass
