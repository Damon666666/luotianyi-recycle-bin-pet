# -*- coding: utf-8 -*-
"""
Inno Setup 安装程序编译脚本（可重复执行，产出 Setup.exe）。

用法（在项目根目录或任意目录执行均可）：
    python scripts/build_installer.py

行为：
- 先校验 PyInstaller 产物存在（缺失时提示先执行 scripts/build_exe.py）；
- 定位 ISCC.exe：环境变量 INNO_ISCC / ISCC_EXE，或常见默认安装路径；
  找不到时给出明确提示与下载地址，不静默跳过；
- 产品名 / 版本 / exe 名以 src/luotianyi_pet/appinfo.py 为单一来源，
  通过 /D 参数覆盖 installer/setup.iss 内的同名默认值；
- 调用 ISCC 编译 installer/setup.iss，产物输出到 dist/installer/。

前提：安装 Inno Setup 6+（下载 https://jrsoftware.org/isinfo.php）
"""

import os
import subprocess
import sys

PROJECT_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SRC_DIR = os.path.join(PROJECT_ROOT, "src")
sys.path.insert(0, SRC_DIR)

from luotianyi_pet.appinfo import PRODUCT_NAME, VERSION   # noqa: E402

SETUP_ISS = os.path.join(PROJECT_ROOT, "installer", "setup.iss")
DIST_DIR = os.path.join(PROJECT_ROOT, "dist")
ONEDIR_EXE = os.path.join(DIST_DIR, PRODUCT_NAME, f"{PRODUCT_NAME}.exe")
ONEFILE_EXE = os.path.join(DIST_DIR, f"{PRODUCT_NAME}.exe")

INNO_DOWNLOAD_URL = "https://jrsoftware.org/isinfo.php"


def fail(message):
    print(f"[错误] {message}")
    sys.exit(1)


def find_iscc():
    """定位 ISCC.exe：环境变量 → 常见安装路径（含盘符根目录自定义安装）→ 注册表卸载项。"""
    for env_name in ("INNO_ISCC", "ISCC_EXE"):
        value = os.environ.get(env_name)
        if value and os.path.exists(value):
            return value

    candidates = []
    for drive in ("C:\\", "D:\\", "E:\\"):
        candidates.append(os.path.join(drive, "Inno Setup 6", "ISCC.exe"))
        for pf in ("Program Files (x86)", "Program Files"):
            candidates.append(os.path.join(drive, pf, "Inno Setup 6", "ISCC.exe"))
    for path in candidates:
        if os.path.exists(path):
            return path

    # 注册表卸载项（用户自定义安装位置）
    try:
        import winreg
        roots = (
            (winreg.HKEY_LOCAL_MACHINE, r"SOFTWARE\Microsoft\Windows\CurrentVersion\Uninstall"),
            (winreg.HKEY_LOCAL_MACHINE, r"SOFTWARE\WOW6432Node\Microsoft\Windows\CurrentVersion\Uninstall"),
            (winreg.HKEY_CURRENT_USER, r"SOFTWARE\Microsoft\Windows\CurrentVersion\Uninstall"),
        )
        for hive, sub in roots:
            try:
                key = winreg.OpenKey(hive, sub)
            except OSError:
                continue
            index = 0
            while True:
                try:
                    name = winreg.EnumKey(key, index)
                except OSError:
                    break
                index += 1
                try:
                    with winreg.OpenKey(key, name) as entry:
                        display, _ = winreg.QueryValueEx(entry, "DisplayName")
                        location, _ = winreg.QueryValueEx(entry, "InstallLocation")
                except OSError:
                    continue
                if "Inno Setup" in str(display):
                    exe = os.path.join(str(location), "ISCC.exe")
                    if os.path.exists(exe):
                        winreg.CloseKey(key)
                        return exe
            winreg.CloseKey(key)
    except OSError:
        pass
    return None


def validate_dist():
    if os.path.exists(ONEDIR_EXE):
        return ONEDIR_EXE
    if os.path.exists(ONEFILE_EXE):
        return ONEFILE_EXE
    fail(
        f"未找到 PyInstaller 产物（{ONEDIR_EXE} 或 {ONEFILE_EXE}）。\n"
        "请先执行: python scripts/build_exe.py"
    )


def main():
    exe_path = validate_dist()
    iscc = find_iscc()
    if iscc is None:
        fail(
            "未找到 Inno Setup 编译器 ISCC.exe。\n"
            f"请安装 Inno Setup 6+（下载地址: {INNO_DOWNLOAD_URL}），\n"
            "或设置环境变量 INNO_ISCC 指向 ISCC.exe 后重试。"
        )

    print(f"[编译] ISCC: {iscc}")
    print(f"[编译] 输入: {SETUP_ISS}")
    print(f"[编译] 打包产物: {exe_path}")

    cmd = [
        iscc,
        f"/DAppName={PRODUCT_NAME}",                 # 产品名单一来源
        f"/DAppVersion={VERSION}",
        f"/DAppExeName={PRODUCT_NAME}.exe",
        SETUP_ISS,
    ]
    result = subprocess.run(cmd, cwd=PROJECT_ROOT)
    if result.returncode != 0:
        fail("Inno Setup 编译失败，请检查上方日志。")

    out = os.path.join(DIST_DIR, "installer", f"{PRODUCT_NAME}_Setup_{VERSION}.exe")
    if not os.path.exists(out):
        fail(f"编译结束但未找到产物: {out}")
    print(f"\n[完成] 安装程序: {out}")


if __name__ == "__main__":
    main()
