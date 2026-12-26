# -*- coding: utf-8 -*-
"""
系统级全局快捷键（跨平台，不依赖第三方库）。

- Windows：沿用原实现——Win32 RegisterHotKey + Qt 原生事件过滤器
  （MOD_NOREPEAT 防按住重复触发，退出时 UnregisterHotKey）。
- Linux/X11：直接通过 ctypes 调用 libX11：
  · XGrabKey 在根窗口抓取（含 NumLock/CapsLock/ScrollLock 组合）；
  · 独立 X11 连接，用 QTimer 轮询事件，不干扰 Qt 自身的事件循环；
  · 支持 XkbSetDetectableAutoRepeat（可用时），避免按住自动重复触发。
- Wayland：协议不允许客户端自行注册全局快捷键，明确提示用
  “启动命令 --toggle-z” 交给桌面环境的自定义快捷键调用（主程序单实例 IPC）。

对外接口：
    parse_hotkey_text(text) → (mods, key) 或 (None, 原因)
    hotkey_support() → (是否支持, 说明)
    default_hint() → 设置页提示文案
    GlobalHotkeyManager(callback)：register / replace / clear / registered / supported
"""

import ctypes
import ctypes.util
import os
import re
import sys

from PyQt5.QtCore import QAbstractNativeEventFilter, QCoreApplication, QTimer

IS_WINDOWS = sys.platform.startswith("win")
IS_LINUX = sys.platform.startswith("linux")

MIN_MAIN_KEY_HINT = "支持字母、数字与 F1~F24；至少需要一个修饰键（Ctrl/Alt/Shift/Win）"

_MOD_ALIASES = {
    "ctrl": "Ctrl", "control": "Ctrl",
    "alt": "Alt",
    "shift": "Shift",
    "meta": "Meta", "win": "Meta", "super": "Meta",
}

# ---------- 修饰键解析 ----------
MOD_ALT = 0x0001
MOD_CONTROL = 0x0002
MOD_SHIFT = 0x0004
MOD_WIN = 0x0008
MOD_NOREPEAT = 0x4000
MODIFIER_VALUES = {"Ctrl": MOD_CONTROL, "Alt": MOD_ALT, "Shift": MOD_SHIFT, "Meta": MOD_WIN}

# X11 修饰键掩码（ShiftMask / ControlMask / Mod1Mask / Mod4Mask）
X11_MODIFIER_MASKS = {"Ctrl": 1 << 2, "Alt": 1 << 3, "Shift": 1 << 0, "Meta": 1 << 6}


def _vk_from_name(name):
    """主键名 → Windows 虚拟键码；不支持返回 None。字母/数字的 VK 与 ASCII 一致。"""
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


def _parse_hotkey(text):
    """解析 "Ctrl+Alt+T" → ((修饰键元组, 主键名), "")；非法返回 (None, 原因)。"""
    if not text or not isinstance(text, str):
        return None, "快捷键为空"
    parts = [part.strip() for part in text.split("+") if part.strip()]
    if len(parts) < 2:
        return None, f"组合不合法：{MIN_MAIN_KEY_HINT}"
    mods = []
    key_part = None
    for part in parts:
        modifier = _MOD_ALIASES.get(part.lower())
        if modifier is not None:
            if modifier not in mods:
                mods.append(modifier)
        else:
            if key_part is not None:
                return None, f"无法识别按键: {part}"
            key_part = part
    if not mods:
        return None, "组合不合法：至少需要一个修饰键（Ctrl/Alt/Shift/Win）"
    if key_part is None:
        return None, f"组合不合法：缺少主键，{MIN_MAIN_KEY_HINT}"
    if _vk_from_name(key_part) is None:
        return None, f"不支持的主键: {key_part}（{MIN_MAIN_KEY_HINT}）"
    if len(key_part) == 1:
        key_part = key_part.upper()
    else:
        key_part = key_part.upper() if re.match(r"^F\d+$", key_part, re.IGNORECASE) else key_part
    return (tuple(mods), key_part), ""


if IS_WINDOWS:
    def parse_hotkey_text(text):
        """'Ctrl+Alt+T' → (mods, vk)；非法返回 (None, 原因)。"""
        parsed, reason = _parse_hotkey(text)
        if parsed is None:
            return None, reason
        mods, key = parsed
        mask = 0
        for modifier in mods:
            mask |= MODIFIER_VALUES[modifier]
        return mask, _vk_from_name(key)
else:
    def parse_hotkey_text(text):
        """'Ctrl+Alt+T' → (X11 修饰键掩码, 主键名)；非法返回 (None, 原因)。"""
        parsed, reason = _parse_hotkey(text)
        if parsed is None:
            return None, reason
        mods, key = parsed
        mask = 0
        for modifier in mods:
            mask |= X11_MODIFIER_MASKS[modifier]
        return mask, key


# ============================================================================
# Windows 后端
# ============================================================================
if IS_WINDOWS:
    from ctypes import wintypes

    WM_HOTKEY = 0x0312
    HOTKEY_ID = 0xC001   # 本程序固定热键 ID（单热键）
    ERROR_HOTKEY_ALREADY_REGISTERED = 1409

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

    class _WindowsBackend:
        supported = True
        unsupported_reason = ""

        def __init__(self, callback):
            self.callback = callback
            self._registered = None        # 当前已注册的 (mods, vk)
            self._filter = _HotkeyEventFilter(callback)
            self._filter_installed = False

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
            ok = ctypes.windll.user32.RegisterHotKey(
                None, HOTKEY_ID, mods | MOD_NOREPEAT, vk
            )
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


# ============================================================================
# X11 后端（Linux / *BSD）
# ============================================================================
if not IS_WINDOWS:
    # X11 事件常量
    KEY_PRESS = 2
    KEY_RELEASE = 3
    GRAB_MODE_ASYNC = 1
    BAD_ACCESS = 10
    XK_NUM_LOCK = 0xFF7F
    XK_CAPS_LOCK = 0xFFE5
    XK_SCROLL_LOCK = 0xFF14

    class _XKeyEvent(ctypes.Structure):
        _fields_ = [
            ("type", ctypes.c_int),
            ("serial", ctypes.c_ulong),
            ("send_event", ctypes.c_int),
            ("display", ctypes.c_void_p),
            ("window", ctypes.c_ulong),
            ("root", ctypes.c_ulong),
            ("subwindow", ctypes.c_ulong),
            ("time", ctypes.c_ulong),
            ("x", ctypes.c_int),
            ("y", ctypes.c_int),
            ("x_root", ctypes.c_int),
            ("y_root", ctypes.c_int),
            ("state", ctypes.c_uint),
            ("keycode", ctypes.c_uint),
            ("same_screen", ctypes.c_int),
        ]

    class _XEvent(ctypes.Union):
        _fields_ = [("type", ctypes.c_int), ("xkey", _XKeyEvent), ("pad", ctypes.c_long * 24)]

    class _XErrorEvent(ctypes.Structure):
        _fields_ = [
            ("type", ctypes.c_int),
            ("display", ctypes.c_void_p),
            ("resourceid", ctypes.c_ulong),
            ("serial", ctypes.c_ulong),
            ("error_code", ctypes.c_ubyte),
            ("request_code", ctypes.c_ubyte),
            ("minor_code", ctypes.c_ubyte),
        ]

    class _XModifierKeymap(ctypes.Structure):
        _fields_ = [
            ("max_keypermod", ctypes.c_int),
            ("modifiermap", ctypes.POINTER(ctypes.c_ubyte)),
        ]

    _x11_lib = None
    _x11_load_attempted = False
    _x11_error_state = {"last_error": 0}
    _X_ERROR_HANDLER_TYPE = ctypes.CFUNCTYPE(ctypes.c_int, ctypes.c_void_p, ctypes.c_void_p)

    def _x11_on_error(display, event_ptr):
        if event_ptr:
            event = ctypes.cast(event_ptr, ctypes.POINTER(_XErrorEvent)).contents
            _x11_error_state["last_error"] = int(event.error_code)
        return 0

    _X_ERROR_HANDLER = _X_ERROR_HANDLER_TYPE(_x11_on_error)

    def _load_x11():
        """加载 libX11 并声明函数签名（一次加载，失败缓存）。"""
        global _x11_lib, _x11_load_attempted
        if _x11_load_attempted:
            return _x11_lib
        _x11_load_attempted = True
        try:
            name = ctypes.util.find_library("X11")
            if not name:
                return None
            lib = ctypes.CDLL(name)
            lib.XOpenDisplay.argtypes = [ctypes.c_char_p]
            lib.XOpenDisplay.restype = ctypes.c_void_p
            lib.XDefaultRootWindow.argtypes = [ctypes.c_void_p]
            lib.XDefaultRootWindow.restype = ctypes.c_ulong
            lib.XGrabKey.argtypes = [
                ctypes.c_void_p, ctypes.c_int, ctypes.c_uint, ctypes.c_ulong,
                ctypes.c_int, ctypes.c_int, ctypes.c_int,
            ]
            lib.XGrabKey.restype = ctypes.c_int
            lib.XUngrabKey.argtypes = [
                ctypes.c_void_p, ctypes.c_int, ctypes.c_uint, ctypes.c_ulong,
            ]
            lib.XUngrabKey.restype = ctypes.c_int
            lib.XSync.argtypes = [ctypes.c_void_p, ctypes.c_int]
            lib.XSync.restype = ctypes.c_int
            lib.XPending.argtypes = [ctypes.c_void_p]
            lib.XPending.restype = ctypes.c_int
            lib.XNextEvent.argtypes = [ctypes.c_void_p, ctypes.POINTER(_XEvent)]
            lib.XNextEvent.restype = ctypes.c_int
            lib.XKeysymToKeycode.argtypes = [ctypes.c_void_p, ctypes.c_ulong]
            lib.XKeysymToKeycode.restype = ctypes.c_ubyte
            lib.XStringToKeysym.argtypes = [ctypes.c_char_p]
            lib.XStringToKeysym.restype = ctypes.c_ulong
            lib.XGetModifierMapping.argtypes = [ctypes.c_void_p]
            lib.XGetModifierMapping.restype = ctypes.POINTER(_XModifierKeymap)
            lib.XFreeModifiermap.argtypes = [ctypes.POINTER(_XModifierKeymap)]
            lib.XSetErrorHandler.argtypes = [ctypes.c_void_p]
            lib.XSetErrorHandler.restype = ctypes.c_void_p
            lib.XCloseDisplay.argtypes = [ctypes.c_void_p]
            lib.XCloseDisplay.restype = ctypes.c_int
            try:
                lib.XkbSetDetectableAutoRepeat.argtypes = [
                    ctypes.c_void_p, ctypes.c_int, ctypes.c_void_p,
                ]
                lib.XkbSetDetectableAutoRepeat.restype = ctypes.c_int
            except AttributeError:
                pass
            _x11_lib = lib
        except OSError:
            _x11_lib = None
        return _x11_lib

    class _X11Backend:
        supported = True
        unsupported_reason = ""

        def __init__(self, callback):
            self.callback = callback
            self._registered = None     # (keycode, 基础修饰键掩码)
            self._grabs = []            # 已抓取的 (keycode, 完整修饰键掩码)
            self._lock_masks = []
            self._pressed = False
            self._lib = _load_x11()
            self._display = None
            self._root = None
            self._timer = QTimer()
            self._timer.setInterval(30)
            self._timer.timeout.connect(self._poll)
            self._open_display()

        # ---------- 生命周期 ----------
        def _open_display(self):
            if self._lib is None:
                raise RuntimeError("无法加载 libX11")
            display = self._lib.XOpenDisplay(None)
            if not display:
                raise RuntimeError(
                    f"无法连接 X11 显示（DISPLAY={os.environ.get('DISPLAY', '')}）"
                )
            self._display = display
            self._root = self._lib.XDefaultRootWindow(display)
            self._lock_masks = self._query_lock_masks()
            # 可检测自动重复：长按不重复触发（不可用时靠按键状态去重）
            try:
                self._lib.XkbSetDetectableAutoRepeat(display, 1, None)
            except Exception:
                pass

        def _query_lock_masks(self):
            """查询 NumLock/CapsLock/ScrollLock 对应的 X11 修饰键掩码。"""
            lib, display = self._lib, self._display
            lock_keycodes = {
                lib.XKeysymToKeycode(display, XK_NUM_LOCK),
                lib.XKeysymToKeycode(display, XK_CAPS_LOCK),
                lib.XKeysymToKeycode(display, XK_SCROLL_LOCK),
            }
            lock_keycodes.discard(0)
            masks = set()
            mapping_ptr = lib.XGetModifierMapping(display)
            if not mapping_ptr:
                return []
            try:
                mapping = mapping_ptr.contents
                per_mod = mapping.max_keypermod
                for modifier in range(8):
                    for index in range(per_mod):
                        keycode = mapping.modifiermap[modifier * per_mod + index]
                        if keycode and keycode in lock_keycodes:
                            masks.add(1 << modifier)
            finally:
                lib.XFreeModifiermap(mapping_ptr)
            return sorted(masks)

        def _lock_combinations(self):
            combos = [0]
            for mask in self._lock_masks:
                combos += [combo | mask for combo in combos]
            return combos

        @property
        def registered(self):
            return self._registered is not None

        # ---------- 注册 / 注销 ----------
        def register(self, text):
            return self.replace(text)

        def replace(self, text):
            """先注销旧键，再注册新键；失败恢复旧键，返回 (ok, 原因)。"""
            mods, key = parse_hotkey_text(text)
            if mods is None:
                return False, key
            lib = self._lib
            if lib is None or not self._display:
                return False, "X11 显示不可用"
            keysym = lib.XStringToKeysym(key.encode("ascii", "ignore"))
            keycode = lib.XKeysymToKeycode(self._display, keysym) if keysym else 0
            if not keysym or not keycode:
                return False, f"当前键盘布局无法映射主键: {key}"

            old = self._registered
            self._ungrab()
            self._registered = None
            error = self._grab(keycode, mods)
            if error:
                message = self._error_text(error)
                if old is not None:
                    if self._grab(*old) == 0:
                        self._registered = old
                        return False, f"{message}，已保留原快捷键。"
                    self._ungrab()
                    return False, f"{message}，且恢复原快捷键失败（快捷键现处于未设置状态）。"
                return False, message
            self._registered = (keycode, mods)
            return True, ""

        def clear(self):
            self._ungrab()
            self._registered = None

        def shutdown(self):
            self.clear()
            self._timer.stop()
            if self._display and self._lib is not None:
                try:
                    self._lib.XCloseDisplay(self._display)
                except Exception:
                    pass
                self._display = None

        def _grab(self, keycode, mods):
            """抓取 keycode+mods 及其锁定键组合；返回 0 成功，否则 X11 错误码。"""
            lib, display = self._lib, self._display
            self._grabs = []
            _x11_error_state["last_error"] = 0
            old_handler = lib.XSetErrorHandler(
                ctypes.cast(_X_ERROR_HANDLER, ctypes.c_void_p)
            )
            try:
                for combo in self._lock_combinations():
                    full_mask = mods | combo
                    lib.XGrabKey(
                        display, keycode, full_mask, self._root,
                        0, GRAB_MODE_ASYNC, GRAB_MODE_ASYNC,
                    )
                    self._grabs.append((keycode, full_mask))
                lib.XSync(display, 0)
                error = _x11_error_state["last_error"]
            finally:
                lib.XSetErrorHandler(old_handler)
            if error:
                self._ungrab()
                return error
            self._timer.start()
            return 0

        def _ungrab(self):
            lib, display = self._lib, self._display
            if self._grabs and lib is not None and display:
                for keycode, mask in self._grabs:
                    lib.XUngrabKey(display, keycode, mask, self._root)
                lib.XSync(display, 0)
            self._grabs = []
            self._pressed = False
            self._timer.stop()

        @staticmethod
        def _error_text(error):
            if error == BAD_ACCESS:
                return f"该组合键已被系统或其他程序占用（X11 BadAccess，错误码 {error}）"
            return f"注册失败（X11 错误码 {error}）：组合键可能已被占用或权限不足"

        # ---------- 事件轮询 ----------
        def _poll(self):
            lib, display = self._lib, self._display
            if not display:
                return
            handled = 0
            while lib.XPending(display) > 0 and handled < 64:
                event = _XEvent()
                lib.XNextEvent(display, ctypes.byref(event))
                handled += 1
                if event.type == KEY_PRESS:
                    if self._pressed:
                        continue
                    self._pressed = True
                    try:
                        self.callback()
                    except Exception as e:
                        print(f"全局快捷键回调失败: {e}")
                elif event.type == KEY_RELEASE:
                    self._pressed = False


# ============================================================================
# 不支持 / 平台分派
# ============================================================================
def _platform_name():
    from PyQt5.QtGui import QGuiApplication
    app = QGuiApplication.instance()
    if app is not None:
        return app.platformName()
    return os.environ.get("QT_QPA_PLATFORM", "")


WAYLAND_REASON = (
    "当前为 Wayland 会话：系统不允许应用自行注册全局快捷键。"
    "可在桌面设置中新建自定义快捷键，把命令设为 “<启动本程序的命令> --toggle-z”"
    "（主程序支持单实例，第二次启动会把命令转交给已运行的实例）。"
)

XWAYLAND_REASON = (
    "当前为 Wayland 会话（程序通过 XWayland/xcb 运行）：XGrabKey 只能在该会话的"
    "X11 窗口获得焦点时收到按键，无法真正全局生效。请在桌面设置中新建自定义快捷键，"
    "把命令设为 “<启动本程序的命令> --toggle-z”。"
)


def _wayland_session():
    """当前登录会话是否为 Wayland（即使应用自身跑在 XWayland/xcb 上）。"""
    return bool(os.environ.get("WAYLAND_DISPLAY")) or os.environ.get("XDG_SESSION_TYPE") == "wayland"


def hotkey_support():
    """返回 (是否支持应用内全局快捷键, 说明)。"""
    if IS_WINDOWS:
        return True, ""
    platform = _platform_name()
    if platform == "xcb":
        if _load_x11() is None:
            return False, "当前系统缺少 libX11，无法注册全局快捷键。"
        if not os.environ.get("DISPLAY"):
            return False, "未设置 DISPLAY，无法连接 X11 显示。"
        if _wayland_session():
            return False, XWAYLAND_REASON
        return True, ""
    if platform == "wayland":
        return False, WAYLAND_REASON
    if platform in ("offscreen", "minimal", "minimalegl", "vnc", "eglfs", "linuxfb"):
        return False, "当前为无窗口/非 X11 图形平台，无法注册全局快捷键。"
    return False, "当前图形平台不支持应用内全局快捷键；可用桌面自定义快捷键执行 “<启动命令> --toggle-z”。"


def default_hint():
    """设置页默认提示文案（支持时为通用说明，不支持时给出可行方案）。"""
    supported, reason = hotkey_support()
    if supported:
        return "系统级全局快捷键：在任意程序中按下即可在置顶 / 置底之间切换。"
    return reason


class _UnsupportedBackend:
    def __init__(self, callback):
        self.callback = callback
        self.supported = False
        self.unsupported_reason = hotkey_support()[1]

    @property
    def registered(self):
        return False

    def register(self, text):
        return False, self.unsupported_reason

    def replace(self, text):
        return False, self.unsupported_reason

    def clear(self):
        pass

    def shutdown(self):
        pass


def _create_backend(callback):
    if IS_WINDOWS:
        return _WindowsBackend(callback)
    supported, reason = hotkey_support()
    if supported:
        try:
            return _X11Backend(callback)
        except Exception as e:
            reason = f"无法初始化 X11 快捷键支持：{e}"
    backend = _UnsupportedBackend(callback)
    backend.unsupported_reason = reason
    return backend


class GlobalHotkeyManager:
    """全局快捷键注册/注销管理（平台后端由 _create_backend 选择）。

    - register：直接注册（启动恢复用）；
    - replace：先注销旧键再注册新键，注册失败时尽力恢复旧键并返回原因（绝不静默失败）；
    - clear：注销当前快捷键。
    """

    def __init__(self, callback):
        self._backend = _create_backend(callback)
        app = QCoreApplication.instance()
        if app is not None:
            app.aboutToQuit.connect(self.clear)

    @property
    def supported(self):
        return getattr(self._backend, "supported", True)

    @property
    def unsupported_reason(self):
        return getattr(self._backend, "unsupported_reason", "")

    @property
    def registered(self):
        return self._backend.registered

    def register(self, text):
        """直接注册（等价于无旧键时的 replace）。"""
        return self._backend.replace(text)

    def replace(self, text):
        """先注销旧键，再注册新键；失败恢复旧键，返回 (ok, 原因)。"""
        return self._backend.replace(text)

    def clear(self):
        self._backend.clear()
