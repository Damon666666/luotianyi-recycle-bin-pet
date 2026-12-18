# -*- coding: utf-8 -*-
"""
叠放布局、边界裁剪与共享绘制（桌宠与设置页预览共用同一套实现）。

坐标约定：所有函数在“1.0× 基准坐标系”中工作（窗口基准尺寸由主窗口按屏幕计算）。
用户缩放由主窗口/预览对 QPainter 施加的整体等比变换统一实现，因此：
- 内部布局（层间距、元素相对位置、背景板、右侧大图）的计算基准不随用户缩放变化；
- 所有可见元素（背景板含圆角、大图含动画帧、左侧层、裁剪边界）随缩放同步变化。

- derive_layer_ranges：按组顺序从第 1 层累加派生每组起止层（起止层不写入配置）。
- compute_layout：由派生层范围计算每层中心；组内第 k 层中心 y = 窗口中心 y + anchor_y
  − k × BASE_LAYER_DISTANCE × 基准层缩放。
- draw_layers / draw_background_plate / draw_right_image：桌面与预览共用的绘制函数；
  draw_layers 的 clip_rect 为裁剪边界（右侧区域=窗口矩形），边界外部分不渲染。
- layer_bounds / group_clip_status：层包围盒与分组裁剪状态，供预览图例使用。
"""

import math
from dataclasses import dataclass, field

from PyQt5.QtCore import QRectF, Qt
from PyQt5.QtGui import QColor, QPen

from .config import (
    BASE_LAYER_DISTANCE, LAYER_ELEMENTS, MAX_BAO_PER_LAYER,
    PLATE_COLOR, PLATE_RADIUS,
)


def compute_total_layers(item_count):
    """叠放总层数 = 文件数 ÷ 每层容量，向上取整（原 draw_left 的计算方式）。"""
    return math.ceil(item_count / MAX_BAO_PER_LAYER) if item_count > 0 else 0


def derive_layer_ranges(group_configs):
    """按组的先后顺序，从第 1 层（层号 0）开始依次累加每组的层数，
    派生每组起始层与结束层（0 起、结束层不含）。组顺序即叠放顺序。"""
    ranges = []
    next_start = 0
    for group in group_configs:
        ranges.append((next_start, next_start + group.layer_count))
        next_start += group.layer_count
    return ranges


@dataclass
class LayerItem:
    """一层的绘制信息（布局计算结果，渲染层只读）。"""
    layer_index: int          # 全局层号（0 起，由派生层范围决定）
    group_index: int          # 所属分组编号
    group_layer_index: int    # 组内序号（0 起，第 0 层即锚点层）
    center_x: float
    center_y: float
    file_count: int           # 本层实际文件数（1~MAX_BAO_PER_LAYER）
    first_item_index: int     # 本层第一个文件的全序号


@dataclass
class Layout:
    """一次叠放布局计算结果。"""
    total_layers: int = 0
    items: list = field(default_factory=list)
    window_rect: QRectF = field(default_factory=QRectF)   # 锚点参照系，同时即裁剪边界（右侧区域=窗口）
    scale: float = 1.0                                    # 基准层缩放（与用户缩放无关）

    @property
    def boundary_rect(self):
        """裁剪边界：右侧区域（窗口矩形），边界外不渲染。"""
        return self.window_rect


def compute_layout(group_configs, window_rect, scale, item_count):
    """由分组配置（层数按组顺序派生起止层）实时计算每层中心（不写死任何分组或坐标）。"""
    layout = Layout(
        total_layers=compute_total_layers(item_count),
        window_rect=QRectF(window_rect),
        scale=scale,
    )
    center = layout.window_rect.center()
    layer_step = BASE_LAYER_DISTANCE * scale   # 组内相邻层中心距（基准坐标系）

    ranges = derive_layer_ranges(group_configs)
    for group_index, (group, (start_layer, end_layer)) in enumerate(zip(group_configs, ranges)):
        for k in range(end_layer - start_layer):
            layer_index = start_layer + k
            if layer_index >= layout.total_layers:
                break   # 与原程序一致：超过总层数即停止
            first_item_index = layer_index * MAX_BAO_PER_LAYER
            layout.items.append(LayerItem(
                layer_index=layer_index,
                group_index=group_index,
                group_layer_index=k,
                center_x=center.x() + group.anchor_x,
                center_y=center.y() + group.anchor_y - k * layer_step,
                file_count=min(MAX_BAO_PER_LAYER, item_count - first_item_index),
                first_item_index=first_item_index,
            ))
    return layout


def draw_layers(painter, layout, pixmaps, clip_rect=None, fade_from=None, opacity=1.0):
    """
    绘制全部叠放层（桌面与预览共用，逐像素复刻原 draw_left 的绘制方式）。

    clip_rect：裁剪边界（桌面/预览均传窗口矩形），边界外部分不渲染；
               None 时不裁剪（预览底图显示完整长条用）。
    fade_from：全序号 >= fade_from 的 bao 半透明显示（拖拽预览的新文件），None 时全部不透明。
    """
    painter.save()
    if opacity != 1.0:
        painter.setOpacity(painter.opacity() * opacity)
    if clip_rect is not None:
        painter.setClipRect(clip_rect)

    scale = layout.scale
    back_scaled_w = pixmaps["long_back"].width() * scale
    back_scaled_h = pixmaps["long_back"].height() * scale
    front_scaled_w = pixmaps["long_front"].width() * scale
    front_scaled_h = pixmaps["long_front"].height() * scale
    bao_scaled_w = pixmaps["bao"].width() * scale
    bao_scaled_h = pixmaps["bao"].height() * scale

    sorted_elems = sorted(LAYER_ELEMENTS, key=lambda e: e[3], reverse=True)

    for item in layout.items:
        painter.save()
        painter.translate(item.center_x, item.center_y)

        for elem in sorted_elems:
            etype, x, y = elem[0], elem[1], elem[2]
            if etype == "long_back":
                draw_layer_image(painter, pixmaps["long_back"], x, y, scale, back_scaled_w, back_scaled_h)
            elif etype == "long_front":
                draw_layer_image(painter, pixmaps["long_front"], x, y, scale, front_scaled_w, front_scaled_h)
            elif etype == "bao":
                bao_index = elem[4] if len(elem) > 4 else 0
                if bao_index >= item.file_count:
                    continue
                is_new = fade_from is not None and (item.first_item_index + bao_index) >= fade_from
                if is_new:
                    painter.save()
                    painter.setOpacity(0.5)
                    draw_layer_image(painter, pixmaps["bao"], x, y, scale, bao_scaled_w, bao_scaled_h)
                    painter.restore()
                else:
                    draw_layer_image(painter, pixmaps["bao"], x, y, scale, bao_scaled_w, bao_scaled_h)

        painter.restore()

    painter.restore()


def draw_layer_image(painter, pixmap, orig_x, orig_y, scale, scaled_w, scaled_h):
    """以层中心为原点绘制一个元素（原 draw_layer_image 原样迁移）。"""
    if pixmap.isNull():
        return
    x = orig_x * scale - scaled_w / 2
    y = orig_y * scale - scaled_h / 2
    scaled_pix = pixmap.scaled(int(scaled_w), int(scaled_h), Qt.KeepAspectRatio, Qt.SmoothTransformation)
    painter.drawPixmap(int(x), int(y), scaled_pix)


# ---------- 右侧区域：边界计算 / 背景板 / 大图（桌面与预览共用） ----------

def compute_right_rect(window_rect, image_pixmap):
    """窗口内按图片宽高比居中得到的右侧背景框（原 get_right_rect 的算法，
    坐标基准由调用方决定——桌面传 1.0× 基准窗口矩形）。"""
    rect = QRectF(window_rect)
    target_rect = rect
    if image_pixmap is not None and not image_pixmap.isNull():
        img_ratio = image_pixmap.width() / image_pixmap.height()
        target_w = rect.width()
        target_h = target_w / img_ratio
        if target_h > rect.height():
            target_h = rect.height()
            target_w = target_h * img_ratio
        target_rect = QRectF(
            rect.x() + (rect.width() - target_w) / 2,
            rect.y() + (rect.height() - target_h) / 2,
            target_w,
            target_h
        )
    return target_rect


def draw_background_plate(painter, right_rect, enabled=True):
    """半透明背景板（含圆角，桌面与预览共用）。关闭时全透明绘制，布局不变。"""
    painter.save()
    if not enabled:
        painter.setOpacity(0.0)
    painter.setPen(Qt.NoPen)
    painter.setBrush(QColor(*PLATE_COLOR))
    painter.drawRoundedRect(right_rect, PLATE_RADIUS, PLATE_RADIUS)
    painter.restore()


def draw_right_image(painter, right_rect, pixmap):
    """右侧大图（含动画帧；缺失时回退图标）——桌面与预览共用（原 draw_right 的图片部分）。"""
    if pixmap is not None and not pixmap.isNull():
        scaled = pixmap.scaled(
            int(right_rect.width()),
            int(right_rect.height()),
            Qt.KeepAspectRatio,
            Qt.SmoothTransformation
        )
        px = right_rect.center().x() - scaled.width() / 2
        py = right_rect.center().y() - scaled.height() / 2
        painter.drawPixmap(int(px), int(py), scaled)
    else:
        draw_recycle_icon(painter, right_rect)


def draw_recycle_icon(painter, rect):
    """原 draw_default_recycle_icon 原样迁移（右侧图片缺失时的回退图标）。"""
    painter.setPen(Qt.NoPen)
    body = QRectF(rect.x() + rect.width()*0.15, rect.y() + rect.height()*0.35,
                  rect.width()*0.70, rect.height()*0.50)
    painter.setBrush(QColor(80, 160, 220, 200))
    painter.drawRoundedRect(body, 8, 8)
    cap = QRectF(rect.x() + rect.width()*0.10, rect.y() + rect.height()*0.25,
                 rect.width()*0.80, rect.height()*0.15)
    painter.setBrush(QColor(60, 120, 180, 200))
    painter.drawRoundedRect(cap, 5, 5)
    painter.setPen(QPen(QColor(255, 255, 255, 200), 3))
    painter.drawArc(QRectF(rect.x()+rect.width()*0.35, rect.y()+rect.height()*0.15,
                           rect.width()*0.30, rect.height()*0.20), 0, 180*16)


# ---------- 包围盒与裁剪状态（预览取景 / 图例） ----------

def _element_rect(elem_type, orig_x, orig_y, scale, pixmaps):
    """元素绘制后的实际矩形（定位方式与 draw_layer_image 一致），供包围盒计算。"""
    pixmap = pixmaps.get(elem_type)
    if pixmap is None or pixmap.isNull():
        return QRectF()
    w = pixmap.width() * scale
    h = pixmap.height() * scale
    scaled = pixmap.scaled(int(w), int(h), Qt.KeepAspectRatio, Qt.SmoothTransformation)
    return QRectF(orig_x * scale - w / 2, orig_y * scale - h / 2, scaled.width(), scaled.height())


def layer_bounds(item, pixmaps, scale):
    """一层的包围盒（世界坐标，即窗口坐标），用于预览取景与裁剪状态判断。"""
    bounds = QRectF()
    for elem in LAYER_ELEMENTS:
        etype, x, y = elem[0], elem[1], elem[2]
        if etype == "bao":
            bao_index = elem[4] if len(elem) > 4 else 0
            if bao_index >= item.file_count:
                continue
        rect = _element_rect(etype, x, y, scale, pixmaps)
        if not rect.isEmpty():
            rect.translate(item.center_x, item.center_y)
            bounds = rect if bounds.isNull() else bounds.united(rect)
    return bounds


def group_clip_status(group_index, layout, pixmaps):
    """分组裁剪状态：'none' 正常 / 'partial' 部分超出边界 / 'full' 完全超出 / 'empty' 无层。"""
    group_items = [item for item in layout.items if item.group_index == group_index]
    if not group_items:
        return "empty"

    boundary = layout.boundary_rect
    any_intersect = False
    fully_inside = True
    for item in group_items:
        bounds = layer_bounds(item, pixmaps, layout.scale)
        if bounds.isEmpty():
            continue
        if boundary.intersects(bounds):
            any_intersect = True
            if not boundary.contains(bounds):
                fully_inside = False
        else:
            fully_inside = False

    if not any_intersect:
        return "full"
    return "none" if fully_inside else "partial"
