"""测试文本预处理与按键指令解析器。"""

from autotyper.parser import CharAction, KeyComboAction, WaitAction, parse_actions
from autotyper.win_input import VK_CODES


def test_plain_text_preserves_braces_and_chinese() -> None:
    text = "你好，世界！{ENTER}\r\nHello 😀"
    actions = parse_actions(text, enable_key_tags=False)
    rendered = "".join(a.char for a in actions if isinstance(a, CharAction))
    assert rendered == "你好，世界！{ENTER}\nHello 😀"
    assert len(actions) == len(rendered)


def test_strip_leading_indent_removes_spaces_and_tabs() -> None:
    text = "def foo():\r\n    return 1\n\t\t# comment"
    actions = parse_actions(text, strip_leading_indent=True)
    rendered = "".join(a.char for a in actions if isinstance(a, CharAction))
    assert rendered == "def foo():\nreturn 1\n# comment"


def test_shift_enter_replaces_newlines() -> None:
    actions = parse_actions("第一行\n第二行", shift_enter_for_newline=True)
    assert isinstance(actions[3], KeyComboAction)
    assert actions[3].vks == (VK_CODES["SHIFT"], VK_CODES["ENTER"])


def test_key_tags_mode_parses_combos_repeats_waits_and_escapes() -> None:
    text = "A{{x}}{ENTER}{CTRL+B}粗体{BACKSPACE 2}{WAIT:250}{unknown}"
    actions = parse_actions(text, enable_key_tags=True)

    # 验证关键节点
    assert actions[0] == CharAction("A")
    assert actions[1] == CharAction("{")
    assert actions[2] == CharAction("x")
    assert actions[3] == CharAction("}")
    assert actions[4] == KeyComboAction((VK_CODES["ENTER"],), "{ENTER}")
    assert actions[5] == KeyComboAction((VK_CODES["CTRL"], VK_CODES["B"]), "{CTRL+B}")
    assert actions[6] == CharAction("粗")
    assert actions[7] == CharAction("体")
    assert actions[8] == KeyComboAction((VK_CODES["BACKSPACE"],), "{BACKSPACE}")
    assert actions[9] == KeyComboAction((VK_CODES["BACKSPACE"],), "{BACKSPACE}")
    assert actions[10] == WaitAction(250)

    # 未识别的 {unknown} 原样保留为普通字符
    tail = "".join(a.char for a in actions[11:] if isinstance(a, CharAction))
    assert tail == "{unknown}"
