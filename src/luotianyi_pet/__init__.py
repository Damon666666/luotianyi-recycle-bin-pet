# -*- coding: utf-8 -*-
"""洛天依主题美化回收站 —— Windows / Linux 桌面宠物应用包（Linux 移植版）。

入口（等价）：
    python 回收站.py               # 项目根目录（保持原启动方式）
    python -m src.luotianyi_pet    # 包方式

产品名与版本号的单一来源见 appinfo.py。
"""
from .appinfo import PRODUCT_NAME, VERSION

__all__ = ["PRODUCT_NAME", "VERSION"]
