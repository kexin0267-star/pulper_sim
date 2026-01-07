# ==============
# AII_qt_patched.py
# ==============
from __future__ import annotations
import math
import bisect
import traceback
import sys
import json
import ast
import hashlib  # <--- [新增] 用于生成唯一颜色
from dataclasses import dataclass
from typing import List, Dict, Optional, Any, Set
from pathlib import Path
import re  # <--- 确保导入正则模块

import pandas as pd
from PyQt6.QtCore import Qt, QPointF, QRectF
from PyQt6.QtGui import QPainter, QPen, QBrush, QColor, QFont, QPolygonF
from PyQt6.QtWidgets import QWidget, QApplication, QMainWindow, QScrollArea


# =========================
# 1. 辅助函数 & 数据结构
# =========================
@dataclass
class SlotState:
    slot_id: int
    position: int
    occupied: bool
    ball_id: Optional[Any] = None


@dataclass
class Frame:
    sim_time: float
    by_id: Dict[int, SlotState]
    n_slots: int


@dataclass
class ConveyorCellState:
    occupied: bool
    group_id: Optional[str]  # 这里的 group_id 存储的是 ball_id


def smoothstep(u: float) -> float:
    return u * u * (3 - 2 * u)


def shortest_step_delta(p0: int, p1: int, n: int) -> int:
    diff = (p1 - p0) % n
    return diff if diff <= n // 2 else diff - n


def _short_item_text(s: str) -> str:
    if not s: return ""
    ss = str(s)
    tail = ss.split("_")[-1]
    return tail[-3:]


def _first_ball_id(ball_id: Any) -> Optional[str]:
    """Return a stable single id for coloring when ball_id may be a list/tuple."""
    if ball_id is None:
        return None
    if isinstance(ball_id, (list, tuple)):
        for x in ball_id:
            if x:
                return str(x)
        return None
    s = str(ball_id)
    return s if s else None

def _parse_ball_ids_from_payload(payload_str: Any) -> List[str]:
    """
    从 payload 中提取一个或多个 parent_roll。
    - 普通单件：返回 [parent_roll]
    - batch (is_batch=True, items=[...])：返回 items 里每个 Item.payload.parent_roll 的列表
    兼容：
      - payload 为 dict（内存直接传递）
      - payload 为字符串（CSV 的 payload 列）
    """
    if pd.isna(payload_str) or payload_str == "":
        return []

    # Case 1: dict / object 结构（内存直接传递）
    if isinstance(payload_str, dict):
        # batch 格式：{'is_batch': True, 'items': [Item(...), ...], 'batch_size': 3, ...}
        if payload_str.get("is_batch") and isinstance(payload_str.get("items"), list):
            out: List[str] = []
            for it in payload_str.get("items", []):
                try:
                    # it 可能是 dict，也可能是自定义对象（Item）
                    if isinstance(it, dict):
                        pr = (it.get("payload") or {}).get("parent_roll")
                    else:
                        pr = getattr(getattr(it, "payload", None), "get", lambda _k, _d=None: None)("parent_roll", None) \
                             if getattr(it, "payload", None) is not None else None
                        if pr is None and hasattr(it, "payload") and isinstance(it.payload, dict):
                            pr = it.payload.get("parent_roll")
                    if pr:
                        out.append(str(pr))
                except Exception:
                    continue
            return out

        pr = payload_str.get("parent_roll")
        return [str(pr)] if pr else []

    # Case 2: 字符串（CSV payload）
    s = str(payload_str).strip()
    if not s or s.lower() == "nan":
        return []

    # 先用正则：一次抓取全部 parent_roll（支持你这个 batch 的字符串格式）
    ids = re.findall(r"['\"]parent_roll['\"]\s*:\s*['\"]([^'\"]+)['\"]", s)
    if ids:
        return [str(x) for x in ids if x]

    # Case 3: 兜底 AST（仅对纯 dict 字符串有效）
    try:
        d = ast.literal_eval(s)
        if isinstance(d, dict):
            if d.get("is_batch") and isinstance(d.get("items"), list):
                out: List[str] = []
                for it in d.get("items", []):
                    if isinstance(it, dict):
                        pr = (it.get("payload") or {}).get("parent_roll")
                        if pr:
                            out.append(str(pr))
                return out
            pr = d.get("parent_roll")
            return [str(pr)] if pr else []
    except Exception:
        pass

    return []


# def _parse_ball_id_from_payload(payload_str: Any) -> Optional[str]:
#     """
#     兼容旧接口：只返回第一个 parent_roll。
#     （真正的多 ID 解析请用 _parse_ball_ids_from_payload）
#     """
#     ids = _parse_ball_ids_from_payload(payload_str)
#     return ids[0] if ids else None


# --- [新增] 根据 ID 生成唯一颜色 ---
def get_item_color(item_id: str) -> QColor:
    """
    根据字符串 ID 生成固定的高饱和度颜色。
    相同的 ID 永远返回相同的颜色。
    """
    if not item_id:
        return QColor("#757575")  # 默认灰色

    # 使用 MD5 哈希保证唯一性和一致性
    hash_obj = hashlib.md5(str(item_id).encode('utf-8'))
    hash_int = int(hash_obj.hexdigest(), 16)

    # 提取 Hue (0-359)
    hue = hash_int % 360

    # 固定 Saturation 和 Value 保证颜色鲜艳且明亮
    # Saturation: 150-230, Value: 200-240
    sat = 180 + (hash_int % 50)
    val = 210 + (hash_int % 30)

    return QColor.fromHsv(hue, sat, val)


def load_frames_unified(csv_path: Path) -> List[Frame]:
    """
    统一解析 CSV (支持 Outer, Inner, Conveyor 所有设备)
    必须列：sim_time, slot_id, position, occupied
    可选列：payload (解析 parent_roll)
    """
    if not csv_path.exists():
        return []

    try:
        df = pd.read_csv(csv_path)

        # 兼容性检查：如果是旧格式可能没有 slot_id，尝试构造
        if "slot_id" not in df.columns and "position" in df.columns:
            df["slot_id"] = df["position"]

        required = {"sim_time", "slot_id", "position", "occupied"}
        if not required.issubset(df.columns):
            # 尝试模糊匹配列名
            for col in df.columns:
                if "time" in col.lower(): df.rename(columns={col: "sim_time"}, inplace=True)
                if "occ" in col.lower(): df.rename(columns={col: "occupied"}, inplace=True)
                if "pos" in col.lower(): df.rename(columns={col: "position"}, inplace=True)
                if "slot" in col.lower(): df.rename(columns={col: "slot_id"}, inplace=True)

            # 再次检查
            if not required.issubset(df.columns):
                # print(f"[AII_qt] CSV 缺少必要列: {required - set(df.columns)} in {csv_path.name}")
                return []

        df["sim_time"] = pd.to_numeric(df["sim_time"], errors="coerce").fillna(0.0)
        df["slot_id"] = pd.to_numeric(df["slot_id"], errors="coerce").fillna(0).astype(int)
        df["position"] = pd.to_numeric(df["position"], errors="coerce").fillna(0).astype(int)

        def to_bool(v):
            return str(v).strip().lower() in ("1", "true", "yes", "t", "y")

        df["occupied"] = df["occupied"].apply(to_bool)

        if "payload" not in df.columns:
            df["payload"] = ""

        frames = []
        # 计算最大 slot_id 以确定设备容量
        n_slots = int(df["slot_id"].max()) + 1 if not df.empty else 10
        n_slots = max(1, n_slots)

        for t, g in df.groupby("sim_time", sort=True):
            by_id = {}
            for _, r in g.iterrows():
                sid = int(r["slot_id"])
                occ = bool(r["occupied"])

                ball_id: Any = None
                if occ:
                    ids = _parse_ball_ids_from_payload(r["payload"])
                    if len(ids) == 1:
                        ball_id = ids[0]
                    elif len(ids) > 1:
                        ball_id = ids
                    else:
                        ball_id = None

                by_id[sid] = SlotState(
                    slot_id=sid,
                    position=int(r["position"]),
                    occupied=occ,
                    ball_id=ball_id,
                )

            # 补全缺失的 slot
            frames.append(
                Frame(
                    sim_time=float(t),
                    by_id=by_id,
                    n_slots=n_slots,
                )
            )

        frames.sort(key=lambda f: f.sim_time)
        return frames

    except Exception as e:
        print(f"Error parsing CSV {csv_path}: {e}")
        traceback.print_exc()
        return []


# 兼容旧代码调用
load_frames_long = load_frames_unified


# =========================
# 2. 组件类
# =========================
class BaseDeviceWidget(QWidget):
    def __init__(self, dev_id: str, parent=None):
        super().__init__(parent)
        self.dev_id = dev_id

    def paint_id(self, p: QPainter):
        p.setPen(Qt.GlobalColor.black)
        font = p.font()
        font.setBold(True)
        font.setPointSize(8)
        p.setFont(font)
        p.drawText(
            self.rect().adjusted(2, 2, -2, -2),
            Qt.AlignmentFlag.AlignTop | Qt.AlignmentFlag.AlignLeft,
            str(self.dev_id),
        )

    def get_entry_point(self) -> QPointF:
        return QPointF(0.0, float(self.height() / 2))

    def get_exit_point(self) -> QPointF:
        return QPointF(float(self.width()), float(self.height() / 2))


class RackSlotsWidget(BaseDeviceWidget):
    def __init__(self, dev_id: str, total_slots: int = 10, parent=None):
        super().__init__(dev_id, parent)
        self.total_slots = max(1, int(total_slots))
        self.upper_level = 0
        self.lower_level = 0
        self.is_stalled = False
        self.upper_items_head: List[Any] = []
        self._last_drop_id: Optional[str] = None
        self._drop_ttl: float = 0.0
        self.upper_min: Optional[int] = None
        self.upper_cap: Optional[int] = None

        # --- storage_rack multi-layer upper support ---
        self.upper_layers = 1  # upper has how many layers (for storage_rack batch_size)
        self.upper_row_gap = 14  # vertical gap between upper layers

        self.margin_x = 30
        self.margin_y = 20
        self.text_width = 40
        self.radius = 8
        self.gap = 8
        self.row_gap = 40
        self.update_geometry_size()

    def update_geometry_size(self):
        ball_area_w = self.total_slots * (2 * self.radius + self.gap)
        w = self.margin_x + self.text_width + ball_area_w + self.margin_x

        # Height: upper_layers * (one row height) + gaps + lower row
        upper_block_h = self.upper_layers * (2 * self.radius) + (self.upper_layers - 1) * self.upper_row_gap
        h = self.margin_y * 2 + upper_block_h + self.row_gap + (2 * self.radius)

        self.setFixedSize(int(w), int(h))

    def get_exit_point(self) -> QPointF:
        step_x = 2 * self.radius + self.gap
        start_x = self.margin_x + self.text_width
        last_center_x = start_x + self.radius + (self.total_slots - 1) * step_x
        return QPointF(float(last_center_x + self.radius), float(self.margin_y + self.radius + 5))

    def get_entry_point(self) -> QPointF:
        return QPointF(0.0, float(self.margin_y + self.radius))

    def set_total_slots(self, total: int):
        total = max(1, int(total))
        if total != self.total_slots:
            self.total_slots = total
            self.update_geometry_size()
            self.update()

    def set_upper_layers(self, n: int):
        """Set number of upper layers (used by storage_rack via params.batch_size)."""
        n = max(1, int(n))
        if n != getattr(self, "upper_layers", 1):
            self.upper_layers = n
            self.update_geometry_size()
            self.update()


    def set_state(self, upper: int, lower: int):
        self.upper_level = int(upper)
        self.lower_level = int(lower)
        self.update()

    def set_items_head(self, items: List[Any]):
        self.upper_items_head = list(items) if items else []
        self.update()

    def set_stall_status(self, is_stalled: bool):
        if self.is_stalled != bool(is_stalled):
            self.is_stalled = bool(is_stalled)
            self.update()

    def set_limits(self, upper_min: Optional[int], upper_cap: Optional[int]):
        self.upper_min = None if upper_min is None else int(upper_min)
        self.upper_cap = None if upper_cap is None else int(upper_cap)
        self.update()

    def tick_anim(self):
        if self._drop_ttl > 0:
            self._drop_ttl = max(0.0, self._drop_ttl - 0.016)
            self.update()

    def transfer_one_from_right(self, drop_id: Optional[str] = None):
        self._last_drop_id = drop_id
        self._drop_ttl = 1.0
        self.update()

    def paintEvent(self, _):
        try:
            p = QPainter(self)
            p.setRenderHint(QPainter.RenderHint.Antialiasing)
            self.paint_id(p)

            # First upper row y
            y_up0 = self.margin_y + self.radius

            # Lower row y sits below the last upper layer
            y_low = y_up0 + (self.upper_layers - 1) * (2 * self.radius + self.upper_row_gap) + (2 * self.radius + self.row_gap)

            # NOTE:
            # - 对单层/普通货架：upper_items_head 里每个元素是一个 ball_id(str)
            # - 对 batch 货架（storage_rack batch_size>1）：upper_items_head 里每个元素可以是 [ball_id_layer1, ball_id_layer2, ...]
            #   这样同一“槽位”在不同层可以显示不同颜色
            per_layer = max(0, min(self.total_slots, int(self.upper_level)))
            base_items = self.upper_items_head[:per_layer] if self.upper_items_head else []

            for li in range(self.upper_layers):
                # 针对第 li 层，把 base_items 映射成这一层对应的 ball_id 列表
                layer_items: List[Optional[str]] = []
                for x in base_items:
                    if isinstance(x, (list, tuple)):
                        layer_items.append(str(x[li]) if li < len(x) and x[li] else None)
                    else:
                        layer_items.append(str(x) if x else None)

                y_up = y_up0 + li * (2 * self.radius + self.upper_row_gap)
                label = f"Upper{li+1}" if self.upper_layers > 1 else "Upper"
                self._draw_lane(p, y_up, label, per_layer, layer_items)

            # Draw lower (single row as before)
            self._draw_lane(p, y_low, "Lower", self.lower_level, None)
            self._draw_traffic_light(p, y_up0, y_low)

            if self._drop_ttl > 0 and self._last_drop_id:
                # 掉落动画的颜色也匹配 ID
                p.setPen(get_item_color(self._last_drop_id))
                p.setFont(QFont("Arial", 8, QFont.Weight.Bold))
                txt = f"DROP: {_short_item_text(self._last_drop_id)}"
                p.drawText(
                    QRectF(self.width() - 90, 2, 88, 18),
                    Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter,
                    txt,
                )
            p.end()
        except Exception:
            traceback.print_exc()

    def _draw_traffic_light(self, p: QPainter, y_top, y_bottom):
        center_y = (y_top + y_bottom) / 2 + self.radius
        center_x = self.margin_x + self.text_width / 2
        light_radius = 6
        p.setPen(Qt.PenStyle.NoPen)
        color = QColor("#F44336") if self.is_stalled else QColor("#4CAF50")
        p.setBrush(color)
        p.drawEllipse(QPointF(center_x, center_y), float(light_radius), float(light_radius))
        p.setBrush(QColor(255, 255, 255, 100))
        p.drawEllipse(QPointF(center_x - 2, center_y - 2), 2.0, 2.0)
        p.setPen(color)
        p.setFont(QFont("Arial", 7, QFont.Weight.Bold))
        text = "STOP" if self.is_stalled else "GO"
        p.drawText(
            QRectF(center_x + 10, center_y - 10, 40, 20),
            Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter,
            text,
        )

    def _draw_lane(self, p: QPainter, y: float, label: str, count: int, items_head: Optional[List[Any]]):
        p.setPen(Qt.GlobalColor.black)
        p.setFont(QFont("Arial", 8))
        p.drawText(
            QRectF(0, y - 15, self.text_width + self.margin_x, 30),
            Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter,
            label,
        )
        step_x = 2 * self.radius + self.gap
        start_x = self.margin_x + self.text_width + self.radius

        p.setPen(QPen(QColor("#BDBDBD"), 2))
        p.drawLine(
            int(start_x),
            int(y + self.radius + 5),
            int(start_x + (self.total_slots - 1) * step_x),
            int(y + self.radius + 5),
        )

        def x_line_for_threshold(thr: int) -> float:
            thr = max(0, min(self.total_slots, int(thr)))
            return start_x + thr * step_x - step_x / 2.0

        if "Upper" in label and (self.upper_min is not None or self.upper_cap is not None):
            y0 = y - self.radius - 6
            y1 = y + self.radius + 16
            if self.upper_cap is not None:
                thr_cap = self.total_slots - int(self.upper_cap)
                x = x_line_for_threshold(thr_cap)
                p.setPen(QPen(QColor("#D32F2F"), 2))
                p.drawLine(int(x), int(y0), int(x), int(y1))
                p.setPen(QColor("#D32F2F"))
                p.setFont(QFont("Arial", 7, QFont.Weight.Bold))
                p.drawText(QRectF(x - 18, y0 - 14, 36, 12), Qt.AlignmentFlag.AlignCenter, "CAP")
            if self.upper_min is not None:
                thr_min = self.total_slots - int(self.upper_min)
                x = x_line_for_threshold(thr_min)
                p.setPen(QPen(QColor("#2E7D32"), 2))
                p.drawLine(int(x), int(y0), int(x), int(y1))
                p.setPen(QColor("#2E7D32"))
                p.setFont(QFont("Arial", 7, QFont.Weight.Bold))
                p.drawText(QRectF(x - 18, y0 - 14, 36, 12), Qt.AlignmentFlag.AlignCenter, "MIN")

        threshold = self.total_slots - int(count)
        filled_indices = [i for i in range(self.total_slots) if i >= threshold]

        # 映射 ID 到槽位
        mapping: Dict[int, str] = {}
        if items_head and "Upper" in label and filled_indices:
            # 假设 items_head[0] 是最右边（或者最容易掉落的）
            for j, idx in enumerate(reversed(filled_indices)):
                if j >= len(items_head):
                    break
                val = items_head[j]
                if val:
                    mapping[idx] = str(val)

        for i in range(self.total_slots):
            is_filled = (i >= threshold)
            cx = start_x + i * step_x

            if is_filled:
                p.setPen(Qt.GlobalColor.black)

                # --- [修改] 根据 ID 设置特定颜色 ---
                if i in mapping:
                    ball_id = mapping[i]
                    p.setBrush(get_item_color(ball_id))
                else:
                    # 默认颜色 (下层或无ID)
                    p.setBrush(QColor("#2196F3") if "Lower" in label else QColor("#757575"))
            else:
                p.setPen(Qt.PenStyle.DashLine)
                p.setBrush(Qt.BrushStyle.NoBrush)

            p.drawEllipse(QPointF(cx, y), float(self.radius), float(self.radius))

            # 显示文字 (ID 后缀)
            if is_filled and i in mapping:
                p.setPen(Qt.GlobalColor.white)
                p.setFont(QFont("Arial", 6, QFont.Weight.Bold))
                txt = _short_item_text(mapping[i])
                p.drawText(
                    QRectF(cx - self.radius, y - self.radius, self.radius * 2, self.radius * 2),
                    Qt.AlignmentFlag.AlignCenter,
                    txt,
                )


class InnerRackWidget(BaseDeviceWidget):
    def __init__(self, dev_id: str, total_slots: int = 10, parent=None):
        super().__init__(dev_id, parent)
        self.total_slots = max(1, total_slots)
        self.frames: List[Frame] = []
        self.times: List[float] = []
        self._k = 0
        self._u = 0.0
        self.orbit_r = 60
        self.dot_r = 8
        self.center_offset = 80
        self.port_markers: Dict[int, str] = {}
        s = self.center_offset * 2
        self.setFixedSize(s, s)

    def set_port_marker(self, slot_idx: int, label: str):
        self.port_markers[int(slot_idx)] = str(label)
        self.update()

    def get_anchor_by_slot(self, slot_idx: int) -> QPointF:
        n = self.total_slots
        angle = 2 * math.pi * (slot_idx % n) / n - math.pi / 2
        r_anchor = self.orbit_r + 20
        px = self.center_offset + r_anchor * math.cos(angle)
        py = self.center_offset + r_anchor * math.sin(angle)
        return QPointF(float(px), float(py))

    def get_pickup_anchor_point(self) -> QPointF:
        return QPointF(10.0, float(self.center_offset))

    def get_drop_anchor_point(self) -> QPointF:
        return QPointF(float(self.width() - 10), float(self.center_offset))

    def set_frames(self, frames: List[Frame]):
        self.frames = frames
        self.times = [f.sim_time for f in frames]
        if frames:
            self.total_slots = frames[0].n_slots
        self.update()

    def set_time(self, t: float):
        if not self.times:
            return
        idx = bisect.bisect_right(self.times, t)
        self._k = max(0, min(idx - 1, len(self.times) - 2))
        t0 = self.times[self._k]
        t1 = self.times[self._k + 1] if self._k + 1 < len(self.times) else t0
        self._u = (t - t0) / (t1 - t0) if t1 > t0 else 0.0
        self.update()

    def paintEvent(self, _):
        try:
            p = QPainter(self)
            p.setRenderHint(QPainter.RenderHint.Antialiasing)
            cx, cy = self.center_offset, self.center_offset

            self.paint_id(p)
            p.setPen(QPen(QColor("#CCC"), 2))
            p.setBrush(Qt.BrushStyle.NoBrush)
            p.drawEllipse(QPointF(cx, cy), float(self.orbit_r), float(self.orbit_r))

            if self.frames:
                f0 = self.frames[self._k]
                f1 = self.frames[self._k + 1] if self._k + 1 < len(self.frames) else f0
                uu = smoothstep(self._u)
                n = f0.n_slots
            else:
                f0 = None
                f1 = None
                uu = 0.0
                n = self.total_slots

            for i in range(n):
                sid = i
                ball_text = None
                ball_id_str = None

                if f0:
                    st0 = f0.by_id.get(sid)
                    if not st0:
                        st0 = SlotState(sid, 0, False)

                    st1 = f1.by_id.get(sid, st0) if f1 else st0
                    p0, p1 = st0.position % n, st1.position % n
                    diff = shortest_step_delta(p0, p1, n)
                    pos_f = (p0 + uu * diff) % n
                    occ = st0.occupied
                    if occ and st0.ball_id:
                        ball_id_str = _first_ball_id(st0.ball_id)
                        ball_text = ball_id_str
                else:
                    pos_f = float(i)
                    occ = False

                ang = 2 * math.pi * pos_f / n - math.pi / 2
                bx = cx + self.orbit_r * math.cos(ang)
                by = cy + self.orbit_r * math.sin(ang)

                p.setPen(Qt.PenStyle.NoPen)

                # --- [修改] 内循环颜色 ---
                if occ:
                    if ball_id_str:
                        p.setBrush(get_item_color(ball_id_str))
                    else:
                        p.setBrush(QColor("#424242"))
                else:
                    p.setBrush(QColor("#E0E0E0"))

                p.drawEllipse(QPointF(bx, by), float(self.dot_r), float(self.dot_r))

                p.setPen(Qt.GlobalColor.white if occ else Qt.GlobalColor.black)
                p.setFont(QFont("Arial", 7, QFont.Weight.Bold))

                disp_text = _short_item_text(ball_text) if ball_text else str(sid)
                p.drawText(QRectF(bx - 10, by - 10, 20, 20), Qt.AlignmentFlag.AlignCenter, disp_text)

            for slot_idx, label in self.port_markers.items():
                self._draw_port_marker(p, slot_idx, label)
            p.end()
        except Exception:
            traceback.print_exc()

    def _draw_port_marker(self, p: QPainter, slot_idx: int, label: str):
        n = self.total_slots
        angle = 2 * math.pi * (slot_idx % n) / n - math.pi / 2
        r_marker = self.orbit_r + 22
        mx = self.center_offset + r_marker * math.cos(angle)
        my = self.center_offset + r_marker * math.sin(angle)
        rect = QRectF(mx - 8, my - 8, 16, 16)
        color = QColor("#4CAF50") if "P" in label else QColor("#F44336")
        p.setBrush(color)
        p.setPen(Qt.GlobalColor.black)
        p.drawRect(rect)
        p.setPen(Qt.GlobalColor.white)
        p.setFont(QFont("Arial", 7, QFont.Weight.Bold))
        p.drawText(rect, Qt.AlignmentFlag.AlignCenter, label)


class ContinuousConveyorWidget(BaseDeviceWidget):
    def __init__(self, dev_id: str, total_slots: int = 10, orientation: str = "vertical", parent=None):
        super().__init__(dev_id, parent)
        self.total_slots = max(1, int(total_slots))
        self.orientation = orientation.lower()
        self._reverse = False

        self.margin = 6
        self.label_h = 16
        self.slot_long = 30
        self.slot_short = 14
        self.gap = 4

        self._cells: List[ConveyorCellState] = [ConveyorCellState(False, None) for _ in range(self.total_slots)]
        self.frames: List[Frame] = []
        self.times: List[float] = []
        self._current_frame_idx = -1
        self.update_geometry_size()

    def set_orientation(self, orientation: str):
        ori = orientation.lower()
        if ori in ("horizontal", "vertical") and ori != self.orientation:
            self.orientation = ori
            self.update_geometry_size()
            self.update()

    def set_reverse(self, reverse: bool):
        self._reverse = bool(reverse)
        self.update()

    def update_geometry_size(self):
        if self.orientation == "horizontal":
            w = self.margin * 2 + self.total_slots * (self.slot_short + self.gap) - self.gap
            h = self.margin * 2 + self.label_h + self.slot_long
        else:
            w = self.margin * 2 + self.slot_long
            h = self.margin * 2 + self.label_h + self.total_slots * (self.slot_short + self.gap) - self.gap
        self.setFixedSize(int(w), int(h))

    def set_total_slots(self, total: int):
        self.total_slots = max(1, int(total))
        self._cells = [ConveyorCellState(False, None) for _ in range(self.total_slots)]
        self.update_geometry_size()
        self.update()

    def clear(self):
        self._cells = [ConveyorCellState(False, None) for _ in range(self.total_slots)]
        self.update()

    def get_entry_point(self) -> QPointF:
        if self.orientation == "horizontal":
            return QPointF(0.0, float(self.height() / 2 + self.label_h / 2))
        return QPointF(float(self.width() / 2), 0.0)

    def get_exit_point(self) -> QPointF:
        if self.orientation == "horizontal":
            return QPointF(float(self.width()), float(self.height() / 2 + self.label_h / 2))
        return QPointF(float(self.width() / 2), float(self.height()))

    def set_cells(self, cells: List[ConveyorCellState]):
        self._cells = cells[: self.total_slots]
        if len(self._cells) < self.total_slots:
            self._cells.extend([ConveyorCellState(False, None)] * (self.total_slots - len(self._cells)))
        self.update()

    def set_frames(self, frames: List[Frame]):
        self.frames = frames
        self.times = [f.sim_time for f in frames]
        self._current_frame_idx = -1
        self.update()

    def set_time(self, t: float):
        if not self.times:
            return
        idx = bisect.bisect_right(self.times, t)
        idx = max(0, min(idx - 1, len(self.times) - 1))
        if idx != self._current_frame_idx:
            self._current_frame_idx = idx
            frame = self.frames[idx]
            for i in range(self.total_slots):
                slot_data = frame.by_id.get(i)
                is_occupied = slot_data.occupied if slot_data else False

                # 如果这一帧有数据，更新 cells
                ball_id = _first_ball_id(slot_data.ball_id) if (slot_data and slot_data.occupied) else None

                if i < len(self._cells):
                    self._cells[i].occupied = is_occupied
                    self._cells[i].group_id = ball_id
            self.update()

    def paintEvent(self, _):
        try:
            p = QPainter(self)
            p.setRenderHint(QPainter.RenderHint.Antialiasing)
            p.setBrush(QColor("#FAFAFA"))
            p.setPen(QPen(QColor("#BDBDBD"), 1))
            p.drawRect(self.rect().adjusted(1, 1, -1, -1))
            self.paint_id(p)

            x0 = self.margin
            y0 = self.margin + self.label_h

            for i in range(self.total_slots):
                if self.orientation == "horizontal":
                    rect = QRectF(x0 + i * (self.slot_short + self.gap), y0, self.slot_short, self.slot_long)
                    # 默认橙色 (备用)
                    default_color = QColor("#FF9800")
                else:
                    rect = QRectF(x0, y0 + i * (self.slot_short + self.gap), self.slot_long, self.slot_short)
                    # 默认绿色 (备用)
                    default_color = QColor("#8BC34A")

                state = self._cells[i] if i < len(self._cells) else None

                p.setPen(QPen(QColor("#9E9E9E"), 1))
                if state and state.occupied:
                    # --- [修改] 传送带颜色 ---
                    if state.group_id:  # 这里的 group_id 其实就是 ball_id
                        p.setBrush(get_item_color(state.group_id))
                    else:
                        p.setBrush(default_color)

                    p.drawRect(rect)
                else:
                    p.setBrush(Qt.BrushStyle.NoBrush)
                    p.drawRect(rect)
            p.end()
        except Exception:
            traceback.print_exc()


# =========================
# 3. 物理面板 (含特定布局逻辑)
# =========================
class PhysicalPanel(QWidget):
    def __init__(self, config_data: Dict = None, parent=None):
        super().__init__(parent)
        self.setStyleSheet("background-color: #EEF2F5;")
        self.devices: Dict[str, QWidget] = {}
        self.links: List[Dict[str, Any]] = []

        self.outer_widget: Optional[RackSlotsWidget] = None
        self.inner_widget: Optional[InnerRackWidget] = None
        self.outer2_widget: Optional[RackSlotsWidget] = None

        if config_data:
            self.build_from_config(config_data)

    def build_from_config(self, config: Dict):
        try:
            self.links = config.get("links", [])
            self.devices = {}
            self.outer_widget = None
            self.inner_widget = None
            self.outer2_widget = None

            for rack_key in ("outer_rack", "storage_rack"):
                for cfg in config.get(rack_key, []):
                    wid = cfg.get("id")
                    total = cfg.get("total_slots", 10)
                    w = RackSlotsWidget(wid, total, self)

                    # storage_rack: params.batch_size => upper layers
                    if rack_key == "storage_rack":
                        params = cfg.get("params", {}) or {}
                        bs = params.get("batch_size", cfg.get("batch_size", 1))
                        try:
                            bs = int(bs)
                        except Exception:
                            bs = 1
                        w.set_upper_layers(max(1, bs))

                    init_up = int(cfg.get("init_upper", 0))  # per-layer init fill (all layers same)
                    init_low = max(0, total - init_up)
                    w.set_state(init_up, init_low)
                    w.set_limits(cfg.get("upper_min"), cfg.get("upper_cap"))
                    self.devices[wid] = w

                    if "outer_1" in wid:
                        self.outer_widget = w
                    elif "outer_2" in wid:
                        self.outer2_widget = w
                    elif rack_key == "outer_rack" and not self.outer_widget:
                        self.outer_widget = w
                    elif rack_key == "storage_rack" and not self.outer2_widget:
                        self.outer2_widget = w

            for cfg in config.get("inner_rack", []):
                wid = cfg.get("id")
                w = InnerRackWidget(wid, cfg.get("total_slots", 10), self)
                self.devices[wid] = w
                if self.inner_widget is None:
                    self.inner_widget = w

            for cfg in config.get("conveyors", []):
                wid = cfg.get("id")
                w = ContinuousConveyorWidget(wid, cfg.get("n_slots", 10), orientation="vertical", parent=self)
                self.devices[wid] = w

            for cfg in config.get("batchputgetdevices", []):
                wid = cfg.get("id")
                cap = cfg.get("capacity", 1)
                w = ContinuousConveyorWidget(wid, total_slots=cap, orientation="vertical", parent=self)
                self.devices[wid] = w

            for link in self.links:
                from_id = link.get("from_id")
                to_id = link.get("to_id")
                params = link.get("params", {})
                if to_id in self.devices and isinstance(self.devices[to_id], InnerRackWidget):
                    if "pickup_position" in params:
                        self.devices[to_id].set_port_marker(int(params["pickup_position"]), "P")
                if from_id in self.devices and isinstance(self.devices[from_id], InnerRackWidget):
                    if "rack_drop_pos" in params:
                        self.devices[from_id].set_port_marker(int(params["rack_drop_pos"]), "D")

            self.perform_auto_layout()

        except Exception:
            print("Error building UI from config")
            traceback.print_exc()

    def _get_downstream(self, node_id: str) -> List[str]:
        targets = []
        for link in self.links:
            if link.get("from_id") == node_id:
                targets.append(link.get("to_id"))
        return targets

    def perform_auto_layout(self):
        placed_ids = set()
        x_start = 5
        y_top = 5

        if self.outer_widget:
            self.outer_widget.move(x_start, y_top)
            self.outer_widget.show()
            placed_ids.add(self.outer_widget.dev_id)
            inner_x = x_start + self.outer_widget.width() + 5
        else:
            inner_x = x_start

        inner_center_x = 0
        inner_bottom = 0
        inner_right_edge = 0

        if self.inner_widget:
            self.inner_widget.move(int(inner_x), int(y_top))
            self.inner_widget.show()
            placed_ids.add(self.inner_widget.dev_id)
            inner_rect = self.inner_widget.geometry()
            inner_center_x = inner_rect.center().x()
            inner_bottom = inner_rect.bottom()
            inner_right_edge = inner_rect.right()
        else:
            inner_right_edge = inner_x + 200
            inner_bottom = y_top + 200
            inner_center_x = inner_x + 100

        if self.inner_widget:
            start_nodes = self._get_downstream(self.inner_widget.dev_id)
            chains = []
            for node_id in start_nodes:
                current_chain = []
                curr = node_id
                while curr:
                    if self.outer2_widget and curr == self.outer2_widget.dev_id:
                        break
                    current_chain.append(curr)
                    next_nodes = self._get_downstream(curr)
                    if not next_nodes:
                        break
                    curr = next_nodes[0]
                if current_chain:
                    chains.append(current_chain)

            if chains:
                chain_spacing_x = 40
                total_group_width = len(chains) * 50 + (len(chains) - 1) * chain_spacing_x
                group_start_x = inner_center_x - (total_group_width / 2)

                for i, chain in enumerate(chains):
                    current_x = group_start_x + i * (50 + chain_spacing_x)
                    current_y = inner_bottom + 10
                    for cid in chain:
                        w_dev = self.devices.get(cid)
                        if w_dev:
                            if isinstance(w_dev, ContinuousConveyorWidget):
                                w_dev.set_orientation("vertical")
                            w_dev.move(int(current_x), int(current_y))
                            w_dev.show()
                            placed_ids.add(cid)
                            current_y += w_dev.height() + 10

        outer2_x = inner_right_edge + 20
        outer2_y = y_top
        if self.outer2_widget:
            self.outer2_widget.move(int(outer2_x), int(outer2_y))
            self.outer2_widget.show()
            placed_ids.add(self.outer2_widget.dev_id)

        if self.outer2_widget:
            roots = self._get_downstream(self.outer2_widget.dev_id)
            root_y = self.outer2_widget.y() + self.outer2_widget.height() + 5
            root_center_x = self.outer2_widget.x() + self.outer2_widget.width() / 2
            level1_spacing = 80
            for i, root_id in enumerate(roots):
                offset_x = (i - (len(roots) - 1) / 2) * level1_spacing
                pos_x = root_center_x + offset_x - 20
                pos_y = root_y
                curr = root_id
                current_col_y = pos_y
                stack = [curr]
                while stack:
                    cid = stack.pop(0)
                    w_dev = self.devices.get(cid)
                    if w_dev and cid not in placed_ids:
                        if isinstance(w_dev, ContinuousConveyorWidget):
                            w_dev.set_orientation("vertical")
                        w_dev.move(int(pos_x), int(current_col_y))
                        w_dev.show()
                        placed_ids.add(cid)
                        current_col_y += w_dev.height() + 10
                        children = self._get_downstream(cid)
                        for child in children:
                            stack.append(child)

        orphan_x = 20
        orphan_y = 800
        for dev_id, dev in self.devices.items():
            if dev_id not in placed_ids:
                dev.move(int(orphan_x), int(orphan_y))
                dev.show()
                orphan_x += dev.width() + 20

    def paintEvent(self, event):
        super().paintEvent(event)
        try:
            p = QPainter(self)
            p.setRenderHint(QPainter.RenderHint.Antialiasing)
            pen = QPen(QColor("#FF5722"), 1, Qt.PenStyle.DashLine)
            p.setPen(pen)

            for link in self.links:
                from_id = link.get("from_id")
                to_id = link.get("to_id")
                w_from = self.devices.get(from_id)
                w_to = self.devices.get(to_id)
                if not w_from or not w_to:
                    continue
                params = link.get("params", {})
                start_pos = QPointF(float(w_from.pos().x()), float(w_from.pos().y()))
                if hasattr(w_from, "get_exit_point"):
                    if isinstance(w_from, InnerRackWidget) and "rack_drop_pos" in params:
                        try:
                            start_pos += w_from.get_anchor_by_slot(int(params["rack_drop_pos"]))
                        except:
                            start_pos += w_from.get_exit_point()
                    else:
                        start_pos += w_from.get_exit_point()
                else:
                    start_pos += QPointF(float(w_from.width()), float(w_from.height() / 2))

                end_pos = QPointF(float(w_to.pos().x()), float(w_to.pos().y()))
                if hasattr(w_to, "get_entry_point"):
                    if isinstance(w_to, InnerRackWidget) and "pickup_position" in params:
                        try:
                            end_pos += w_to.get_anchor_by_slot(int(params["pickup_position"]))
                        except:
                            end_pos += w_to.get_entry_point()
                    else:
                        end_pos += w_to.get_entry_point()
                else:
                    end_pos += QPointF(0.0, float(w_to.height() / 2))

                self.draw_connection(p, start_pos, end_pos)
            p.end()
        except Exception:
            pass

    # def draw_connection(self, p: QPainter, start: QPointF, end: QPointF):
    #     p.drawLine(start, end)
    #     dx, dy = end.x() - start.x(), end.y() - start.y()
    #     if abs(dx) < 1 and abs(dy) < 1: return
    #     angle = math.atan2(dy, dx)
    #     arrow_size = 5
    #     p1 = end - QPointF(math.cos(angle + math.pi / 6) * arrow_size, math.sin(angle + math.pi / 6) * arrow_size)
    #     p2 = end - QPointF(math.cos(angle - math.pi / 6) * arrow_size, math.sin(angle - math.pi / 6) * arrow_size)
    #     old_brush = p.brush()
    #     p.setBrush(QColor("#FF5722"))
    #     p.drawPolygon(QPolygonF([end, p1, p2]))
    #     p.setBrush(old_brush)


