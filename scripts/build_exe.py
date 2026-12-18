# -*- coding: utf-8 -*-
"""
PyInstaller 打包脚本（可重复执行，产出自带图标的可运行 .exe）。

用法（在项目根目录或任意目录执行均可，路径基于本脚本所在位置解析）：
    python scripts/build_exe.py            # onedir 文件夹模式（默认，推荐：启动快、资源路径稳定）
    python scripts/build_exe.py --onefile  # 单文件模式（首次启动解压到临时目录、启动稍慢）

行为：
- 校验 resources/bao.ico（缺失或非法 ICO 直接报错退出，绝不静默使用默认图标）；
- 校验运行所需全部图片资源存在；
- resources/ 全部内容打入包内（--add-data），运行时经 sys._MEIPASS 解析；
- --windowed 无控制台；exe 图标 = bao.ico；
- 产品名 / 文件描述 / 版本等写入 exe 属性（版本信息文件自动生成于 build/，
  产品名与版本号取自 src/luotianyi_pet/appinfo.py 单一来源）；
- 排除项目未使用的 PyQt5 子模块以减小体积；
- 产物输出到 dist/（onedir：dist/<产品名>/<产品名>.exe；onefile：dist/<产品名>.exe）。

可选优化：安装 UPX（https://upx.github.io/）并加入 PATH 可进一步压缩，
不内置 UPX 二进制；注意 UPX 压缩可能引起个别杀软误报。

依赖：pip install -r requirements-dev.txt（PyInstaller >= 6.0）
"""

import argparse
import os
import subprocess
import sys

# 项目根目录 = scripts/ 的上一级（不依赖调用者当前目录）
PROJECT_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SRC_DIR = os.path.join(PROJECT_ROOT, "src")
sys.path.insert(0, SRC_DIR)

from luotianyi_pet.appinfo import COPYRIGHT, PRODUCT_NAME, PUBLISHER, VERSION   # noqa: E402
from luotianyi_pet.paths import RESOURCES_DIR                        # noqa: E402

ENTRY_SCRIPT = os.path.join(PROJECT_ROOT, "回收站.py")
ICON_PATH = os.path.join(RESOURCES_DIR, "bao.ico")
BUILD_DIR = os.path.join(PROJECT_ROOT, "build")
DIST_DIR = os.path.join(PROJECT_ROOT, "dist")
VERSION_FILE = os.path.join(BUILD_DIR, "version_info.txt")

# 运行必需图片（缺失则报错；不包含 image0-1.png / long.png / "long_back - 副本.png"
# 等未引用资源——它们仍随 resources/ 一并打入包内以保持完整）
REQUIRED_RESOURCES = [
    "image0.png", "Image1.png", "Image2.png", "Image3.png",
    "Image4.png", "Image5.png", "Image6.png",
    "long_front.png", "long_back.png", "bao.png", "bao.ico",
]

# 项目未使用的 PyQt5 子模块（按实际导入：QtWidgets / QtCore / QtGui）
EXCLUDED_MODULES = [
    "PyQt5.QtWebEngineCore", "PyQt5.QtWebEngineWidgets", "PyQt5.QtWebEngine",
    "PyQt5.QtQuick", "PyQt5.QtQml", "PyQt5.QtMultimedia", "PyQt5.QtMultimediaWidgets",
    "PyQt5.QtBluetooth", "PyQt5.QtDBus", "PyQt5.QtNfc", "PyQt5.QtPositioning",
    "PyQt5.QtLocation", "PyQt5.QtSensors", "PyQt5.QtSerialPort", "PyQt5.QtWebSockets",
    "PyQt5.QtWebChannel", "PyQt5.QtSql", "PyQt5.QtTest", "PyQt5.QtXmlPatterns",
    "PyQt5.QtHelp", "PyQt5.QtDesigner",
]


def fail(message):
    print(f"[错误] {message}")
    sys.exit(1)


def validate_icon():
    """校验 bao.ico 存在且为合法 ICO（ICONDIR 头 + 至少 1 个条目）。"""
    if not os.path.exists(ICON_PATH):
        fail(f"应用图标缺失: {ICON_PATH}")
    with open(ICON_PATH, "rb") as f:
        header = f.read(6)
    if header[:4] != b"\x00\x00\x01\x00":
        fail(f"{ICON_PATH} 不是合法的 ICO 文件（文件头无效），请提供合法 ICO，不使用默认图标。")
    entry_count = int.from_bytes(header[4:6], "little")
    if entry_count < 1:
        fail(f"{ICON_PATH} 不含任何图像条目，请提供合法 ICO。")
    print(f"[图标] 校验通过：{ICON_PATH}（{entry_count} 个图像条目）")


def validate_resources():
    """校验运行必需资源全部存在。"""
    missing = [name for name in REQUIRED_RESOURCES
               if not os.path.exists(os.path.join(RESOURCES_DIR, name))]
    if missing:
        fail(f"resources/ 缺少运行必需文件: {', '.join(missing)}")
    print(f"[资源] 校验通过：resources/ 共 {len(os.listdir(RESOURCES_DIR))} 个文件")


def write_version_file():
    """由 appinfo 的单一来源生成 PyInstaller 版本信息文件（自动生成，位于 build/）。"""
    os.makedirs(BUILD_DIR, exist_ok=True)
    version_tuple = tuple(int(x) for x in VERSION.split(".")[:3]) + (0,)
    content = f"""# UTF-8
VSVersionInfo(
  ffi=FixedFileInfo(
    filevers={version_tuple},
    prodvers={version_tuple},
    mask=0x3f, flags=0x0, OS=0x40004, fileType=0x1, subtype=0x0, date=(0, 0)
  ),
  kids=[
    StringFileInfo([
      StringTable('080404b0', [
        StringStruct('CompanyName', '{PUBLISHER}'),
        StringStruct('FileDescription', '{PRODUCT_NAME}'),
        StringStruct('FileVersion', '{VERSION}'),
        StringStruct('InternalName', 'LuoTianYiRecyclePet'),
        StringStruct('LegalCopyright', '{COPYRIGHT}'),
        StringStruct('OriginalFilename', '{PRODUCT_NAME}.exe'),
        StringStruct('ProductName', '{PRODUCT_NAME}'),
        StringStruct('ProductVersion', '{VERSION}'),
      ])
    ]),
    VarFileInfo([VarStruct('Translation', [2052, 1200])])
  ]
)
"""
    with open(VERSION_FILE, "w", encoding="utf-8") as f:
        f.write(content)
    print(f"[版本信息] 已生成 {VERSION_FILE}（{PRODUCT_NAME} v{VERSION}）")


def ensure_pyinstaller():
    try:
        import PyInstaller  # noqa: F401
    except ImportError:
        fail("未安装 PyInstaller。请先执行: pip install -r requirements-dev.txt")


def main():
    parser = argparse.ArgumentParser(description="打包为可运行的 .exe")
    parser.add_argument("--onefile", action="store_true",
                        help="单文件模式（默认 onedir；onefile 首次启动解压、稍慢）")
    args = parser.parse_args()

    validate_icon()
    validate_resources()
    write_version_file()
    ensure_pyinstaller()

    cmd = [
        sys.executable, "-m", "PyInstaller",
        "--noconfirm", "--clean",
        "--name", PRODUCT_NAME,
        "--windowed",                      # 无控制台窗口
        "--icon", ICON_PATH,               # exe 图标
        "--version-file", VERSION_FILE,    # 产品名/文件描述/版本等元信息
        "--add-data", f"{RESOURCES_DIR}{os.pathsep}resources",   # 全部图片与图标
        "--distpath", DIST_DIR,
        "--workpath", BUILD_DIR,
        "--specpath", BUILD_DIR,           # spec 自动生成于 build/（已 gitignore）
    ]
    for module in EXCLUDED_MODULES:
        cmd += ["--exclude-module", module]
    if args.onefile:
        cmd += ["--onefile"]
    else:
        cmd += ["--onedir"]   # 默认：启动快、资源路径稳定
    cmd.append(ENTRY_SCRIPT)

    print("[打包] 执行: " + " ".join(cmd))
    result = subprocess.run(cmd, cwd=PROJECT_ROOT)
    if result.returncode != 0:
        fail("PyInstaller 打包失败，请检查上方日志。")

    if args.onefile:
        out = os.path.join(DIST_DIR, f"{PRODUCT_NAME}.exe")
    else:
        out = os.path.join(DIST_DIR, PRODUCT_NAME, f"{PRODUCT_NAME}.exe")
    if not os.path.exists(out):
        fail(f"打包结束但未找到产物: {out}")
    print(f"\n[完成] 产物: {out}")
    print("下一步: python scripts/build_installer.py（需安装 Inno Setup 6+）")


if __name__ == "__main__":
    main()
