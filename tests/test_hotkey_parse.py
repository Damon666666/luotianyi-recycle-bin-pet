# -*- coding: utf-8 -*-
"""快捷键文本解析（平台无关部分）测试。"""

import os
import sys
import unittest
from unittest import mock

sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "src"))

from luotianyi_pet import hotkey


class HotkeyParseTest(unittest.TestCase):
    def test_valid_combinations(self):
        mods, key = hotkey.parse_hotkey_text("Ctrl+Alt+T")
        self.assertIsNotNone(mods)
        self.assertEqual(key, "T")
        mods, key = hotkey.parse_hotkey_text("shift+meta+f1")
        self.assertIsNotNone(mods)
        self.assertEqual(key, "F1")
        mods, key = hotkey.parse_hotkey_text("Ctrl+Ctrl+9")
        self.assertIsNotNone(mods)
        self.assertEqual(key, "9")
        mods, key = hotkey.parse_hotkey_text("Super+Alt+F24")
        self.assertIsNotNone(mods)
        self.assertEqual(key, "F24")

    def test_invalid_combinations(self):
        for text in ["", "T", "Ctrl+Shift", "Ctrl+F25", "Ctrl+Space", "Ctrl+Alt+回车", "Ctrl+Alt+A+B"]:
            mods, reason = hotkey.parse_hotkey_text(text)
            self.assertIsNone(mods, text)
            self.assertTrue(reason, text)

    @unittest.skipIf(sys.platform.startswith("win"), "Wayland 会话检测仅适用于类 Unix")
    def test_wayland_session_hotkey_support_disabled(self):
        env = {"QT_QPA_PLATFORM": "wayland", "WAYLAND_DISPLAY": "wayland-1",
               "XDG_SESSION_TYPE": "wayland"}
        with mock.patch.dict(os.environ, env, clear=False):
            supported, reason = hotkey.hotkey_support()
        self.assertFalse(supported)
        self.assertIn("Wayland", reason)

    @unittest.skipIf(sys.platform.startswith("win"), "X11 会话检测仅适用于类 Unix")
    def test_xwayland_session_is_not_globally_capturable(self):
        if hotkey._load_x11() is None:
            self.skipTest("libX11 不可用")
        env = {"QT_QPA_PLATFORM": "xcb", "WAYLAND_DISPLAY": "wayland-1",
               "XDG_SESSION_TYPE": "wayland", "DISPLAY": ":0"}
        with mock.patch.dict(os.environ, env, clear=False):
            supported, reason = hotkey.hotkey_support()
        self.assertFalse(supported)
        self.assertIn("XWayland", reason)


if __name__ == "__main__":
    unittest.main()
