# -*- coding: utf-8 -*-
"""统一资源路径解析与用户配置目录（兼容开发环境与 PyInstaller 打包环境）。

- 开发环境：资源位于项目根目录 resources/ 下；
- 打包环境：资源由 PyInstaller --add-data 打进解包目录（onedir 的 _internal、
  onefile 的临时解包目录，即 sys._MEIPASS），不依赖任何硬编码相对路径；
- 用户配置：Windows 写入 %APPDATA%\\<产品名>\\pet_config.json；
  Linux 按 XDG 规范写入 $XDG_CONFIG_HOME/<产品名>/pet_config.json
  （默认 ~/.config/<产品名>/pet_config.json）。启动时自动创建，
  安装目录与可执行文件旁只放只读文件，不写任何用户数据。
"""

import os
import sys

from PyQt5.QtGui import QIcon

from .appinfo import PRODUCT_NAME

# 项目根目录 = src/luotianyi_pet/paths.py 上溯三级
_PROJECT_ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))


def project_root():
    """项目根目录（开发环境）。"""
    return _PROJECT_ROOT


def resource_path(*parts):
    """解析项目资源路径：开发环境基于项目根目录，打包后基于 PyInstaller 解包目录。"""
    if getattr(sys, "frozen", False):
        base = getattr(sys, "_MEIPASS", os.path.dirname(sys.executable))
    else:
        base = _PROJECT_ROOT
    return os.path.join(base, *parts)


# ---------- 图片资源（统一路径来源，桌面 / 托盘 / 设置页 / 打包共用） ----------
RESOURCES_DIR = resource_path("resources")
IMAGE_DEFAULT = os.path.join(RESOURCES_DIR, "image0.png")
IMAGE_ANIM_PATHS = [os.path.join(RESOURCES_DIR, f"Image{i}.png") for i in range(1, 7)]
IMAGE_LONG_FRONT = os.path.join(RESOURCES_DIR, "long_front.png")
IMAGE_LONG_BACK = os.path.join(RESOURCES_DIR, "long_back.png")
IMAGE_BAO = os.path.join(RESOURCES_DIR, "bao.png")
IMAGE_ICON = os.path.join(RESOURCES_DIR, "bao.ico")   # 窗口/托盘/设置页/快捷方式/卸载条目统一图标

# ---------- 用户配置目录（产品名命名，跨平台） ----------
def _config_base_dir():
    """Windows: %APPDATA%；Linux/其他: $XDG_CONFIG_HOME（默认 ~/.config）。"""
    if sys.platform.startswith("win"):
        return os.environ.get("APPDATA") or os.path.expanduser("~")
    config_home = os.environ.get("XDG_CONFIG_HOME")
    if not config_home or not os.path.isabs(config_home):
        config_home = os.path.join(os.path.expanduser("~"), ".config")
    return config_home


CONFIG_DIR = os.path.join(_config_base_dir(), PRODUCT_NAME)
CONFIG_FILE = os.path.join(CONFIG_DIR, "pet_config.json")

_icon_cache = None


def ensure_config_dir():
    """创建（幂等）并返回用户配置目录。"""
    os.makedirs(CONFIG_DIR, exist_ok=True)
    return CONFIG_DIR


def load_app_icon():
    """加载 bao.ico 作为统一应用图标（窗口、托盘、设置页、浮层共用）。"""
    global _icon_cache
    if _icon_cache is None:
        _icon_cache = QIcon(IMAGE_ICON)
        if _icon_cache.isNull():
            # Qt 在部分平台/主题下可能无法解码 ICO，回退到 PNG
            _icon_cache = QIcon(IMAGE_BAO)
        if _icon_cache.isNull():
            print(f"警告：应用图标无效或缺失: {IMAGE_ICON}")
    return _icon_cache
