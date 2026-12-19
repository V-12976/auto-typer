"""AutoTyper 图形界面（基于 tkinter + ttk，支持 Windows 高 DPI 清晰渲染）。"""

from __future__ import annotations

import ctypes
from pathlib import Path
import sys
import tkinter as tk
from tkinter import filedialog, messagebox, ttk

from . import __app_name__, __version__
from .engine import EngineState, TypingConfig, TypingEngine
from .hotkeys import GlobalHotkeyManager
from .parser import parse_actions


def enable_windows_dpi_awareness() -> None:
    """在创建 Tk 窗口前开启 Windows 高 DPI 感知，避免高分屏模糊。"""
    try:
        ctypes.windll.shcore.SetProcessDpiAwareness(1)
    except Exception:
        try:
            ctypes.windll.user32.SetProcessDPIAware()
        except Exception:
            pass


def resource_path(relative_path: str) -> Path:
    """兼容源码运行与 PyInstaller 单文件打包的资源路径解析。"""
    base = Path(getattr(sys, "_MEIPASS", Path(__file__).resolve().parent.parent))
    return base / relative_path


MACRO_HELP_TEXT = """按键指令模式语法说明（勾选“解析按键指令”后生效）：

1. 常用功能键
   {ENTER}  回车        {TAB}    制表符      {SPACE}  空格
   {BACKSPACE} / {BS}   退格      {DELETE} / {DEL}  删除
   {ESC}    退出键      {HOME}   行首        {END}    行尾
   {PGUP}   上翻页      {PGDN}   下翻页      {INSERT} 插入

2. 方向键与 F 功能键
   {UP}  {DOWN}  {LEFT}  {RIGHT}
   {F1} ~ {F12}

3. 组合快捷键（使用 + 连接）
   {CTRL+A}  全选       {CTRL+B}  加粗        {CTRL+I}  斜体
   {CTRL+Z}  撤销       {CTRL+S}  保存        {SHIFT+ENTER} 软换行
   {CTRL+SHIFT+Z}  重做  {ALT+TAB} 切换窗口

4. 重复次数（空格 + 次数，最多 200 次）
   {BACKSPACE 3}   连续按 3 次退格
   {TAB 2}         连续按 2 次 Tab
   {DOWN 5}        连续按 5 次向下方向键

5. 延时等待（毫秒，0~60000）
   {WAIT:500}      暂停 0.5 秒后再继续输入
   {WAIT:1500}     暂停 1.5 秒

6. 字面花括号
   输入 {{ 表示单个 {，输入 }} 表示单个 }。
   未识别的 {普通内容} 会按原样文本输出，不会报错。
"""


class AutoTyperApp:
    """桌面自动打字机主界面。"""

    def __init__(self, root: tk.Tk) -> None:
        self.root = root
        self.root.title(f"{__app_name__} v{__version__}")

        self._apply_icon()
        self._configure_styles()

        # 状态变量
        self.var_topmost = tk.BooleanVar(value=True)
        self.var_interval_ms = tk.IntVar(value=45)
        self.var_jitter_pct = tk.IntVar(value=20)
        self.var_newline_ms = tk.IntVar(value=80)
        self.var_countdown_s = tk.IntVar(value=3)

        self.var_key_tags = tk.BooleanVar(value=False)
        self.var_strip_indent = tk.BooleanVar(value=False)
        self.var_shift_enter = tk.BooleanVar(value=False)
        self.var_physical_mode = tk.BooleanVar(value=False)
        self.var_sync_window = tk.BooleanVar(value=True)
        self.var_esc_stop = tk.BooleanVar(value=True)

        self.var_stats = tk.StringVar(value="字数: 0 | 行数: 0 | 预计耗时: 0.0 秒")
        self.var_status = tk.StringVar(value="就绪：请粘贴文本后点击“开始输入”或按 F8")
        self.var_progress_text = tk.StringVar(value="0 / 0 (0%)")
        self.var_preview = tk.StringVar(value="当前进度预览：—")

        # 引擎与全局热键
        self.engine = TypingEngine(
            on_state_change=self._cb_state_change,
            on_progress=self._cb_progress,
            on_countdown=self._cb_countdown,
            on_complete=self._cb_complete,
        )
        self.hotkeys = GlobalHotkeyManager(
            on_toggle=self._on_global_toggle,
            on_stop=self._on_global_stop,
        )

        self._build_ui()
        self._apply_topmost()
        self._fit_and_center_window()
        self._bind_events()

        self.hotkeys.start()
        self.root.protocol("WM_DELETE_WINDOW", self._on_close)

    def _apply_icon(self) -> None:
        ico = resource_path("assets/icon.ico")
        if ico.exists():
            try:
                self.root.iconbitmap(str(ico))
            except Exception:
                pass

    def _configure_styles(self) -> None:
        self.bg_main = "#F5F7FA"
        self.bg_card = "#FFFFFF"
        self.fg_primary = "#1F2937"
        self.fg_muted = "#6B7280"
        self.accent = "#2563EB"
        self.accent_hover = "#1D4ED8"
        self.danger = "#DC2626"
        self.success = "#059669"
        self.warning = "#D97706"

        self.root.configure(bg=self.bg_main)
        style = ttk.Style(self.root)
        available = style.theme_names()
        if "clam" in available:
            style.theme_use("clam")

        base_font = ("Microsoft YaHei UI", 9)
        bold_font = ("Microsoft YaHei UI", 9, "bold")
        title_font = ("Microsoft YaHei UI", 12, "bold")

        style.configure(".", font=base_font, background=self.bg_main, foreground=self.fg_primary)
        style.configure("Main.TFrame", background=self.bg_main)
        style.configure("Card.TFrame", background=self.bg_card, relief="flat")
        style.configure(
            "Card.TLabelframe",
            background=self.bg_card,
            bordercolor="#E5E7EB",
            lightcolor="#E5E7EB",
            darkcolor="#E5E7EB",
            borderwidth=1,
            relief="solid",
        )
        style.configure(
            "Card.TLabelframe.Label",
            background=self.bg_card,
            foreground="#374151",
            font=bold_font,
        )
        style.configure("Title.TLabel", font=title_font, background=self.bg_main, foreground="#111827")
        style.configure("Muted.TLabel", font=("Microsoft YaHei UI", 8), background=self.bg_main, foreground=self.fg_muted)
        style.configure("Card.TLabel", background=self.bg_card, foreground=self.fg_primary)
        style.configure("CardMuted.TLabel", font=("Microsoft YaHei UI", 8), background=self.bg_card, foreground=self.fg_muted)
        style.configure("Card.TCheckbutton", background=self.bg_card, foreground=self.fg_primary)
        style.configure("Main.TCheckbutton", background=self.bg_main, foreground=self.fg_primary)

        style.configure(
            "Primary.TButton",
            font=("Microsoft YaHei UI", 10, "bold"),
            background=self.accent,
            foreground="#FFFFFF",
            borderwidth=0,
            padding=(18, 8),
        )
        style.map(
            "Primary.TButton",
            background=[("active", self.accent_hover), ("disabled", "#93C5FD")],
            foreground=[("disabled", "#F3F4F6")],
        )

        style.configure(
            "Danger.TButton",
            font=("Microsoft YaHei UI", 10, "bold"),
            background="#FEE2E2",
            foreground="#B91C1C",
            borderwidth=0,
            padding=(16, 8),
        )
        style.map(
            "Danger.TButton",
            background=[("active", "#FECACA"), ("disabled", "#F3F4F6")],
            foreground=[("disabled", "#9CA3AF")],
        )

        style.configure(
            "Tool.TButton",
            font=("Microsoft YaHei UI", 9),
            background="#FFFFFF",
            foreground="#374151",
            bordercolor="#D1D5DB",
            borderwidth=1,
            padding=(10, 4),
        )
        style.map("Tool.TButton", background=[("active", "#EFF6FF")])

        style.configure(
            "Preset.TButton",
            font=("Microsoft YaHei UI", 8),
            background="#F3F4F6",
            foreground="#374151",
            borderwidth=0,
            padding=(8, 3),
        )
        style.map("Preset.TButton", background=[("active", "#DBEAFE")])

        style.configure(
            "Horizontal.TProgressbar",
            troughcolor="#E5E7EB",
            background=self.accent,
            borderwidth=0,
            thickness=10,
        )

    def _build_ui(self) -> None:
        container = ttk.Frame(self.root, style="Main.TFrame", padding=(14, 12, 14, 12))
        container.pack(fill=tk.BOTH, expand=True)

        # --- 1. 顶部标题栏 ---
        header = ttk.Frame(container, style="Main.TFrame")
        header.pack(fill=tk.X, pady=(0, 8))

        ttk.Label(header, text="AutoTyper 自动打字机", style="Title.TLabel").pack(side=tk.LEFT)
        ttk.Label(
            header,
            text="  支持中英文 / 标点 / Emoji / 组合快捷键（不受输入法影响）",
            style="Muted.TLabel",
        ).pack(side=tk.LEFT, pady=(4, 0))

        ttk.Checkbutton(
            header,
            text="窗口置顶",
            variable=self.var_topmost,
            command=self._apply_topmost,
            style="Main.TCheckbutton",
        ).pack(side=tk.RIGHT)

        # --- 2. 文本编辑区卡片 ---
        editor_card = ttk.LabelFrame(container, text=" 待输入内容 ", style="Card.TLabelframe", padding=(10, 8))
        editor_card.pack(fill=tk.BOTH, expand=True, pady=(0, 10))

        toolbar = ttk.Frame(editor_card, style="Card.TFrame")
        toolbar.pack(fill=tk.X, pady=(0, 6))

        ttk.Button(toolbar, text="读取剪贴板", style="Tool.TButton", command=self._load_clipboard).pack(side=tk.LEFT, padx=(0, 6))
        ttk.Button(toolbar, text="导入文本文件", style="Tool.TButton", command=self._load_file).pack(side=tk.LEFT, padx=(0, 6))

        self.btn_insert_tag = ttk.Menubutton(toolbar, text="插入按键指令", style="Tool.TButton")
        self.btn_insert_tag.pack(side=tk.LEFT, padx=(0, 6))
        self._build_tag_menu()

        ttk.Button(toolbar, text="清空", style="Tool.TButton", command=self._clear_text).pack(side=tk.LEFT)
        ttk.Label(toolbar, textvariable=self.var_stats, style="CardMuted.TLabel").pack(side=tk.RIGHT)

        text_wrap = tk.Frame(editor_card, bg="#D1D5DB", bd=1, relief="flat")
        text_wrap.pack(fill=tk.BOTH, expand=True)

        self.text_box = tk.Text(
            text_wrap,
            wrap=tk.WORD,
            undo=True,
            font=("Microsoft YaHei UI", 10),
            bg="#FFFFFF",
            fg="#111827",
            insertbackground="#2563EB",
            selectbackground="#BFDBFE",
            relief="flat",
            padx=8,
            pady=6,
            height=9,
        )
        scrollbar = ttk.Scrollbar(text_wrap, orient=tk.VERTICAL, command=self.text_box.yview)
        self.text_box.configure(yscrollcommand=scrollbar.set)
        scrollbar.pack(side=tk.RIGHT, fill=tk.Y)
        self.text_box.pack(side=tk.LEFT, fill=tk.BOTH, expand=True)

        # --- 3. 速度与选项卡片 ---
        settings_card = ttk.LabelFrame(container, text=" 输入设置 ", style="Card.TLabelframe", padding=(10, 8))
        settings_card.pack(fill=tk.X, pady=(0, 10))

        # 3.1 速度预设与倒计时行
        preset_row = ttk.Frame(settings_card, style="Card.TFrame")
        preset_row.pack(fill=tk.X, pady=(0, 6))

        ttk.Label(preset_row, text="速度预设:", style="Card.TLabel").pack(side=tk.LEFT, padx=(0, 6))
        for label, ms, jit, nl in (
            ("极速", 18, 10, 40),
            ("快速", 35, 15, 70),
            ("适中", 50, 20, 100),
            ("稳妥", 90, 25, 150),
        ):
            ttk.Button(
                preset_row,
                text=label,
                style="Preset.TButton",
                command=lambda m=ms, j=jit, n=nl: self._apply_preset(m, j, n),
            ).pack(side=tk.LEFT, padx=(0, 6))

        ttk.Label(preset_row, text="启动倒计时(秒):", style="Card.TLabel").pack(side=tk.LEFT, padx=(14, 4))
        ttk.Spinbox(preset_row, from_=0, to=15, increment=1, width=4, textvariable=self.var_countdown_s).pack(side=tk.LEFT)

        # 3.2 精细节奏参数行
        timing_row = ttk.Frame(settings_card, style="Card.TFrame")
        timing_row.pack(fill=tk.X, pady=(0, 8))

        ttk.Label(timing_row, text="单字间隔(ms):", style="Card.TLabel").pack(side=tk.LEFT, padx=(0, 4))
        ttk.Spinbox(timing_row, from_=0, to=2000, increment=5, width=6, textvariable=self.var_interval_ms).pack(side=tk.LEFT)

        ttk.Label(timing_row, text="随机抖动(%):", style="Card.TLabel").pack(side=tk.LEFT, padx=(14, 4))
        ttk.Spinbox(timing_row, from_=0, to=60, increment=5, width=5, textvariable=self.var_jitter_pct).pack(side=tk.LEFT)

        ttk.Label(timing_row, text="换行停顿(ms):", style="Card.TLabel").pack(side=tk.LEFT, padx=(14, 4))
        ttk.Spinbox(timing_row, from_=0, to=2000, increment=20, width=6, textvariable=self.var_newline_ms).pack(side=tk.LEFT)

        # 3.3 功能复选框（三行整洁网格）
        opts_frame = ttk.Frame(settings_card, style="Card.TFrame")
        opts_frame.pack(fill=tk.X)

        tag_row = ttk.Frame(opts_frame, style="Card.TFrame")
        tag_row.grid(row=0, column=0, sticky="w", padx=(0, 18), pady=(0, 4))
        ttk.Checkbutton(
            tag_row,
            text="解析按键指令（如 {ENTER}、{CTRL+A}、{WAIT:500}）",
            variable=self.var_key_tags,
            command=self._update_stats,
            style="Card.TCheckbutton",
        ).pack(side=tk.LEFT)
        ttk.Button(
            tag_row,
            text="? 语法说明",
            style="Preset.TButton",
            command=self._show_macro_help,
        ).pack(side=tk.LEFT, padx=(6, 0))

        ttk.Checkbutton(
            opts_frame,
            text="打字时按 Esc 紧急停止",
            variable=self.var_esc_stop,
            style="Card.TCheckbutton",
        ).grid(row=0, column=1, sticky="w", pady=(0, 4))

        ttk.Checkbutton(
            opts_frame,
            text="忽略行首空格/Tab（适配自动缩进编辑器）",
            variable=self.var_strip_indent,
            command=self._update_stats,
            style="Card.TCheckbutton",
        ).grid(row=1, column=0, sticky="w", padx=(0, 18), pady=(0, 4))

        ttk.Checkbutton(
            opts_frame,
            text="换行改用 Shift+Enter（防表单误提交）",
            variable=self.var_shift_enter,
            style="Card.TCheckbutton",
        ).grid(row=1, column=1, sticky="w", pady=(0, 4))

        ttk.Checkbutton(
            opts_frame,
            text="防乱码同步模式（等待目标窗口响应后再发下一字，推荐）",
            variable=self.var_sync_window,
            style="Card.TCheckbutton",
        ).grid(row=2, column=0, sticky="w", padx=(0, 18))

        ttk.Checkbutton(
            opts_frame,
            text="物理按键兼容模式（ASCII 走虚拟键）",
            variable=self.var_physical_mode,
            style="Card.TCheckbutton",
        ).grid(row=2, column=1, sticky="w")

        # --- 4. 进度与状态区 ---
        status_card = ttk.Frame(container, style="Card.TFrame", padding=(12, 10))
        status_card.pack(fill=tk.X, pady=(0, 10))

        top_status = ttk.Frame(status_card, style="Card.TFrame")
        top_status.pack(fill=tk.X, pady=(0, 6))

        self.lbl_status = tk.Label(
            top_status,
            textvariable=self.var_status,
            font=("Microsoft YaHei UI", 9, "bold"),
            bg=self.bg_card,
            fg=self.accent,
            anchor="w",
        )
        self.lbl_status.pack(side=tk.LEFT, fill=tk.X, expand=True)

        ttk.Label(top_status, textvariable=self.var_progress_text, style="CardMuted.TLabel").pack(side=tk.RIGHT)

        self.progress_bar = ttk.Progressbar(status_card, mode="determinate", maximum=100, value=0)
        self.progress_bar.pack(fill=tk.X, pady=(0, 5))

        ttk.Label(status_card, textvariable=self.var_preview, style="CardMuted.TLabel", anchor="w").pack(fill=tk.X)

        # --- 5. 底部操作按钮区 ---
        action_bar = ttk.Frame(container, style="Main.TFrame")
        action_bar.pack(fill=tk.X)

        self.btn_start = ttk.Button(
            action_bar,
            text="开始输入 (F8)",
            style="Primary.TButton",
            command=self._on_start_button_click,
        )
        self.btn_start.pack(side=tk.LEFT, padx=(0, 10))

        self.btn_stop = ttk.Button(
            action_bar,
            text="停止 (F9)",
            style="Danger.TButton",
            command=self._on_stop_click,
            state=tk.DISABLED,
        )
        self.btn_stop.pack(side=tk.LEFT)

        ttk.Label(
            action_bar,
            text="全局快捷键：F8 开始/暂停/继续  ·  F9 立即停止  ·  Esc 急停",
            style="Muted.TLabel",
        ).pack(side=tk.RIGHT)

    def _build_tag_menu(self) -> None:
        menu = tk.Menu(self.btn_insert_tag, tearoff=False)
        items = [
            ("回车 {ENTER}", "{ENTER}"),
            ("软换行 {SHIFT+ENTER}", "{SHIFT+ENTER}"),
            ("制表符 {TAB}", "{TAB}"),
            ("退格 {BACKSPACE}", "{BACKSPACE}"),
            ("删除 {DELETE}", "{DELETE}"),
            ("---", ""),
            ("方向键 上 {UP}", "{UP}"),
            ("方向键 下 {DOWN}", "{DOWN}"),
            ("方向键 左 {LEFT}", "{LEFT}"),
            ("方向键 右 {RIGHT}", "{RIGHT}"),
            ("行首 {HOME} / 行尾 {END}", "{HOME}"),
            ("---", ""),
            ("全选 {CTRL+A}", "{CTRL+A}"),
            ("加粗 {CTRL+B}", "{CTRL+B}"),
            ("撤销 {CTRL+Z}", "{CTRL+Z}"),
            ("暂停 0.5 秒 {WAIT:500}", "{WAIT:500}"),
            ("暂停 1 秒 {WAIT:1000}", "{WAIT:1000}"),
        ]
        for label, token in items:
            if label == "---":
                menu.add_separator()
            else:
                menu.add_command(
                    label=label,
                    command=lambda t=token: self._insert_tag(t),
                )
        self.btn_insert_tag["menu"] = menu

    def _insert_tag(self, token: str) -> None:
        self.text_box.insert(tk.INSERT, token)
        self.text_box.focus_set()
        if not self.var_key_tags.get():
            self.var_key_tags.set(True)
        self._update_stats()

    def _bind_events(self) -> None:
        self.text_box.bind("<KeyRelease>", lambda _e: self._update_stats())
        self.text_box.bind("<<Paste>>", lambda _e: self.root.after(10, self._update_stats))
        for var in (self.var_interval_ms, self.var_newline_ms):
            var.trace_add("write", lambda *_args: self._update_stats())

    def _fit_and_center_window(self) -> None:
        """按系统 DPI 与控件实际所需尺寸自适应窗口大小，避免高分屏裁切底部内容。"""
        self.root.update_idletasks()
        dpi = float(self.root.winfo_fpixels("1i"))
        scale = max(1.0, dpi / 96.0)

        req_w = self.root.winfo_reqwidth()
        req_h = self.root.winfo_reqheight()
        sw = self.root.winfo_screenwidth()
        sh = self.root.winfo_screenheight()

        target_w = min(int(sw * 0.90), max(int(760 * scale), req_w + int(24 * scale)))
        target_h = min(int(sh * 0.86), max(int(660 * scale), req_h + int(24 * scale)))

        min_w = min(target_w, req_w)
        min_h = min(target_h, req_h)

        x = max(0, (sw - target_w) // 2)
        y = max(0, (sh - target_h) // 2)
        self.root.minsize(min_w, min_h)
        self.root.geometry(f"{target_w}x{target_h}+{x}+{y}")

    def _apply_topmost(self) -> None:
        self.root.attributes("-topmost", bool(self.var_topmost.get()))

    def _apply_preset(self, interval_ms: int, jitter_pct: int, newline_ms: int) -> None:
        self.var_interval_ms.set(interval_ms)
        self.var_jitter_pct.set(jitter_pct)
        self.var_newline_ms.set(newline_ms)
        self._update_stats()

    def _get_text(self) -> str:
        # tk.Text 末尾会自动附带一个换行符，使用 "end-1c" 获取真实输入内容
        return self.text_box.get("1.0", "end-1c")

    def _build_config(self) -> TypingConfig:
        def safe_int(var: tk.IntVar, default: int, low: int, high: int) -> int:
            try:
                val = int(var.get())
            except Exception:
                val = default
            return max(low, min(val, high))

        return TypingConfig(
            interval_ms=safe_int(self.var_interval_ms, 45, 0, 2000),
            jitter_percent=safe_int(self.var_jitter_pct, 20, 0, 60),
            newline_extra_ms=safe_int(self.var_newline_ms, 80, 0, 2000),
            countdown_seconds=safe_int(self.var_countdown_s, 3, 0, 15),
            enable_key_tags=bool(self.var_key_tags.get()),
            strip_leading_indent=bool(self.var_strip_indent.get()),
            shift_enter_for_newline=bool(self.var_shift_enter.get()),
            physical_mode=bool(self.var_physical_mode.get()),
            sync_window=bool(self.var_sync_window.get()),
            esc_emergency_stop=bool(self.var_esc_stop.get()),
        )

    def _update_stats(self) -> None:
        text = self._get_text()
        char_count = len(text)
        line_count = text.count("\n") + 1 if text else 0

        cfg = self._build_config()
        actions = parse_actions(
            text,
            enable_key_tags=cfg.enable_key_tags,
            strip_leading_indent=cfg.strip_leading_indent,
            shift_enter_for_newline=cfg.shift_enter_for_newline,
        )
        est_ms = len(actions) * cfg.interval_ms + text.count("\n") * cfg.newline_extra_ms
        est_s = est_ms / 1000.0
        if est_s >= 60:
            mins = int(est_s // 60)
            secs = est_s % 60
            est_str = f"{mins} 分 {secs:.0f} 秒"
        else:
            est_str = f"{est_s:.1f} 秒"

        if cfg.enable_key_tags:
            self.var_stats.set(
                f"字数: {char_count} | 指令步数: {len(actions)} | 行数: {line_count} | 预计耗时: {est_str}"
            )
        else:
            self.var_stats.set(
                f"字数: {char_count} | 行数: {line_count} | 预计耗时: {est_str}"
            )

    def _load_clipboard(self) -> None:
        try:
            content = self.root.clipboard_get()
        except tk.TclError:
            messagebox.showinfo("提示", "当前剪贴板中没有可用的文本内容。", parent=self.root)
            return
        self.text_box.delete("1.0", tk.END)
        self.text_box.insert("1.0", content)
        self._update_stats()

    def _load_file(self) -> None:
        file_path = filedialog.askopenfilename(
            parent=self.root,
            title="选择文本文件",
            filetypes=[
                ("文本文件", "*.txt;*.md;*.py;*.java;*.c;*.cpp;*.js;*.ts;*.json;*.csv"),
                ("所有文件", "*.*"),
            ],
        )
        if not file_path:
            return
        raw = Path(file_path).read_bytes()
        content = None
        for enc in ("utf-8-sig", "utf-8", "gb18030", "gbk"):
            try:
                content = raw.decode(enc)
                break
            except UnicodeDecodeError:
                continue
        if content is None:
            content = raw.decode("utf-8", errors="replace")

        self.text_box.delete("1.0", tk.END)
        self.text_box.insert("1.0", content)
        self._update_stats()

    def _clear_text(self) -> None:
        if self.engine.state != EngineState.IDLE:
            return
        self.text_box.delete("1.0", tk.END)
        self.progress_bar["value"] = 0
        self.var_progress_text.set("0 / 0 (0%)")
        self.var_preview.set("当前进度预览：—")
        self._update_stats()

    def _show_macro_help(self) -> None:
        win = tk.Toplevel(self.root)
        win.title("按键指令语法说明")
        dpi = float(self.root.winfo_fpixels("1i"))
        scale = max(1.0, dpi / 96.0)
        win.geometry(f"{int(560 * scale)}x{int(450 * scale)}")
        win.resizable(True, True)
        win.transient(self.root)
        if self.var_topmost.get():
            win.attributes("-topmost", True)

        frame = ttk.Frame(win, style="Main.TFrame", padding=12)
        frame.pack(fill=tk.BOTH, expand=True)

        txt = tk.Text(
            frame,
            font=("Consolas", 9),
            bg="#FFFFFF",
            fg="#1F2937",
            relief="flat",
            padx=10,
            pady=8,
            wrap=tk.WORD,
        )
        txt.insert("1.0", MACRO_HELP_TEXT.strip())
        txt.configure(state=tk.DISABLED)
        txt.pack(fill=tk.BOTH, expand=True, pady=(0, 10))

        ttk.Button(frame, text="知道了", style="Primary.TButton", command=win.destroy).pack(side=tk.RIGHT)

    # --- 控制逻辑 ---
    def _on_start_button_click(self) -> None:
        self._toggle_action(via_hotkey=False)

    def _on_global_toggle(self) -> None:
        self.root.after(0, lambda: self._toggle_action(via_hotkey=True))

    def _on_global_stop(self) -> None:
        self.root.after(0, self._on_stop_click)

    def _toggle_action(self, *, via_hotkey: bool) -> None:
        state = self.engine.state
        if state == EngineState.IDLE:
            text = self._get_text()
            if not text:
                self.var_status.set("请先输入或粘贴需要自动打字的文本内容")
                self.lbl_status.configure(fg=self.warning)
                return
            cfg = self._build_config()
            self.engine.start(text, cfg)
        elif state == EngineState.RUNNING:
            self.engine.pause()
        elif state == EngineState.PAUSED:
            # 点窗口按钮继续时给 2 秒切换焦点时间；按全局 F8 时光标已在目标框，直接恢复
            resume_delay = 0 if via_hotkey else min(2, max(0, self._build_config().countdown_seconds))
            self.engine.resume(countdown_seconds=resume_delay)
        elif state == EngineState.COUNTDOWN:
            self.engine.stop()

    def _on_stop_click(self) -> None:
        self.engine.stop()

    # --- 引擎回调（统一通过 root.after 回到主线程更新 UI） ---
    def _cb_state_change(self, state: EngineState, message: str) -> None:
        self.root.after(0, lambda: self._apply_state_ui(state, message))

    def _cb_progress(self, current: int, total: int, preview: str) -> None:
        self.root.after(0, lambda: self._apply_progress_ui(current, total, preview))

    def _cb_countdown(self, remaining: int) -> None:
        self.root.after(0, lambda: self._apply_countdown_ui(remaining))

    def _cb_complete(self, completed: bool, typed: int, total: int) -> None:
        self.root.after(0, lambda: self._apply_complete_ui(completed, typed, total))

    def _apply_state_ui(self, state: EngineState, message: str) -> None:
        self.var_status.set(message)
        if state == EngineState.IDLE:
            self.btn_start.configure(text="开始输入 (F8)")
            self.btn_stop.configure(state=tk.DISABLED)
            self.text_box.configure(state=tk.NORMAL)
        elif state == EngineState.COUNTDOWN:
            self.btn_start.configure(text="取消倒计时 (F8)")
            self.btn_stop.configure(state=tk.NORMAL)
            self.text_box.configure(state=tk.DISABLED)
            self.lbl_status.configure(fg=self.warning)
        elif state == EngineState.RUNNING:
            self.btn_start.configure(text="暂停 (F8)")
            self.btn_stop.configure(state=tk.NORMAL)
            self.text_box.configure(state=tk.DISABLED)
            self.lbl_status.configure(fg=self.accent)
        elif state == EngineState.PAUSED:
            self.btn_start.configure(text="继续输入 (F8)")
            self.btn_stop.configure(state=tk.NORMAL)
            self.lbl_status.configure(fg=self.warning)

    def _apply_countdown_ui(self, remaining: int) -> None:
        if remaining > 0:
            self.btn_start.configure(text=f"倒计时 {remaining}s... (取消)")

    def _apply_progress_ui(self, current: int, total: int, preview: str) -> None:
        pct = (current / total * 100.0) if total > 0 else 0.0
        self.progress_bar["value"] = pct
        self.var_progress_text.set(f"{current} / {total} ({pct:.0f}%)")
        if preview:
            self.var_preview.set(f"当前位置：{preview}")

    def _apply_complete_ui(self, completed: bool, typed: int, total: int) -> None:
        if completed:
            self.lbl_status.configure(fg=self.success)
            self.var_preview.set("当前位置：全部输入完成 ✓")
        else:
            self.lbl_status.configure(fg=self.danger)

    def _on_close(self) -> None:
        self.engine.stop()
        self.hotkeys.stop()
        self.root.destroy()


def run_app() -> None:
    """启动图形界面主循环。"""
    enable_windows_dpi_awareness()
    root = tk.Tk()
    AutoTyperApp(root)
    root.mainloop()
