# -*- coding: utf-8 -*-
"""freedesktop Trash 后端测试（隔离到临时 XDG_DATA_HOME，不触碰真实回收站）。"""

import os
import re
import sys
import tempfile
import time
import unittest
from unittest import mock
from urllib.parse import unquote

sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "src"))

from luotianyi_pet import trash


class TrashTest(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.root = self._tmp.name
        self.data_home = os.path.join(self.root, "data")
        self.home = os.path.join(self.root, "home")
        os.makedirs(self.home)
        self._env = mock.patch.dict(os.environ, {
            "XDG_DATA_HOME": self.data_home,
            "HOME": self.home,
        })
        self._env.start()
        self.addCleanup(self._env.stop)
        self.addCleanup(self._tmp.cleanup)
        self.home_trash = trash.home_trash_dir()
        # 只测试家庭回收站，避免扫描宿主机上真实的其他挂载点回收站
        self._dirs = mock.patch.object(
            trash, "trash_directories", side_effect=lambda: [trash.home_trash_dir()]
        )
        self._dirs.start()
        self.addCleanup(self._dirs.stop)

    def _make_file(self, name, content="hello"):
        path = os.path.join(self.root, name)
        os.makedirs(os.path.dirname(path), exist_ok=True)
        with open(path, "w", encoding="utf-8") as f:
            f.write(content)
        return path

    def test_move_file_writes_trashinfo_and_counts(self):
        src = self._make_file("hello world #1.txt")
        failed = trash.move_to_trash([src])
        self.assertEqual(failed, [])
        self.assertFalse(os.path.exists(src))

        self.assertEqual(trash.count_trash_items(), 1)
        items = trash.list_trash_items()
        self.assertEqual(items, [os.path.join(self.home_trash, "files", "hello world #1.txt")])

        info_path = os.path.join(self.home_trash, "info", "hello world #1.txt.trashinfo")
        with open(info_path, "r", encoding="utf-8") as f:
            lines = dict(
                line.split("=", 1) for line in f.read().splitlines()
                if "=" in line and not line.startswith("[")
            )
        self.assertEqual(unquote(lines["Path"]), src)
        self.assertRegex(lines["DeletionDate"], r"^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}$")

    def test_name_collision_appends_counter(self):
        a = self._make_file("a/x.txt", "a")
        b = self._make_file("b/x.txt", "b")
        self.assertEqual(trash.move_to_trash([a, b]), [])
        files_dir = os.path.join(self.home_trash, "files")
        self.assertEqual(sorted(os.listdir(files_dir)), ["x.1.txt", "x.txt"])
        # 同名冲突时第一条保持原名，第二条追加 .1
        with open(os.path.join(files_dir, "x.txt"), "r", encoding="utf-8") as f:
            self.assertEqual(f.read(), "a")
        with open(os.path.join(files_dir, "x.1.txt"), "r", encoding="utf-8") as f:
            self.assertEqual(f.read(), "b")
        self.assertEqual(trash.count_trash_items(), 2)

    def test_directory_delete_removes_info_and_readonly_content(self):
        folder = os.path.join(self.root, "folder with space")
        os.makedirs(os.path.join(folder, "sub"))
        with open(os.path.join(folder, "sub", "ro.txt"), "w", encoding="utf-8") as f:
            f.write("x")
        os.chmod(os.path.join(folder, "sub", "ro.txt"), 0o400)
        os.chmod(os.path.join(folder, "sub"), 0o500)

        self.assertEqual(trash.move_to_trash([folder]), [])
        self.assertEqual(trash.count_trash_items(), 1)
        item = trash.list_trash_items()[0]
        trash.permanently_delete_item(item)
        self.assertFalse(os.path.exists(item))
        self.assertFalse(os.path.exists(os.path.join(self.home_trash, "info", "folder with space.trashinfo")))
        self.assertEqual(trash.count_trash_items(), 0)

    def test_percent_and_special_chars_roundtrip(self):
        src = self._make_file("a b%c#d?e.txt")
        self.assertEqual(trash.move_to_trash([src]), [])
        info_path = os.path.join(self.home_trash, "info", "a b%c#d?e.txt.trashinfo")
        with open(info_path, "r", encoding="utf-8") as f:
            path_line = next(line for line in f if line.startswith("Path="))
        self.assertEqual(unquote(path_line.split("=", 1)[1].strip()), src)

    def test_refuse_moving_trash_itself(self):
        trash._ensure_trash_dir(self.home_trash)
        src = self._make_file(os.path.join("data", "Trash", "files", "x.txt"))
        failed = trash.move_to_trash([src])
        self.assertEqual(failed, [src])
        self.assertTrue(os.path.exists(src))

    def test_missing_path_reported_as_failure(self):
        missing = os.path.join(self.root, "does-not-exist")
        self.assertEqual(trash.move_to_trash([missing]), [missing])

    def test_symlink_moved_as_link_and_deleted(self):
        target = self._make_file("target.txt")
        link = os.path.join(self.root, "link.txt")
        os.symlink(target, link)
        self.assertEqual(trash.move_to_trash([link]), [])
        self.assertTrue(os.path.islink(trash.list_trash_items()[0]))
        trash.permanently_delete_item(trash.list_trash_items()[0])
        self.assertEqual(trash.count_trash_items(), 0)

    def test_deletion_date_is_local_now(self):
        src = self._make_file("dated.txt")
        before = time.localtime()
        trash.move_to_trash([src])
        info_path = os.path.join(self.home_trash, "info", "dated.txt.trashinfo")
        with open(info_path, "r", encoding="utf-8") as f:
            content = f.read()
        match = re.search(r"DeletionDate=(\d{4})-(\d{2})-(\d{2})T(\d{2}):(\d{2}):(\d{2})", content)
        self.assertIsNotNone(match)
        values = tuple(int(x) for x in match.groups())
        self.assertEqual(values[:3], (before.tm_year, before.tm_mon, before.tm_mday))


if __name__ == "__main__":
    unittest.main()
