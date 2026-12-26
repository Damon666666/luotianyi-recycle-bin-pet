# -*- coding: utf-8 -*-
"""XDG autostart .desktop 生成与开关测试。"""

import os
import sys
import tempfile
import unittest
from unittest import mock

sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "src"))

from luotianyi_pet import autostart


class AutostartTest(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.root = self._tmp.name
        self._env = mock.patch.dict(os.environ, {
            "XDG_CONFIG_HOME": os.path.join(self.root, "config"),
        })
        self._env.start()
        self.addCleanup(self._env.stop)
        self.addCleanup(self._tmp.cleanup)
        self.icon = os.path.join(self.root, "bao.png")
        with open(self.icon, "wb") as f:
            f.write(b"png")
        self.manager = autostart.AutostartManager(
            "洛天依主题美化回收站", "RecyclePet", self.icon
        )
        self.desktop_path = os.path.join(
            autostart.linux_autostart_dir(), autostart.LINUX_DESKTOP_ID
        )

    def test_desktop_quote_escapes(self):
        self.assertEqual(autostart._desktop_quote("/a b/c"), '"/a b/c"')
        self.assertEqual(autostart._desktop_quote('a"b\\c$d`e%f'),
                         '"a\\"b\\\\c\\$d\\`e%%f"')

    def test_enable_disable_roundtrip(self):
        self.assertFalse(self.manager.is_enabled())
        self.assertTrue(self.manager.enable())
        self.assertTrue(os.path.exists(self.desktop_path))
        self.assertTrue(self.manager.is_enabled())
        with open(self.desktop_path, "r", encoding="utf-8") as f:
            content = f.read()
        self.assertIn("[Desktop Entry]", content)
        self.assertIn(f"Exec={autostart.startup_command()}", content)
        self.assertIn("Name=洛天依主题美化回收站", content)
        self.assertIn(f"Icon={self.icon}", content)
        self.assertTrue(self.manager.disable())
        self.assertFalse(os.path.exists(self.desktop_path))
        self.assertFalse(self.manager.is_enabled())
        self.assertTrue(self.manager.disable())   # 幂等

    def test_stale_entry_reported_disabled_until_reenabled(self):
        self.assertTrue(self.manager.enable())
        with open(self.desktop_path, "w", encoding="utf-8") as f:
            f.write("[Desktop Entry]\nExec=/old/path/pet\n")
        self.assertFalse(self.manager.is_enabled())
        self.assertTrue(self.manager.enable())
        self.assertTrue(self.manager.is_enabled())

    def test_migrate_legacy_desktop(self):
        os.makedirs(autostart.linux_autostart_dir(), exist_ok=True)
        legacy = os.path.join(
            autostart.linux_autostart_dir(), autostart.LINUX_LEGACY_DESKTOP_ID
        )
        with open(legacy, "w", encoding="utf-8") as f:
            f.write("[Desktop Entry]\nExec=old\n")
        self.manager.migrate_legacy()
        self.assertFalse(os.path.exists(legacy))
        self.assertTrue(self.manager.is_enabled())


if __name__ == "__main__":
    unittest.main()
