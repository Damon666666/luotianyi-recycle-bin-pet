# -*- coding: utf-8 -*-
"""
Linux 打包脚本（PyInstaller onedir / onefile + 用户级 .desktop 安装）。

用法（在项目根目录或任意目录执行均可）：
    python3 scripts/build_linux.py              # 产出 dist/<产品名>/<产品名>
    python3 scripts/build_linux.py --onefile    # 单文件 dist/<产品名>
    python3 scripts/build_linux.py --install    # 构建后安装到 ~/.local 并写 .desktop

说明：
- 不写入任何系统目录；--install 只写用户主目录：
  onedir → ~/.local/opt/luotianyi-recycle-bin-pet/
  onefile → ~/.local/bin/luotianyi-recycle-bin-pet
  .desktop → $XDG_DATA_HOME/applications/luotianyi-recycle-bin-pet.desktop
- Linux 下 PyInstaller 不嵌入 exe 图标/版本信息，窗口与托盘图标来自 resources/bao.ico、
  resources/bao.png（启动后由 Qt 加载）；.desktop 使用 bao.png。
- 依赖：pip install -r requirements-dev.txt（PyInstaller >= 6.0）。
"""

import argparse
import os
import shutil
import subprocess
import sys

# 项目根目录 = scripts/ 的上一级
PROJECT_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SRC_DIR = os.path.join(PROJECT_ROOT, "src")
sys.path.insert(0, SRC_DIR)

from luotianyi_pet.appinfo import PRODUCT_NAME, VERSION          # noqa: E402
from luotianyi_pet.autostart import _desktop_quote                # noqa: E402
from luotianyi_pet.paths import RESOURCES_DIR                     # noqa: E402

ENTRY_SCRIPT = os.path.join(PROJECT_ROOT, "回收站.py")
ICON_PNG = os.path.join(RESOURCES_DIR, "bao.png")
BUILD_DIR = os.path.join(PROJECT_ROOT, "build")
DIST_DIR = os.path.join(PROJECT_ROOT, "dist")
APP_SLUG = "luotianyi-recycle-bin-pet"
DESKTOP_ID = f"{APP_SLUG}.desktop"

REQUIRED_RESOURCES = [
    "image0.png", "Image1.png", "Image2.png", "Image3.png",
    "Image4.png", "Image5.png", "Image6.png",
    "long_front.png", "long_back.png", "bao.png", "bao.ico",
]

# 项目未使用的 PyQt5 子模块（保留 QtNetwork / QtDBus：托盘与单实例 IPC 需要）
EXCLUDED_MODULES = [
    "PyQt5.QtWebEngineCore", "PyQt5.QtWebEngineWidgets", "PyQt5.QtWebEngine",
    "PyQt5.QtQuick", "PyQt5.QtQml", "PyQt5.QtMultimedia", "PyQt5.QtMultimediaWidgets",
    "PyQt5.QtBluetooth", "PyQt5.QtNfc", "PyQt5.QtPositioning",
    "PyQt5.QtLocation", "PyQt5.QtSensors", "PyQt5.QtSerialPort", "PyQt5.QtWebSockets",
    "PyQt5.QtWebChannel", "PyQt5.QtSql", "PyQt5.QtTest", "PyQt5.QtXmlPatterns",
    "PyQt5.QtHelp", "PyQt5.QtDesigner",
]


def fail(message):
    print(f"[错误] {message}")
    sys.exit(1)


def validate_resources():
    missing = [name for name in REQUIRED_RESOURCES
               if not os.path.exists(os.path.join(RESOURCES_DIR, name))]
    if missing:
        fail(f"resources/ 缺少运行必需文件: {', '.join(missing)}")
    print(f"[资源] 校验通过：resources/ 共 {len(os.listdir(RESOURCES_DIR))} 个文件")


def ensure_pyinstaller():
    try:
        import PyInstaller  # noqa: F401
    except ImportError:
        fail("未安装 PyInstaller。请先执行: pip install -r requirements-dev.txt")


def build(onefile):
    cmd = [
        sys.executable, "-m", "PyInstaller",
        "--noconfirm", "--clean",
        "--name", PRODUCT_NAME,
        "--add-data", f"{RESOURCES_DIR}{os.pathsep}resources",
        "--distpath", DIST_DIR,
        "--workpath", BUILD_DIR,
        "--specpath", BUILD_DIR,
    ]
    for module in EXCLUDED_MODULES:
        cmd += ["--exclude-module", module]
    cmd.append("--onefile" if onefile else "--onedir")
    cmd.append(ENTRY_SCRIPT)

    print("[打包] 执行: " + " ".join(cmd))
    result = subprocess.run(cmd, cwd=PROJECT_ROOT)
    if result.returncode != 0:
        fail("PyInstaller 打包失败，请检查上方日志。")

    if onefile:
        out = os.path.join(DIST_DIR, PRODUCT_NAME)
    else:
        out = os.path.join(DIST_DIR, PRODUCT_NAME, PRODUCT_NAME)
    if not os.path.exists(out):
        fail(f"打包结束但未找到产物: {out}")
    return out


def install(out, onefile):
    """用户级安装：复制到 ~/.local 并写入 .desktop（仅当显式 --install）。"""
    home = os.path.expanduser("~")
    data_home = os.environ.get("XDG_DATA_HOME")
    if not data_home or not os.path.isabs(data_home):
        data_home = os.path.join(home, ".local", "share")
    icons_dir = os.path.join(data_home, "icons")
    os.makedirs(icons_dir, exist_ok=True)
    icon_path = os.path.join(icons_dir, f"{APP_SLUG}.png")
    shutil.copy2(ICON_PNG, icon_path)

    if onefile:
        bin_dir = os.path.join(home, ".local", "bin")
        os.makedirs(bin_dir, exist_ok=True)
        target = os.path.join(bin_dir, APP_SLUG)
        shutil.copy2(out, target)
        os.chmod(target, 0o755)
        exec_path = target
    else:
        install_dir = os.path.join(home, ".local", "opt", APP_SLUG)
        if os.path.exists(install_dir):
            print(f"[安装] 覆盖现有安装目录: {install_dir}")
            shutil.rmtree(install_dir)
        os.makedirs(os.path.dirname(install_dir), exist_ok=True)
        # build() 返回 onedir 目录内的可执行文件路径，复制整个 onedir 目录
        shutil.copytree(os.path.dirname(out), install_dir)
        exec_path = os.path.join(install_dir, PRODUCT_NAME)

    apps_dir = os.path.join(data_home, "applications")
    os.makedirs(apps_dir, exist_ok=True)
    desktop_path = os.path.join(apps_dir, DESKTOP_ID)
    content = (
        "[Desktop Entry]\n"
        "Type=Application\n"
        "Version=1.0\n"
        f"Name={PRODUCT_NAME}\n"
        f"Comment=洛天依主题桌面回收站宠物（Linux 移植版） v{VERSION}\n"
        f"Exec={_desktop_quote(exec_path)}\n"
        f"Icon={icon_path}\n"
        "Terminal=false\n"
        "Categories=Utility;\n"
        "StartupNotify=false\n"
    )
    with open(desktop_path, "w", encoding="utf-8") as f:
        f.write(content)
    os.chmod(desktop_path, 0o644)
    print(f"[安装] 可执行文件: {exec_path}")
    print(f"[安装] 启动器: {desktop_path}")
    print("[安装] 之后可在应用菜单中搜索“洛天依主题美化回收站”启动。")


def main():
    parser = argparse.ArgumentParser(description="打包 Linux 版本（PyInstaller）")
    parser.add_argument("--onefile", action="store_true",
                        help="单文件模式（默认 onedir；onefile 首次启动解压、稍慢）")
    parser.add_argument("--install", action="store_true",
                        help="构建后安装到 ~/.local 并写入应用菜单 .desktop")
    args = parser.parse_args()

    validate_resources()
    ensure_pyinstaller()
    out = build(args.onefile)
    print(f"\n[完成] 产物: {out}")
    if args.install:
        install(out, args.onefile)
    else:
        print("提示: 加 --install 可安装到 ~/.local 并生成应用菜单启动器。")


if __name__ == "__main__":
    main()
