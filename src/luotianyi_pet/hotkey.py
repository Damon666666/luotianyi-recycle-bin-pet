# -*- coding: utf-8 -*-
"""
系统级全局快捷键（Win32 RegisterHotKey + Qt 原生事件过滤器，无第三方依赖）。

方案：
- 注册：RegisterHotKey(None, HOTKEY_ID, mods, vk)（MOD_NOREPEAT 防止按住重复触发）；
- 消息：WM_HOTKEY(0x0312) → QAbstractNativeEventFilter（在任意程序中按下均生效）；
- 注销：程序退出时 UnregisterHotKey；重复设置前先注销旧键，失败时恢复旧键；
- 解析：可读文本 "Ctrl+Alt+T" ↔ (modifiers, vk)；
- 支持：修饰键 Ctrl / Alt / Shift / Win(Meta)，主键 A~Z、0~9、F1~F24。
"""

import ctypes
import re

from PyQt5.QtCore import QAbstractNativeEventFilter, QCoreApplication

MOD_ALT = 0x0001
MOD_CONTROL = 0x0002
MOD_SHIFT = 0x0004
MOD_WIN = 0x0008
MOD_NOREPEAT = 0x4000

WM_HOTKEY = 0x0312
HOTKEY_ID = 0xC001   # 本程序固定热键 ID（单热键）

# 显示顺序与名称（PortableText 中 Win 键写作 Meta）
MODIFIER_VALUES = {"Ctrl": MOD_CONTROL, "Alt": MOD_ALT, "Shift": MOD_SHIFT, "Meta": MOD_WIN}

ERROR_HOTKEY_ALREADY_REGISTERED = 1409

MIN_MAIN_KEY_HINT = "支持字母、数字与 F1~F24；至少需要一个修饰键（Ctrl/Alt/Shift/Win）"


def _vk_from_name(name):
    """主键名 → 虚拟键码；不支持返回 None。字母/数字的 VK 与 ASCII 一致。"""
    if len(name) == 1:
        ch = name.upper()
        if "A" <= ch <= "Z" or "0" <= ch <= "9":
            return ord(ch)
    match = re.match(r"^F(\d{1,2})$", name, re.IGNORECASE)
    if match:
        number = int(match.group(1))
        if 1 <= number <= 24:
            return 0x70 + number - 1
    return None


def parse_hotkey_text(text):
    """'Ctrl+Alt+T' → (mods, vk)；非法返回 (None, 原因)。"""
    if not text or not isinstance(text, str):
        return None, "快捷键为空"
    parts = [part for part in text.split("+") if part]
    if len(parts) < 2:
        return None, f"组合不合法：{MIN_MAIN_KEY_HINT}"
    mods = 0
    key_part = None
    for part in parts:
        modifier = MODIFIER_VALUES.get(part)
        if modifier is not None:
            mods |= modifier
        else:
            if key_part is not None:
                return None, f"无法识别按键: {part}"
            key_part = part
    if mods == 0:
        return None, f"组合不合法：至少需要一个修饰键（Ctrl/Alt/Shift/Win）"
    if key_part is None:
        return None, f"组合不合法：缺少主键，{MIN_MAIN_KEY_HINT}"
    vk = _vk_from_name(key_part)
    if vk is None:
        return None, f"不支持的主键: {key_part}（{MIN_MAIN_KEY_HINT}）"
    return mods, vk


class _HotkeyEventFilter(QAbstractNativeEventFilter):
    """WM_HOTKEY 原生事件过滤器：命中本程序热键 ID 时触发回调。"""

    def __init__(self, callback):
        super().__init__()
        self.callback = callback

    def nativeEventFilter(self, event_type, message):
        if event_type == b"windows_generic_MSG":
            msg = ctypes.wintypes.MSG.from_address(int(message))
            if msg.message == WM_HOTKEY and msg.wParam == HOTKEY_ID:
                self.callback()
                return True, 0
        return False, 0


class GlobalHotkeyManager:
    """全局快捷键注册/注销管理。

    - register：直接注册（启动恢复用）；
    - replace：先注销旧键再注册新键，注册失败时尽力恢复旧键并返回原因（绝不静默失败）；
    - clear：注销当前快捷键。
    """

    def __init__(self, callback):
        self.callback = callback
        self._registered = None        # 当前已注册的 (mods, vk)
        self._filter = _HotkeyEventFilter(callback)
        self._filter_installed = False
        app = QCoreApplication.instance()
        if app is not None:
            app.aboutToQuit.connect(self.clear)

    @property
    def registered(self):
        return self._registered is not None

    def register(self, text):
        """直接注册（等价于无旧键时的 replace）。"""
        return self.replace(text)

    def replace(self, text):
        """先注销旧键，再注册新键；失败恢复旧键，返回 (ok, 原因)。"""
        mods, vk = parse_hotkey_text(text)
        if mods is None:
            return False, vk   # vk 位置承载失败原因
        old = self._registered
        self._unregister()
        if not self._register(mods, vk):
            error = self._error_message()
            if old is not None:
                if self._register(*old):
                    return False, f"{error}，已保留原快捷键。"
                self._unregister()
                return False, f"{error}，且恢复原快捷键失败（快捷键现处于未设置状态）。"
            return False, error
        return True, ""

    def clear(self):
        self._unregister()

    def _register(self, mods, vk):
        ok = ctypes.windll.user32.RegisterHotKey(None, HOTKEY_ID, mods | MOD_NOREPEAT, vk)
        if not ok:
            return False
        self._registered = (mods, vk)
        app = QCoreApplication.instance()
        if app is not None and not self._filter_installed:
            app.installNativeEventFilter(self._filter)
            self._filter_installed = True
        return True

    def _unregister(self):
        if self._registered is not None:
            ctypes.windll.user32.UnregisterHotKey(None, HOTKEY_ID)
            self._registered = None
        if self._filter_installed:
            app = QCoreApplication.instance()
            if app is not None:
                app.removeNativeEventFilter(self._filter)
            self._filter_installed = False

    @staticmethod
    def _error_message():
        code = ctypes.windll.kernel32.GetLastError()
        if code == ERROR_HOTKEY_ALREADY_REGISTERED:
            return f"该组合键已被系统或其他程序占用（错误 {code}）"
        return f"注册失败（Windows 错误码 {code}）：组合键可能已被占用或权限不足"
