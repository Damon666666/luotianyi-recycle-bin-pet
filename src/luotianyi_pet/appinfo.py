# -*- coding: utf-8 -*-
"""产品信息单一来源：产品名与版本号。

所有用户可见与系统级标识（窗口标题、托盘提示、托盘"关于"、设置页标题、
桌面调整浮层、安装程序、卸载条目、开机自启动条目、用户配置目录名、
可执行文件属性等）统一从此处读取，避免多处硬编码造成不一致。
"""

# 产品名称（固定需求，不得替换为占位名）
PRODUCT_NAME = "洛天依主题美化回收站"

# 版本号（发布前由_自由的山猫_确认；未指定时使用 0.1.0，README 已标注）
VERSION = "0.1.0"

# 旧版内部标识：仅用于注册表自启动条目的迁移清理，不是显示名
LEGACY_APP_NAME = "RecyclePet"

# 发布者 / 项目链接
PUBLISHER = "_自由的山猫_"
PROJECT_URL = "https://github.com/Damon666666/luotianyi-recycle-bin-pet"
COPYRIGHT = f"Copyright (c) 2026 {PUBLISHER}"
