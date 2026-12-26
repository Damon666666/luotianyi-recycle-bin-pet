# -*- coding: utf-8 -*-
"""
设置页与桌面调整模式浮层（UI 模块；布局/裁剪/绘制逻辑在 layout.py，参数与持久化在 config.py）。

- SettingsWindow：设置页
    · 顶部标题与版本信息（产品名，来自 appinfo）
    · 叠放分组编辑：每组只填“层数 + 锚点坐标”，动态增删组；
      起止层由 layout.derive_layer_ranges 按组顺序自动派生，并以只读方式展示
    · PreviewWidget：实时预览（满载：所有组的所有层均填满方块），
      复用桌面同一套 compute_layout / draw_layers / draw_background_plate /
      draw_right_image，仅做整体等比缩放适配
    · 图例：组编号 / 派生层范围 / 锚点坐标 / 是否发生裁剪
    · 半透明背景板开关
    · 桌宠位置与缩放的只读显示 + “进入桌面调整模式”按钮
- AdjustPanel：桌面调整模式浮层（产品名标题 + 确认 / 取消 / 重置 + 实时位置缩放 + 缩放控件）
"""

from PyQt5.QtCore import QPointF, QRectF, Qt, QTimer, pyqtSignal
from PyQt5.QtGui import QColor, QFont, QKeySequence, QPainter, QPen
from PyQt5.QtWidgets import (
    QApplication, QCheckBox, QFrame, QGroupBox, QHBoxLayout, QLabel,
    QPushButton, QRadioButton, QScrollArea, QSpinBox, QVBoxLayout, QWidget,
)

from .appinfo import PRODUCT_NAME, VERSION
from .config import (
    MAX_BAO_PER_LAYER, MAX_TOTAL_LAYERS, Z_BOTTOM, Z_TOP, GroupConfig,
    PLATE_RADIUS, SCALE_STEP, save_config,
)
from .hotkey import default_hint, hotkey_support, parse_hotkey_text
from .layout import (
    compute_layout, derive_layer_ranges, draw_background_plate, draw_layers,
    draw_right_image, group_clip_status, layer_bounds,
)
from .paths import load_app_icon

# 分组锚点标记用色（图例同色）
GROUP_COLORS = [QColor(c) for c in ("#2f9bff", "#ffab2e", "#5ce07c", "#ff5f6d", "#c58bff", "#ffe14d")]

CLIP_STATUS_TEXT = {
    "none": "正常",
    "partial": "部分裁剪",
    "full": "完全超出边界（不显示）",
    "empty": "无层",
}

ANCHOR_RANGE = (-2000, 2000)   # 锚点输入框/拖拽的取值范围

# 兼容旧引用：实际文案由 hotkey.default_hint() 按运行平台动态给出
HOTKEY_DEFAULT_HINT = "系统级全局快捷键：在任意程序中按下即可在置顶 / 置底之间切换。"


class PreviewWidget(QWidget):
    """实时预览：满载展示（所有组的所有层填满方块），世界坐标 = 桌面 1.0× 基准坐标，
    绘制时仅做整体等比缩放 + 平移适配；背景板与右侧大图与桌面共用同一绘制函数。"""

    changed = pyqtSignal()      # 拖拽锚点过程中（实时同步输入框/图例）
    finished = pyqtSignal()     # 拖拽结束时（持久化）

    def __init__(self, pet, config, parent=None):
        super().__init__(parent)
        self.pet = pet
        self.config = config
        self.setMouseTracking(True)
        self.setMinimumSize(420, 300)
        self.dragging_group = None
        self.hover_group = None
        self._drag_last = QPointF()

    def _full_item_count(self):
        """满载文件数：让派生出的每一层都装填 MAX_BAO_PER_LAYER 个方块，
        与当前回收站实际数量无关。"""
        ranges = derive_layer_ranges(self.config.group_configs)
        return ranges[-1][1] * MAX_BAO_PER_LAYER if ranges else 0

    def current_layout(self):
        """满载布局：与桌面 draw_left 同一函数、同一参数源（1.0× 基准坐标）。"""
        return compute_layout(
            self.config.group_configs,
            self.pet.base_rect(),
            self.pet.base_scale,
            self._full_item_count(),
        )

    def _pixmaps(self):
        return self.pet.layer_pixmaps()

    def _world_rect(self, layout):
        """预览世界范围 = 窗口矩形 ∪ 全部层包围盒（外扩边距）。"""
        world = QRectF(layout.window_rect)
        for item in layout.items:
            bounds = layer_bounds(item, self._pixmaps(), layout.scale)
            if not bounds.isEmpty():
                world = world.united(bounds)
        world = world.adjusted(-36, -36, 36, 36)
        if world.width() <= 0 or world.height() <= 0:
            world = QRectF(-160, -160, 320, 320)
        return world

    def _transform(self, layout):
        """世界坐标 → 预览坐标 的整体等比缩放与偏移（只做缩放适配）。"""
        world = self._world_rect(layout)
        s = min(self.width() / world.width(), self.height() / world.height())
        offset = QPointF(
            (self.width() - world.width() * s) / 2.0 - world.left() * s,
            (self.height() - world.height() * s) / 2.0 - world.top() * s,
        )
        return world, s, offset

    def _to_world(self, pos, s, offset):
        return QPointF((pos.x() - offset.x()) / s, (pos.y() - offset.y()) / s)

    def paintEvent(self, event):
        painter = QPainter(self)
        painter.setRenderHint(QPainter.Antialiasing)
        painter.setRenderHint(QPainter.SmoothPixmapTransform)
        painter.fillRect(self.rect(), QColor(36, 39, 46))

        layout = self.current_layout()
        world, s, offset = self._transform(layout)
        painter.translate(offset)
        painter.scale(s, s)

        pixmaps = self._pixmaps()
        boundary = layout.boundary_rect
        right_rect = self.pet.get_right_rect()   # 与桌面同一计算（1.0× 基准坐标）
        center = layout.window_rect.center()

        # ① 满载底图（半透明、不裁剪）：看清全部长条与锚点
        draw_layers(painter, layout, pixmaps, clip_rect=None, opacity=0.35)

        # ② 半透明背景板（与桌面同一开关、同一样式）
        draw_background_plate(painter, right_rect, self.config.background_enabled)

        # ③ 裁剪后的实际层显示（与桌面同一裁剪边界）
        draw_layers(painter, layout, pixmaps, clip_rect=boundary)

        # ④ 右侧大图（绘制顺序与桌面一致：覆盖边界内的层）
        draw_right_image(painter, right_rect, self.pet.default_image)

        # ⑤ 右侧区域边界（= 裁剪边界，与桌面一致）
        painter.setPen(QPen(QColor(120, 185, 255), 1.5 / s, Qt.DashLine))
        painter.setBrush(QColor(255, 255, 255, 20))
        painter.drawRoundedRect(boundary, PLATE_RADIUS, PLATE_RADIUS)
        font = QFont()
        font.setPixelSize(max(10, round(11 / s)))
        painter.setFont(font)
        painter.setPen(QColor(150, 200, 255))
        painter.drawText(boundary.topLeft() + QPointF(4, -6), "右侧区域边界")

        # ⑥ 锚点标记（组编号圆点，可拖拽）
        for gi, group in enumerate(self.config.group_configs):
            pos = QPointF(center.x() + group.anchor_x, center.y() + group.anchor_y)
            color = GROUP_COLORS[gi % len(GROUP_COLORS)]
            r = 7.0
            painter.setBrush(color)
            painter.setPen(QPen(QColor(255, 255, 255, 230), 1.4 / s))
            painter.drawEllipse(pos, r, r)
            painter.setFont(font)
            painter.setPen(QColor(15, 17, 22))
            painter.drawText(QRectF(pos.x() - r, pos.y() - r, 2 * r, 2 * r), Qt.AlignCenter, str(gi + 1))

        # 未添加分组提示
        if not self.config.group_configs:
            painter.resetTransform()
            painter.setPen(QColor(160, 166, 176))
            painter.setFont(self.font())
            painter.drawText(self.rect(), Qt.AlignCenter, "未添加分组：没有叠放层（点“＋ 添加分组”）")

        painter.end()

    # ---------- 锚点拖拽 ----------
    def _anchor_pos(self, group, layout):
        c = layout.window_rect.center()
        return QPointF(c.x() + group.anchor_x, c.y() + group.anchor_y)

    def _hit_group(self, world_pos):
        layout = self.current_layout()
        for gi, group in enumerate(self.config.group_configs):
            ap = self._anchor_pos(group, layout)
            if abs(world_pos.x() - ap.x()) + abs(world_pos.y() - ap.y()) <= 16:
                return gi
        return None

    def mousePressEvent(self, event):
        if event.button() == Qt.LeftButton:
            layout = self.current_layout()
            _, s, offset = self._transform(layout)
            wpos = self._to_world(QPointF(event.pos()), s, offset)
            gi = self._hit_group(wpos)
            if gi is not None:
                self.dragging_group = gi
                self._drag_last = wpos
                self.setCursor(Qt.ClosedHandCursor)
                event.accept()
                return
        super().mousePressEvent(event)

    def mouseMoveEvent(self, event):
        layout = self.current_layout()
        _, s, offset = self._transform(layout)
        wpos = self._to_world(QPointF(event.pos()), s, offset)

        if self.dragging_group is not None:
            delta = wpos - self._drag_last
            self._drag_last = wpos
            group = self.config.group_configs[self.dragging_group]
            group.anchor_x = max(ANCHOR_RANGE[0], min(ANCHOR_RANGE[1], group.anchor_x + round(delta.x())))
            group.anchor_y = max(ANCHOR_RANGE[0], min(ANCHOR_RANGE[1], group.anchor_y + round(delta.y())))
            self.changed.emit()
            self.update()
            event.accept()
            return

        hover = self._hit_group(wpos)
        if hover != self.hover_group:
            self.hover_group = hover
            self.setCursor(Qt.OpenHandCursor if hover is not None else Qt.ArrowCursor)
        super().mouseMoveEvent(event)

    def mouseReleaseEvent(self, event):
        if event.button() == Qt.LeftButton and self.dragging_group is not None:
            self.dragging_group = None
            self.finished.emit()
            event.accept()
            return
        super().mouseReleaseEvent(event)


class GroupRow(QWidget):
    """一组叠放参数的编辑行：只填层数与锚点坐标；起止层由程序派生并只读展示。"""

    changed = pyqtSignal()
    remove_requested = pyqtSignal(QWidget)

    def __init__(self, group, index, parent=None):
        super().__init__(parent)
        self.group = group
        self.index = index

        layout = QHBoxLayout(self)
        layout.setContentsMargins(6, 2, 6, 2)
        layout.addWidget(QLabel(f"组{index + 1}"))

        layout.addWidget(QLabel("层数"))
        self.count_spin = QSpinBox()
        self.count_spin.setRange(1, 999)
        self.count_spin.setToolTip("本组包含几层（至少 1 层）")
        layout.addWidget(self.count_spin)

        layout.addWidget(QLabel("X"))
        self.x_spin = QSpinBox()
        self.x_spin.setRange(*ANCHOR_RANGE)
        layout.addWidget(self.x_spin)

        layout.addWidget(QLabel("Y"))
        self.y_spin = QSpinBox()
        self.y_spin.setRange(*ANCHOR_RANGE)
        layout.addWidget(self.y_spin)

        # 派生层范围（只读展示）
        self.derived_label = QLabel()
        self.derived_label.setMinimumWidth(96)
        self.derived_label.setStyleSheet("color: #7fb3ff;")
        layout.addWidget(self.derived_label)

        remove_btn = QPushButton("删除")
        remove_btn.setFixedWidth(52)
        remove_btn.clicked.connect(lambda: self.remove_requested.emit(self))
        layout.addWidget(remove_btn)

        self.count_spin.valueChanged.connect(self._on_count_changed)
        self.x_spin.valueChanged.connect(self._on_x_changed)
        self.y_spin.valueChanged.connect(self._on_y_changed)

        self.sync_from_group()

    def sync_from_group(self):
        """把 GroupConfig 的当前值同步到输入框（不触发写回），供预览拖拽后刷新。"""
        for spin, value in (
            (self.count_spin, self.group.layer_count),
            (self.x_spin, self.group.anchor_x),
            (self.y_spin, self.group.anchor_y),
        ):
            spin.blockSignals(True)
            spin.setValue(value)
            spin.blockSignals(False)

    def set_derived_range(self, start_layer, end_layer):
        """只读展示派生出的层范围（1 起、含）。"""
        self.derived_label.setText(f"→ 第 {start_layer}~{end_layer} 层")

    def _on_count_changed(self, value):
        self.group.layer_count = value
        self.changed.emit()

    def _on_x_changed(self, value):
        self.group.anchor_x = value
        self.changed.emit()

    def _on_y_changed(self, value):
        self.group.anchor_y = value
        self.changed.emit()


class HotkeyCaptureButton(QPushButton):
    """快捷键录入控件：点击进入捕获状态，按下合法组合键即完成录入；
    Esc 或失焦取消；单独修饰键/非法组合给出提示。"""

    captured = pyqtSignal(str)      # 已捕获合法组合的可读文本（PortableText）
    cancelled = pyqtSignal()        # Esc / 失焦取消
    failed = pyqtSignal(str)        # 非法组合提示

    _MODIFIER_KEYS = (Qt.Key_Control, Qt.Key_Alt, Qt.Key_Shift, Qt.Key_Meta, Qt.Key_AltGr)
    _MOD_MASK = Qt.ControlModifier | Qt.AltModifier | Qt.ShiftModifier | Qt.MetaModifier

    def __init__(self, text="点击录入快捷键", parent=None):
        super().__init__(text, parent)
        self.base_text = text
        self.capturing = False

    def start_capture(self):
        self.capturing = True
        self.setText("请按下组合键…（Esc 取消）")
        self.setFocus()

    def _stop(self):
        self.capturing = False
        self.setText(self.base_text)

    def keyPressEvent(self, event):
        if not self.capturing:
            return super().keyPressEvent(event)

        key = event.key()
        if key == Qt.Key_Escape:
            self._stop()
            self.cancelled.emit()
            event.accept()
            return
        if key in self._MODIFIER_KEYS:
            event.accept()   # 单独修饰键：等待主键，不结束录入
            return

        mask = int(event.modifiers() & self._MOD_MASK)
        if not mask:
            self.failed.emit("请至少按住一个修饰键（Ctrl/Alt/Shift/Win，Linux 下 Win 为 Super/Meta）再按主键")
            event.accept()
            return

        text = QKeySequence(key | mask).toString(QKeySequence.PortableText)
        mods, reason = parse_hotkey_text(text)
        if mods is None:
            self.failed.emit(reason)
            event.accept()
            return

        self._stop()
        self.captured.emit(text)
        event.accept()

    def focusOutEvent(self, event):
        if self.capturing:
            self._stop()
            self.cancelled.emit()
        super().focusOutEvent(event)


class SettingsWindow(QWidget):
    """设置页：产品名标题/版本 + 分组编辑（层数+锚点，起止层派生）+ 满载实时预览/图例
    + 背景板开关 + 位置缩放入口。"""

    def __init__(self, pet, config):
        super().__init__()
        self.pet = pet
        self.config = config
        self.rows = []

        self.setWindowTitle(f"{PRODUCT_NAME} · 设置")
        self.setWindowIcon(load_app_icon())
        self.setMinimumSize(900, 560)
        self.resize(980, 680)

        root = QVBoxLayout(self)
        root.setContentsMargins(12, 12, 12, 12)

        # 顶部标题 / 版本信息（产品名，来自 appinfo 单一来源）
        header = QLabel(f"{PRODUCT_NAME}  v{VERSION}")
        header.setStyleSheet("font-size: 16px; font-weight: bold; color: #d7dbe2;")
        root.addWidget(header)

        body = QWidget()
        body_lay = QHBoxLayout(body)
        body_lay.setContentsMargins(0, 0, 0, 0)

        # ---------- 左侧：控制区 ----------
        left = QWidget()
        left_lay = QVBoxLayout(left)
        left_lay.setContentsMargins(0, 0, 0, 0)

        # 叠放分组编辑
        group_box = QGroupBox("左侧叠放分组（每组只填层数与锚点；起止层按组顺序自动派生）")
        gb_lay = QVBoxLayout(group_box)
        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        self.rows_host = QWidget()
        self.rows_lay = QVBoxLayout(self.rows_host)
        self.rows_lay.setContentsMargins(0, 0, 0, 0)
        self.rows_lay.setSpacing(4)
        scroll.setWidget(self.rows_host)
        gb_lay.addWidget(scroll, 1)
        add_btn = QPushButton("＋ 添加分组")
        add_btn.clicked.connect(self._add_group)
        gb_lay.addWidget(add_btn)
        self.layer_hint = QLabel()
        self.layer_hint.setWordWrap(True)
        gb_lay.addWidget(self.layer_hint)
        left_lay.addWidget(group_box, 1)

        # 背景板开关
        plate_box = QGroupBox("半透明背景板")
        plate_lay = QVBoxLayout(plate_box)
        self.bg_check = QCheckBox("显示右侧半透明背景板")
        self.bg_check.setChecked(self.config.background_enabled)
        self.bg_check.toggled.connect(self._on_background_toggled)
        plate_lay.addWidget(self.bg_check)
        left_lay.addWidget(plate_box)

        # 窗口层级与全局快捷键
        z_box = QGroupBox("窗口层级与全局快捷键")
        z_lay = QVBoxLayout(z_box)

        z_row = QHBoxLayout()
        z_row.addWidget(QLabel("窗口层级"))
        self.z_top_radio = QRadioButton("置顶")
        self.z_bottom_radio = QRadioButton("置底")
        z_row.addWidget(self.z_top_radio)
        z_row.addWidget(self.z_bottom_radio)
        z_row.addStretch()
        z_lay.addLayout(z_row)

        hk_row = QHBoxLayout()
        self.hotkey_btn = HotkeyCaptureButton()
        self.hotkey_label = QLabel()
        self.hotkey_clear_btn = QPushButton("清空")
        hk_row.addWidget(self.hotkey_btn)
        hk_row.addWidget(self.hotkey_label)
        hk_row.addWidget(self.hotkey_clear_btn)
        hk_row.addStretch()
        z_lay.addLayout(hk_row)

        self.hotkey_supported, self.hotkey_unsupported_reason = hotkey_support()
        self.hotkey_hint = QLabel(default_hint())
        self.hotkey_hint.setWordWrap(True)
        z_lay.addWidget(self.hotkey_hint)
        if not self.hotkey_supported:
            self.hotkey_btn.setEnabled(False)
            self.hotkey_hint.setStyleSheet("color: #e0a23e;")

        left_lay.addWidget(z_box)

        # 位置与缩放（只读 + 调整模式入口）
        pos_box = QGroupBox("桌宠位置与缩放")
        pos_lay = QVBoxLayout(pos_box)
        self.pos_label = QLabel()
        self.scale_label = QLabel()
        self.adjust_btn = QPushButton("进入桌面调整模式")
        self.adjust_btn.clicked.connect(self._enter_adjust_mode)
        tip = QLabel("操作说明：拖拽移动桌宠；滚轮或浮层 −/＋ 对桌宠整体等比缩放（0.5×–2.0×，"
                     "以桌宠中心为锚点，不跳位）；浮层内确认 / 取消 / 重置。确认后保存，刷新或重启保持。")
        tip.setWordWrap(True)
        pos_lay.addWidget(self.pos_label)
        pos_lay.addWidget(self.scale_label)
        pos_lay.addWidget(self.adjust_btn)
        pos_lay.addWidget(tip)
        left_lay.addWidget(pos_box)
        left_lay.addStretch()

        # ---------- 右侧：实时预览 + 图例 ----------
        right = QWidget()
        right_lay = QVBoxLayout(right)
        right_lay.setContentsMargins(0, 0, 0, 0)
        right_lay.addWidget(QLabel("实时预览（满载：所有层均填满方块；与桌面共用同一套布局/裁剪/绘制，仅整体等比缩放适配）"))
        self.preview = PreviewWidget(self.pet, self.config)
        self.preview.changed.connect(self._on_preview_changed)
        self.preview.finished.connect(self._on_preview_finished)
        right_lay.addWidget(self.preview, 1)

        self.legend = QLabel()
        self.legend.setWordWrap(True)
        self.legend.setTextFormat(Qt.RichText)
        self.legend.setStyleSheet(
            "QLabel { background: #23262d; border-radius: 6px; padding: 8px; color: #d7dbe2; }"
        )
        right_lay.addWidget(self.legend)

        body_lay.addWidget(left, 2)
        body_lay.addWidget(right, 3)
        root.addWidget(body, 1)

        self.z_top_radio.toggled.connect(lambda on: on and self.pet.set_z_order(Z_TOP))
        self.z_bottom_radio.toggled.connect(lambda on: on and self.pet.set_z_order(Z_BOTTOM))
        self.hotkey_btn.clicked.connect(self.hotkey_btn.start_capture)
        self.hotkey_btn.captured.connect(self._on_hotkey_captured)
        self.hotkey_btn.cancelled.connect(lambda: self._reset_hotkey_hint())
        self.hotkey_btn.failed.connect(self._on_hotkey_capture_failed)
        self.hotkey_clear_btn.clicked.connect(self._on_hotkey_clear)

        self._rebuild_rows()
        self.refresh_info()
        self.refresh_z_order_state()
        self.refresh_legend()

        # 回收站数量定时变化时，预览与图例随之更新
        self.refresh_timer = QTimer(self)
        self.refresh_timer.timeout.connect(self._periodic_refresh)
        self.refresh_timer.start(1500)

    # ---------- 分组编辑与派生 ----------
    def _rebuild_rows(self):
        while self.rows_lay.count():
            item = self.rows_lay.takeAt(0)
            if item.widget():
                item.widget().deleteLater()
        self.rows = []
        for index, group in enumerate(self.config.group_configs):
            row = GroupRow(group, index)
            row.changed.connect(self._on_group_changed)
            row.remove_requested.connect(self._remove_group)
            self.rows_lay.addWidget(row)
            self.rows.append(row)
        self.rows_lay.addStretch()
        self._refresh_derived()

    def _sync_rows(self):
        for row in self.rows:
            row.sync_from_group()
        self._refresh_derived()

    def _refresh_derived(self):
        """按组顺序重新派生起止层：更新每行的只读展示与总层数提示（不修改用户输入）。"""
        ranges = derive_layer_ranges(self.config.group_configs)
        for row, (start, end) in zip(self.rows, ranges):
            row.set_derived_range(start + 1, end)
        total = ranges[-1][1] if ranges else 0
        if total > MAX_TOTAL_LAYERS:
            self.layer_hint.setStyleSheet("color: #e0a23e;")
            self.layer_hint.setText(
                f"提示：派生总层数为 {total}，超过建议上限 {MAX_TOTAL_LAYERS}，"
                "叠放可能超出屏幕范围。已保留你的输入，请自行调整各组层数。")
        else:
            self.layer_hint.setStyleSheet("color: #8a929e;")
            self.layer_hint.setText(f"自动派生：共 {total} 层（按组顺序从第 1 层开始累加）。")

    def _on_group_changed(self):
        """分组参数变化：立即重新派生 → 写回 config → 预览/图例即时更新 → 桌面重绘。"""
        self._refresh_derived()
        self.preview.update()
        self.refresh_legend()
        self.pet.update()
        save_config(self.config)

    def _on_preview_changed(self):
        """预览中拖拽锚点：同步输入框与图例（拖动过程中不落盘）。"""
        self._sync_rows()
        self.preview.update()
        self.refresh_legend()
        self.pet.update()

    def _on_preview_finished(self):
        save_config(self.config)

    def _add_group(self):
        last = self.config.group_configs[-1] if self.config.group_configs else None
        new_group = GroupConfig(
            layer_count=2,
            anchor_x=last.anchor_x if last else 0,
            anchor_y=last.anchor_y if last else 0,
        )
        self.config.group_configs.append(new_group)
        self._rebuild_rows()
        self._on_group_changed()

    def _remove_group(self, row):
        if row.group in self.config.group_configs:
            self.config.group_configs.remove(row.group)
        self._rebuild_rows()
        self._on_group_changed()

    # ---------- 背景板 / 位置缩放 ----------
    def _on_background_toggled(self, checked):
        self.config.background_enabled = checked
        self.preview.update()
        self.pet.update()
        save_config(self.config)

    def refresh_info(self):
        self.pos_label.setText(f"当前位置：X {self.pet.x()}, Y {self.pet.y()}")
        self.scale_label.setText(f"当前缩放：{self.pet.zoom * 100:.0f}%")

    # ---------- 窗口层级 / 全局快捷键（与托盘、快捷键共用同一状态源） ----------
    def refresh_z_order_state(self):
        """从统一状态源（config）同步层级单选与快捷键显示（含快捷键/托盘触发的变更）。"""
        top = self.config.window_z_order == Z_TOP
        for radio, checked in ((self.z_top_radio, top), (self.z_bottom_radio, not top)):
            radio.blockSignals(True)
            radio.setChecked(checked)
            radio.blockSignals(False)
        self._refresh_hotkey_display()

    def _refresh_hotkey_display(self):
        self.hotkey_label.setText("当前：" + (self.config.hotkey or "未设置"))
        self.hotkey_clear_btn.setEnabled(bool(self.config.hotkey))

    def _reset_hotkey_hint(self):
        supported, reason = hotkey_support()
        self.hotkey_hint.setStyleSheet("color: #8a929e;" if supported else "color: #e0a23e;")
        self.hotkey_hint.setText(default_hint() if supported else reason)

    def _on_hotkey_capture_failed(self, reason):
        self.hotkey_hint.setStyleSheet("color: #e0a23e;")
        self.hotkey_hint.setText(reason)

    def _on_hotkey_captured(self, text):
        if self.pet.set_hotkey(text):
            self.hotkey_hint.setStyleSheet("color: #8a929e;")
            self.hotkey_hint.setText(f"已注册全局快捷键 {text}：在任意程序中按下即可切换置顶 / 置底。")
        else:
            # 注册失败：pet 已弹窗明确提示并保留原快捷键，仅刷新显示
            self._reset_hotkey_hint()
        self._refresh_hotkey_display()

    def _on_hotkey_clear(self):
        self.pet.clear_hotkey()
        self._reset_hotkey_hint()
        self._refresh_hotkey_display()

    def _enter_adjust_mode(self):
        self.hide()   # 设置页隐藏，桌宠回到桌面可操作状态
        self.pet.enter_adjust_mode(on_finished=self._adjust_finished)

    def _adjust_finished(self):
        self.refresh_info()
        self.show()
        self.raise_()
        self.activateWindow()

    # ---------- 图例与刷新 ----------
    def refresh_legend(self):
        layout = self.preview.current_layout()
        pixmaps = self.preview._pixmaps()
        ranges = derive_layer_ranges(self.config.group_configs)
        lines = []
        for index, (group, (start, end)) in enumerate(zip(self.config.group_configs, ranges)):
            color = GROUP_COLORS[index % len(GROUP_COLORS)].name()
            status = group_clip_status(index, layout, pixmaps)
            lines.append(
                f'<span style="color:{color};">●</span> 组{index + 1} · '
                f'层 {start + 1}~{end}（派生） · '
                f'锚点({group.anchor_x}, {group.anchor_y}) · {CLIP_STATUS_TEXT[status]}'
            )
        header = ("<b>图例</b>：圆点 = 组锚点（可在预览中拖拽）；虚线框 = 右侧区域边界，"
                  "框外部分不渲染；半透明 = 完整长条位置，实色 = 裁剪后实际显示；"
                  "预览为 1.0× 基准（用户缩放仅整体放大/缩小，不改变相对关系）。<br>")
        self.legend.setText(header + "<br>".join(lines))

    def _periodic_refresh(self):
        if self.isVisible():
            self.preview.update()
            self.refresh_legend()

    def showEvent(self, event):
        super().showEvent(event)
        self.refresh_info()
        self.refresh_z_order_state()
        self.refresh_legend()
        self.preview.update()

    def closeEvent(self, event):
        self.pet.settings_window = None
        super().closeEvent(event)


ADJUST_PANEL_QSS = """
QFrame#adjustBox {
    background: rgba(30, 32, 38, 240);
    border: 1px solid rgba(255, 255, 255, 45);
    border-radius: 10px;
}
QLabel#title { color: #ffffff; font-size: 14px; font-weight: bold; }
QLabel#info { color: #ffffff; font-size: 13px; }
QLabel#hint { color: #9aa2ad; font-size: 11px; }
QPushButton {
    background: #3a404c; color: #e8eaee; border: none;
    border-radius: 4px; padding: 5px 14px; font-size: 12px;
}
QPushButton:hover { background: #4a5160; }
QPushButton#confirmBtn { background: #2f8f5b; }
QPushButton#confirmBtn:hover { background: #37a76b; }
"""


class AdjustPanel(QWidget):
    """桌面调整模式浮层：产品名标题 + 实时位置/缩放显示 + 确认 / 取消 / 重置 + 整体缩放控件。"""

    def __init__(self, pet, on_confirm, on_cancel, on_reset):
        super().__init__(pet, Qt.FramelessWindowHint | Qt.Window)
        self.setAttribute(Qt.WA_TranslucentBackground)
        self.pet = pet
        self.setWindowIcon(load_app_icon())
        self.setStyleSheet(ADJUST_PANEL_QSS)

        box = QFrame()
        box.setObjectName("adjustBox")
        lay = QVBoxLayout(box)
        lay.setContentsMargins(14, 10, 14, 10)

        title = QLabel(f"{PRODUCT_NAME} · 调整模式")
        title.setObjectName("title")
        lay.addWidget(title)

        self.info_label = QLabel()
        self.info_label.setObjectName("info")
        lay.addWidget(self.info_label)

        btn_lay = QHBoxLayout()
        self.zoom_out_btn = QPushButton("−")
        self.zoom_in_btn = QPushButton("＋")
        self.confirm_btn = QPushButton("确认")
        self.confirm_btn.setObjectName("confirmBtn")
        self.cancel_btn = QPushButton("取消")
        self.reset_btn = QPushButton("重置")
        for btn in (self.zoom_out_btn, self.zoom_in_btn, self.confirm_btn, self.cancel_btn, self.reset_btn):
            btn_lay.addWidget(btn)
        lay.addLayout(btn_lay)

        hint = QLabel("拖拽移动 · 滚轮 / −＋ 整体等比缩放（0.5×–2.0×）")
        hint.setObjectName("hint")
        lay.addWidget(hint)

        outer = QVBoxLayout(self)
        outer.setContentsMargins(0, 0, 0, 0)
        outer.addWidget(box)

        self.zoom_in_btn.clicked.connect(lambda: pet.adjust_zoom(SCALE_STEP))
        self.zoom_out_btn.clicked.connect(lambda: pet.adjust_zoom(1.0 / SCALE_STEP))
        self.confirm_btn.clicked.connect(on_confirm)
        self.cancel_btn.clicked.connect(on_cancel)
        self.reset_btn.clicked.connect(on_reset)

        self.update_info(pet.x(), pet.y(), pet.zoom)

    def update_info(self, x, y, zoom):
        self.info_label.setText(f"位置：{x}, {y}    缩放：{zoom * 100:.0f}%")

    def follow_pet(self):
        """跟随桌宠停靠（优先下方，越界时换上方），并限制在屏幕可用区内。"""
        screen = QApplication.primaryScreen()
        if not screen:
            return
        geo = screen.availableGeometry()
        x = max(geo.left() + 6, min(self.pet.x(), geo.right() - self.width() - 6))
        y = self.pet.y() + self.pet.height() + 8
        if y + self.height() > geo.bottom():
            y = self.pet.y() - self.height() - 8
        y = max(geo.top() + 6, min(y, geo.bottom() - self.height() - 6))
        self.move(x, y)

    def showEvent(self, event):
        super().showEvent(event)
        self.follow_pet()
