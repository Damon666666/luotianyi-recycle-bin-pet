# -*- coding: utf-8 -*-
"""
跨平台回收站后端。

- Windows：沿用原实现的 Shell API
  （SHGetSpecialFolderPathW 定位回收站，SHFileOperationW 移入，$R/$I 文件删除）。
- Linux：按 freedesktop.org Trash 规范实现，不依赖第三方库：
  · 家庭回收站：$XDG_DATA_HOME/Trash（默认 ~/.local/share/Trash）；
  · 其他挂载点：$topdir/.Trash-$uid（其次 $topdir/.Trash/$uid），不可用时回退家庭回收站；
  · 移入回收站时写入 info/<name>.trashinfo（Path + DeletionDate），再移动文件；
  · 清空回收站逐项永久删除 files/ 下的项目及其 .trashinfo 元数据。

对外接口（两个平台一致）：
    list_trash_items()、count_trash_items()、move_to_trash(paths)、
    permanently_delete_item(item_path)、open_trash()
"""

import errno
import os
import shutil
import stat
import subprocess
import sys
from datetime import datetime
from urllib.parse import quote

IS_WINDOWS = sys.platform.startswith("win")

if IS_WINDOWS:
    import ctypes
    from ctypes import wintypes

    CSIDL_BITBUCKET = 0x000A

    class SHFILEOPSTRUCTW(ctypes.Structure):
        _fields_ = [
            ("hwnd", wintypes.HWND),
            ("wFunc", ctypes.c_uint),
            ("pFrom", ctypes.c_wchar_p),
            ("pTo", ctypes.c_wchar_p),
            ("fFlags", ctypes.c_ushort),
            ("fAnyOperationsAborted", wintypes.BOOL),
            ("hNameMappings", ctypes.c_void_p),
            ("lpszProgressTitle", ctypes.c_wchar_p),
        ]

    def _get_recycle_bin_root():
        buf = ctypes.create_unicode_buffer(260)
        result = ctypes.windll.shell32.SHGetSpecialFolderPathW(
            None, buf, CSIDL_BITBUCKET, False
        )
        if result and buf.value:
            return buf.value
        return r"C:\$Recycle.Bin"

    def list_trash_items():
        root = _get_recycle_bin_root()
        items = []
        if not os.path.isdir(root):
            return items
        try:
            for entry in os.listdir(root):
                subdir = os.path.join(root, entry)
                if not os.path.isdir(subdir):
                    continue
                try:
                    for item_name in os.listdir(subdir):
                        if item_name.startswith("$R"):
                            items.append(os.path.join(subdir, item_name))
                except PermissionError:
                    continue
        except OSError as e:
            print(f"扫描回收站出错: {e}")
        return items

    def count_trash_items():
        return len(list_trash_items())

    def move_to_trash(paths):
        """请求 Windows Shell 将路径移入回收站；返回失败路径列表。"""
        if not paths:
            return []
        FO_DELETE = 3
        FOF_ALLOWUNDO = 0x40
        FOF_NOCONFIRMATION = 0x10
        FOF_SILENT = 0x4
        FOF_NOERRORUI = 0x400
        p_from = "\0".join(paths) + "\0\0"
        op = SHFILEOPSTRUCTW()
        op.hwnd = None
        op.wFunc = FO_DELETE
        op.pFrom = p_from
        op.pTo = None
        op.fFlags = FOF_ALLOWUNDO | FOF_NOCONFIRMATION | FOF_SILENT | FOF_NOERRORUI
        op.fAnyOperationsAborted = False
        op.hNameMappings = None
        op.lpszProgressTitle = None
        code = ctypes.windll.shell32.SHFileOperationW(ctypes.byref(op))
        if code != 0 or op.fAnyOperationsAborted:
            print(f"移入回收站失败（代码 {code}）")
            return list(paths)
        return []

    def permanently_delete_item(item_path):
        """永久删除回收站中的 $R 项目及其 $I 元数据。"""
        try:
            os.chmod(item_path, stat.S_IWRITE | stat.S_IREAD)
        except OSError:
            pass
        try:
            if os.path.isdir(item_path):
                shutil.rmtree(item_path, onerror=lambda func, path, exc_info: (
                    os.chmod(path, stat.S_IWRITE), func(path)
                ))
            else:
                os.remove(item_path)
        except Exception as e:
            print(f"删除失败: {item_path}, 错误: {e}")
        info_path = item_path.replace("$R", "$I", 1)
        try:
            if os.path.exists(info_path):
                if os.path.isdir(info_path):
                    shutil.rmtree(info_path, onerror=lambda func, path, exc_info: (
                        os.chmod(path, stat.S_IWRITE), func(path)
                    ))
                else:
                    os.remove(info_path)
        except Exception as e:
            print(f"删除元数据失败: {info_path}, 错误: {e}")

    def open_trash():
        """打开 Windows 回收站。"""
        try:
            subprocess.Popen(["explorer", "shell:RecycleBinFolder"])
            return True
        except OSError:
            try:
                os.startfile("::{645FF040-5081-101B-9F08-00AA002F954E}")
                return True
            except OSError:
                return False

else:
    # ---------- freedesktop.org Trash 规范实现（Linux / *BSD / macOS 通用） ----------

    def _xdg_dir(env_name, default):
        """读取 XDG 目录变量；非绝对路径按规范视为未设置。"""
        value = os.environ.get(env_name)
        if value and os.path.isabs(value):
            return value
        return default

    def home_trash_dir():
        """家庭回收站目录：$XDG_DATA_HOME/Trash。"""
        data_home = _xdg_dir(
            "XDG_DATA_HOME",
            os.path.join(os.path.expanduser("~"), ".local", "share"),
        )
        return os.path.join(data_home, "Trash")

    def _unescape_mountinfo(raw):
        """解码 /proc/self/mountinfo 路径中的八进制转义（\\040 等）。"""
        for escaped, plain in (
            ("\\040", " "), ("\\011", "\t"), ("\\012", "\n"), ("\\134", "\\"),
        ):
            raw = raw.replace(escaped, plain)
        return raw

    def _mount_points():
        """枚举当前挂载点（/proc/self/mountinfo）；其它平台返回空列表。"""
        points = []
        try:
            with open("/proc/self/mountinfo", "r", encoding="utf-8",
                      errors="surrogateescape") as f:
                for line in f:
                    fields = line.split()
                    if len(fields) >= 5:
                        points.append(_unescape_mountinfo(fields[4]))
        except OSError:
            pass
        return points

    def _mount_point_for(path):
        """返回 path 所属挂载点（向上查找 ismount）。"""
        path = os.path.abspath(path)
        while not os.path.ismount(path):
            parent = os.path.dirname(path)
            if parent == path:
                break
            path = parent
        return path

    def _ensure_trash_dir(trash_dir):
        """确保回收站目录的 files/ 与 info/ 存在（权限 0700）。"""
        try:
            os.makedirs(trash_dir, mode=0o700, exist_ok=True)
            os.makedirs(os.path.join(trash_dir, "files"), mode=0o700, exist_ok=True)
            os.makedirs(os.path.join(trash_dir, "info"), mode=0o700, exist_ok=True)
            return True
        except OSError:
            return False

    def _trash_for_path(abs_path):
        """为待删除文件选择回收站目录。

        返回 (trash_dir, path_is_absolute, mount_point)：
        - 家庭回收站：Path 写绝对路径（path_is_absolute=True）；
        - $topdir/.Trash-$uid：Path 写相对挂载点的路径。
        """
        home = home_trash_dir()
        try:
            file_dev = os.lstat(abs_path).st_dev
            home_dev = os.stat(os.path.dirname(home)).st_dev
        except OSError:
            return home, True, None

        if file_dev == home_dev:
            return home, True, None

        mount = _mount_point_for(abs_path)
        for candidate in (
            os.path.join(mount, f".Trash-{os.getuid()}"),
            os.path.join(mount, ".Trash", str(os.getuid())),
        ):
            if _ensure_trash_dir(candidate):
                return candidate, False, mount
        # 规范要求挂载点不可用时回退家庭回收站（跨设备移动会退化为复制+删除）
        return home, True, None

    def trash_directories():
        """当前可用的全部回收站目录（家庭回收站 + 各挂载点回收站）。"""
        dirs = []
        seen = set()

        def add(trash_dir):
            files_dir = os.path.join(trash_dir, "files")
            if not os.path.isdir(files_dir):
                return
            try:
                key = os.path.realpath(trash_dir)
            except OSError:
                key = trash_dir
            if key in seen:
                return
            seen.add(key)
            dirs.append(trash_dir)

        add(home_trash_dir())
        uid = str(os.getuid())
        for mount in _mount_points():
            add(os.path.join(mount, f".Trash-{os.getuid()}"))
            add(os.path.join(mount, ".Trash", uid))
        return dirs

    def list_trash_items():
        """列出所有回收站 files/ 下的项目（含文件夹），返回绝对路径列表。"""
        items = []
        for trash_dir in trash_directories():
            files_dir = os.path.join(trash_dir, "files")
            try:
                names = os.listdir(files_dir)
            except OSError:
                continue
            for name in sorted(names):
                items.append(os.path.join(files_dir, name))
        return items

    def count_trash_items():
        return len(list_trash_items())

    def _unique_trash_name(files_dir, info_dir, name):
        """处理同名冲突：保留原文件名，冲突时追加 .1 / .2 …"""
        if name in ("", ".", ".."):
            name = "item"
        stem, ext = os.path.splitext(name)
        candidate = name
        counter = 1
        while (os.path.lexists(os.path.join(files_dir, candidate))
               or os.path.exists(os.path.join(info_dir, candidate + ".trashinfo"))):
            candidate = f"{stem}.{counter}{ext}"
            counter += 1
        return candidate

    def _write_trashinfo(info_path, original_path, absolute,
                         mount_point=None):
        """原子写入 .trashinfo（先写临时文件再 rename）。"""
        if absolute or not mount_point:
            path_value = original_path
        else:
            try:
                path_value = os.path.relpath(original_path, mount_point)
            except ValueError:
                path_value = original_path
        deletion_date = datetime.now().strftime("%Y-%m-%dT%H:%M:%S")
        content = (
            "[Trash Info]\n"
            f"Path={quote(path_value, safe='/')}\n"
            f"DeletionDate={deletion_date}\n"
        )
        tmp_path = info_path + ".tmp"
        with open(tmp_path, "w", encoding="utf-8") as f:
            f.write(content)
        os.replace(tmp_path, info_path)

    def _is_inside_trash(abs_path):
        """防止把回收站目录自身（或用户主目录等）移入回收站造成灾难。"""
        home = os.path.realpath(home_trash_dir())
        real = os.path.realpath(abs_path)
        if real == home or real.startswith(home + os.sep):
            return True
        for trash_dir in trash_directories():
            real_trash = os.path.realpath(trash_dir)
            if real == real_trash or real.startswith(real_trash + os.sep):
                return True
        return False

    def _move_one(abs_path):
        if abs_path == os.path.sep:
            raise ValueError("不能移动根目录")
        if _is_inside_trash(abs_path):
            raise ValueError("不能把回收站自身移入回收站")
        trash_dir, absolute, mount = _trash_for_path(abs_path)
        if not _ensure_trash_dir(trash_dir):
            trash_dir, absolute, mount = home_trash_dir(), True, None
            if not _ensure_trash_dir(trash_dir):
                raise OSError(f"无法创建回收站目录: {trash_dir}")

        files_dir = os.path.join(trash_dir, "files")
        info_dir = os.path.join(trash_dir, "info")
        name = os.path.basename(abs_path.rstrip(os.sep)) or "item"
        target_name = _unique_trash_name(files_dir, info_dir, name)
        target = os.path.join(files_dir, target_name)
        info_path = os.path.join(info_dir, target_name + ".trashinfo")

        _write_trashinfo(info_path, abs_path, absolute, mount)
        try:
            try:
                os.rename(abs_path, target)
            except OSError as e:
                if e.errno == errno.EXDEV:
                    shutil.move(abs_path, target)
                else:
                    raise
        except BaseException:
            # 未成功移入时清理元数据；若目标已存在（边界失败）则保留，避免误删
            if not os.path.lexists(target):
                try:
                    os.remove(info_path)
                except OSError:
                    pass
            raise
        return target

    def move_to_trash(paths):
        """按 freedesktop Trash 规范移入回收站；返回失败路径列表。"""
        failed = []
        for path in paths or []:
            abs_path = os.path.abspath(path)
            if not os.path.lexists(abs_path):
                print(f"移入回收站失败（不存在）: {abs_path}")
                failed.append(path)
                continue
            try:
                _move_one(abs_path)
            except Exception as e:
                print(f"移入回收站失败: {abs_path}, 错误: {e}")
                failed.append(path)
        return failed

    def _remove_tree(path):
        """删除目录，遇权限问题时放宽目标与父目录权限后重试。"""
        def _relax(func, target, exc):
            for candidate in (target, os.path.dirname(target)):
                try:
                    os.chmod(candidate, 0o700)
                except OSError:
                    pass
            try:
                func(target)
            except OSError as e:
                print(f"删除失败: {target}, 错误: {e}")

        try:
            shutil.rmtree(path, onexc=_relax)
        except TypeError:   # Python < 3.12 没有 onexc
            shutil.rmtree(path, onerror=_relax)
        except OSError as e:
            print(f"删除目录失败: {path}, 错误: {e}")

    def permanently_delete_item(item_path):
        """永久删除回收站 files/ 下的项目及其 info/ 下对应元数据。"""
        item_path = os.path.abspath(item_path)
        trash_dir = os.path.dirname(os.path.dirname(item_path))
        if os.path.basename(os.path.dirname(item_path)) != "files":
            print(f"拒绝删除：不是回收站项目 {item_path}")
            return
        try:
            if os.path.islink(item_path) or not os.path.isdir(item_path):
                os.remove(item_path)
            else:
                _remove_tree(item_path)
        except Exception as e:
            print(f"删除失败: {item_path}, 错误: {e}")
        info_path = os.path.join(
            trash_dir, "info", os.path.basename(item_path) + ".trashinfo"
        )
        try:
            if os.path.lexists(info_path):
                os.remove(info_path)
        except Exception as e:
            print(f"删除元数据失败: {info_path}, 错误: {e}")

    def open_trash():
        """用系统文件管理器打开回收站（优先 trash:// 虚拟目录）。"""
        commands = []
        if shutil.which("gio"):
            commands.append(["gio", "open", "trash:///"])
        if shutil.which("xdg-open"):
            commands.append(["xdg-open", "trash:///"])
        files_dir = os.path.join(home_trash_dir(), "files")
        if os.path.isdir(files_dir) and shutil.which("xdg-open"):
            commands.append(["xdg-open", files_dir])
        for cmd in commands:
            try:
                subprocess.Popen(
                    cmd, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                    start_new_session=True,
                )
                return True
            except OSError as e:
                print(f"打开回收站失败（{cmd[0]}）: {e}")
        return False
