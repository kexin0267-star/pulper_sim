
# AII_qt.py
# 最终修复版：包含 ConveyorCellState 定义，支持 JSON 配置驱动 UI + 自动布局 + 端口标记
from __future__ import annotations
import math
import bisect
import traceback
from dataclasses import dataclass
from typing import List, Dict, Optional, Any
from pathlib import Path

import pandas as pd
from PyQt6.QtCore import Qt, QPointF, QRectF
from PyQt6.QtGui import QPainter, QPen, QBrush, QColor, QFont, QPolygonF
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


# ✨ 关键修复：确保这个类在模块顶层定义，以便 chain_app_new.py 可以导入它
@dataclass
class ConveyorCellState:
    occupied: bool
    group_id: Optional[str]


def load_frames_long(csv_path: Path) -> List[Frame]:
    if not csv_path.exists(): return []
    try:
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
    except Exception:
        print(f"Error loading CSV: {csv_path}")
        traceback.print_exc()
        return []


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
# 1. 基础组件类 (Base Widget)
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
        p.drawText(self.rect().adjusted(2, 2, -2, -2), Qt.AlignmentFlag.AlignTop | Qt.AlignmentFlag.AlignLeft,
                   str(self.dev_id))

    def get_entry_point(self) -> QPointF:
        return QPointF(0.0, float(self.height() / 2))

    def get_exit_point(self) -> QPointF:
        return QPointF(float(self.width()), float(self.height() / 2))


# =========================
# 2. Outer Rack 组件
# =========================
class RackSlotsWidget(BaseDeviceWidget):
    def __init__(self, dev_id: str, total_slots: int = 10, parent=None):
        super().__init__(dev_id, parent)
        self.total_slots = max(1, int(total_slots))
        self.upper_level = 0
        self.lower_level = 0
        self.margin_x = 30
        self.margin_y = 20
        self.text_width = 40
        self.radius = 12
        self.gap = 10
        self.row_gap = 40
        self.update_geometry_size()

    def update_geometry_size(self):
        ball_area_w = self.total_slots * (2 * self.radius + self.gap)
        w = self.margin_x + self.text_width + ball_area_w + self.margin_x
        h = self.margin_y * 2 + (2 * self.radius) * 2 + self.row_gap
        self.setFixedSize(int(w), int(h))

    def get_exit_point(self) -> QPointF:
        step_x = 2 * self.radius + self.gap
        start_x = self.margin_x + self.text_width
        last_center_x = start_x + self.radius + (self.total_slots - 1) * step_x
        return QPointF(float(last_center_x + self.radius), float(self.margin_y + self.radius))

    def get_entry_point(self) -> QPointF:
        return QPointF(0.0, float(self.margin_y + self.radius))

    def set_total_slots(self, total: int):
        if total != self.total_slots:
            self.total_slots = max(1, int(total))
            self.update_geometry_size()
            self.update()

    def set_state(self, upper: int, lower: int):
        self.upper_level = upper
        self.lower_level = lower
        self.update()

    def tick_anim(self):
        pass

    def transfer_one_from_right(self):
        pass

    def paintEvent(self, _):
        try:
            p = QPainter(self)
            p.setRenderHint(QPainter.RenderHint.Antialiasing)
            p.setBrush(QColor("#E1F5FE"))
            p.setPen(QPen(QColor("#0288D1"), 1))
            p.drawRoundedRect(self.rect().adjusted(1, 1, -1, -1), 5, 5)
            self.paint_id(p)

            y_up = self.margin_y + self.radius
            y_low = y_up + 2 * self.radius + self.row_gap
            self._draw_lane(p, y_up, "Upper", self.upper_level)
            self._draw_lane(p, y_low, "Lower", self.lower_level)
            p.end()
        except Exception:
            print(f"Error in RackSlotsWidget({self.dev_id}).paintEvent")
            traceback.print_exc()

    def _draw_lane(self, p, y, label, count):
        p.setPen(Qt.GlobalColor.black)
        p.drawText(QRectF(0, y - 15, self.text_width + self.margin_x, 30),
                   Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter, label)
        step_x = 2 * self.radius + self.gap
        start_x = self.margin_x + self.text_width + self.radius
        p.setPen(QPen(QColor("#BDBDBD"), 2))
        p.drawLine(int(start_x), int(y + self.radius + 5),
                   int(start_x + (self.total_slots - 1) * step_x), int(y + self.radius + 5))
        threshold = self.total_slots - count
        for i in range(self.total_slots):
            is_filled = (i >= threshold)
            cx = start_x + i * step_x
            if is_filled:
                p.setPen(Qt.GlobalColor.black)
                p.setBrush(QColor("#2196F3") if "Lower" in label else QColor("#757575"))
            else:
                p.setPen(Qt.PenStyle.DashLine)
                p.setBrush(Qt.BrushStyle.NoBrush)
            p.drawEllipse(QPointF(cx, y), float(self.radius), float(self.radius))


# =========================
# 3. Inner Rack 组件
# =========================
class InnerRackWidget(BaseDeviceWidget):
    def __init__(self, dev_id: str, total_slots: int = 10, parent=None):
        super().__init__(dev_id, parent)
        self.total_slots = max(1, total_slots)
        self.frames = []
        self.times = []
        self._k = 0
        self._u = 0.0
        self.orbit_r = 60
        self.dot_r = 8
        self.center_offset = 80
        self.port_markers = {}
        s = self.center_offset * 2
        self.setFixedSize(s, s)

    def set_port_marker(self, slot_idx: int, label: str):
        self.port_markers[slot_idx] = label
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
        if frames: self.total_slots = frames[0].n_slots
        self.update()

    def set_time(self, t: float):
        if not self.times: return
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

            # 背景
            p.setBrush(QColor("#FFF3E0"))
            p.setPen(QPen(QColor("#FF9800"), 1))
            p.drawEllipse(5, 5, self.width() - 10, self.height() - 10)
            self.paint_id(p)

            # 轨道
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
                uu = 0.0
                n = self.total_slots

            # 绘制所有槽位
            for i in range(n):
                sid = i

                if f0:
                    st0 = f0.by_id.get(sid)
                    if not st0: continue
                    st1 = f1.by_id.get(sid, st0)
                    p0, p1 = st0.position % n, st1.position % n
                    diff = shortest_step_delta(p0, p1, n)
                    pos_f = (p0 + uu * diff) % n
                    occ = st0.occupied
                else:
                    pos_f = float(i)
                    occ = False

                ang = 2 * math.pi * pos_f / n - math.pi / 2
                bx = cx + self.orbit_r * math.cos(ang)
                by = cy + self.orbit_r * math.sin(ang)

                p.setPen(Qt.PenStyle.NoPen)
                p.setBrush(QColor("#424242") if occ else QColor("#E0E0E0"))
                p.drawEllipse(QPointF(bx, by), float(self.dot_r), float(self.dot_r))

                p.setPen(Qt.GlobalColor.white if occ else Qt.GlobalColor.black)
                p.setFont(QFont("Arial", 7, QFont.Weight.Bold))
                p.drawText(QRectF(bx - 10, by - 10, 20, 20), Qt.AlignmentFlag.AlignCenter, str(sid))

            # 绘制端口标记
            for slot_idx, label in self.port_markers.items():
                self._draw_port_marker(p, slot_idx, label)

            p.end()
        except Exception:
            print(f"Error in InnerRackWidget({self.dev_id}).paintEvent")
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


# =========================
# 4. Conveyor 组件
# =========================
class ContinuousConveyorWidget(BaseDeviceWidget):
    def __init__(self, dev_id: str, total_slots: int = 10, orientation: str = "horizontal", parent=None):
        super().__init__(dev_id, parent)
        self.total_slots = max(1, int(total_slots))
        self.orientation = orientation
        self._reverse = False
        self.margin = 10
        self.label_h = 15
        self.slot_w = 40
        self.slot_h = 20
        self.gap = 5
        self._cells = [ConveyorCellState(False, None) for _ in range(self.total_slots)]
        self.update_geometry_size()

    def set_reverse(self, reverse: bool):
        self._reverse = reverse
        self.update()

    def update_geometry_size(self):
        step_x = self.slot_w + self.gap
        step_y = self.slot_h + self.gap
        if self.orientation == "vertical":
            w = self.margin * 2 + self.slot_w
            h = self.margin * 2 + self.label_h + self.total_slots * step_y
        else:
            w = self.margin * 2 + self.total_slots * step_x
            h = self.margin * 2 + self.label_h + self.slot_h
        self.setFixedSize(int(w), int(h))

    def set_total_slots(self, total: int):
        self.total_slots = total
        self.update_geometry_size()

    def set_cells(self, cells: List[ConveyorCellState]):
        self._cells = cells[:self.total_slots]
        if len(self._cells) < self.total_slots:
            self._cells.extend([ConveyorCellState(False, None)] * (self.total_slots - len(self._cells)))
        self.update()

    def clear(self):
        self._cells = [ConveyorCellState(False, None) for _ in range(self.total_slots)]
        self.update()

    def get_entry_point(self) -> QPointF:
        if self.orientation == "vertical": return QPointF(float(self.width() / 2), 0.0)
        if self._reverse:
            return QPointF(float(self.width()), float(self.height() / 2))
        else:
            return QPointF(0.0, float(self.height() / 2))

    def get_exit_point(self) -> QPointF:
        if self.orientation == "vertical": return QPointF(float(self.width() / 2), float(self.height()))
        if self._reverse:
            return QPointF(0.0, float(self.height() / 2))
        else:
            return QPointF(float(self.width()), float(self.height() / 2))

    def paintEvent(self, _):
        try:
            p = QPainter(self)
            p.setRenderHint(QPainter.RenderHint.Antialiasing)

            p.setBrush(QColor("#F5F5F5"))
            p.setPen(QPen(QColor("#BDBDBD"), 1))
            p.drawRect(self.rect().adjusted(1, 1, -1, -1))
            self.paint_id(p)

            if self.orientation == "vertical":
                x0, y0 = self.margin, self.margin + self.label_h
                for i in range(self.total_slots):
                    rect = QRectF(x0, y0 + i * (self.slot_h + self.gap), self.slot_w, self.slot_h)
                    self._draw_cell(p, rect, self._cells[i])
            else:
                x0, y0 = self.margin, self.margin + self.label_h
                for i in range(self.total_slots):
                    idx = (self.total_slots - 1 - i) if self._reverse else i
                    rect = QRectF(x0 + i * (self.slot_w + self.gap), y0, self.slot_w, self.slot_h)
                    if 0 <= idx < len(self._cells):
                        self._draw_cell(p, rect, self._cells[idx])
            p.end()
        except Exception:
            print(f"Error in Conveyor({self.dev_id}).paintEvent")
            traceback.print_exc()

    def _draw_cell(self, p, rect, cell):
        p.setPen(QPen(QColor("#9E9E9E"), 1))
        if cell.occupied:
            p.setBrush(QColor("#8BC34A"))
            p.drawRect(rect)
            if cell.group_id:
                p.setPen(Qt.GlobalColor.black)
                p.setFont(QFont("Arial", 6))
                p.drawText(rect, Qt.AlignmentFlag.AlignCenter, cell.group_id[:4])
        else:
            p.setBrush(Qt.BrushStyle.NoBrush)
            p.drawRect(rect)


# =========================
# 5. 配置驱动的物理面板
# =========================
class PhysicalPanel(QWidget):
    def __init__(self, config_data: Dict = None, parent=None):
        super().__init__(parent)
        self.setStyleSheet("background-color: #EEF2F5;")
        self.devices = {}
        self.links = []

        self.outer_widget = None
        self.inner_widget = None
        self.conv1_widget = None
        self.conv2_widget = None
        self.conv3_widget = None

        if config_data:
            self.build_from_config(config_data)

    def build_from_config(self, config: Dict):
        try:
            self.links = config.get("links", [])

            # 1. 创建 Outer Rack
            for cfg in config.get("outer_rack", []):
                wid = cfg.get("id")
                total = cfg.get("total_slots", 10)
                w = RackSlotsWidget(wid, total, self)
                init_up = cfg.get("init_upper", 0)
                init_low = max(0, total - init_up)
                w.set_state(init_up, init_low)
                self.devices[wid] = w
                if not self.outer_widget: self.outer_widget = w

            # 2. 创建 Inner Rack
            for cfg in config.get("inner_rack", []):
                wid = cfg.get("id")
                w = InnerRackWidget(wid, cfg.get("total_slots", 10), self)
                self.devices[wid] = w
                if not self.inner_widget: self.inner_widget = w

            # 3. 创建 Conveyors
            for cfg in config.get("conveyors", []):
                wid = cfg.get("id")
                orient = "horizontal"
                if "cutter" in wid: orient = "vertical"
                w = ContinuousConveyorWidget(wid, cfg.get("n_slots", 10), orient, self)
                self.devices[wid] = w
                if "conv_1" in wid:
                    self.conv1_widget = w
                    w.set_reverse(True)
                elif "cutter" in wid:
                    self.conv2_widget = w
                elif "conv_2" in wid:
                    self.conv3_widget = w

            # 4. 解析链接，标记端口 (P/D)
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

            # 5. 自动布局
            self.perform_auto_layout()
        except Exception:
            print("Error building UI from config")
            traceback.print_exc()

    def perform_auto_layout(self):
        x_start, y_start = 50, 50
        x, y = x_start, y_start
        max_h = 0
        ordered_ids = []
        for k, v in self.devices.items():
            if isinstance(v, RackSlotsWidget): ordered_ids.append(k)
        for k, v in self.devices.items():
            if isinstance(v, InnerRackWidget): ordered_ids.append(k)
        for k, v in self.devices.items():
            if isinstance(v, ContinuousConveyorWidget): ordered_ids.append(k)

        col_count = 0
        for dev_id in ordered_ids:
            w = self.devices[dev_id]
            w.move(x, y)
            w.show()
            w_w = w.width()
            w_h = w.height()
            x += w_w + 80
            max_h = max(max_h, w_h)
            col_count += 1
            if col_count >= 2:
                col_count = 0
                x = x_start
                y += max_h + 80
                max_h = 0

    def paintEvent(self, event):
        super().paintEvent(event)
        try:
            p = QPainter(self)
            p.setRenderHint(QPainter.RenderHint.Antialiasing)
            pen = QPen(QColor("#FF5722"), 2, Qt.PenStyle.DashLine)
            p.setPen(pen)

            for link in self.links:
                from_id = link.get("from_id")
                to_id = link.get("to_id")
                if from_id not in self.devices or to_id not in self.devices: continue

                w_from = self.devices[from_id]
                w_to = self.devices[to_id]
                params = link.get("params", {})

                # 起点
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

                # 终点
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
            print("Error in PhysicalPanel.paintEvent")
            traceback.print_exc()

    def draw_connection(self, p, start, end):
        try:
            p.drawLine(start, end)
            dx, dy = end.x() - start.x(), end.y() - start.y()
            if abs(dx) < 1 and abs(dy) < 1: return
            angle = math.atan2(dy, dx)
            arrow_size = 10
            p1 = end - QPointF(math.cos(angle + math.pi / 6) * arrow_size, math.sin(angle + math.pi / 6) * arrow_size)
            p2 = end - QPointF(math.cos(angle - math.pi / 6) * arrow_size, math.sin(angle - math.pi / 6) * arrow_size)
            p.setBrush(QColor("#FF5722"))
            p.drawPolygon(QPolygonF([end, p1, p2]))
        except Exception:
            pass

