# -*- coding: utf-8 -*-
"""
洛天依主题美化回收站 —— 主窗口与程序入口。

本模块职责：主窗口 RecyclePet（桌面绘制、系统托盘、清空回收站、拖拽删除、
桌面调整模式）与 main() 入口。产品名/版本来自 appinfo（单一来源），
资源路径来自 paths（兼容开发与打包环境），布局/绘制逻辑在 layout.py，
设置页与调整浮层在 settings_ui.py。

整体缩放：窗口基准尺寸与层基准缩放按原公式计算（1.0× 基准，不随用户缩放变化），
用户缩放 = 窗口物理尺寸 × zoom + paintEvent 中一次整体 painter.scale(zoom)。
因此背景板（含圆角）、右侧大图（含动画帧）、左侧层、层间距、裁剪边界全部同步缩放，
以桌宠中心为锚点，不跳位。

用户配置：Windows 写入 %APPDATA%\\<产品名>\\pet_config.json；
Linux 写入 $XDG_CONFIG_HOME/<产品名>/pet_config.json（默认 ~/.config，见 paths.py），
不写入安装目录。
开机自启动：Windows 用注册表 Run 项；Linux 用 XDG autostart .desktop。
回收站：Windows 用 Shell API；Linux 按 freedesktop.org Trash 规范（见 trash.py）。

依赖：pip install -r requirements.txt
图片资源位于项目根目录 resources/ 下：
    image0.png              # 非回收状态显示的静态图片
    Image1.png ~ Image6.png # 回收状态循环播放的动画帧
    long_front.png          # 层的前置长条
    long_back.png           # 层的后置长条
    bao.png                 # 表示文件的正方形图片（层内方块）
    bao.ico                 # 应用图标（托盘/窗口/设置页/打包统一使用）
"""

import argparse
import ctypes
import os
import sys

if sys.platform.startswith("win"):
    from ctypes import wintypes

from PyQt5.QtCore import QCoreApplication, QLibraryInfo, QPoint, QRectF, Qt, QTimer
from PyQt5.QtGui import QIcon, QPainter, QPixmap
from PyQt5.QtNetwork import QLocalServer, QLocalSocket
from PyQt5.QtWidgets import (
    QApplication, QMenu, QMessageBox, QStyle, QSystemTrayIcon, QWidget,
)

from .appinfo import LEGACY_APP_NAME, PRODUCT_NAME, VERSION
from .autostart import AutostartManager
from .config import (
    EDGE_GAP, LAYER_WIDTH_FRACTION, RIGHT_HEIGHT_FRACTION, SCALE_MAX,
    SCALE_MIN, SCALE_STEP, SCREEN_MARGIN, WINDOW_PADDING, Z_BOTTOM, Z_TOP,
    load_config, save_config,
)
from .hotkey import GlobalHotkeyManager
from .layout import (
    compute_layout, compute_right_rect, draw_background_plate, draw_layers,
    draw_right_image,
)
from .paths import (
    IMAGE_ANIM_PATHS, IMAGE_BAO, IMAGE_DEFAULT, IMAGE_LONG_BACK,
    IMAGE_LONG_FRONT, load_app_icon, resource_path,
)
from .settings_ui import AdjustPanel, SettingsWindow
from .trash import (
    count_trash_items, list_trash_items, move_to_trash, open_trash,
    permanently_delete_item,
)


# ---------- 窗口层级（Windows 原生 SetWindowPos；其他平台用 Qt 窗口标志） ----------
IS_WINDOWS = sys.platform.startswith("win")

if IS_WINDOWS:
    # 类型安全声明：ctypes 未声明 argtypes 时 HWND 参数按 32 位传递，64 位 Windows 下
    # HWND_TOPMOST(-1)/HWND_BOTTOM(1) 等常量会被截断成非法句柄值（原程序置底因此失效）。
    HWND_TOPMOST = -1
    HWND_NOTOPMOST = -2
    HWND_BOTTOM = 1
    SWP_NOSIZE = 0x0001
    SWP_NOMOVE = 0x0002
    SWP_NOACTIVATE = 0x0010

    _user32 = ctypes.windll.user32
    _user32.SetWindowPos.argtypes = [
        wintypes.HWND, wintypes.HWND, wintypes.INT, wintypes.INT,
        wintypes.INT, wintypes.INT, wintypes.UINT,
    ]
    _user32.SetWindowPos.restype = wintypes.BOOL


# ---------- 主窗口 ----------
class RecyclePet(QWidget):
    def __init__(self, ipc_server=None):
        super().__init__()
        self.setWindowFlags(Qt.FramelessWindowHint | Qt.WindowStaysOnBottomHint | Qt.Tool)
        self.setAttribute(Qt.WA_TranslucentBackground)
        self.setAcceptDrops(True)
        self.setWindowTitle(PRODUCT_NAME)   # 任务栏 / Alt+Tab 显示名
        # 悬停提示：帮助发现拖动 / 右键清空 / 双击打开 / 托盘入口
        if QApplication.platformName() == "wayland":
            self.setToolTip("原生 Wayland 下无法移动窗口（可设置 QT_QPA_PLATFORM=xcb 使用 XWayland）\n"
                            "右键清空回收站 · 双击打开回收站 · 托盘图标打开设置")
        else:
            self.setToolTip("左键拖动移动 · 右键清空回收站 · 双击打开回收站 · 托盘图标打开设置")

        # 加载配置：默认值取自原程序，存在用户配置文件时覆盖
        self.config = load_config()

        self.load_images()

        # 1.0× 基准（内部布局计算基准，不随用户缩放变化）与用户整体缩放
        self.base_scale = 1.0
        self.base_width = 0
        self.base_height = 0
        self.zoom = self.config.scale if self.config.scale is not None else 1.0

        self.adjust_window_size()                          # 计算基准尺寸与基准层缩放
        self.apply_zoom(self.zoom, keep_center=False)      # 物理窗口 = 基准 × 缩放（屏幕限幅）

        self.move_to_bottom_right()
        if self.config.pet_x is not None and self.config.pet_y is not None:
            self.move_to_saved_position()

        self.count = count_trash_items()
        self.preview_count = None

        self.clearing = False
        self.clear_items = []
        self.anim_index = 0

        # 桌面调整模式状态
        self.adjust_mode = False
        self._adjust_backup = None
        self._adjust_on_finished = None
        self._drag_offset = None
        self.adjust_panel = None
        self.settings_window = None

        # 普通模式下的直接拖动状态（左键按住移动超过阈值才视为拖动）
        self._move_press_pos = None
        self._move_drag_offset = None
        self._moving = False

        # 单实例 IPC 服务（Linux 桌面自定义快捷键 --toggle-z 也走这里）
        self.ipc_server = ipc_server
        if self.ipc_server is not None:
            self.ipc_server.newConnection.connect(self._on_ipc_connection)

        # 窗口层级切换期间抑制 showEvent 的层级调用（由 apply_z_order 统一处理）
        self._suppress_show_z = False

        # 系统级全局快捷键管理器（Windows: Win32 RegisterHotKey；Linux: XGrabKey）
        self.hotkey_manager = GlobalHotkeyManager(self.toggle_z_order)
        self.hotkey_supported = self.hotkey_manager.supported

        # 开机自启动管理（Windows 注册表 / Linux XDG autostart）
        self.autostart = AutostartManager(PRODUCT_NAME, LEGACY_APP_NAME, IMAGE_BAO)

        self.clear_timer = QTimer(self)
        self.clear_timer.timeout.connect(self.clear_next_item)

        self.anim_timer = QTimer(self)
        self.anim_timer.timeout.connect(self.next_anim_frame)

        self.refresh_timer = QTimer(self)
        self.refresh_timer.timeout.connect(self.refresh_count)
        self.refresh_timer.start(2000)

        # 旧版自启动条目（RecyclePet）迁移为产品名条目，保持开关状态
        self._migrate_startup_entry()

        self.setup_tray()

        # 窗口创建时仍带 WindowStaysOnBottomHint（原属性），随后按配置统一到层级管理
        self.apply_z_order(self.config.window_z_order)
        self.show()

        # 启动时注册已保存的全局快捷键；失败仅提示，不阻止程序启动
        # （Wayland 等不支持应用内全局快捷键的平台跳过，设置页会给出替代方案）
        if self.config.hotkey and self.hotkey_supported:
            ok, err = self.hotkey_manager.replace(self.config.hotkey)
            if not ok:
                QTimer.singleShot(0, lambda e=err: QMessageBox.warning(
                    self, "快捷键注册失败",
                    f"无法注册全局快捷键 {self.config.hotkey}：\n{e}\n可在设置页重新设置。"))

    # ---------- 图片资源加载 ----------
    def load_images(self):
        """加载全部图片资源（路径集中在 paths.py，兼容开发与打包环境）。"""
        self.default_image = self._load_pixmap(IMAGE_DEFAULT)
        self.anim_frames = [self._load_pixmap(path) for path in IMAGE_ANIM_PATHS]
        self.long_front = self._load_pixmap(IMAGE_LONG_FRONT)
        self.long_back = self._load_pixmap(IMAGE_LONG_BACK)
        self.bao = self._load_pixmap(IMAGE_BAO)

        if self.long_front.isNull() or self.long_back.isNull() or self.bao.isNull():
            print("警告：左侧分层图片缺失，将使用简单矩形代替。")

    @staticmethod
    def _load_pixmap(path):
        pix = QPixmap()
        if os.path.exists(path):
            pix.load(path)
        return pix

    def layer_pixmaps(self):
        """左侧图层图片映射（layout.draw_layers 与设置页预览共用）。"""
        return {"long_back": self.long_back, "long_front": self.long_front, "bao": self.bao}

    # ---------- 窗口基准尺寸 / 用户缩放 ----------
    def base_rect(self):
        """1.0× 基准坐标系下的窗口矩形（绘制与裁剪统一基准）。"""
        return QRectF(0, 0, self.base_width, self.base_height)

    def adjust_window_size(self):
        """按屏幕计算 1.0× 基准尺寸与基准层缩放（内部布局基准，不随用户缩放变化）。"""
        screen = QApplication.primaryScreen()
        if not screen:
            return
        avail_geo = screen.availableGeometry()
        max_width = avail_geo.width() - SCREEN_MARGIN
        max_height = avail_geo.height() - SCREEN_MARGIN

        # 右侧区域目标高度：屏幕可用高度的 1/3
        target_right_h = avail_geo.height() // RIGHT_HEIGHT_FRACTION

        # 右侧图片宽高比
        if not self.default_image.isNull():
            ratio = self.default_image.width() / self.default_image.height()
        else:
            ratio = 1.0

        target_right_w = int(target_right_h * ratio)

        # 确保右侧区域不超出屏幕
        if target_right_w > max_width:
            target_right_w = max_width
            target_right_h = int(target_right_w / ratio)
            if target_right_h > max_height:
                target_right_h = max_height
                target_right_w = int(target_right_h * ratio)

        # 1.0× 基准窗口尺寸（原 new_width = w + 10 的边距）
        self.base_width = target_right_w + WINDOW_PADDING
        self.base_height = target_right_h + WINDOW_PADDING

        # 基准层缩放：层长 = 右侧区域宽度的 3/10（原默认计算）
        target_layer_w = target_right_w * LAYER_WIDTH_FRACTION
        if not self.long_front.isNull() and self.long_front.width() > 0:
            self.base_scale = target_layer_w / self.long_front.width()
        else:
            self.base_scale = 1.0

    def apply_zoom(self, new_zoom, keep_center=True):
        """应用用户整体缩放：
        - 窗口物理尺寸 = 基准尺寸 × zoom（限制在 SCALE_MIN~SCALE_MAX）；
        - 以桌宠中心为锚点调整位置，缩放前后中心屏幕位置不变；
        - 窗口不得超出屏幕可用区：超出时压低缩放上限，并夹回可用区内。"""
        screen = QApplication.primaryScreen()
        avail = screen.availableGeometry() if screen else None

        max_zoom = SCALE_MAX
        if avail is not None and self.base_width > 0 and self.base_height > 0:
            max_zoom = min(max_zoom,
                           avail.width() / self.base_width,
                           avail.height() / self.base_height)
        zoom = max(SCALE_MIN, min(SCALE_MAX, float(new_zoom), max_zoom))

        center = None
        if keep_center:
            center = QPoint(self.x() + self.width() // 2, self.y() + self.height() // 2)

        self.zoom = zoom
        self.setFixedSize(int(round(self.base_width * zoom)), int(round(self.base_height * zoom)))

        if keep_center and center is not None:
            x = int(round(center.x() - self.width() / 2))
            y = int(round(center.y() - self.height() / 2))
            if avail is not None:   # 整体保持在屏幕可用区内
                x = max(avail.left(), min(x, avail.right() - self.width()))
                y = max(avail.top(), min(y, avail.bottom() - self.height()))
            self.move(x, y)
        self.update()

    def get_right_rect(self):
        """返回右侧背景框（也是图片显示区域）的矩形（1.0× 基准坐标，桌面与预览共用）。"""
        return compute_right_rect(self.base_rect(), self.default_image)

    def move_to_bottom_right(self):
        screen = QApplication.primaryScreen()
        if screen:
            geo = screen.availableGeometry()
            x = geo.right() - self.width() - EDGE_GAP
            y = geo.bottom() - self.height() - EDGE_GAP
            self.move(x, y)

    def move_to_saved_position(self):
        """应用持久化位置，并防止出现在屏幕外（分辨率变化时的保护）。"""
        screen = QApplication.primaryScreen()
        if not screen:
            return
        geo = screen.availableGeometry()
        x = max(geo.left(), min(self.config.pet_x, geo.right() - self.width()))
        y = max(geo.top(), min(self.config.pet_y, geo.bottom() - self.height()))
        self.move(x, y)

    # ---------- 开机自启动（Windows 注册表 / Linux XDG autostart） ----------
    def get_startup_command(self):
        """当前平台用于开机自启动的命令行字符串（供展示/调试）。"""
        from .autostart import startup_command
        return startup_command()

    def is_startup_enabled(self):
        return self.autostart.is_enabled()

    def enable_startup(self):
        return self.autostart.enable()

    def disable_startup(self):
        return self.autostart.disable()

    def toggle_startup(self, enabled):
        """切换自启动状态"""
        if enabled:
            self.enable_startup()
        else:
            self.disable_startup()

    def _migrate_startup_entry(self):
        """旧版自启动条目迁移（Windows: RecyclePet → 产品名；Linux: 旧 .desktop 清理）。"""
        self.autostart.migrate_legacy()

    # ---------- 单实例 IPC ----------
    def _on_ipc_connection(self):
        while self.ipc_server.hasPendingConnections():
            socket = self.ipc_server.nextPendingConnection()
            socket.readyRead.connect(lambda s=socket: self._handle_ipc_data(s))

    def _handle_ipc_data(self, socket):
        data = bytes(socket.readAll()).decode("utf-8", "replace")
        for command in (line.strip() for line in data.splitlines()):
            if command == "toggle-z":
                self.toggle_z_order()
            elif command == "show-settings":
                if not self.isVisible():
                    self.show()
                self.open_settings()
            elif command == "show":
                if not self.isVisible():
                    self.show()
        socket.disconnectFromServer()

    # ---------- 系统托盘 ----------
    def setup_tray(self):
        self.tray = QSystemTrayIcon(self)

        # 托盘图标统一使用 bao.ico；无效时回退 bao.png，再回退系统回收站图标
        icon = load_app_icon()
        if icon.isNull() and not self.bao.isNull():
            icon = QIcon(self.bao)
        if icon.isNull():
            icon = self.style().standardIcon(QStyle.SP_TrashIcon)
        self.tray.setIcon(icon)

        self.tray.setToolTip(PRODUCT_NAME)

        menu = QMenu()

        # 开机自启动选项（可勾选）
        self.startup_action = menu.addAction("开机自启动")
        self.startup_action.setCheckable(True)
        self.startup_action.setChecked(self.is_startup_enabled())
        self.startup_action.toggled.connect(self.toggle_startup)

        menu.addSeparator()

        # 设置页（叠放分组 / 位置缩放 / 背景板）
        settings_action = menu.addAction("设置")
        settings_action.triggered.connect(self.open_settings)

        adjust_action = menu.addAction("调整位置/缩放…")
        adjust_action.triggered.connect(self._enter_adjust_mode_from_tray)

        show_action = menu.addAction("显示/隐藏")
        show_action.triggered.connect(self.toggle_visible)

        # 当前层级状态入口（与设置页、全局快捷键共用同一状态源）
        self.z_action = menu.addAction("窗口置顶")
        self.z_action.setCheckable(True)
        self.z_action.setChecked(self.config.window_z_order == Z_TOP)
        self.z_action.toggled.connect(self._on_tray_z_toggled)

        menu.addSeparator()

        quit_action = menu.addAction("退出")
        quit_action.triggered.connect(self.quit)

        menu.addSeparator()

        # “关于”项：产品名与版本信息
        about_action = menu.addAction("关于")
        about_action.triggered.connect(self.show_about)

        self.tray.setContextMenu(menu)
        self.tray.activated.connect(self._on_tray_activated)
        self.tray.show()

    def _on_tray_activated(self, reason):
        """托盘图标激活：单击/双击打开设置页，中键切换显示，右键仍弹出菜单。"""
        if reason in (QSystemTrayIcon.Trigger, QSystemTrayIcon.DoubleClick):
            self.open_settings()
        elif reason == QSystemTrayIcon.MiddleClick:
            self.toggle_visible()

    def _enter_adjust_mode_from_tray(self):
        """托盘菜单快捷入口：直接进入桌面调整模式（拖动 / 滚轮缩放）。"""
        if not self.isVisible():
            self.show()
        if self.config.pet_x is not None and self.config.pet_y is not None:
            self.move_to_saved_position()
        self.enter_adjust_mode()

    def show_about(self):
        """“关于”对话框：标题与内容使用产品名。"""
        QMessageBox.about(
            self,
            PRODUCT_NAME,
            f"{PRODUCT_NAME} v{VERSION}\n\n"
            "洛天依主题美化回收站桌面宠物。\n"
            "左侧叠放长条随回收站文件数量变化；右键可清空回收站，\n"
            "托盘菜单可打开设置、管理开机自启动与显示状态。"
        )

    # ---------- 窗口行为 ----------
    @staticmethod
    def _set_window_pos(hwnd, insert_after, extra_flags=0):
        """类型安全的 SetWindowPos 封装：仅调整层级，不移动位置、不改变尺寸。"""
        _user32.SetWindowPos(
            wintypes.HWND(hwnd), wintypes.HWND(insert_after),
            0, 0, 0, 0, SWP_NOSIZE | SWP_NOMOVE | extra_flags)

    def showEvent(self, event):
        super().showEvent(event)
        if self._suppress_show_z or not IS_WINDOWS:
            return
        try:
            hwnd = int(self.winId())
            if self.config.window_z_order == Z_BOTTOM:
                # 原"显示时强制置底"逻辑：现按当前层级状态决定（类型化调用）
                self._set_window_pos(hwnd, HWND_BOTTOM, 0)
            else:
                # 置顶模式：显示时保持置顶（不抢焦点）
                self._set_window_pos(hwnd, HWND_TOPMOST, SWP_NOACTIVATE)
        except:
            pass

    def toggle_visible(self):
        if self.isVisible():
            self.hide()
        else:
            self.show()
            if self.config.pet_x is not None and self.config.pet_y is not None:
                self.move_to_saved_position()
            else:
                self.move_to_bottom_right()

    def quit(self):
        self.hotkey_manager.clear()   # 退出时注销已注册的全局快捷键
        self.tray.hide()
        QApplication.quit()

    def closeEvent(self, event):
        event.ignore()
        self.hide()

    def open_settings(self):
        if self.settings_window is None:
            self.settings_window = SettingsWindow(self, self.config)
        self.settings_window.refresh_info()
        self.settings_window.show()
        self.settings_window.raise_()
        self.settings_window.activateWindow()

    # ---------- 窗口层级与全局快捷键（设置页 / 托盘 / 快捷键共用同一状态源） ----------
    def apply_z_order(self, mode):
        """按当前层级状态应用窗口属性：
        - 置顶/置底互斥：切换 Qt 窗口标志，不残留上一次的属性；
        - 切换期间不抢焦点（WA_ShowWithoutActivating + SWP_NOACTIVATE）、不移动位置；
        - 窗口未显示时仅更新标志，不触发显示。"""
        want_top = mode == Z_TOP
        was_visible = self.isVisible()
        self._suppress_show_z = True
        self.setAttribute(Qt.WA_ShowWithoutActivating, True)
        try:
            self.setWindowFlag(Qt.WindowStaysOnBottomHint, not want_top)
            self.setWindowFlag(Qt.WindowStaysOnTopHint, want_top)
            if was_visible:
                self.show()
                if IS_WINDOWS:
                    try:
                        hwnd = int(self.winId())
                        if want_top:
                            self._set_window_pos(hwnd, HWND_TOPMOST, SWP_NOACTIVATE)
                        else:
                            # 置顶/置底互斥：先移除置顶样式，再压到底层，不残留上一次属性
                            self._set_window_pos(hwnd, HWND_NOTOPMOST, SWP_NOACTIVATE)
                            self._set_window_pos(hwnd, HWND_BOTTOM, SWP_NOACTIVATE)
                    except Exception:
                        pass
        finally:
            self._suppress_show_z = False
            self.setAttribute(Qt.WA_ShowWithoutActivating, False)

    def set_z_order(self, mode, persist=True):
        """统一层级入口：修改配置并立即生效、持久化，同步设置页与托盘显示。"""
        if mode not in (Z_TOP, Z_BOTTOM):
            return
        self.config.window_z_order = mode
        self.apply_z_order(mode)
        if persist:
            save_config(self.config)
        self._sync_z_order_ui()

    def toggle_z_order(self):
        """在置顶与置底之间切换（设置页/托盘/全局快捷键共用）。"""
        self.set_z_order(Z_BOTTOM if self.config.window_z_order == Z_TOP else Z_TOP)

    def _on_tray_z_toggled(self, checked):
        self.set_z_order(Z_TOP if checked else Z_BOTTOM)

    def _sync_tray_z_order(self):
        if getattr(self, "z_action", None) is not None:
            self.z_action.blockSignals(True)
            self.z_action.setChecked(self.config.window_z_order == Z_TOP)
            self.z_action.blockSignals(False)

    def _sync_z_order_ui(self):
        """层级/快捷键变化后，同步托盘勾选状态与设置页选项（若打开）。"""
        self._sync_tray_z_order()
        if self.settings_window is not None:
            self.settings_window.refresh_z_order_state()

    def set_hotkey(self, text):
        """设置全局快捷键：先注销旧键再注册新键；失败保留原快捷键并明确提示，不静默失败。"""
        ok, err = self.hotkey_manager.replace(text)
        if not ok:
            QMessageBox.warning(self, "快捷键注册失败", f"无法注册快捷键 {text}：\n{err}")
            self._sync_z_order_ui()
            return False
        self.config.hotkey = text
        save_config(self.config)
        self._sync_z_order_ui()
        return True

    def clear_hotkey(self):
        """清空全局快捷键并持久化。"""
        self.hotkey_manager.clear()
        self.config.hotkey = ""
        save_config(self.config)
        self._sync_z_order_ui()

    # ---------- 回收站状态 ----------
    def refresh_count(self):
        self.count = count_trash_items()
        self.update()

    def next_anim_frame(self):
        if self.clearing and self.anim_frames:
            self.anim_index = (self.anim_index + 1) % len(self.anim_frames)
            self.update()

    # ---------- 绘制（全部在 1.0× 基准坐标，用户缩放由整体变换统一施加） ----------
    def paintEvent(self, event):
        painter = QPainter(self)
        painter.setRenderHint(QPainter.Antialiasing)
        painter.setRenderHint(QPainter.SmoothPixmapTransform)
        # 整体等比缩放：背景板、右侧大图、左侧层、裁剪边界随窗口同步缩放
        painter.scale(self.zoom, self.zoom)

        self.draw_background(painter)
        self.draw_left(painter)
        self.draw_right(painter)

        painter.end()

    def draw_background(self, p: QPainter):
        """半透明背景板：与预览共用 draw_background_plate；关闭时全透明（布局不变）。"""
        draw_background_plate(p, self.get_right_rect(), self.config.background_enabled)

    def draw_right(self, p: QPainter):
        """右侧大图（含清空动画帧），与预览共用 draw_right_image。"""
        if self.clearing and self.anim_frames:
            pix = self.anim_frames[self.anim_index]
        else:
            pix = self.default_image
        draw_right_image(p, self.get_right_rect(), pix)

    # ---------- 左侧区域绘制（布局与裁剪统一由 layout.py 计算，预览共用） ----------
    def draw_left(self, p: QPainter):
        display = self.preview_count if self.preview_count is not None else self.count
        if display <= 0:
            return

        if self.long_front.isNull() or self.long_back.isNull() or self.bao.isNull():
            self.draw_left_fallback(p, display)
            return

        # 1.0× 基准坐标系：布局用基准缩放；用户缩放已由 paintEvent 的整体变换统一应用
        window_rect = self.base_rect()
        layout = compute_layout(self.config.group_configs, window_rect, self.base_scale, display)
        fade_from = self.count if self.preview_count is not None else None
        # 裁剪边界 = 右侧区域（窗口矩形）：边界外部分不渲染（原依赖 Qt 窗口裁剪，现显式化）
        draw_layers(p, layout, self.layer_pixmaps(), clip_rect=window_rect, fade_from=fade_from)

    def draw_left_fallback(self, p: QPainter, display):
        # 简单矩形回退（略）
        pass

    # ---------- 鼠标事件 ----------
    def mousePressEvent(self, event):
        if self.adjust_mode:
            if event.button() == Qt.LeftButton:
                self._drag_offset = event.globalPos() - self.frameGeometry().topLeft()
                event.accept()
            return
        if event.button() == Qt.LeftButton:
            # 普通模式直接拖动（移动超过系统阈值后生效，单击/双击不受影响）
            self._move_press_pos = event.globalPos()
            self._move_drag_offset = event.globalPos() - self.frameGeometry().topLeft()
            self._moving = False
            event.accept()
            return
        if event.button() == Qt.RightButton:
            self.ask_clear_recycle_bin()

    def mouseMoveEvent(self, event):
        if self.adjust_mode and (event.buttons() & Qt.LeftButton):
            self.move(event.globalPos() - self._drag_offset)
            if self.adjust_panel is not None:
                self.adjust_panel.follow_pet()
                self.adjust_panel.update_info(self.x(), self.y(), self.zoom)
            event.accept()
            return
        if (not self.adjust_mode and (event.buttons() & Qt.LeftButton)
                and self._move_press_pos is not None):
            if not self._moving:
                moved = (event.globalPos() - self._move_press_pos).manhattanLength()
                if moved < QApplication.startDragDistance():
                    return
                self._moving = True
                self.setCursor(Qt.ClosedHandCursor)
            self.move(event.globalPos() - self._move_drag_offset)
            event.accept()
            return
        super().mouseMoveEvent(event)

    def mouseReleaseEvent(self, event):
        if self.adjust_mode and event.button() == Qt.LeftButton:
            event.accept()
            return
        if (not self.adjust_mode and event.button() == Qt.LeftButton
                and self._move_press_pos is not None):
            moved = self._moving
            self._move_press_pos = None
            self._move_drag_offset = None
            self._moving = False
            if moved:
                self.unsetCursor()
                self.config.pet_x, self.config.pet_y = self.x(), self.y()
                save_config(self.config)
                if self.settings_window is not None:
                    self.settings_window.refresh_info()
            event.accept()
            return
        super().mouseReleaseEvent(event)

    def wheelEvent(self, event):
        if self.adjust_mode:
            steps = event.angleDelta().y() / 120.0
            if steps:
                self.adjust_zoom(SCALE_STEP ** steps)
            event.accept()
            return
        super().wheelEvent(event)

    def mouseDoubleClickEvent(self, event):
        if self.adjust_mode:
            return
        if event.button() == Qt.LeftButton:
            self.open_recycle_bin()

    def open_recycle_bin(self):
        """打开系统回收站（Windows: 资源管理器；Linux: trash:// via gio/xdg-open）。"""
        if not open_trash():
            print("打开回收站失败：未找到可用的文件管理器入口（gio / xdg-open）")

    def ask_clear_recycle_bin(self):
        if self.clearing:
            return
        ret = QMessageBox.question(self, "请天依吃小笼包", "确定要清空回收站吗？",
                                   QMessageBox.Yes | QMessageBox.No, QMessageBox.No)
        if ret == QMessageBox.Yes:
            self.start_clearing()

    def start_clearing(self):
        self.clear_items = list_trash_items()
        if not self.clear_items:
            QMessageBox.information(self, "好吃！", "回收站已经空了。")
            return
        print(f"找到 {len(self.clear_items)} 个待删除项")
        self.clearing = True
        self.anim_index = 0
        self.anim_timer.start(60)
        self.clear_timer.start(180)
        self.update()

    def clear_next_item(self):
        if not self.clear_items:
            self.finish_clearing()
            return
        item = self.clear_items.pop(0)
        permanently_delete_item(item)
        self.count = count_trash_items()
        self.update()
        if not self.clear_items:
            self.finish_clearing()

    def finish_clearing(self):
        self.clearing = False
        self.clear_timer.stop()
        self.anim_timer.stop()
        self.clear_items = []
        self.refresh_count()
        self.update()
        QMessageBox.information(self, "好吃！", "回收站已清空。")

    # ---------- 拖拽预览与删除 ----------
    def dragEnterEvent(self, event):
        if event.mimeData().hasUrls():
            paths = [u.toLocalFile() for u in event.mimeData().urls() if u.isLocalFile()]
            if paths:
                self.preview_count = self.count + len(paths)
                event.acceptProposedAction()
                self.update()
                return
        event.ignore()

    def dragMoveEvent(self, event):
        if event.mimeData().hasUrls():
            event.acceptProposedAction()
        else:
            event.ignore()

    def dragLeaveEvent(self, event):
        self.preview_count = None
        self.update()
        event.accept()

    def dropEvent(self, event):
        paths = [u.toLocalFile() for u in event.mimeData().urls() if u.isLocalFile()]
        self.preview_count = None
        self.update()
        if paths:
            move_to_trash(paths)
            self.refresh_count()
            event.acceptProposedAction()
        else:
            event.ignore()

    # ---------- 桌面调整模式 ----------
    def enter_adjust_mode(self, on_finished=None):
        """进入桌面调整模式：记录进入前的位置/缩放，显示浮层控件。"""
        if self.adjust_mode:
            return
        if not self.isVisible():
            self.show()
        self.adjust_mode = True
        self._adjust_backup = (self.pos(), self.zoom)
        self._adjust_on_finished = on_finished
        self.setCursor(Qt.OpenHandCursor)
        self.adjust_panel = AdjustPanel(
            self, self._adjust_confirm, self._adjust_cancel, self._adjust_reset
        )
        self.adjust_panel.show()
        self.adjust_panel.raise_()

    def exit_adjust_mode(self):
        if not self.adjust_mode:
            return
        self.adjust_mode = False
        if self.adjust_panel is not None:
            self.adjust_panel.close()
            self.adjust_panel.deleteLater()
            self.adjust_panel = None
        self.unsetCursor()
        self.update()
        callback, self._adjust_on_finished = self._adjust_on_finished, None
        if callback:
            callback()

    def _adjust_confirm(self):
        """确认：保存当前位置与整体缩放并持久化，退出调整模式。"""
        self.config.pet_x, self.config.pet_y = self.x(), self.y()
        self.config.scale = self.zoom
        save_config(self.config)
        self.exit_adjust_mode()

    def _adjust_cancel(self):
        """取消：恢复进入前的位置与缩放，不写入配置。"""
        pos, zoom = self._adjust_backup
        self.apply_zoom(zoom, keep_center=False)
        self.move(pos)
        self.update()
        self.exit_adjust_mode()

    def _adjust_reset(self):
        """重置：恢复程序默认（右下角位置 + 1.0× 整体缩放），不退出模式。"""
        self.adjust_window_size()
        self.apply_zoom(1.0, keep_center=False)
        self.move_to_bottom_right()
        self.update()
        if self.adjust_panel is not None:
            self.adjust_panel.update_info(self.x(), self.y(), self.zoom)
            self.adjust_panel.follow_pet()

    def adjust_zoom(self, factor):
        """整体等比缩放：背景板、大图、左侧层、层间距、裁剪边界同步变化，
        以桌宠中心为锚点不跳位，窗口不超出屏幕可用区。"""
        self.apply_zoom(self.zoom * factor)
        if self.adjust_panel is not None:
            self.adjust_panel.update_info(self.x(), self.y(), self.zoom)
            self.adjust_panel.follow_pet()


# ---------- Wayland 会话默认走 XWayland（窗口绝对坐标能力） ----------
def _xcb_plugin_available():
    """检查 Qt xcb 平台插件是否可用（兼容系统安装与 PyInstaller 打包）。"""
    candidates = []
    plugin_dir = QLibraryInfo.location(QLibraryInfo.PluginsPath)
    if plugin_dir:
        candidates.append(os.path.join(plugin_dir, "platforms", "libqxcb.so"))
    for path in os.environ.get("QT_PLUGIN_PATH", "").split(os.pathsep):
        if path:
            candidates.append(os.path.join(path, "platforms", "libqxcb.so"))
            candidates.append(os.path.join(path, "libqxcb.so"))
    try:
        for path in QCoreApplication.libraryPaths():
            candidates.append(os.path.join(path, "platforms", "libqxcb.so"))
            candidates.append(os.path.join(path, "libqxcb.so"))
    except Exception:
        pass
    try:
        import PyQt5
        pkg_dir = os.path.dirname(PyQt5.__file__)
        candidates.append(os.path.join(pkg_dir, "Qt5", "plugins", "platforms", "libqxcb.so"))
    except Exception:
        pass
    if getattr(sys, "frozen", False):
        base = getattr(sys, "_MEIPASS", os.path.dirname(sys.executable))
        candidates.append(os.path.join(base, "PyQt5", "Qt5", "plugins", "platforms", "libqxcb.so"))
    return any(os.path.exists(path) for path in candidates)


def _select_qt_platform():
    """Wayland 会话下默认改用 XWayland(xcb)。

    本应用的移动/拖动/置底依赖窗口绝对坐标；Wayland 的 xdg_toplevel 不允许客户端
    定位窗口，原生 Wayland 下这些功能不可用。存在 DISPLAY（XWayland）时默认切到
    xcb；显式设置 QT_QPA_PLATFORM 时尊重用户选择（例如 wayland 或 xcb）。
    """
    if os.environ.get("QT_QPA_PLATFORM"):
        return None
    wayland_session = (bool(os.environ.get("WAYLAND_DISPLAY"))
                       or os.environ.get("XDG_SESSION_TYPE") == "wayland")
    display = os.environ.get("DISPLAY")
    if not wayland_session or not display:
        return None
    if display.startswith(":"):
        number = display[1:].split(".", 1)[0]
        if number and not os.path.exists(f"/tmp/.X11-unix/X{number}"):
            return ("Wayland 会话：未发现 XWayland 显示套接字，继续使用原生 Wayland"
                    "（窗口定位/拖动/置底不可用）。")
    if not _xcb_plugin_available():
        return ("Wayland 会话：未找到 xcb 平台插件，继续使用原生 Wayland"
                "（窗口定位/拖动/置底不可用）。")
    os.environ["QT_QPA_PLATFORM"] = "xcb"
    return ("Wayland 会话：使用 XWayland(xcb) 运行以支持窗口定位/拖动/置底；"
            "设置 QT_QPA_PLATFORM=wayland 可强制原生 Wayland。")


# ---------- 单实例与命令行（Linux 桌面自定义快捷键可执行 “启动命令 --toggle-z”） ----------
IPC_SERVER_NAME = "luotianyi-recycle-bin-pet"


def _send_ipc_command(command, timeout_ms=400):
    """向已运行的实例发送单行命令；成功返回 True。"""
    socket = QLocalSocket()
    socket.connectToServer(IPC_SERVER_NAME)
    if not socket.waitForConnected(timeout_ms):
        return False
    socket.write(command.encode("utf-8") + b"\n")
    socket.flush()
    socket.waitForBytesWritten(timeout_ms)
    socket.disconnectFromServer()
    return True


def main(argv=None):
    parser = argparse.ArgumentParser(
        prog="luotianyi-recycle-bin-pet",
        description=f"{PRODUCT_NAME} v{VERSION}（Linux 移植版）",
    )
    parser.add_argument(
        "--toggle-z", action="store_true",
        help="让已运行的实例切换窗口置顶/置底后退出；若没有实例则正常启动",
    )
    parser.add_argument(
        "--show-settings", action="store_true",
        help="让已运行的实例打开设置页后退出；若没有实例则正常启动",
    )
    args = parser.parse_args(argv)

    platform_note = _select_qt_platform()
    if platform_note:
        print(platform_note, flush=True)

    QApplication.setAttribute(Qt.AA_EnableHighDpiScaling, True)
    app = QApplication(sys.argv[:1])
    app.setQuitOnLastWindowClosed(False)
    app.setApplicationName(PRODUCT_NAME)
    app.setApplicationVersion(VERSION)
    app.setWindowIcon(load_app_icon())

    # 已运行实例：把命令转交过去后立即退出（避免重复托盘图标/桌宠）
    if args.toggle_z and _send_ipc_command("toggle-z"):
        sys.exit(0)
    if args.show_settings and _send_ipc_command("show-settings"):
        sys.exit(0)

    server = QLocalServer()
    if not server.listen(IPC_SERVER_NAME):
        # 区分“已有实例”与“残留 socket”：能连上就转交，否则清理残留后重建
        if _send_ipc_command("toggle-z" if args.toggle_z else "show-settings"):
            sys.exit(0)
        QLocalServer.removeServer(IPC_SERVER_NAME)
        if not server.listen(IPC_SERVER_NAME):
            print("警告：无法创建单实例 IPC 服务，继续启动（可能同时运行多个实例）")
            server = None

    pet = RecyclePet(ipc_server=server)
    if args.show_settings:
        # 没有已运行实例时也要真正打开设置页，而不是只启动桌宠
        QTimer.singleShot(0, pet.open_settings)
    sys.exit(app.exec_())
