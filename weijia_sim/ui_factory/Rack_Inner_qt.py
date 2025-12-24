
# Rack_Inner_qt.py
from __future__ import annotations
import math
import bisect
from dataclasses import dataclass
from typing import List, Dict, Optional, Tuple
from pathlib import Path

import pandas as pd
from PyQt6.QtCore import Qt, QSize, QPointF, QRectF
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


def load_frames_long(csv_path: Path) -> List[Frame]:
    """读取内循环的长格式 CSV 数据"""
    df = pd.read_csv(csv_path)
    if "slot_id" not in df.columns:
        return []
    if "sim_time" not in df.columns:
        return []

    df = df.copy()
    df["slot_id"] = pd.to_numeric(df["slot_id"], errors="coerce").fillna(0).astype(int)
    df["position"] = pd.to_numeric(df["position"], errors="coerce").fillna(0).astype(int)

    def to_bool(v):
        s = str(v).strip().lower()
        return s in ("true", "1", "yes", "t", "y")

    df["occupied"] = df["occupied"].apply(to_bool)

    slot_ids = sorted(df["slot_id"].unique().tolist())
    n = len(slot_ids)

    frames: List[Frame] = []
    for sim_time, g in df.groupby("sim_time", sort=True):
        by_id: Dict[int, SlotState] = {}
        for _, row in g.iterrows():
            sid = int(row["slot_id"])
            by_id[sid] = SlotState(sid, int(row["position"]), bool(row["occupied"]))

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
    dp = (curr_pos_f - prev_pos_f) % n
    if dp == 0:
        return False
    rel = (target_pos - prev_pos_f) % n
    return 0 < rel <= dp + 1e-9


# =========================
# 1. Outer Rack 组件
# =========================
class RackSlotsWidget(QWidget):
    """Outer Rack 可视化组件"""

    def __init__(self, total_slots: int = 10, parent=None):
        super().__init__(parent)
        self.total_slots = max(1, int(total_slots))
        self.upper_level = 0
        self.lower_level = 0

        self.margin_x = 30
        self.margin_y = 20
        self.text_width = 50
        self.radius = 12
        self.gap = 10
        self.row_gap = 50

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

    def get_exit_point(self) -> QPointF:
        step_x = 2 * self.radius + self.gap
        start_x = self.margin_x + self.text_width
        last_center_x = start_x + self.radius + (self.total_slots - 1) * step_x
        return QPointF(last_center_x + self.radius, float(self.margin_y + self.radius))

    def get_lower_entry_point(self) -> QPointF:
        pt = self.get_exit_point()
        return QPointF(pt.x(), float(self.margin_y + self.radius + 2 * self.radius + self.row_gap))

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
        if self._anim_phase is not None:
            return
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
                t = smoothstep(self._fall_t)
                self._fall_pos = self._fall_start * (1 - t) + self._fall_end * t

        elif self._anim_phase == "shift":
            self._shift_t += 0.1
            if self._shift_t >= 1.0:
                self._anim_phase = None
                if self._pending_state:
                    self.upper_level, self.lower_level = self._pending_state
                    self._pending_state = None
        self.update()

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
        font = p.font()
        font.setBold(True)
        p.setFont(font)
        p.drawText(QRectF(0, y - 15, self.text_width + self.margin_x, 30),
                   Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter, label)

        step_x = 2 * self.radius + self.gap
        start_x = self.margin_x + self.text_width + self.radius
        end_x = start_x + (self.total_slots - 1) * step_x

        p.setPen(QPen(QColor(220, 220, 220), 4, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap))
        p.drawLine(int(start_x - self.radius), int(y + self.radius + 8),
                   int(end_x + self.radius), int(y + self.radius + 8))

        shift_offset = step_x * (1.0 - self._shift_t) if is_shift else 0
        threshold = self.total_slots - count

        for i in range(self.total_slots):
            is_filled = (i >= threshold)
            if hide_rightmost and i == self.total_slots - 1:
                is_filled = False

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
    """Inner Rack 可视化组件 (缩小版)"""

    def __init__(self, pickup_slot_id=4, drop_slot_id=3, parent=None):
        super().__init__(parent)
        self.frames: List[Frame] = []
        self.times: List[float] = []

        self.pickup_slot_id = pickup_slot_id
        self.drop_slot_id = drop_slot_id
        self.pickup_position = None
        self.drop_position = None

        self._k = 0
        self._u = 0.0
        self._finished = False
        self._last_pos_f: Dict[int, float] = {}
        self._fill_latch: Dict[int, bool] = {}
        self._empty_latch: Dict[int, bool] = {}
        self._last_step_k = None

        self.orbit_r = 70
        self.dot_r = 10
        self.center_offset = 110

        s = self.center_offset * 2
        self.setFixedSize(s, s)

    def get_pickup_anchor_point(self) -> QPointF:
        if self.pickup_position is None or not self.frames:
            return QPointF(float(self.center_offset - self.orbit_r - 20), float(self.center_offset))

        n = self.frames[0].n_slots
        angle = 2 * math.pi * (self.pickup_position % n) / n - math.pi / 2
        r_anchor = self.orbit_r + 25
        px = self.center_offset + r_anchor * math.cos(angle)
        py = self.center_offset + r_anchor * math.sin(angle)
        return QPointF(px, py)

    def get_drop_anchor_point(self) -> QPointF:
        if self.drop_position is None or not self.frames:
            return QPointF(float(self.center_offset + self.orbit_r + 20), float(self.center_offset))

        n = self.frames[0].n_slots
        angle = 2 * math.pi * (self.drop_position % n) / n - math.pi / 2
        r_anchor = self.orbit_r + 25
        px = self.center_offset + r_anchor * math.cos(angle)
        py = self.center_offset + r_anchor * math.sin(angle)
        return QPointF(px, py)

    def set_frames(self, frames: List[Frame]):
        self.frames = frames or []
        self.times = [f.sim_time for f in self.frames]
        self._k = 0
        self._u = 0.0
        self._last_pos_f.clear()
        self._fill_latch.clear()
        self._empty_latch.clear()

        if self.frames:
            f0 = self.frames[0]
            st_p = f0.by_id.get(self.pickup_slot_id)
            if st_p:
                self.pickup_position = st_p.position % f0.n_slots
            st_d = f0.by_id.get(self.drop_slot_id)
            if st_d:
                self.drop_position = st_d.position % f0.n_slots
        self.update()

    def set_time(self, t: float):
        if not self.times:
            return
        idx = bisect.bisect_right(self.times, t)
        self._k = max(0, min(idx - 1, len(self.times) - 2))
        t0 = self.times[self._k]
        t1 = self.times[self._k + 1] if self._k + 1 < len(self.times) else t0
        self._u = (t - t0) / (t1 - t0) if t1 > t0 else 0.0
        self._finished = (t >= self.times[-1])
        self.update()

    def paintEvent(self, _):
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
            self._fill_latch.clear()
            self._empty_latch.clear()
            self._last_step_k = self._k

        def draw_marker(pos, label, col):
            ang = 2 * math.pi * (pos % n) / n - math.pi / 2
            mx = cx + (self.orbit_r + 20) * math.cos(ang)
            my = cy + (self.orbit_r + 20) * math.sin(ang)
            r = QRectF(mx - 10, my - 10, 20, 20)
            p.setPen(QPen(col, 2))
            p.drawRect(r)
            p.setPen(Qt.GlobalColor.black)
            p.drawText(r, Qt.AlignmentFlag.AlignCenter, label)

        if self.pickup_position is not None:
            draw_marker(self.pickup_position, "P", QColor("#555"))
        if self.drop_position is not None:
            draw_marker(self.drop_position, "D", QColor("#1E5BFF"))

        for sid, st0 in f0.by_id.items():
            st1 = f1.by_id.get(sid, st0)
            p0 = st0.position % n
            p1 = st1.position % n
            diff = shortest_step_delta(p0, p1, n)
            pos_f = (p0 + uu * diff) % n

            occ0, occ1 = st0.occupied, st1.occupied
            occ = occ0
            prev = self._last_pos_f.get(sid, float(p0))

            if (not occ0) and occ1 and self.pickup_position is not None:
                if not self._fill_latch.get(sid):
                    if crossed_into_position(prev, pos_f, self.pickup_position, n):
                        self._fill_latch[sid] = True
                occ = bool(self._fill_latch.get(sid))
            elif occ0 and (not occ1) and self.drop_position is not None:
                if not self._empty_latch.get(sid):
                    if crossed_into_position(prev, pos_f, self.drop_position, n):
                        self._empty_latch[sid] = True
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


# =========================
# 3. Conveyor（连续纸条版，支持动画帧刷新）
# =========================

@dataclass
class ConveyorCellState:
    occupied: bool
    group_id: Optional[str]  # parent_roll（或你的合并ID），没有则 None


class ContinuousConveyorWidget(QWidget):
    """
    传送带可视化（槽位 + “连续纸条”覆盖 gap，不留空隙）
    - 只负责显示：外部每帧调用 set_cells(...) 即可
    - 支持 vertical / horizontal
    """

    def __init__(self, total_slots: int = 10, orientation: str = "horizontal", title: str = "Conveyor", parent=None):
        super().__init__(parent)
        self.total_slots = max(1, int(total_slots))
        self.orientation = orientation  # "vertical" / "horizontal"
        self.title = title

        # geometry
        self.margin = 14
        self.label_h = 20
        self.slot_w = 46
        self.slot_h = 22
        self.gap = 8

        self._cells: List[ConveyorCellState] = [ConveyorCellState(False, None) for _ in range(self.total_slots)]
        self.update_geometry_size()

    def set_total_slots(self, total: int):
        total = max(1, int(total))
        if total != self.total_slots:
            self.total_slots = total
            self._cells = [ConveyorCellState(False, None) for _ in range(self.total_slots)]
            self.update_geometry_size()
            self.updateGeometry()
            self.update()

    def set_orientation(self, orientation: str):
        if orientation != self.orientation:
            self.orientation = orientation
            self.update_geometry_size()
            self.updateGeometry()
            self.update()

    def set_title(self, title: str):
        self.title = title
        self.update()

    def clear(self):
        self._cells = [ConveyorCellState(False, None) for _ in range(self.total_slots)]
        self.update()

    def set_cells(self, cells: List[ConveyorCellState]):
        # 防御：长度不一致时截断/补齐
        if cells is None:
            self.clear()
            return
        if len(cells) != self.total_slots:
            if len(cells) > self.total_slots:
                cells = cells[: self.total_slots]
            else:
                cells = cells + [ConveyorCellState(False, None) for _ in range(self.total_slots - len(cells))]
        self._cells = cells
        self.update()

    def update_geometry_size(self):
        step_x = self.slot_w + self.gap
        step_y = self.slot_h + self.gap
        if self.orientation == "vertical":
            w = self.margin * 2 + self.slot_w
            h = self.margin * 2 + self.label_h + self.total_slots * step_y - self.gap
        else:
            w = self.margin * 2 + self.total_slots * step_x - self.gap
            h = self.margin * 2 + self.label_h + self.slot_h
        self.setFixedSize(int(w), int(h))

    def sizeHint(self):
        return self.size()

    # --------- 关键接口：物理对齐锚点（相对自身坐标） ---------
    def get_entry_point(self) -> QPointF:
        if self.orientation == "vertical":
            x = self.margin + self.slot_w / 2
            y = self.margin + self.label_h
            return QPointF(float(x), float(y - 6))
        else:
            x = self.margin
            y = self.margin + self.label_h + self.slot_h / 2
            return QPointF(float(x - 6), float(y))

    def get_exit_point(self) -> QPointF:
        if self.orientation == "vertical":
            x = self.margin + self.slot_w / 2
            y = self.margin + self.label_h + (self.total_slots - 1) * (self.slot_h + self.gap) + self.slot_h
            return QPointF(float(x), float(y + 6))
        else:
            x = self.margin + (self.total_slots - 1) * (self.slot_w + self.gap) + self.slot_w
            y = self.margin + self.label_h + self.slot_h / 2
            return QPointF(float(x + 6), float(y))

    @staticmethod
    def _color_for_group(group_id: str) -> QColor:
        h = 0
        for ch in group_id:
            h = (h * 131 + ord(ch)) % 360
        return QColor.fromHsv(h, 120, 230)

    def paintEvent(self, _):
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)

        # title
        p.setPen(Qt.GlobalColor.black)
        font = p.font()
        font.setBold(True)
        p.setFont(font)
        p.drawText(QRectF(0, 0, self.width(), self.label_h), Qt.AlignmentFlag.AlignCenter, self.title)

        # slots
        p.setFont(QFont("Arial", 7))
        pen_slot = QPen(QColor(70, 70, 70), 1)
        brush_slot = QBrush(QColor(245, 245, 245))
        p.setPen(pen_slot)
        p.setBrush(brush_slot)

        # 计算每个 group 的区间 (min..max)，并做 lane 叠放
        groups: Dict[str, List[int]] = {}
        for i, c in enumerate(self._cells):
            if c.occupied and c.group_id:
                groups.setdefault(c.group_id, []).append(i)

        intervals: List[Tuple[int, int, str]] = []
        for gid, poss in groups.items():
            intervals.append((min(poss), max(poss), gid))
        intervals.sort(key=lambda x: (x[0], x[1]))

        # lane 分配：避免重叠
        lane_ends: List[int] = []
        placed: List[Tuple[int, int, int, str]] = []
        for a, b, gid in intervals:
            lane = None
            for j, e in enumerate(lane_ends):
                if a > e:
                    lane = j
                    lane_ends[j] = b
                    break
            if lane is None:
                lane = len(lane_ends)
                lane_ends.append(b)
            placed.append((lane, a, b, gid))
        lane_count = max(1, len(lane_ends))

        # 画槽位网格
        if self.orientation == "vertical":
            x0 = self.margin
            y0 = self.margin + self.label_h
            step = self.slot_h + self.gap
            for i in range(self.total_slots):
                y = y0 + i * step
                p.drawRect(QRectF(x0, y, self.slot_w, self.slot_h))
        else:
            x0 = self.margin
            y0 = self.margin + self.label_h
            step = self.slot_w + self.gap
            for i in range(self.total_slots):
                x = x0 + i * step
                p.drawRect(QRectF(x, y0, self.slot_w, self.slot_h))

        # lane 高度/宽度分配：塞入 slot 内
        pad = 2
        lane_gap = 2
        if self.orientation == "vertical":
            usable_w = max(8, self.slot_w - 2 * pad)
            block_w = max(8, (usable_w - (lane_count - 1) * lane_gap) // lane_count)
        else:
            usable_h = max(8, self.slot_h - 2 * pad)
            block_h = max(8, (usable_h - (lane_count - 1) * lane_gap) // lane_count)

        # 画连续纸条（覆盖 gap，不留空隙）
        p.setPen(QPen(QColor(40, 40, 40), 1))
        for lane, a, b, gid in placed:
            col = self._color_for_group(gid)
            p.setBrush(QBrush(col))

            if self.orientation == "vertical":
                x0 = self.margin
                y0 = self.margin + self.label_h
                step = self.slot_h + self.gap

                y_a = y0 + a * step
                y_b = y0 + b * step
                height = (y_b - y_a) + self.slot_h + (b - a) * self.gap  # 覆盖gap
                x_lane = x0 + pad + lane * (block_w + lane_gap)
                rect = QRectF(x_lane, y_a + pad, block_w, height - 2 * pad)
                p.drawRect(rect)
                # label
                p.setPen(QColor(20, 20, 20))
                p.drawText(QRectF(x_lane + 2, y_a + pad, block_w, 14), Qt.AlignmentFlag.AlignLeft, gid)
                p.setPen(QPen(QColor(40, 40, 40), 1))
            else:
                x0 = self.margin
                y0 = self.margin + self.label_h
                step = self.slot_w + self.gap

                x_a = x0 + a * step
                x_b = x0 + b * step
                width = (x_b - x_a) + self.slot_w + (b - a) * self.gap  # 覆盖gap
                y_lane = y0 + pad + lane * (block_h + lane_gap)
                rect = QRectF(x_a + pad, y_lane, width - 2 * pad, block_h)
                p.drawRect(rect)
                # label
                p.setPen(QColor(20, 20, 20))
                p.drawText(QRectF(x_a + pad + 2, y_lane, 220, block_h), Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter, gid)
                p.setPen(QPen(QColor(40, 40, 40), 1))

        p.end()


# =========================
# 4. 组合面板
# =========================
class PhysicalPanel(QWidget):
    def __init__(self, parent=None):
        super().__init__(parent)
        self.setStyleSheet("background-color: #F5F5F5;")

        self.outer_widget = RackSlotsWidget(parent=self)
        self.inner_widget = InnerRackWidget(parent=self)

        # 两条传送带（连续纸条版）
        self.conv1_widget = ContinuousConveyorWidget(total_slots=10, orientation="vertical", title="conv_1", parent=self)
        self.conv2_widget = ContinuousConveyorWidget(total_slots=5, orientation="horizontal", title="conv_2", parent=self)
        self.conv3_widget = ContinuousConveyorWidget(total_slots=10,orientation="horizontal",title="conv_3",parent=self)

        self.padding_left = 20
        self.padding_top = 30

        self.gap_outer_to_inner = 60
        self.gap_inner_to_conv1 = 20

    def resizeEvent(self, event):
        super().resizeEvent(event)

        # 1) Outer 固定放左上
        self.outer_widget.move(self.padding_left, self.padding_top)

        # 2) Inner：对齐 Outer 的出口 → Inner 的 pickup
        pt_exit = self.outer_widget.get_exit_point()
        pt_pick = self.inner_widget.get_pickup_anchor_point()

        global_exit_x = self.outer_widget.x() + pt_exit.x()
        global_exit_y = self.outer_widget.y() + pt_exit.y()

        inner_x = global_exit_x + self.gap_outer_to_inner - pt_pick.x()
        inner_y = global_exit_y - pt_pick.y()
        self.inner_widget.move(int(inner_x), int(inner_y))

        # 3) Conv1：竖直放在 Inner 的 drop 出口下方，入口对齐 drop
        pt_drop = self.inner_widget.get_drop_anchor_point()
        conv1_entry = self.conv1_widget.get_entry_point()
        global_drop_x = self.inner_widget.x() + pt_drop.x()
        global_drop_y = self.inner_widget.y() + pt_drop.y()

        conv1_x = global_drop_x - conv1_entry.x()
        conv1_y = global_drop_y + self.gap_inner_to_conv1 - conv1_entry.y()
        self.conv1_widget.move(int(conv1_x), int(conv1_y))

        # 4) Conv2：入口(左)对齐 Conv1 出口(底)，并向右偏移一点
        conv1_exit = self.conv1_widget.get_exit_point()
        conv2_entry = self.conv2_widget.get_entry_point()

        global_c1_exit_x = self.conv1_widget.x() + conv1_exit.x()
        global_c1_exit_y = self.conv1_widget.y() + conv1_exit.y()

        gap_c1_to_c2_x = 30
        conv2_x = global_c1_exit_x + gap_c1_to_c2_x - conv2_entry.x()
        conv2_y = global_c1_exit_y - conv2_entry.y()
        self.conv2_widget.move(int(conv2_x), int(conv2_y))

        # 5) Conv3：入口对齐 Conv2 出口，继续向右
        conv2_exit = self.conv2_widget.get_exit_point()
        conv3_entry = self.conv3_widget.get_entry_point()

        global_c2_exit_x = self.conv2_widget.x() + conv2_exit.x()
        global_c2_exit_y = self.conv2_widget.y() + conv2_exit.y()

        gap_c2_to_c3_x = 30
        conv3_x = global_c2_exit_x + gap_c2_to_c3_x - conv3_entry.x()
        conv3_y = global_c2_exit_y - conv3_entry.y()
        self.conv3_widget.move(int(conv3_x), int(conv3_y))


        self.update()

    def paintEvent(self, event):
        super().paintEvent(event)
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)

        def gpos(w: QWidget, pt: QPointF) -> QPointF:
            return QPointF(w.x() + pt.x(), w.y() + pt.y())

        out_exit = gpos(self.outer_widget, self.outer_widget.get_exit_point())
        in_pick = gpos(self.inner_widget, self.inner_widget.get_pickup_anchor_point())

        in_drop = gpos(self.inner_widget, self.inner_widget.get_drop_anchor_point())
        c1_entry = gpos(self.conv1_widget, self.conv1_widget.get_entry_point())

        c1_exit = gpos(self.conv1_widget, self.conv1_widget.get_exit_point())
        c2_entry = gpos(self.conv2_widget, self.conv2_widget.get_entry_point())

        c2_exit = gpos(self.conv2_widget, self.conv2_widget.get_exit_point())
        c3_entry = gpos(self.conv3_widget, self.conv3_widget.get_entry_point())
        p.drawLine(c2_exit, c3_entry)

        pen = QPen(QColor("#888"), 2, Qt.PenStyle.DashLine)
        p.setPen(pen)
        p.drawLine(out_exit, in_pick)
        p.drawLine(in_drop, c1_entry)
        p.drawLine(c1_exit, c2_entry)
        p.drawLine(c2_exit, c3_entry)

        p.end()


