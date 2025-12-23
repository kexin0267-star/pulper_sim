
# Rack_Inner_qt.py

from __future__ import annotations
import math
import bisect
from dataclasses import dataclass
from typing import List, Dict, Optional
from pathlib import Path  # 新增

import pandas as pd  # 新增：需要 pandas 来读取 CSV
from PyQt6.QtCore import Qt, QSize, QPointF, QTimer, QRectF
from PyQt6.QtGui import QPainter, QPen, QBrush, QColor, QFont
from PyQt6.QtWidgets import QWidget

# =========================
# 辅助函数 & 数据结构
# =========================

@dataclass
class SlotState:
    slot_id: int
    position: int
    occupied: bool


@dataclass
class Frame:
    sim_time: float
    by_id: Dict[int, SlotState]
    n_slots: int


# --- 新增：数据加载函数 ---
def load_frames_long(csv_path: Path) -> List[Frame]:
    """读取内循环的长格式 CSV 数据"""
    df = pd.read_csv(csv_path)
    # 简单的列名清洗
    if "slot_id" not in df.columns: return []

    df["slot_id"] = pd.to_numeric(df["slot_id"], errors='coerce').fillna(0).astype(int)
    df["position"] = pd.to_numeric(df["position"], errors='coerce').fillna(0).astype(int)

    # 兼容各种布尔值写法
    def to_bool(v):
        s = str(v).strip().lower()
        return s in ("true", "1", "yes", "t", "y")

    df["occupied"] = df["occupied"].apply(to_bool)

    frames = []
    if "sim_time" not in df.columns: return []

    # 确保涵盖所有 slot_id
    slot_ids = sorted(df["slot_id"].unique().tolist())
    n = len(slot_ids)

    # 分组构建帧
    for sim_time, g in df.groupby("sim_time", sort=True):
        by_id = {}
        for _, row in g.iterrows():
            sid = int(row["slot_id"])
            by_id[sid] = SlotState(sid, int(row["position"]), bool(row["occupied"]))

        # 补全缺失的 slot (防御性编程)
        for sid in slot_ids:
            if sid not in by_id:
                by_id[sid] = SlotState(sid, 0, False)

        frames.append(Frame(float(sim_time), by_id, n))

    frames.sort(key=lambda f: f.sim_time)
    return frames


def smoothstep(u: float) -> float:
    return u * u * (3 - 2 * u)


def shortest_step_delta(p0: int, p1: int, n: int) -> int:
    diff = (p1 - p0) % n
    return diff if diff <= n // 2 else diff - n


def crossed_into_position(prev_pos_f: float, curr_pos_f: float, target_pos: int, n: int) -> bool:
    """边缘触发检测：判断移动过程中是否穿过了 target_pos"""
    dp = (curr_pos_f - prev_pos_f) % n
    if dp == 0: return False
    rel = (target_pos - prev_pos_f) % n
    return 0 < rel <= dp + 1e-9


# =========================
# 1. Outer Rack 组件
# =========================
class RackSlotsWidget(QWidget):
    """
    Outer Rack 可视化组件
    """

    def __init__(self, total_slots: int = 10, parent=None):
        super().__init__(parent)
        self.total_slots = max(1, int(total_slots))
        self.upper_level = 0
        self.lower_level = 0

        # 样式
        self.margin_x = 30
        self.margin_y = 20
        self.text_width = 50
        self.radius = 12
        self.gap = 10
        self.row_gap = 50

        # 动画变量
        self._anim_phase = None
        self._fall_pos = QPointF()
        self._fall_start = QPointF()
        self._fall_end = QPointF()
        self._fall_t = 0.0
        self._shift_t = 0.0
        self._pending_state = None

        self.update_geometry_size()

    def update_geometry_size(self):
        ball_area_w = self.total_slots * (2 * self.radius + self.gap)
        w = self.margin_x + self.text_width + ball_area_w + self.margin_x
        h = self.margin_y * 2 + (2 * self.radius) * 2 + self.row_gap
        self.resize(int(w), int(h))

    def sizeHint(self):
        ball_area_w = self.total_slots * (2 * self.radius + self.gap)
        w = self.margin_x + self.text_width + ball_area_w + self.margin_x
        h = self.margin_y * 2 + (2 * self.radius) * 2 + self.row_gap
        return QSize(int(w), int(h))

    # --- 关键接口：物理对齐 ---
    def get_exit_point(self) -> QPointF:
        """返回 Upper 轨道最右端的坐标（相对于自身）"""
        step_x = 2 * self.radius + self.gap
        start_x = self.margin_x + self.text_width
        # 最后一个槽的中心
        last_center_x = start_x + self.radius + (self.total_slots - 1) * step_x
        # 出口点设在球的右边缘
        return QPointF(last_center_x + self.radius, float(self.margin_y + self.radius))

    def get_lower_entry_point(self) -> QPointF:
        pt = self.get_exit_point()
        return QPointF(pt.x(), float(self.margin_y + self.radius + 2 * self.radius + self.row_gap))

    # --- 外部控制 ---
    def set_total_slots(self, total: int):
        if total != self.total_slots:
            self.total_slots = max(1, int(total))
            self.update_geometry_size()
            self.updateGeometry()

    def set_state(self, upper: int, lower: int):
        if self._anim_phase is not None:
            self._pending_state = (upper, lower)
            return
        self.upper_level = upper
        self.lower_level = lower
        self.update()

    def transfer_one_from_right(self):
        if self._anim_phase is not None: return
        self._fall_start = self.get_exit_point()
        self._fall_start.setX(self._fall_start.x() - self.radius)

        self._fall_end = self.get_lower_entry_point()
        self._fall_end.setX(self._fall_end.x() - self.radius)

        self._fall_pos = self._fall_start
        self._fall_t = 0.0
        self._anim_phase = "fall"
        self.update()

    def tick_anim(self):
        if self._anim_phase == "fall":
            self._fall_t += 0.08
            if self._fall_t >= 1.0:
                self._anim_phase = "shift"
                self._shift_t = 0.0
                self.upper_level = max(0, self.upper_level - 1)
                self.lower_level = min(self.total_slots, self.lower_level + 1)
            else:
                t = self._fall_t
                t = t * t * (3 - 2 * t)
                self._fall_pos = self._fall_start * (1 - t) + self._fall_end * t

        elif self._anim_phase == "shift":
            self._shift_t += 0.1
            if self._shift_t >= 1.0:
                self._anim_phase = None
                if self._pending_state:
                    self.upper_level, self.lower_level = self._pending_state
                    self._pending_state = None
        self.update()

    # --- 绘制 ---
    def paintEvent(self, _):
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)

        y_up = self.margin_y + self.radius
        y_low = self.margin_y + self.radius + 2 * self.radius + self.row_gap

        hide_right = (self._anim_phase == "fall")
        is_shift = (self._anim_phase == "shift")

        self._draw_lane(p, y_up, "Upper", self.upper_level, False, hide_right)
        self._draw_lane(p, y_low, "Lower", self.lower_level, is_shift, False)

        if self._anim_phase == "fall":
            p.setPen(QPen(Qt.GlobalColor.black, 2))
            p.setBrush(QBrush(QColor(50, 50, 50)))
            p.drawEllipse(self._fall_pos, float(self.radius), float(self.radius))
        p.end()

    def _draw_lane(self, p, y, label, count, is_shift, hide_rightmost):
        p.setPen(Qt.GlobalColor.black)
        font = p.font();
        font.setBold(True);
        p.setFont(font)
        p.drawText(QRectF(0, y - 15, self.text_width + self.margin_x, 30),
                   Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter, label)

        step_x = 2 * self.radius + self.gap
        start_x = self.margin_x + self.text_width + self.radius
        end_x = start_x + (self.total_slots - 1) * step_x

        p.setPen(QPen(QColor(220, 220, 220), 4, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap))
        p.drawLine(int(start_x - self.radius), int(y + self.radius + 8), int(end_x + self.radius),
                   int(y + self.radius + 8))

        shift_offset = step_x * (1.0 - self._shift_t) if is_shift else 0
        threshold = self.total_slots - count

        for i in range(self.total_slots):
            is_filled = (i >= threshold)
            if hide_rightmost and i == self.total_slots - 1: is_filled = False

            cx = start_x + i * step_x
            draw_cx = cx
            if is_shift and is_filled and i != self.total_slots - 1:
                draw_cx += shift_offset

            if is_filled:
                p.setPen(QPen(Qt.GlobalColor.black, 2))
                p.setBrush(QBrush(QColor(100, 150, 250) if "Lower" in label else QColor(50, 50, 50)))
            else:
                p.setPen(QPen(QColor(200, 200, 200), 1, Qt.PenStyle.DashLine))
                p.setBrush(Qt.BrushStyle.NoBrush)

            p.drawEllipse(QPointF(draw_cx, y), float(self.radius), float(self.radius))


# =========================
# 2. Inner Rack 组件
# =========================
class InnerRackWidget(QWidget):
    """
    Inner Rack 可视化组件 (缩小版)
    """

    def __init__(self, pickup_slot_id=4, drop_slot_id=3, parent=None):
        super().__init__(parent)
        self.frames: List[Frame] = []
        self.times: List[float] = []

        self.pickup_slot_id = pickup_slot_id
        self.drop_slot_id = drop_slot_id
        self.pickup_position = None
        self.drop_position = None

        self._k = 0;
        self._u = 0.0;
        self._finished = False
        self._last_pos_f = {};
        self._fill_latch = {};
        self._empty_latch = {};
        self._last_step_k = None

        self.orbit_r = 70
        self.dot_r = 10
        self.center_offset = 110

        s = self.center_offset * 2
        self.setFixedSize(s, s)

    # --- 关键接口：物理对齐 ---
    def get_pickup_anchor_point(self) -> QPointF:
        if self.pickup_position is None or not self.frames:
            return QPointF(float(self.center_offset - self.orbit_r - 20), float(self.center_offset))

        n = self.frames[0].n_slots
        angle = 2 * math.pi * (self.pickup_position % n) / n - math.pi / 2
        r_anchor = self.orbit_r + 25
        px = self.center_offset + r_anchor * math.cos(angle)
        py = self.center_offset + r_anchor * math.sin(angle)
        return QPointF(px, py)

    def set_frames(self, frames: List[Frame]):
        self.frames = frames or []
        self.times = [f.sim_time for f in self.frames]
        self._k = 0;
        self._u = 0.0
        self._last_pos_f.clear();
        self._fill_latch.clear();
        self._empty_latch.clear()

        if self.frames:
            f0 = self.frames[0]
            st_p = f0.by_id.get(self.pickup_slot_id)
            if st_p: self.pickup_position = st_p.position % f0.n_slots
            st_d = f0.by_id.get(self.drop_slot_id)
            if st_d: self.drop_position = st_d.position % f0.n_slots
        self.update()

    def set_time(self, t: float):
        if not self.times: return
        idx = bisect.bisect_right(self.times, t)
        self._k = max(0, min(idx - 1, len(self.times) - 2))
        t0 = self.times[self._k]
        t1 = self.times[self._k + 1] if self._k + 1 < len(self.times) else t0
        self._u = (t - t0) / (t1 - t0) if t1 > t0 else 0.0
        self._finished = (t >= self.times[-1])
        self.update()

    def paintEvent(self, event):
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)

        cx, cy = self.center_offset, self.center_offset

        p.setPen(QPen(QColor("#CCC"), 2))
        p.setBrush(Qt.BrushStyle.NoBrush)
        p.drawEllipse(QPointF(cx, cy), float(self.orbit_r), float(self.orbit_r))

        if not self.frames:
            p.drawText(self.rect(), Qt.AlignmentFlag.AlignCenter, "No Inner Data")
            return

        f0 = self.frames[self._k]
        f1 = self.frames[self._k + 1] if self._k + 1 < len(self.frames) else f0
        uu = smoothstep(self._u)
        n = f0.n_slots

        if self._last_step_k != self._k:
            self._fill_latch.clear();
            self._empty_latch.clear();
            self._last_step_k = self._k

        def draw_marker(pos, label, col):
            ang = 2 * math.pi * (pos % n) / n - math.pi / 2
            mx = cx + (self.orbit_r + 20) * math.cos(ang)
            my = cy + (self.orbit_r + 20) * math.sin(ang)
            r = QRectF(mx - 10, my - 10, 20, 20)
            p.setPen(QPen(col, 2));
            p.drawRect(r)
            p.setPen(Qt.GlobalColor.black);
            p.drawText(r, Qt.AlignmentFlag.AlignCenter, label)

        if self.pickup_position is not None: draw_marker(self.pickup_position, "P", QColor("#555"))
        if self.drop_position is not None: draw_marker(self.drop_position, "D", QColor("#1E5BFF"))

        for sid, st0 in f0.by_id.items():
            st1 = f1.by_id.get(sid, st0)
            p0 = st0.position % n;
            p1 = st1.position % n
            diff = shortest_step_delta(p0, p1, n)
            pos_f = (p0 + uu * diff) % n

            occ0, occ1 = st0.occupied, st1.occupied
            occ = occ0
            prev = self._last_pos_f.get(sid, float(p0))

            if (not occ0) and occ1 and self.pickup_position is not None:
                if not self._fill_latch.get(sid):
                    if crossed_into_position(prev, pos_f, self.pickup_position, n): self._fill_latch[sid] = True
                occ = bool(self._fill_latch.get(sid))
            elif occ0 and (not occ1) and self.drop_position is not None:
                if not self._empty_latch.get(sid):
                    if crossed_into_position(prev, pos_f, self.drop_position, n): self._empty_latch[sid] = True
                occ = not bool(self._empty_latch.get(sid))

            self._last_pos_f[sid] = pos_f

            ang = 2 * math.pi * pos_f / n - math.pi / 2
            bx = cx + self.orbit_r * math.cos(ang)
            by = cy + self.orbit_r * math.sin(ang)

            p.setPen(Qt.PenStyle.NoPen)
            p.setBrush(QColor(60, 60, 60) if occ else QColor(220, 220, 220))
            p.drawEllipse(QPointF(bx, by), float(self.dot_r), float(self.dot_r))

            p.setPen(QColor("white" if occ else "black"))
            p.setFont(QFont("Arial", 7))
            p.drawText(QRectF(bx - 10, by - 10, 20, 20), Qt.AlignmentFlag.AlignCenter, str(sid))