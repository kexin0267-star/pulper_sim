from __future__ import annotations

import math
from PyQt6.QtCore import Qt, QSize, QPoint, QPointF, QTimer
from PyQt6.QtGui import QPainter, QPen, QBrush, QColor
from PyQt6.QtWidgets import QWidget


class RackSlotsWidget(QWidget):
    """
    Outer + Inner 可视化组件

    [新增特性] 机械旋转逻辑：
    1. 实时计算目标角度 (Target Angle)。
    2. 掉落优先 (Drop First)：如果有 Drop 动画，暂停旋转。
    3. 掉落完成后，平滑旋转至目标角度 (Smooth Rotation)。
    """

    def __init__(self, total_slots: int = 10, parent=None):
        super().__init__(parent)

        self.total_slots = max(1, int(total_slots))
        self.upper_level = 0
        self.lower_level = 0
        self._upper_frozen_count = None
        self._upper_hide_rightmost = False

        # --- 样式 ---
        self.margin_x = 30
        self.margin_y = 20
        self.text_width = 50
        self.radius = 12
        self.gap = 10
        self.row_gap = 50

        # ===== 动画定时器 =====
        self._timer = QTimer(self)
        self._timer.timeout.connect(self._tick)

        # ===== Outer 动画变量 =====
        self._anim_phase = None
        self._fall_pos = QPointF()
        self._fall_start = QPointF()
        self._fall_end = QPointF()
        self._fall_t = 0.0
        self._shift_t = 0.0
        self._pending_outer_state = None

        # ===== Inner 数据与动画 =====
        self.inner_total_slots = 5
        self.inner_pos_to_paper: dict[int, str] = {}

        # [核心] 旋转控制
        self._current_angle = -90.0  # 初始角度 (Slot 0 在顶部)
        self._target_angle = -90.0

        # 掉落动画状态
        self._drop_active = False
        self._drop_pos_id = -1
        self._drop_t = 0.0
        self._drop_start = QPointF()
        self._drop_end = QPointF()
        self._drop_current = QPointF()

        total_h = self.margin_y * 2 + (2 * self.radius) * 2 + self.row_gap
        self.setMinimumHeight(int(total_h))

    def sizeHint(self) -> QSize:
        ball_area_w = self.total_slots * (2 * self.radius) + (self.total_slots - 1) * self.gap
        w = self.margin_x + self.text_width + ball_area_w + self.margin_x + 120
        return QSize(int(w), int(self.minimumHeight()))

    # =========================
    # 外部接口 (Outer)
    # =========================
    def set_total_slots(self, total: int):
        total = max(1, int(total))
        if total != self.total_slots:
            self.total_slots = total
            self.upper_level = max(0, min(self.upper_level, self.total_slots))
            self.lower_level = max(0, min(self.lower_level, self.total_slots))
            self.updateGeometry()
            self.update()

    def set_state(self, upper_level: int, lower_level: int | None = None):
        upper = max(0, min(int(upper_level), self.total_slots))
        lower = max(0, self.total_slots - upper) if lower_level is None else max(0, min(int(lower_level),
                                                                                        self.total_slots))

        if self._anim_phase is not None:
            self._pending_outer_state = (upper, lower)
            return

        self.upper_level = upper
        self.lower_level = lower
        self.update()

    def set_upper_bound(self, u_min, u_max):
        pass

    def transfer_one_from_right(self):
        if self._anim_phase is not None or self.upper_level <= 0 or self.lower_level >= self.total_slots:
            return

        self._upper_frozen_count = self.upper_level
        self._upper_hide_rightmost = True

        start_x = self._slot_center_x(self.total_slots - 1)
        start_y = self._upper_y()
        end_x = self._slot_center_x(self.total_slots - 1)
        end_y = self._lower_y()

        self._fall_start = QPointF(start_x, start_y)
        self._fall_end = QPointF(end_x, end_y)
        self._fall_pos = QPointF(start_x, start_y)
        self._fall_t = 0.0
        self._anim_phase = "fall"
        self._timer.start(16)
        self.update()

    # =========================
    # 外部接口 (Inner)
    # =========================
    def set_inner_state(self, pos_to_paper: dict, slot0_pos: int = 0, total_slots: int | None = None,
                        force_reset: bool = False):
        """
        更新圆盘状态。
        pos_to_paper: {position_int: item_name}
        slot0_pos:  Slot 0 当前所在的 Position (用于计算旋转角度)
        """
        self.inner_pos_to_paper = {int(k): str(v) for k, v in dict(pos_to_paper).items()}
        if total_slots is not None:
            self.inner_total_slots = max(1, int(total_slots))

        # 计算目标角度：
        # Slot 0 在 Pos 0 -> 角度 -90 (12点钟)
        # Slot 0 在 Pos 1 -> 角度 -90 + 72 (顺时针转了一格)
        # 公式： -90 + (pos * 360 / total)
        step = 360.0 / self.inner_total_slots
        target = -90.0 + (slot0_pos * step)

        if force_reset:
            self._drop_active = False
            self._current_angle = target
            self._target_angle = target
        else:
            # 处理跨越 360 度的跳变，保证旋转走最近路线 (可选，这里简化为顺时针累加)
            # 如果 CSV 数据是连续顺时针，target 会持续增加 (-90 -> -18 -> 54...)
            # 我们尽量让 target 保持连续性
            while target < self._current_angle - 180: target += 360
            while target > self._current_angle + 180: target -= 360

            # [修正] 你的数据是顺时针旋转，Position 0->1->2
            # 这里的角度计算应该能够捕捉到这个变化
            self._target_angle = target

        self.update()

    def inner_drop_to(self, pos_id: int):
        """
        触发掉落动画。
        pos_id: 目标位置 (0-4)
        """
        if pos_id is None: return

        # 计算起止点 (注意：掉落是基于“视觉位置”的，不是基于 Slot ID)
        # pos_id 这里指的是 Position 0-4
        cx, cy = self._inner_center()
        end = self._pos_to_coord(cx, cy, int(pos_id))  # 获取该 Position 的固定坐标
        start = QPointF(end.x(), end.y() - 60)

        self._drop_active = True
        self._drop_pos_id = int(pos_id)
        self._drop_t = 0.0
        self._drop_start = start
        self._drop_end = end
        self._drop_current = start

        if not self._timer.isActive():
            self._timer.start(16)
        self.update()

    # =========================
    # 动画 Tick
    # =========================
    def _tick(self):
        # --- Outer Logic ---
        if self._anim_phase == "fall":
            self._fall_t += 0.06
            if self._fall_t >= 1.0:
                self._anim_phase = "shift"
                self._shift_t = 0.0
                self.upper_level = max(0, self.upper_level - 1)
                self.lower_level = min(self.total_slots, self.lower_level + 1)
                self._upper_frozen_count = None
                self._upper_hide_rightmost = False
            else:
                t = self._fall_t
                t = t * t * (3 - 2 * t)
                x = self._fall_start.x() * (1 - t) + self._fall_end.x() * t
                y = self._fall_start.y() * (1 - t) + self._fall_end.y() * t
                self._fall_pos = QPointF(x, y)

        elif self._anim_phase == "shift":
            self._shift_t += 0.12
            if self._shift_t >= 1.0:
                self._anim_phase = None
                if self._pending_outer_state is not None:
                    u, l = self._pending_outer_state
                    self._pending_outer_state = None
                    self.upper_level = max(0, min(int(u), self.total_slots))
                    self.lower_level = max(0, min(int(l), self.total_slots))

        # --- Inner Logic ---

        # 1. 掉落动画
        if self._drop_active:
            self._drop_t += 0.08
            if self._drop_t >= 1.0:
                self._drop_active = False
                self._drop_pos_id = -1
            else:
                t = self._drop_t
                t = t * t * (3 - 2 * t)
                x = self._drop_start.x() * (1 - t) + self._drop_end.x() * t
                y = self._drop_start.y() * (1 - t) + self._drop_end.y() * t
                self._drop_current = QPointF(x, y)

        # 2. 旋转动画 (仅在不掉落时进行)
        # 这实现了 "Drop then Rotate" 的效果
        if not self._drop_active:
            diff = self._target_angle - self._current_angle
            if abs(diff) > 0.5:
                # 简单的 P控制 逼近
                self._current_angle += diff * 0.15
            else:
                self._current_angle = self._target_angle

        self.update()

        # Stop condition
        is_rotating = (abs(self._target_angle - self._current_angle) > 0.5)
        if (self._anim_phase is None) and (not self._drop_active) and (not is_rotating):
            if self._timer.isActive():
                self._timer.stop()

    # =========================
    # 绘制
    # =========================
    def paintEvent(self, _):
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        p.fillRect(self.rect(), self.palette().window())

        y_upper = self._upper_y()
        y_lower = self._lower_y()

        # Outer
        upper_draw = self._upper_frozen_count if self._upper_frozen_count is not None else self.upper_level
        self._draw_lane(p, y_upper, "Upper", upper_draw, QColor(50, 50, 50), self._upper_hide_rightmost, False)

        lower_shift_mode = (self._anim_phase == "shift")
        self._draw_lane(p, y_lower, "Lower", self.lower_level, QColor(100, 150, 250), False, lower_shift_mode)

        if self._anim_phase == "fall":
            p.setPen(QPen(Qt.GlobalColor.black, 2))
            p.setBrush(QBrush(QColor(50, 50, 50)))
            p.drawEllipse(self._fall_pos, float(self.radius), float(self.radius))

        # Inner
        self._draw_inner_disk(p)

        if self._drop_active:
            p.setPen(QPen(Qt.GlobalColor.black, 2))
            p.setBrush(QBrush(QColor(120, 160, 255)))  # 浅蓝
            p.drawEllipse(self._drop_current, 6.0, 6.0)

        p.end()

    def _draw_lane(self, p: QPainter, center_y: int, label: str, ball_count: int, color: QColor,
                   hide_rightmost_ball: bool, lower_shift_mode: bool):
        p.setPen(QPen(Qt.GlobalColor.black))
        font = p.font()
        font.setBold(True)
        p.setFont(font)

        rect = self.rect()
        rect.setHeight(int(2 * self.radius))
        rect.moveTop(int(center_y - self.radius))
        rect.setWidth(self.text_width)
        p.drawText(rect, Qt.AlignmentFlag.AlignVCenter | Qt.AlignmentFlag.AlignRight, f"{label} ")

        start_x = self.margin_x + self.text_width
        step_x = 2 * self.radius + self.gap
        end_x = start_x + self.total_slots * step_x - self.gap

        pen_track = QPen(QColor(220, 220, 220), 4)
        pen_track.setCapStyle(Qt.PenCapStyle.RoundCap)
        p.setPen(pen_track)
        track_y = int(center_y + self.radius + 8)
        p.drawLine(int(start_x), track_y, int(end_x), track_y)
        self._draw_flow_arrows(p, start_x, end_x, track_y)

        pen_ball = QPen(Qt.GlobalColor.black, 2)
        pen_empty = QPen(QColor(200, 200, 200), 1, Qt.PenStyle.DashLine)

        threshold = self.total_slots - ball_count
        shift_offset = 0.0
        if lower_shift_mode:
            t = max(0.0, min(1.0, self._shift_t))
            shift_offset = step_x * (1.0 - t)

        for i in range(self.total_slots):
            cx = start_x + self.radius + i * step_x
            is_filled = (i >= threshold)

            if hide_rightmost_ball and i == (self.total_slots - 1) and is_filled:
                is_filled = False

            draw_cx = cx
            if lower_shift_mode and is_filled and i != (self.total_slots - 1):
                draw_cx = cx + shift_offset

            if is_filled:
                p.setPen(pen_ball)
                p.setBrush(QBrush(color))
            else:
                p.setPen(pen_empty)
                p.setBrush(Qt.BrushStyle.NoBrush)

            p.drawEllipse(QPoint(int(draw_cx), int(center_y)), int(self.radius), int(self.radius))

    def _draw_flow_arrows(self, p: QPainter, x_start, x_end, y):
        p.save()
        p.setPen(QPen(QColor(180, 180, 180), 2))
        arrow_size = 5
        total_len = x_end - x_start
        for factor in (0.25, 0.5, 0.75):
            ax = int(x_start + total_len * factor)
            p.drawLine(ax - arrow_size, y - arrow_size, ax, y)
            p.drawLine(ax - arrow_size, y + arrow_size, ax, y)
        p.restore()

    def _draw_inner_disk(self, p: QPainter):
        if self.inner_total_slots <= 0:
            return

        cx, cy = self._inner_center()
        disk_r = 22
        slot_r = 6
        paper_r = 6

        p.setPen(QPen(QColor(180, 180, 180), 2))
        p.setBrush(QBrush(QColor(245, 245, 245)))
        p.drawEllipse(QPointF(cx, cy), disk_r, disk_r)

        # 我们使用 Slot ID 来循环，而不是 Position
        # Slot 0 在 _current_angle
        # Slot 1 在 _current_angle + step ...

        step_rad = 2 * math.pi / self.inner_total_slots

        # 逆向映射: 我们需要知道每个 Pos 上是否有纸，以便决定隐藏
        # inner_pos_to_paper 存的是 {Position: Item}

        for i in range(self.inner_total_slots):
            # i 是 Slot ID
            # 计算该 Slot 当前的视觉角度
            # _current_angle 是 Slot 0 的角度 (度)
            angle_deg = self._current_angle + i * (360.0 / self.inner_total_slots)
            angle_rad = math.radians(angle_deg)

            rr = 22 - 8
            sx = cx + rr * math.cos(angle_rad)
            sy = cy + rr * math.sin(angle_rad)
            center_pt = QPointF(sx, sy)

            # 槽位圈
            p.setPen(QPen(QColor(200, 200, 200), 2))
            p.setBrush(Qt.BrushStyle.NoBrush)
            p.drawEllipse(center_pt, slot_r, slot_r)

            # --- 绘制纸张 ---
            # 难点：我们只知道 {Pos: Item}，但现在我们在遍历 Slot。
            # 我们需要推算出当前这个 Slot 在哪个 Pos。
            # 角度 -90 = Pos 0.
            # 归一化角度到 0..360 (以 -90 为起点)

            # 简便方法：我们不需要确切的 Pos ID 来画图，
            # 我们只需要知道“视觉上在这个位置是否应该画纸”。
            # 但是为了配合 Drop 动画的“隐藏”功能，我们必须知道当前这个 Slot 对应的 Pos ID。

            # 估算当前 Slot 对应的 Pos ID (四舍五入)
            # Slot 0 角度 -> Pos
            # -90 deg -> Pos 0
            # -18 deg -> Pos 1
            # 公式: (Angle + 90) / 72 = Pos
            normalized_angle = (angle_deg + 90) % 360
            estimated_pos = int(round(normalized_angle / (360.0 / self.inner_total_slots))) % self.inner_total_slots

            has_paper = (estimated_pos in self.inner_pos_to_paper)
            is_being_dropped = (self._drop_active and estimated_pos == self._drop_pos_id)

            if has_paper and not is_being_dropped:
                p.setPen(QPen(Qt.GlobalColor.black, 2))
                p.setBrush(QBrush(QColor(120, 160, 255)))
                p.drawEllipse(center_pt, paper_r, paper_r)

    def _inner_center(self):
        y_upper = self._upper_y()
        y_lower = self._lower_y()
        cy = int((y_upper + y_lower) / 2)
        start_x = self.margin_x + self.text_width
        step_x = 2 * self.radius + self.gap
        end_x = start_x + self.total_slots * step_x - self.gap
        cx = int(end_x + 70)
        return cx, cy

    def _pos_to_coord(self, cx: int, cy: int, pos_id: int) -> QPointF:
        """根据固定的 Position ID 获取屏幕坐标 (用于 Drop 终点)"""
        if self.inner_total_slots <= 0: return QPointF(cx, cy)
        # Pos 0 永远在 Top (-90度)
        angle_deg = -90.0 + pos_id * (360.0 / self.inner_total_slots)
        angle_rad = math.radians(angle_deg)
        rr = 22 - 8
        return QPointF(cx + rr * math.cos(angle_rad), cy + rr * math.sin(angle_rad))

    def _slot_center_x(self, idx: int) -> int:
        step_x = 2 * self.radius + self.gap
        start_x = self.margin_x + self.text_width
        return int(start_x + self.radius + idx * step_x)

    def _upper_y(self) -> int:
        return int(self.margin_y + self.radius)

    def _lower_y(self) -> int:
        return int(self.margin_y + self.radius + 2 * self.radius + self.row_gap)