

# AII_qt.py
# 修复版：支持反向流动 (Right-to-Left) + 坐标防越界布局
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
    df = pd.read_csv(csv_path)
    if "slot_id" not in df.columns or "sim_time" not in df.columns: return []
    df = df.copy()
    df["slot_id"] = pd.to_numeric(df["slot_id"], errors="coerce").fillna(0).astype(int)
    df["position"] = pd.to_numeric(df["position"], errors="coerce").fillna(0).astype(int)
    df["occupied"] = df["occupied"].apply(lambda v: str(v).lower() in ("true", "1", "yes", "t"))
    slot_ids = sorted(df["slot_id"].unique().tolist())
    n = len(slot_ids)
    frames: List[Frame] = []
    for sim_time, g in df.groupby("sim_time", sort=True):
        by_id = {}
        for _, row in g.iterrows():
            sid = int(row["slot_id"])
            by_id[sid] = SlotState(sid, int(row["position"]), bool(row["occupied"]))
        for sid in slot_ids:
            if sid not in by_id: by_id[sid] = SlotState(sid, 0, False)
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
    if dp == 0: return False
    rel = (target_pos - prev_pos_f) % n
    return 0 < rel <= dp + 1e-9


# =========================
# 1. Outer Rack 组件
# =========================
class RackSlotsWidget(QWidget):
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
        return self.size()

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
            p.setBrush(QBrush(QColor("#4CAF50")))  # 绿色掉落球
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

        p.setPen(QPen(QColor("#E0E0E0"), 4, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap))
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
                color = QColor("#2196F3") if "Lower" in label else QColor("#757575")
                p.setBrush(QBrush(color))
            else:
                p.setPen(QPen(QColor("#BDBDBD"), 1, Qt.PenStyle.DashLine))
                p.setBrush(Qt.BrushStyle.NoBrush)

            p.drawEllipse(QPointF(draw_cx, y), float(self.radius), float(self.radius))


# =========================
# 2. Inner Rack 组件
# =========================
class InnerRackWidget(QWidget):
    def __init__(self, pickup_slot_id=4, drop_slot_id=3, parent=None):
        super().__init__(parent)
        self.frames, self.times = [], []
        self.pickup_slot_id = pickup_slot_id
        self.drop_slot_id = drop_slot_id
        self.pickup_position = None
        self.drop_position = None
        self._k = 0
        self._u = 0.0
        self._finished = False
        self._last_pos_f = {}
        self._fill_latch = {}
        self._empty_latch = {}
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
        self._k, self._u = 0, 0.0
        self._last_pos_f.clear()
        self._fill_latch.clear()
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

    def paintEvent(self, _):
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        cx, cy = self.center_offset, self.center_offset

        p.setPen(QPen(QColor("#CCC"), 2))
        p.setBrush(Qt.BrushStyle.NoBrush)
        p.drawEllipse(QPointF(cx, cy), float(self.orbit_r), float(self.orbit_r))

        if not self.frames:
            p.setPen(Qt.GlobalColor.black)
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

        if self.pickup_position is not None: draw_marker(self.pickup_position, "P", QColor("#555"))
        if self.drop_position is not None: draw_marker(self.drop_position, "D", QColor("#1976D2"))

        for sid, st0 in f0.by_id.items():
            st1 = f1.by_id.get(sid, st0)
            p0, p1 = st0.position % n, st1.position % n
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
            p.setBrush(QColor("#424242") if occ else QColor("#E0E0E0"))
            p.drawEllipse(QPointF(bx, by), float(self.dot_r), float(self.dot_r))

            p.setPen(QColor("white" if occ else "black"))
            p.setFont(QFont("Arial", 7))
            p.drawText(QRectF(bx - 10, by - 10, 20, 20), Qt.AlignmentFlag.AlignCenter, str(sid))


# =========================
# 3. Conveyor (升级版：支持反向绘制 + 丝滑插值)
# =========================
@dataclass
class ConveyorCellState:
    occupied: bool
    group_id: Optional[str]


class ContinuousConveyorWidget(QWidget):
    def __init__(self, total_slots: int = 10, orientation: str = "horizontal", title: str = "Conveyor", parent=None):
        super().__init__(parent)
        self.total_slots = max(1, int(total_slots))
        self.orientation = orientation
        self.title = title

        # === ✨ 新增：控制是否反向流动 ===
        self._reverse = False  # False=从左到右(0->N), True=从右到左(0在右)

        self.margin = 14
        self.label_h = 20
        self.slot_w = 46
        self.slot_h = 22
        self.gap = 8

        self._cells_curr: List[ConveyorCellState] = [ConveyorCellState(False, None) for _ in range(self.total_slots)]
        self._cells_next: List[ConveyorCellState] = [ConveyorCellState(False, None) for _ in range(self.total_slots)]
        self._alpha = 0.0

        self.update_geometry_size()

    # === ✨ 新增 API ===
    def set_reverse(self, reverse: bool):
        if self._reverse != reverse:
            self._reverse = reverse
            self.update()

    def set_total_slots(self, total: int):
        total = max(1, int(total))
        if total != self.total_slots:
            self.total_slots = total
            self.clear()
            self.update_geometry_size()
            self.updateGeometry()
            self.update()

    def set_title(self, title: str):
        self.title = title
        self.update()

    def set_orientation(self, orientation: str):
        if self.orientation != orientation:
            self.orientation = orientation
            self.update_geometry_size()
            self.updateGeometry()
            self.update()

    def clear(self):
        empty = [ConveyorCellState(False, None) for _ in range(self.total_slots)]
        self.set_interpolated_cells(empty, empty, 0.0)

    def set_interpolated_cells(self, cells_curr, cells_next, alpha):
        def normalize(cells):
            if not cells: return [ConveyorCellState(False, None) for _ in range(self.total_slots)]
            if len(cells) < self.total_slots: return cells + [ConveyorCellState(False, None) for _ in
                                                              range(self.total_slots - len(cells))]
            return cells[:self.total_slots]

        self._cells_curr = normalize(cells_curr)
        self._cells_next = normalize(cells_next)
        self._alpha = max(0.0, min(1.0, alpha))
        self.update()

    def set_cells(self, cells):
        self.set_interpolated_cells(cells, cells, 0.0)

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

    # 锚点计算 (考虑 Reverse 影响视觉出入口)
    def get_entry_point(self) -> QPointF:
        if self.orientation == "vertical":
            # 竖向默认 上->下，入口在上
            return QPointF(float(self.margin + self.slot_w / 2), float(self.margin + self.label_h))
        else:
            # 横向
            if not self._reverse:
                # 左->右：入口在左
                return QPointF(float(self.margin), float(self.margin + self.label_h + self.slot_h / 2))
            else:
                # 右->左：入口在右 (Slot 0)
                return self.get_visual_right_point()

    def get_exit_point(self) -> QPointF:
        if self.orientation == "vertical":
            # 竖向默认 上->下，出口在下
            y = self.margin + self.label_h + (self.total_slots - 1) * (self.slot_h + self.gap) + self.slot_h
            return QPointF(float(self.margin + self.slot_w / 2), float(y))
        else:
            # 横向
            if not self._reverse:
                # 左->右：出口在右
                return self.get_visual_right_point()
            else:
                # 右->左：出口在左 (Slot N)
                return QPointF(float(self.margin), float(self.margin + self.label_h + self.slot_h / 2))

    def get_visual_right_point(self) -> QPointF:
        x = self.margin + (self.total_slots - 1) * (self.slot_w + self.gap) + self.slot_w
        return QPointF(float(x), float(self.margin + self.label_h + self.slot_h / 2))

    @staticmethod
    def _color_for_group(group_id: str) -> QColor:
        h = 0
        for ch in group_id: h = (h * 131 + ord(ch)) % 360
        return QColor.fromHsv(h, 120, 230)

    def _extract_groups(self, cells):
        groups = {}
        temp_map = {}
        for i, c in enumerate(cells):
            if c.occupied and c.group_id:
                temp_map.setdefault(c.group_id, []).append(i)
        for gid, indices in temp_map.items():
            if indices: groups[gid] = (min(indices), max(indices))
        return groups

    def paintEvent(self, _):
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)

        # 标题
        p.setPen(Qt.GlobalColor.black)
        font = p.font();
        font.setBold(True);
        p.setFont(font)
        title_text = self.title
        if self._reverse: title_text += " (<< R to L)"
        p.drawText(QRectF(0, 0, self.width(), self.label_h), Qt.AlignmentFlag.AlignCenter, title_text)

        # 背景槽
        p.setFont(QFont("Arial", 7))
        p.setPen(QPen(QColor("#BDBDBD"), 1))
        p.setBrush(QBrush(QColor("#F5F5F5")))

        if self.orientation == "vertical":
            x0, y0, step = self.margin, self.margin + self.label_h, self.slot_h + self.gap
            for i in range(self.total_slots):
                p.drawRect(QRectF(x0, y0 + i * step, self.slot_w, self.slot_h))
        else:
            x0, y0, step = self.margin, self.margin + self.label_h, self.slot_w + self.gap
            for i in range(self.total_slots):
                p.drawRect(QRectF(x0 + i * step, y0, self.slot_w, self.slot_h))

        # 绘制纸条
        groups_curr = self._extract_groups(self._cells_curr)
        groups_next = self._extract_groups(self._cells_next)
        all_gids = sorted(list(set(groups_curr.keys()) | set(groups_next.keys())))

        p.setPen(QPen(QColor("#424242"), 1))
        pad = 2

        for gid in all_gids:
            p.setBrush(QBrush(self._color_for_group(gid)))
            start_f, end_f = 0.0, 0.0

            # 计算插值 float index (0.0 -> N.0)
            has_c, has_n = gid in groups_curr, gid in groups_next
            if has_c and has_n:
                s0, e0 = groups_curr[gid];
                s1, e1 = groups_next[gid]
                start_f = s0 + (s1 - s0) * self._alpha
                end_f = e0 + (e1 - e0) * self._alpha
            elif has_c:
                s0, e0 = groups_curr[gid]
                start_f = s0 + 1.0 * self._alpha;
                end_f = e0 + 1.0 * self._alpha
            elif has_n:
                s1, e1 = groups_next[gid]
                start_f = s1 - 1.0 + 1.0 * self._alpha;
                end_f = e1 - 1.0 + 1.0 * self._alpha

            # === ✨ 坐标变换逻辑 ===
            if self.orientation == "vertical":
                # 垂直暂不处理反向 (通常是从上到下)
                x0, y0, step = self.margin, self.margin + self.label_h, self.slot_h + self.gap
                y_s = y0 + start_f * step
                y_e = y0 + end_f * step
                h_rect = (y_e - y_s) + self.slot_h
                rect = QRectF(x0 + pad, y_s + pad, self.slot_w - 2 * pad, h_rect - 2 * pad)
                if rect.bottom() > (self.margin + self.label_h) and rect.top() < self.height():
                    p.drawRect(rect)
                    p.setPen(QColor("#212121"));
                    p.drawText(rect, Qt.AlignmentFlag.AlignCenter, gid);
                    p.setPen(QPen(QColor("#424242"), 1))
            else:
                # 水平处理反向
                x0, y0, step = self.margin, self.margin + self.label_h, self.slot_w + self.gap

                if not self._reverse:
                    # [Normal: Left -> Right]
                    # x_start 对应 index 小的
                    x_s = x0 + start_f * step
                    x_e = x0 + end_f * step
                    w_rect = (x_e - x_s) + self.slot_w
                    rect = QRectF(x_s + pad, y0 + pad, w_rect - 2 * pad, self.slot_h - 2 * pad)
                else:
                    # [Reverse: Right -> Left]
                    # Slot 0 在最右边。 X 坐标 = 总宽 - margin - (index+1)*step
                    # 注意：start_f 是较小的index (即右边)，end_f 是较大的index (即左边)
                    # 视觉上，矩形的 Left 是由 end_f 决定的，Right 是由 start_f 决定的

                    # 基础 X (Slot 0 的左边缘) = margin + (total-1)*step
                    # 任意 Slot i 的左边缘 X = margin + (total-1-i)*step

                    # 为了平滑，我们反向计算
                    # Visual X = StartX + (TotalSlots - 1 - Index) * Step

                    vis_start_f = (self.total_slots - 1) - start_f
                    vis_end_f = (self.total_slots - 1) - end_f

                    # 此时 vis_end_f 会小于 vis_start_f (因为 end_f > start_f)
                    # 矩形左边是 min(vis), 右边是 max(vis)

                    x_left_idx = vis_end_f  # 较小的 X
                    x_right_idx = vis_start_f  # 较大的 X

                    x_s = x0 + x_left_idx * step
                    x_e = x0 + x_right_idx * step

                    w_rect = (x_e - x_s) + self.slot_w
                    rect = QRectF(x_s + pad, y0 + pad, w_rect - 2 * pad, self.slot_h - 2 * pad)

                # 绘制
                if rect.right() > self.margin and rect.left() < self.width():
                    p.drawRect(rect)
                    p.setPen(QColor("#212121"));
                    p.drawText(rect, Qt.AlignmentFlag.AlignCenter, gid);
                    p.setPen(QPen(QColor("#424242"), 1))
        p.end()


# =========================
# 4. 组合面板 (S型蛇形布局 + 坐标修复)
# =========================
class PhysicalPanel(QWidget):
    def __init__(self, parent=None):
        super().__init__(parent)
        self.setStyleSheet("background-color: #EEF2F5;")  # 工业灰背景

        self.outer_widget = RackSlotsWidget(parent=self)
        self.inner_widget = InnerRackWidget(parent=self)

        # === 1. 定义组件方向 ===
        # Conv 1: 横向 (向左传 -> 开启 Reverse)
        self.conv1_widget = ContinuousConveyorWidget(10, "horizontal", "conv_1 (<-)", parent=self)
        self.conv1_widget.set_reverse(True)  # ✨ 关键：开启反向

        # Conv 2: 竖向 (向下传)
        self.conv2_widget = ContinuousConveyorWidget(5, "vertical", "cutter_1 (v)", parent=self)
        self.conv2_widget.set_orientation("vertical")  # 确保竖向

        # Conv 3: 横向 (向右传)
        self.conv3_widget = ContinuousConveyorWidget(10, "horizontal", "conv_2 (->)", parent=self)

        # 初始位置偏移，防止往左画出界
        self.start_x = 50
        self.start_y = 50

        self.gap_h_outer_inner = 50
        self.gap_h_inner_c1 = 40
        self.gap_v_c1_c2 = 40
        self.gap_h_c2_c3 = 40

    def resizeEvent(self, event):
        super().resizeEvent(event)

        # --- 1. Outer Rack (左上角 + 偏移) ---
        # 往右移一点，给左边的 Conv2 留位置
        self.outer_widget.move(self.start_x + 100, self.start_y)

        # --- 2. Inner Rack (Outer 右侧 + 下沉) ---
        pt_out_exit = self.outer_widget.get_exit_point()
        pt_in_pick = self.inner_widget.get_pickup_anchor_point()

        abs_out_x = self.outer_widget.x() + pt_out_exit.x()
        abs_out_y = self.outer_widget.y() + pt_out_exit.y()
        lower_lane_offset = 74

        inner_x = abs_out_x + self.gap_h_outer_inner - pt_in_pick.x()
        inner_y = abs_out_y + lower_lane_offset - pt_in_pick.y()
        self.inner_widget.move(int(inner_x), int(inner_y))

        # --- 3. Conv 1 (Inner 左侧) ---
        # 摆放：Conv1 的 [右端] (Reverse模式下的入口) 对齐 Inner 的 Drop
        pt_in_drop = self.inner_widget.get_drop_anchor_point()
        pt_c1_entry_right = self.conv1_widget.get_entry_point()  # Reverse下入口在右

        abs_in_drop_x = self.inner_widget.x() + pt_in_drop.x()
        abs_in_drop_y = self.inner_widget.y() + pt_in_drop.y()

        c1_x = abs_in_drop_x - pt_c1_entry_right.x() - self.gap_h_inner_c1
        c1_y = abs_in_drop_y - pt_c1_entry_right.y()
        self.conv1_widget.move(int(c1_x), int(c1_y))

        # --- 4. Conv 2 (Conv 1 左端下方) ---
        # 摆放：Conv2 的 [顶端] 对齐 Conv1 的 [左端] (Reverse模式下的出口)
        pt_c1_exit_left = self.conv1_widget.get_exit_point()
        pt_c2_top = self.conv2_widget.get_entry_point()

        abs_c1_left_x = self.conv1_widget.x() + pt_c1_exit_left.x()
        abs_c1_left_y = self.conv1_widget.y() + pt_c1_exit_left.y()

        c2_x = abs_c1_left_x - pt_c2_top.x()
        c2_y = abs_c1_left_y + self.gap_v_c1_c2 - pt_c2_top.y()
        self.conv2_widget.move(int(c2_x), int(c2_y))

        # --- 5. Conv 3 (Conv 2 底部右侧) ---
        # 摆放：Conv3 的 [左端] 对齐 Conv2 的 [底端]
        pt_c2_bottom = self.conv2_widget.get_exit_point()
        pt_c3_left = self.conv3_widget.get_entry_point()

        abs_c2_bottom_x = self.conv2_widget.x() + pt_c2_bottom.x()
        abs_c2_bottom_y = self.conv2_widget.y() + pt_c2_bottom.y()

        c3_x = abs_c2_bottom_x + self.gap_h_c2_c3 - pt_c3_left.x()
        c3_y = abs_c2_bottom_y - pt_c3_left.y()
        self.conv3_widget.move(int(c3_x), int(c3_y))

    def paintEvent(self, event):
        super().paintEvent(event)
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)

        def gpos(w, pt): return QPointF(w.x() + pt.x(), w.y() + pt.y())

        out_exit = gpos(self.outer_widget, self.outer_widget.get_exit_point())
        in_pick = gpos(self.inner_widget, self.inner_widget.get_pickup_anchor_point())
        in_drop = gpos(self.inner_widget, self.inner_widget.get_drop_anchor_point())

        # Conv1: 入口在右，出口在左
        c1_entry = gpos(self.conv1_widget, self.conv1_widget.get_entry_point())
        c1_exit = gpos(self.conv1_widget, self.conv1_widget.get_exit_point())

        c2_top = gpos(self.conv2_widget, self.conv2_widget.get_entry_point())
        c2_bottom = gpos(self.conv2_widget, self.conv2_widget.get_exit_point())

        c3_left = gpos(self.conv3_widget, self.conv3_widget.get_entry_point())

        pen = QPen(QColor("#FF5722"), 2, Qt.PenStyle.DashLine);
        p.setPen(pen)

        # 1. Out -> In
        p.drawLine(out_exit, in_pick)
        # 2. In -> C1 (连到右侧入口)
        p.drawLine(in_drop, c1_entry)
        # 3. C1 -> C2 (左侧出口 -> 顶部)
        p.drawLine(c1_exit, QPointF(c1_exit.x() - 20, c1_exit.y()))
        p.drawLine(QPointF(c1_exit.x() - 20, c1_exit.y()), QPointF(c1_exit.x() - 20, c2_top.y()))
        p.drawLine(QPointF(c1_exit.x() - 20, c2_top.y()), c2_top)
        # 4. C2 -> C3 (底部 -> 左侧)
        p.drawLine(c2_bottom, QPointF(c2_bottom.x(), c2_bottom.y() + 20))
        p.drawLine(QPointF(c2_bottom.x(), c2_bottom.y() + 20), QPointF(c3_left.x(), c2_bottom.y() + 20))
        p.drawLine(QPointF(c3_left.x(), c2_bottom.y() + 20), c3_left)

        p.end()