"""文本预处理与按键指令解析器。

支持两种模式：
1. 纯文本模式（默认）：逐字原样输出，花括号 `{}` 也按字面输入，适合文章和代码。
2. 按键指令模式（可选）：解析 `{ENTER}`、`{TAB}`、`{BACKSPACE}`、`{UP}`、`{CTRL+A}`、
   `{SHIFT+ENTER}`、`{DOWN 3}`、`{WAIT:500}` 等键盘控制指令；用 `{{` 和 `}}` 表示字面花括号。
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Union

from .win_input import VK_CODES


@dataclass(frozen=True)
class CharAction:
    """输入单个字符。"""

    char: str

    @property
    def display(self) -> str:
        if self.char == "\n":
            return "↵"
        if self.char == "\t":
            return "⇥"
        if self.char == " ":
            return "␣"
        return self.char


@dataclass(frozen=True)
class KeyComboAction:
    """按下单个功能键或组合键。"""

    vks: tuple[int, ...]
    label: str

    @property
    def display(self) -> str:
        return self.label


@dataclass(frozen=True)
class WaitAction:
    """暂停指定毫秒数。"""

    ms: int

    @property
    def display(self) -> str:
        return f"{{WAIT:{self.ms}}}"


Action = Union[CharAction, KeyComboAction, WaitAction]


def preprocess_text(text: str, strip_leading_indent: bool = False) -> str:
    """统一换行符，并按需去除每行行首缩进（适配带自动缩进的代码编辑器）。"""
    normalized = text.replace("\r\n", "\n").replace("\r", "\n")
    if strip_leading_indent:
        lines = normalized.split("\n")
        normalized = "\n".join(line.lstrip(" \t") for line in lines)
    return normalized


def _parse_single_tag(inner: str) -> list[Action] | None:
    """尝试解析 `{...}` 内部指令；若不是合法指令则返回 None（回退为字面文本）。"""
    content = inner.strip()
    if not content:
        return None

    upper = content.upper()

    # 1) 延时指令：{WAIT:500} 或 {SLEEP:500}
    if upper.startswith("WAIT:") or upper.startswith("SLEEP:"):
        _, _, raw_ms = upper.partition(":")
        raw_ms = raw_ms.strip()
        if raw_ms.isdigit():
            ms = max(0, min(int(raw_ms), 60000))
            return [WaitAction(ms=ms)]
        return None

    # 2) 解析可选重复次数，如 {BACKSPACE 3}、{TAB 2}、{CTRL+Z 2}
    parts = upper.split()
    repeat = 1
    if len(parts) == 2 and parts[1].isdigit():
        repeat = int(parts[1])
        if repeat <= 0 or repeat > 200:
            return None
        key_expr = parts[0]
    elif len(parts) == 1:
        key_expr = parts[0]
    else:
        return None

    # 3) 解析单键或组合键，如 ENTER、CTRL+A、CTRL+SHIFT+S、CTRL++
    # 处理尾部的 "+"（例如 CTRL++ 表示 Ctrl 和 + 号，或单独 + 不作为分隔符）
    tokens = _split_combo_tokens(key_expr)
    if not tokens:
        return None

    vks: list[int] = []
    for tok in tokens:
        if tok not in VK_CODES:
            return None
        vks.append(VK_CODES[tok])

    label = "{" + "+".join(tokens) + "}"
    action = KeyComboAction(vks=tuple(vks), label=label)
    return [action] * repeat


def _split_combo_tokens(expr: str) -> list[str]:
    """拆分组合键表达式（支持如 CTRL+A、CTRL+SHIFT+TAB、CTRL+=）。"""
    if not expr:
        return []
    raw_parts = expr.split("+")
    # 拒绝连续空段（如 "CTRL+" 或 "+A"）
    if any(p == "" for p in raw_parts):
        return []
    return raw_parts


def parse_actions(
    text: str,
    *,
    enable_key_tags: bool = False,
    strip_leading_indent: bool = False,
    shift_enter_for_newline: bool = False,
) -> list[Action]:
    """将待输入文本解析为可执行的按键动作序列。"""
    cleaned = preprocess_text(text, strip_leading_indent=strip_leading_indent)
    actions: list[Action] = []

    def append_char(ch: str) -> None:
        if ch == "\n" and shift_enter_for_newline:
            actions.append(
                KeyComboAction(
                    vks=(VK_CODES["SHIFT"], VK_CODES["ENTER"]),
                    label="{SHIFT+ENTER}",
                )
            )
        else:
            actions.append(CharAction(char=ch))

    if not enable_key_tags:
        for ch in cleaned:
            append_char(ch)
        return actions

    i = 0
    n = len(cleaned)
    while i < n:
        ch = cleaned[i]
        if ch == "{":
            # 转义左花括号 "{{"
            if i + 1 < n and cleaned[i + 1] == "{":
                append_char("{")
                i += 2
                continue
            close_idx = cleaned.find("}", i + 1)
            # 限制指令不能跨行，避免误匹配大段文本
            newline_idx = cleaned.find("\n", i + 1)
            if close_idx != -1 and (newline_idx == -1 or close_idx < newline_idx):
                inner = cleaned[i + 1 : close_idx]
                parsed = _parse_single_tag(inner)
                if parsed is not None:
                    actions.extend(parsed)
                    i = close_idx + 1
                    continue
            append_char("{")
            i += 1
        elif ch == "}":
            # 转义右花括号 "}}"
            if i + 1 < n and cleaned[i + 1] == "}":
                append_char("}")
                i += 2
                continue
            append_char("}")
            i += 1
        else:
            append_char(ch)
            i += 1

    return actions
