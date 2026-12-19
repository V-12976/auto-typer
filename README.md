# AutoTyper 自动打字机

面向 Windows 平台的轻量级桌面模拟键盘输入工具，采用原生 Win32 `SendInput` API，**不依赖输入法状态**，可直接精准输入中文、英文、数字、全角/半角标点、Emoji 及各类键盘功能键与组合快捷键。

## 主要特性

- **全字符支持**：中文、英文、符号、Emoji（含 UTF-16 代理对）原样输出，不受当前中英文输入法或大写锁定干扰。
- **全能键盘指令（可选）**：勾选“解析按键指令”后，支持 `{ENTER}`、`{TAB}`、`{BACKSPACE}`、`{UP/DOWN/LEFT/RIGHT}`、`{F1}~{F12}`、`{CTRL+A}`、`{SHIFT+ENTER}`、`{BACKSPACE 3}`、`{WAIT:500}` 等任意按键与延时；纯文本模式下花括号按原样输出，适合直接粘贴文章或代码。
- **安全与可控**：
  - 支持启动倒计时与窗口置顶
  - 全局热键：`F8` 开始 / 暂停 / 继续，`F9` 停止，打字期间按 `Esc` 紧急停止
  - 支持断点续打、实时进度条与当前字符预览
  - 异常或手动停止时自动释放所有修饰键，防止卡键
- **兼容性选项**：
  - 可调输入速度预设（极速 / 快速 / 适中 / 稳妥）、单字间隔、随机抖动、换行停顿
  - 忽略行首空格/Tab（适配带自动缩进的编辑器）
  - 换行改用 `Shift+Enter`（防止部分网页表单回车直接提交）
  - 物理按键兼容模式（适配极少数不接收 Unicode 注入的窗口）

## 直接运行（源码）

```powershell
.\.venv\Scripts\python.exe main.py
```

## 打包独立 EXE（方便分享给他人）

运行一键打包脚本：

```powershell
.\.venv\Scripts\python.exe build.py
```

打包完成后，将 `dist/AutoTyper.exe` 直接发给其他 Windows 用户即可双击运行，**对方无需安装 Python 或任何依赖**。

> **提示**：如果目标软件是以“管理员身份”运行的，受 Windows UIPI 安全机制限制，请同样右键“以管理员身份运行” `AutoTyper.exe`。

## 运行测试

```powershell
.\.venv\Scripts\python.exe -m pytest -v
```
