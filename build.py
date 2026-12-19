"""一键生成应用图标并打包 AutoTyper 为独立单文件 Windows 可执行程序（dist/AutoTyper.exe）。"""

from __future__ import annotations

from pathlib import Path
import subprocess
import sys

ROOT = Path(__file__).resolve().parent
ASSETS_DIR = ROOT / "assets"
ICON_PATH = ASSETS_DIR / "icon.ico"

# 排除仅在开发环境存在的无关库，显著减小打包体积并加快启动速度
EXCLUDED_MODULES = [
    "PIL",
    "pyautogui",
    "pyscreeze",
    "pymsgbox",
    "pygetwindow",
    "pytweening",
    "mouseinfo",
    "pyperclip",
    "pygments",
    "pytest",
    "_pytest",
    "colorama",
]


def generate_icon(output_path: Path) -> None:
    """使用 Pillow 绘制简洁清晰的键盘主题图标（多分辨率 .ico）。"""
    from PIL import Image, ImageDraw

    output_path.parent.mkdir(parents=True, exist_ok=True)
    size = 256
    img = Image.new("RGBA", (size, size), (0, 0, 0, 0))
    draw = ImageDraw.Draw(img)

    # 圆角蓝色背景
    draw.rounded_rectangle((12, 12, 244, 244), radius=48, fill=(37, 99, 235, 255))
    # 白色键盘主体
    draw.rounded_rectangle((42, 74, 214, 188), radius=20, fill=(255, 255, 255, 255))

    # 键盘按键网格（3 行）
    key_color = (37, 99, 235, 255)
    # 第一行 5 键
    for i in range(5):
        x0 = 56 + i * 30
        draw.rounded_rectangle((x0, 90, x0 + 22, 112), radius=5, fill=key_color)
    # 第二行 4 键 + 回车键
    for i in range(4):
        x0 = 62 + i * 30
        draw.rounded_rectangle((x0, 122, x0 + 22, 144), radius=5, fill=key_color)
    draw.rounded_rectangle((182, 122, 200, 144), radius=5, fill=(16, 185, 129, 255))
    # 第三行 空格键
    draw.rounded_rectangle((80, 154, 176, 174), radius=6, fill=key_color)

    img.save(
        output_path,
        format="ICO",
        sizes=[(256, 256), (128, 128), (64, 64), (48, 48), (32, 32), (16, 16)],
    )


def build_exe() -> None:
    if not ICON_PATH.exists():
        print(f"正在生成应用图标: {ICON_PATH}")
        generate_icon(ICON_PATH)

    cmd = [
        sys.executable,
        "-m",
        "PyInstaller",
        "--noconfirm",
        "--clean",
        "--onefile",
        "--windowed",
        "--name",
        "AutoTyper",
        "--icon",
        str(ICON_PATH),
        "--add-data",
        f"{ICON_PATH};assets",
    ]
    for mod in EXCLUDED_MODULES:
        cmd.extend(["--exclude-module", mod])
    cmd.append(str(ROOT / "main.py"))

    print("执行 PyInstaller 打包命令...")
    subprocess.run(cmd, cwd=ROOT, check=True)
    exe_path = ROOT / "dist" / "AutoTyper.exe"
    size_mb = exe_path.stat().st_size / (1024 * 1024)
    print(f"\n打包成功！输出文件: {exe_path} ({size_mb:.2f} MB)")


if __name__ == "__main__":
    build_exe()
