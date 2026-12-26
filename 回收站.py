# -*- coding: utf-8 -*-
"""开发入口（保持原启动方式）：python 回收站.py

实际逻辑位于 src/luotianyi_pet/ 包内；本文件仅作为稳定入口。
打包脚本（scripts/build_exe.py、scripts/build_linux.py）也以本文件为 PyInstaller 入口。
"""
from src.luotianyi_pet.main_window import main

if __name__ == "__main__":
    main()
