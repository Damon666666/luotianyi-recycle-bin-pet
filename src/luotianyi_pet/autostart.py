# -*- coding: utf-8 -*-
"""
开机自启动管理（跨平台）。

- Windows：沿用原实现，写入 HKCU\\Software\\Microsoft\\Windows\\CurrentVersion\\Run，
  条目名 = 产品名，值为带引号的启动命令；旧条目名 RecyclePet 自动迁移。
- Linux：写入 XDG autostart 目录（$XDG_CONFIG_HOME/autostart 或
  ~/.config/autostart）下的 luotianyi-recycle-bin-pet.desktop，
  字段遵循 Desktop Entry Specification 的 Exec 引号规则。
"""

import os
import sys

from .paths import resource_path

IS_WINDOWS = sys.platform.startswith("win")

if IS_WINDOWS:
    import winreg

WINDOWS_RUN_KEY = r"Software\Microsoft\Windows\CurrentVersion\Run"
LINUX_DESKTOP_ID = "luotianyi-recycle-bin-pet.desktop"
LINUX_LEGACY_DESKTOP_ID = "RecyclePet.desktop"


def startup_argv():
    """返回开机自启动要执行的参数列表。

    打包环境直接指向可执行文件本身；开发环境使用当前解释器执行项目根目录入口。
    Windows 开发环境优先 pythonw.exe（与上游一致，不弹控制台）。
    """
    if getattr(sys, "frozen", False):
        return [sys.executable]
    python = sys.executable
    if IS_WINDOWS:
        pythonw = os.path.join(os.path.dirname(python), "pythonw.exe")
        if os.path.exists(pythonw):
            python = pythonw
    return [python, resource_path("回收站.py")]


def startup_command():
    """Windows 注册表使用的命令行字符串（与原实现格式一致）。"""
    if IS_WINDOWS:
        return " ".join(f'"{arg}"' for arg in startup_argv())
    return " ".join(_desktop_quote(arg) for arg in startup_argv())


def _desktop_quote(arg):
    """Desktop Entry Exec 引号规则：双引号包裹并转义反斜杠、引号、$、`，% 写成 %%。"""
    escaped = (
        arg.replace("\\", "\\\\")
        .replace('"', '\\"')
        .replace("`", "\\`")
        .replace("$", "\\$")
        .replace("%", "%%")
    )
    return f'"{escaped}"'


def linux_autostart_dir():
    """XDG autostart 目录（$XDG_CONFIG_HOME/autostart 或 ~/.config/autostart）。"""
    config_home = os.environ.get("XDG_CONFIG_HOME")
    if not config_home or not os.path.isabs(config_home):
        config_home = os.path.join(os.path.expanduser("~"), ".config")
    return os.path.join(config_home, "autostart")


class AutostartManager:
    """开机自启动开关（两个平台统一接口）。"""

    def __init__(self, app_name, legacy_name=None, icon_path=None):
        self.app_name = app_name
        self.legacy_name = legacy_name
        self.icon_path = icon_path

    # ---------- 平台分派 ----------
    def is_enabled(self):
        if IS_WINDOWS:
            return self._win_is_enabled()
        return self._linux_is_enabled()

    def enable(self):
        if IS_WINDOWS:
            return self._win_enable()
        return self._linux_enable()

    def disable(self):
        if IS_WINDOWS:
            return self._win_disable()
        return self._linux_disable()

    def migrate_legacy(self):
        """清理旧版自启动条目（保留开启状态）。"""
        if IS_WINDOWS:
            self._win_migrate_legacy()
        else:
            self._linux_migrate_legacy()

    # ---------- Windows 注册表 ----------
    def _win_is_enabled(self):
        try:
            key = winreg.OpenKey(
                winreg.HKEY_CURRENT_USER, WINDOWS_RUN_KEY, 0, winreg.KEY_READ
            )
            value, _ = winreg.QueryValueEx(key, self.app_name)
            winreg.CloseKey(key)
            return value == startup_command()
        except FileNotFoundError:
            return False
        except Exception:
            return False

    def _win_enable(self):
        try:
            key = winreg.OpenKey(
                winreg.HKEY_CURRENT_USER, WINDOWS_RUN_KEY, 0, winreg.KEY_SET_VALUE
            )
            winreg.SetValueEx(
                key, self.app_name, 0, winreg.REG_SZ, startup_command()
            )
            winreg.CloseKey(key)
            return True
        except Exception as e:
            print(f"添加自启动失败: {e}")
            return False

    def _win_disable(self):
        try:
            key = winreg.OpenKey(
                winreg.HKEY_CURRENT_USER, WINDOWS_RUN_KEY, 0, winreg.KEY_SET_VALUE
            )
            winreg.DeleteValue(key, self.app_name)
            winreg.CloseKey(key)
            return True
        except FileNotFoundError:
            return True
        except Exception as e:
            print(f"移除自启动失败: {e}")
            return False

    def _win_migrate_legacy(self):
        """旧版自启动条目名称迁移：RecyclePet → 产品名（保持开关状态不变）。"""
        if not self.legacy_name:
            return
        try:
            key = winreg.OpenKey(
                winreg.HKEY_CURRENT_USER, WINDOWS_RUN_KEY, 0,
                winreg.KEY_READ | winreg.KEY_SET_VALUE,
            )
            try:
                winreg.QueryValueEx(key, self.legacy_name)
            except FileNotFoundError:
                winreg.CloseKey(key)
                return
            winreg.DeleteValue(key, self.legacy_name)
            winreg.SetValueEx(
                key, self.app_name, 0, winreg.REG_SZ, startup_command()
            )
            winreg.CloseKey(key)
            print(f"已迁移开机自启动条目: {self.legacy_name} -> {self.app_name}")
        except OSError as e:
            print(f"自启动条目迁移失败: {e}")

    # ---------- Linux XDG autostart ----------
    def _linux_desktop_path(self):
        return os.path.join(linux_autostart_dir(), LINUX_DESKTOP_ID)

    def _linux_desktop_content(self):
        lines = [
            "[Desktop Entry]",
            "Type=Application",
            "Version=1.0",
            f"Name={self.app_name}",
            "Comment=洛天依主题桌面回收站宠物",
            f"Exec={startup_command()}",
            "Terminal=false",
            "X-GNOME-Autostart-enabled=true",
            "X-GNOME-Autostart-Delay=3",
            "StartupNotify=false",
        ]
        if self.icon_path and os.path.exists(self.icon_path):
            lines.append(f"Icon={self.icon_path}")
        return "\n".join(lines) + "\n"

    def _linux_is_enabled(self):
        path = self._linux_desktop_path()
        try:
            with open(path, "r", encoding="utf-8") as f:
                content = f.read()
        except OSError:
            return False
        expected_exec = f"Exec={startup_command()}"
        return any(line.strip() == expected_exec for line in content.splitlines())

    def _linux_enable(self):
        path = self._linux_desktop_path()
        try:
            os.makedirs(os.path.dirname(path), exist_ok=True)
            tmp_path = path + ".tmp"
            with open(tmp_path, "w", encoding="utf-8") as f:
                f.write(self._linux_desktop_content())
            os.chmod(tmp_path, 0o644)
            os.replace(tmp_path, path)
            return True
        except OSError as e:
            print(f"添加自启动失败: {e}")
            return False

    def _linux_disable(self):
        try:
            os.remove(self._linux_desktop_path())
            return True
        except FileNotFoundError:
            return True
        except OSError as e:
            print(f"移除自启动失败: {e}")
            return False

    def _linux_migrate_legacy(self):
        """清理旧版 .desktop 自启动条目，若旧条目存在则等价迁移到新条目。"""
        legacy_path = os.path.join(linux_autostart_dir(), LINUX_LEGACY_DESKTOP_ID)
        if not os.path.exists(legacy_path):
            return
        try:
            os.remove(legacy_path)
            if not self._linux_is_enabled():
                self._linux_enable()
            print(f"已迁移开机自启动条目: {LINUX_LEGACY_DESKTOP_ID} -> {LINUX_DESKTOP_ID}")
        except OSError as e:
            print(f"自启动条目迁移失败: {e}")
