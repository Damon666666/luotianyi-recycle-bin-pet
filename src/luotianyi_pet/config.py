# -*- coding: utf-8 -*-
"""
集中配置模块：
- 渲染常量与可调参数默认值（原 回收站.py 模块级常量原样迁移，值未改动）
- 统一 Config 对象与持久化

用户配置文件位于 %APPDATA%\\<产品名>\\pet_config.json（Windows）或
$XDG_CONFIG_HOME/<产品名>/pet_config.json（Linux，默认 ~/.config，见 paths.py），
开发环境与打包环境行为一致；安装目录只放只读的默认配置示例
（config/config.example.json，运行时不读取）。

旧版迁移：
- v1 格式配置（scale 为层缩放系数、分组存起止层）按版本标记自动换算；
- 旧脚本目录 / exe 旁的 pet_config.json 首次运行时自动复制到用户配置目录。
"""

import json
import os
import shutil
import sys
from dataclasses import asdict, dataclass, field

from .paths import CONFIG_DIR, CONFIG_FILE, ensure_config_dir, project_root

# ---------- 叠放渲染常量（原模块级常量，值未改动） ----------
MAX_BAO_PER_LAYER = 4        # 每层最多文件数；叠放总层数 = ceil(文件数 / 4)
BASE_LAYER_DISTANCE = 60     # 相邻层中心距离（未缩放，绘制时 × 基准层缩放）
LEFT_PAD = 10                # 原程序保留、未实际使用

# 每层元素构成：(类型, x偏移, y偏移, z序[, bao序号]) —— 原 LAYER_ELEMENTS 原样迁移。
# x/y 为图片原始像素坐标，绘制时 × 基准层缩放；z 越大越靠后（原程序按 z 逆序绘制）。
LAYER_ELEMENTS = [
    ("long_back", 0, -55, 100),
    ("bao",       0, -60, 4, 0),
    ("bao",       0, -40, 2, 1),
    ("bao",      50, -50, 3, 2),
    ("bao",     -50, -50, 3, 3),
    ("long_front", 0,  0, 0),
]

# ---------- 窗口 / 右侧区域 / 背景板（原 adjust_window_size / move_to_bottom_right / draw_background） ----------
SCREEN_MARGIN = 40             # 窗口与屏幕可用区的最小间距（原 max_width/max_height 的 40）
EDGE_GAP = 20                  # 默认右下角位置距屏幕可用区边缘的距离
RIGHT_HEIGHT_FRACTION = 3      # 右侧区域目标高 = 屏幕可用高度 // 3
LAYER_WIDTH_FRACTION = 0.3     # 层长 = 右侧区域宽 × 0.3（决定基准层缩放）
WINDOW_PADDING = 10            # 窗口在右侧区域基础上的边距（原 new_width = w + 10）

PLATE_COLOR = (255, 255, 255, 60)   # 半透明背景板颜色（原 QColor(255, 255, 255, 60)）
PLATE_RADIUS = 15                   # 背景板圆角半径

# ---------- 用户缩放（整体等比缩放，1.0× = 原有效果） ----------
SCALE_MIN = 0.5
SCALE_MAX = 2.0
SCALE_STEP = 1.1    # 滚轮一格 / ±按钮一次的缩放倍率

# ---------- 设置页校验 ----------
MAX_TOTAL_LAYERS = 200   # 派生总层数建议上限（超过仅提示，不修正用户输入）

# ---------- 窗口层级（默认置底 = 原程序行为） ----------
Z_TOP = "top"        # 置顶
Z_BOTTOM = "bottom"  # 置底

# ---------- 配置格式版本 ----------
CONFIG_VERSION = 2   # v1=旧版（scale 为层缩放系数、分组存起止层），v2=现版（scale 为整体缩放、分组只存层数）


@dataclass
class GroupConfig:
    """一组叠放层（只存用户输入）：
    layer_count = 本组层数（≥1）；anchor = 组内第 1 层中心相对窗口中心的偏移（窗口像素）。
    起止层按组顺序运行时派生（layout.derive_layer_ranges），不写入配置。"""
    layer_count: int = 3
    anchor_x: int = -160
    anchor_y: int = -30


@dataclass
class Config:
    """全部可调参数的统一配置对象。默认值取自原程序，存在用户配置文件时覆盖。"""
    group_configs: list = field(default_factory=lambda: [
        GroupConfig(3, -160, -30),   # 原第1~3层
        GroupConfig(4, 160, 10),     # 原第4~7层
        GroupConfig(2, -225, -10),   # 原第8~9层
        GroupConfig(3, 225, 60),     # 原第10~12层
        GroupConfig(4, -30, -50),    # 原第13~16层
    ])
    pet_x: int = None            # None = 未保存，使用默认右下角位置
    pet_y: int = None
    scale: float = None          # 用户整体缩放倍率；None = 未保存，使用 1.0× 基准
    background_enabled: bool = True   # 半透明背景板开关（原程序始终绘制）
    window_z_order: str = Z_BOTTOM    # 窗口层级：置顶/置底（默认置底 = 原程序行为）
    hotkey: str = ""                  # 全局快捷键可读文本（如 "Ctrl+Alt+T"）；空 = 未设置


def _migrate_legacy_config():
    """首次运行时，把旧版脚本目录（开发）或可执行文件旁（打包）的 pet_config.json
    复制到用户配置目录，保证用户既有设置不丢失。"""
    if os.path.exists(CONFIG_FILE):
        return
    if getattr(sys, "frozen", False):
        legacy = os.path.join(os.path.dirname(sys.executable), "pet_config.json")
    else:
        legacy = os.path.join(project_root(), "pet_config.json")
    if os.path.exists(legacy):
        try:
            ensure_config_dir()
            shutil.copyfile(legacy, CONFIG_FILE)
            print(f"已迁移旧配置文件: {legacy} -> {CONFIG_FILE}")
        except OSError as e:
            print(f"迁移旧配置失败: {e}")


def save_config(config):
    """把全部可调参数写入用户配置目录下的 pet_config.json。
    分组只保存用户输入（层数/锚点/组顺序），起止层在运行时派生、不落盘。"""
    data = {
        "config_version": CONFIG_VERSION,
        "group_configs": [asdict(g) for g in config.group_configs],
        "pet_x": config.pet_x,
        "pet_y": config.pet_y,
        "scale": config.scale,
        "background_enabled": config.background_enabled,
        "window_z_order": config.window_z_order,
        "hotkey": config.hotkey,
    }
    try:
        ensure_config_dir()
        with open(CONFIG_FILE, "w", encoding="utf-8") as f:
            json.dump(data, f, ensure_ascii=False, indent=2)
    except OSError as e:
        print(f"保存配置失败: {e}")


def load_config():
    """读取持久化配置；文件缺失或内容损坏时返回默认配置（默认值不变）。"""
    _migrate_legacy_config()
    config = Config()
    if not os.path.exists(CONFIG_FILE):
        return config
    try:
        with open(CONFIG_FILE, "r", encoding="utf-8") as f:
            data = json.load(f)

        groups = data.get("group_configs")
        if isinstance(groups, list):
            parsed = []
            for g in groups:
                if not isinstance(g, dict):
                    continue
                if "layer_count" in g:
                    count = int(g.get("layer_count", 1))
                elif "start_layer" in g and "end_layer" in g:
                    # 兼容 v1 配置：由旧起止层换算层数（仅迁移用）
                    count = int(g["end_layer"]) - int(g["start_layer"])
                else:
                    continue
                group = GroupConfig(
                    count,
                    int(g.get("anchor_x", 0)),
                    int(g.get("anchor_y", 0)),
                )
                if group.layer_count >= 1:
                    parsed.append(group)
            if parsed:
                config.group_configs = parsed

        if isinstance(data.get("pet_x"), (int, float)) and isinstance(data.get("pet_y"), (int, float)):
            config.pet_x = int(data["pet_x"])
            config.pet_y = int(data["pet_y"])

        scale = data.get("scale")
        if data.get("config_version", 1) >= 2:
            # v2 起 scale 为用户整体缩放倍率；超出范围的异常值视为未保存，回落 1.0× 基准
            if isinstance(scale, (int, float)) and SCALE_MIN <= scale <= SCALE_MAX:
                config.scale = float(scale)
        # v1 旧文件的 scale 是层缩放系数（如 0.579…），语义不同，直接忽略 → 1.0× 基准

        if "background_enabled" in data:
            config.background_enabled = bool(data["background_enabled"])

        z_order = data.get("window_z_order")
        if z_order in (Z_TOP, Z_BOTTOM):
            config.window_z_order = z_order

        hotkey = data.get("hotkey")
        if isinstance(hotkey, str) and hotkey.strip():
            config.hotkey = hotkey.strip()
    except (OSError, ValueError, TypeError, KeyError) as e:
        print(f"读取配置失败，使用默认值: {e}")
    return config
