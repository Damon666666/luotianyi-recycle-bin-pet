# -*- coding: utf-8 -*-
"""X11 全局快捷键真实抓取/冲突/回调测试。

需要可访问的 X11 显示（Xorg 或 XWayland）。默认跳过，运行方式：
    PET_X11_TESTS=1 QT_QPA_PLATFORM=xcb DISPLAY=:0 XAUTHORITY=... python3 -m unittest tests.test_hotkey_x11
"""

import os
import sys
import time
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "src"))

RUN = os.environ.get("PET_X11_TESTS") == "1"
if RUN:
    os.environ.setdefault("QT_QPA_PLATFORM", "xcb")


@unittest.skipUnless(RUN, "set PET_X11_TESTS=1 且在 X11 显示下运行")
class HotkeyX11Test(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        # 模拟纯 X11 会话：当前真实会话可能是 Wayland（XWayland 下不可全局抓键），
        # 此测试专门验证 X11 后端本身。
        os.environ.pop("WAYLAND_DISPLAY", None)
        os.environ.pop("XDG_SESSION_TYPE", None)
        from PyQt5.QtWidgets import QApplication
        cls.app = QApplication.instance() or QApplication([])
        from luotianyi_pet import hotkey
        cls.hotkey = hotkey

    def test_register_conflict_and_callback(self):
        # 用 Ctrl+Alt+J 而非 Ctrl+Alt+F1~F12：后者在 X11 中通常被服务器保留给虚拟终端切换，
        # 即使 XGrabKey 成功也不会到达客户端。
        calls = []
        manager = self.hotkey.GlobalHotkeyManager(lambda: calls.append(1))
        self.assertTrue(manager.supported, manager.unsupported_reason)
        ok, err = manager.replace("Ctrl+Alt+J")
        self.assertTrue(ok, err)

        other = self.hotkey.GlobalHotkeyManager(lambda: None)
        ok2, err2 = other.replace("Ctrl+Alt+J")
        self.assertFalse(ok2)
        self.assertIn("BadAccess", err2)
        self.assertFalse(other.registered)

        # 用 XTEST 注入 Ctrl+Alt+J，验证回调确实触发且抓取生效
        try:
            from Xlib import X, XK, display
            from Xlib.ext import xtest
        except ImportError:
            manager.clear()
            self.skipTest("python-xlib 未安装，跳过按键注入验证")
        d = display.Display()
        if not d.query_extension("XTEST"):
            manager.clear()
            self.skipTest("X 服务器无 XTEST 扩展")
        # 部分 XWayland 会话会忽略 XTEST 合成输入（扩展存在但指针/按键不动）：
        # 先用指针移动探测合成输入是否真正生效，否则只验证注册与冲突检测。
        root = d.screen().root
        pointer = root.query_pointer()
        before = pointer.root_x
        xtest.fake_input(d, X.MotionNotify, x=before + 20, y=pointer.root_y)
        d.sync()
        time.sleep(0.1)
        if root.query_pointer().root_x == before:
            manager.clear()
            other.clear()
            self.skipTest("当前 X 服务器忽略 XTEST 合成输入（如部分 XWayland），无法验证按键回调")

        for name, down in (("Control_L", True), ("Alt_L", True), ("j", True),
                           ("j", False), ("Alt_L", False), ("Control_L", False)):
            keycode = d.keysym_to_keycode(XK.string_to_keysym(name))
            xtest.fake_input(d, X.KeyPress if down else X.KeyRelease, keycode)
            d.sync()
            time.sleep(0.01)

        deadline = time.time() + 2.0
        while time.time() < deadline and not calls:
            self.app.processEvents()
            time.sleep(0.01)
        manager.clear()
        other.clear()
        self.assertTrue(calls, "XTEST 注入的 Ctrl+Alt+J 未触发全局快捷键回调")


if __name__ == "__main__":
    unittest.main()
