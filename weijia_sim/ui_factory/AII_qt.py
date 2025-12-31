# # ==============
# # AII_qt.py  V2.8 (Unified Widget + Generic Layout)
# # ==============
# from __future__ import annotations
# import math
# import bisect
# import traceback
# from dataclasses import dataclass
# from typing import List, Dict, Optional, Any, Set
# from pathlib import Path
#
# import pandas as pd
# from PyQt6.QtCore import Qt, QPointF, QRectF
# from PyQt6.QtGui import QPainter, QPen, QBrush, QColor, QFont, QPolygonF
# from PyQt6.QtWidgets import QWidget
#
#
# # =========================
# # 辅助函数 & 数据结构
# # =========================
# @dataclass
# class SlotState:
#     slot_id: int
#     position: int
#     occupied: bool
#
#
# @dataclass
# class Frame:
#     sim_time: float
#     by_id: Dict[int, SlotState]
#     n_slots: int
#
#
# @dataclass
# class ConveyorCellState:
#     occupied: bool
#     group_id: Optional[str]
#
#
# def load_frames_long(csv_path: Path) -> List[Frame]:
#     if not csv_path.exists():
#         return []
#     try:
#         df = pd.read_csv(csv_path)
#         if "slot_id" not in df.columns or "sim_time" not in df.columns:
#             return []
#         df = df.copy()
#         df["slot_id"] = pd.to_numeric(df["slot_id"], errors="coerce").fillna(0).astype(int)
#         df["position"] = pd.to_numeric(df["position"], errors="coerce").fillna(0).astype(int)
#         df["occupied"] = df["occupied"].apply(lambda v: str(v).lower() in ("true", "1", "yes", "t"))
#         slot_ids = sorted(df["slot_id"].unique().tolist())
#         n = len(slot_ids)
#         frames: List[Frame] = []
#         for sim_time, g in df.groupby("sim_time", sort=True):
#             by_id: Dict[int, SlotState] = {}
#             for _, row in g.iterrows():
#                 sid = int(row["slot_id"])
#                 by_id[sid] = SlotState(sid, int(row["position"]), bool(row["occupied"]))
#             for sid in slot_ids:
#                 if sid not in by_id:
#                     by_id[sid] = SlotState(sid, 0, False)
#             frames.append(Frame(float(sim_time), by_id, n))
#         frames.sort(key=lambda f: f.sim_time)
#         return frames
#     except Exception:
#         print(f"Error loading CSV: {csv_path}")
#         traceback.print_exc()
#         return []
#
#
# def smoothstep(u: float) -> float:
#     return u * u * (3 - 2 * u)
#
#
# def shortest_step_delta(p0: int, p1: int, n: int) -> int:
#     diff = (p1 - p0) % n
#     return diff if diff <= n // 2 else diff - n
#
#
# def _short_item_text(s: str) -> str:
#     ss = str(s)
#     tail = ss.split("_")[-1]
#     return tail[-3:]
#
#
# # =========================
# # 组件类
# # =========================
# class BaseDeviceWidget(QWidget):
#     def __init__(self, dev_id: str, parent=None):
#         super().__init__(parent)
#         self.dev_id = dev_id
#
#     def paint_id(self, p: QPainter):
#         p.setPen(Qt.GlobalColor.black)
#         font = p.font()
#         font.setBold(True)
#         font.setPointSize(8)
#         p.setFont(font)
#         p.drawText(
#             self.rect().adjusted(2, 2, -2, -2),
#             Qt.AlignmentFlag.AlignTop | Qt.AlignmentFlag.AlignLeft,
#             str(self.dev_id),
#         )
#
#     def get_entry_point(self) -> QPointF:
#         return QPointF(0.0, float(self.height() / 2))
#
#     def get_exit_point(self) -> QPointF:
#         return QPointF(float(self.width()), float(self.height() / 2))
#
#
# class RackSlotsWidget(BaseDeviceWidget):
#     def __init__(self, dev_id: str, total_slots: int = 10, parent=None):
#         super().__init__(dev_id, parent)
#         self.total_slots = max(1, int(total_slots))
#         self.upper_level = 0
#         self.lower_level = 0
#         self.is_stalled = False
#
#         self.upper_items_head: List[str] = []
#
#         self._last_drop_id: Optional[str] = None
#         self._drop_ttl: float = 0.0
#
#         self.upper_min: Optional[int] = None
#         self.upper_cap: Optional[int] = None
#
#         self.margin_x = 30
#         self.margin_y = 20
#         self.text_width = 40
#         self.radius = 8
#         self.gap = 8
#         self.row_gap = 40
#         self.update_geometry_size()
#
#     def update_geometry_size(self):
#         ball_area_w = self.total_slots * (2 * self.radius + self.gap)
#         w = self.margin_x + self.text_width + ball_area_w + self.margin_x
#         h = self.margin_y * 2 + (2 * self.radius) * 2 + self.row_gap
#         self.setFixedSize(int(w), int(h))
#
#     def get_exit_point(self) -> QPointF:
#         step_x = 2 * self.radius + self.gap
#         start_x = self.margin_x + self.text_width
#         last_center_x = start_x + self.radius + (self.total_slots - 1) * step_x
#         return QPointF(float(last_center_x + self.radius), float(self.margin_y + self.radius + 5))
#
#     def get_entry_point(self) -> QPointF:
#         return QPointF(0.0, float(self.margin_y + self.radius))
#
#     def set_total_slots(self, total: int):
#         total = max(1, int(total))
#         if total != self.total_slots:
#             self.total_slots = total
#             self.update_geometry_size()
#             self.update()
#
#     def set_state(self, upper: int, lower: int):
#         self.upper_level = int(upper)
#         self.lower_level = int(lower)
#         self.update()
#
#     def set_items_head(self, items: List[str]):
#         self.upper_items_head = list(items) if items else []
#         self.update()
#
#     def set_stall_status(self, is_stalled: bool):
#         if self.is_stalled != bool(is_stalled):
#             self.is_stalled = bool(is_stalled)
#             self.update()
#
#     def set_limits(self, upper_min: Optional[int], upper_cap: Optional[int]):
#         self.upper_min = None if upper_min is None else int(upper_min)
#         self.upper_cap = None if upper_cap is None else int(upper_cap)
#         self.update()
#
#     def tick_anim(self):
#         if self._drop_ttl > 0:
#             self._drop_ttl = max(0.0, self._drop_ttl - 0.016)
#             self.update()
#
#     def transfer_one_from_right(self, drop_id: Optional[str] = None):
#         self._last_drop_id = drop_id
#         self._drop_ttl = 1.0
#         self.update()
#
#     def paintEvent(self, _):
#         try:
#             p = QPainter(self)
#             p.setRenderHint(QPainter.RenderHint.Antialiasing)
#             self.paint_id(p)
#
#             y_up = self.margin_y + self.radius
#             y_low = y_up + 2 * self.radius + self.row_gap
#
#             self._draw_lane(p, y_up, "Upper", self.upper_level, self.upper_items_head)
#             self._draw_lane(p, y_low, "Lower", self.lower_level, None)
#
#             self._draw_traffic_light(p, y_up, y_low)
#
#             if self._drop_ttl > 0 and self._last_drop_id:
#                 p.setPen(QColor("#D32F2F"))
#                 p.setFont(QFont("Arial", 8, QFont.Weight.Bold))
#                 txt = f"DROP: {_short_item_text(self._last_drop_id)}"
#                 p.drawText(
#                     QRectF(self.width() - 90, 2, 88, 18),
#                     Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter,
#                     txt,
#                 )
#             p.end()
#         except Exception:
#             traceback.print_exc()
#
#     def _draw_traffic_light(self, p: QPainter, y_top, y_bottom):
#         center_y = (y_top + y_bottom) / 2 + self.radius
#         center_x = self.margin_x + self.text_width / 2
#         light_radius = 6
#
#         p.setPen(Qt.PenStyle.NoPen)
#         color = QColor("#F44336") if self.is_stalled else QColor("#4CAF50")
#         p.setBrush(color)
#         p.drawEllipse(QPointF(center_x, center_y), float(light_radius), float(light_radius))
#
#         p.setBrush(QColor(255, 255, 255, 100))
#         p.drawEllipse(QPointF(center_x - 2, center_y - 2), 2.0, 2.0)
#
#         p.setPen(color)
#         p.setFont(QFont("Arial", 7, QFont.Weight.Bold))
#         text = "STOP" if self.is_stalled else "GO"
#         p.drawText(
#             QRectF(center_x + 10, center_y - 10, 40, 20),
#             Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter,
#             text,
#         )
#
#     def _draw_lane(self, p: QPainter, y: float, label: str, count: int, items_head: Optional[List[str]]):
#         p.setPen(Qt.GlobalColor.black)
#         p.setFont(QFont("Arial", 8))
#         p.drawText(
#             QRectF(0, y - 15, self.text_width + self.margin_x, 30),
#             Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter,
#             label,
#         )
#
#         step_x = 2 * self.radius + self.gap
#         start_x = self.margin_x + self.text_width + self.radius
#
#         p.setPen(QPen(QColor("#BDBDBD"), 2))
#         p.drawLine(
#             int(start_x),
#             int(y + self.radius + 5),
#             int(start_x + (self.total_slots - 1) * step_x),
#             int(y + self.radius + 5),
#         )
#
#         # Marker Lines
#         def x_line_for_threshold(thr: int) -> float:
#             thr = max(0, min(self.total_slots, int(thr)))
#             return start_x + thr * step_x - step_x / 2.0
#
#         if "Upper" in label and (self.upper_min is not None or self.upper_cap is not None):
#             y0 = y - self.radius - 6
#             y1 = y + self.radius + 16
#
#             if self.upper_cap is not None:
#                 thr_cap = self.total_slots - int(self.upper_cap)
#                 x = x_line_for_threshold(thr_cap)
#                 p.setPen(QPen(QColor("#D32F2F"), 2))
#                 p.drawLine(int(x), int(y0), int(x), int(y1))
#                 p.setPen(QColor("#D32F2F"))
#                 p.setFont(QFont("Arial", 7, QFont.Weight.Bold))
#                 p.drawText(QRectF(x - 18, y0 - 14, 36, 12), Qt.AlignmentFlag.AlignCenter, "CAP")
#
#             if self.upper_min is not None:
#                 thr_min = self.total_slots - int(self.upper_min)
#                 x = x_line_for_threshold(thr_min)
#                 p.setPen(QPen(QColor("#2E7D32"), 2))
#                 p.drawLine(int(x), int(y0), int(x), int(y1))
#                 p.setPen(QColor("#2E7D32"))
#                 p.setFont(QFont("Arial", 7, QFont.Weight.Bold))
#                 p.drawText(QRectF(x - 18, y0 - 14, 36, 12), Qt.AlignmentFlag.AlignCenter, "MIN")
#
#         # Filling
#         threshold = self.total_slots - int(count)
#         filled_indices = [i for i in range(self.total_slots) if i >= threshold]
#
#         mapping: Dict[int, str] = {}
#         if items_head and "Upper" in label and filled_indices:
#             for j, idx in enumerate(reversed(filled_indices)):
#                 if j >= len(items_head):
#                     break
#                 mapping[idx] = str(items_head[j])
#
#         for i in range(self.total_slots):
#             is_filled = (i >= threshold)
#             cx = start_x + i * step_x
#             if is_filled:
#                 p.setPen(Qt.GlobalColor.black)
#                 p.setBrush(QColor("#2196F3") if "Lower" in label else QColor("#757575"))
#             else:
#                 p.setPen(Qt.PenStyle.DashLine)
#                 p.setBrush(Qt.BrushStyle.NoBrush)
#
#             p.drawEllipse(QPointF(cx, y), float(self.radius), float(self.radius))
#
#             if is_filled and i in mapping:
#                 p.setPen(Qt.GlobalColor.white)
#                 p.setFont(QFont("Arial", 6, QFont.Weight.Bold))
#                 txt = _short_item_text(mapping[i])
#                 p.drawText(
#                     QRectF(cx - self.radius, y - self.radius, self.radius * 2, self.radius * 2),
#                     Qt.AlignmentFlag.AlignCenter,
#                     txt,
#                 )
#
#
# class InnerRackWidget(BaseDeviceWidget):
#     def __init__(self, dev_id: str, total_slots: int = 10, parent=None):
#         super().__init__(dev_id, parent)
#         self.total_slots = max(1, total_slots)
#         self.frames: List[Frame] = []
#         self.times: List[float] = []
#         self._k = 0
#         self._u = 0.0
#         self.orbit_r = 60
#         self.dot_r = 8
#         self.center_offset = 80
#         self.port_markers: Dict[int, str] = {}
#         s = self.center_offset * 2
#         self.setFixedSize(s, s)
#
#     def set_port_marker(self, slot_idx: int, label: str):
#         self.port_markers[int(slot_idx)] = str(label)
#         self.update()
#
#     def get_anchor_by_slot(self, slot_idx: int) -> QPointF:
#         n = self.total_slots
#         angle = 2 * math.pi * (slot_idx % n) / n - math.pi / 2
#         r_anchor = self.orbit_r + 20
#         px = self.center_offset + r_anchor * math.cos(angle)
#         py = self.center_offset + r_anchor * math.sin(angle)
#         return QPointF(float(px), float(py))
#
#     def get_pickup_anchor_point(self) -> QPointF:
#         return QPointF(10.0, float(self.center_offset))
#
#     def get_drop_anchor_point(self) -> QPointF:
#         return QPointF(float(self.width() - 10), float(self.center_offset))
#
#     def set_frames(self, frames: List[Frame]):
#         self.frames = frames
#         self.times = [f.sim_time for f in frames]
#         if frames:
#             self.total_slots = frames[0].n_slots
#         self.update()
#
#     def set_time(self, t: float):
#         if not self.times:
#             return
#         idx = bisect.bisect_right(self.times, t)
#         self._k = max(0, min(idx - 1, len(self.times) - 2))
#         t0 = self.times[self._k]
#         t1 = self.times[self._k + 1] if self._k + 1 < len(self.times) else t0
#         self._u = (t - t0) / (t1 - t0) if t1 > t0 else 0.0
#         self.update()
#
#     def paintEvent(self, _):
#         try:
#             p = QPainter(self)
#             p.setRenderHint(QPainter.RenderHint.Antialiasing)
#             cx, cy = self.center_offset, self.center_offset
#
#             self.paint_id(p)
#
#             p.setPen(QPen(QColor("#CCC"), 2))
#             p.setBrush(Qt.BrushStyle.NoBrush)
#             p.drawEllipse(QPointF(cx, cy), float(self.orbit_r), float(self.orbit_r))
#
#             if self.frames:
#                 f0 = self.frames[self._k]
#                 f1 = self.frames[self._k + 1] if self._k + 1 < len(self.frames) else f0
#                 uu = smoothstep(self._u)
#                 n = f0.n_slots
#             else:
#                 f0 = None
#                 f1 = None
#                 uu = 0.0
#                 n = self.total_slots
#
#             for i in range(n):
#                 sid = i
#                 if f0:
#                     st0 = f0.by_id.get(sid)
#                     if not st0:
#                         continue
#                     st1 = f1.by_id.get(sid, st0) if f1 else st0
#                     p0, p1 = st0.position % n, st1.position % n
#                     diff = shortest_step_delta(p0, p1, n)
#                     pos_f = (p0 + uu * diff) % n
#                     occ = st0.occupied
#                 else:
#                     pos_f = float(i)
#                     occ = False
#
#                 ang = 2 * math.pi * pos_f / n - math.pi / 2
#                 bx = cx + self.orbit_r * math.cos(ang)
#                 by = cy + self.orbit_r * math.sin(ang)
#
#                 p.setPen(Qt.PenStyle.NoPen)
#                 p.setBrush(QColor("#424242") if occ else QColor("#E0E0E0"))
#                 p.drawEllipse(QPointF(bx, by), float(self.dot_r), float(self.dot_r))
#                 p.setPen(Qt.GlobalColor.white if occ else Qt.GlobalColor.black)
#                 p.setFont(QFont("Arial", 7, QFont.Weight.Bold))
#                 p.drawText(QRectF(bx - 10, by - 10, 20, 20), Qt.AlignmentFlag.AlignCenter, str(sid))
#
#             for slot_idx, label in self.port_markers.items():
#                 self._draw_port_marker(p, slot_idx, label)
#
#             p.end()
#         except Exception:
#             traceback.print_exc()
#
#     def _draw_port_marker(self, p: QPainter, slot_idx: int, label: str):
#         n = self.total_slots
#         angle = 2 * math.pi * (slot_idx % n) / n - math.pi / 2
#         r_marker = self.orbit_r + 22
#         mx = self.center_offset + r_marker * math.cos(angle)
#         my = self.center_offset + r_marker * math.sin(angle)
#         rect = QRectF(mx - 8, my - 8, 16, 16)
#         color = QColor("#4CAF50") if "P" in label else QColor("#F44336")
#         p.setBrush(color)
#         p.setPen(Qt.GlobalColor.black)
#         p.drawRect(rect)
#         p.setPen(Qt.GlobalColor.white)
#         p.setFont(QFont("Arial", 7, QFont.Weight.Bold))
#         p.drawText(rect, Qt.AlignmentFlag.AlignCenter, label)
#
#
# class ContinuousConveyorWidget(BaseDeviceWidget):
#     """
#     通用传送带组件：
#     - 支持 vertical (垂直传送带) 和 horizontal (Batch设备/横向传送带)
#     - 支持 set_frames (CSV时间回放) 和 set_cells (直接设置)
#     """
#
#     def __init__(self, dev_id: str, total_slots: int = 10, orientation: str = "vertical", parent=None):
#         super().__init__(dev_id, parent)
#         self.total_slots = max(1, int(total_slots))
#         self.orientation = orientation.lower()  # "vertical" or "horizontal"
#         self._reverse = False
#
#         # 样式参数
#         self.margin = 6
#         self.label_h = 16
#         self.slot_long = 30  # 槽位长边
#         self.slot_short = 14  # 槽位短边 (垂直时的宽，水平时的高)
#         self.gap = 4
#
#         # 状态数据 (绘制用)
#         self._cells: List[ConveyorCellState] = [ConveyorCellState(False, None) for _ in range(self.total_slots)]
#
#         # 动画数据 (时间轴回放用)
#         self.frames: List[Frame] = []
#         self.times: List[float] = []
#         self._current_frame_idx = -1
#
#         self.update_geometry_size()
#
#     def set_reverse(self, reverse: bool):
#         self._reverse = bool(reverse)
#         self.update()
#
#     def update_geometry_size(self):
#         """根据方向计算 W/H"""
#         if self.orientation == "horizontal":
#             # 水平：宽 = 边距 + N个格子; 高 = 标签 + 长边
#             w = self.margin * 2 + self.total_slots * (self.slot_short + self.gap) - self.gap
#             h = self.margin * 2 + self.label_h + self.slot_long
#         else:
#             # 垂直：宽 = 边距 + 长边; 高 = 标签 + N个格子
#             w = self.margin * 2 + self.slot_long
#             h = self.margin * 2 + self.label_h + self.total_slots * (self.slot_short + self.gap) - self.gap
#
#         self.setFixedSize(int(w), int(h))
#
#     def set_total_slots(self, total: int):
#         self.total_slots = max(1, int(total))
#         # 重置 cells
#         self._cells = [ConveyorCellState(False, None) for _ in range(self.total_slots)]
#         self.update_geometry_size()
#         self.update()
#
#     def clear(self):
#         self._cells = [ConveyorCellState(False, None) for _ in range(self.total_slots)]
#         self.update()
#
#     # --- 锚点接口 ---
#     def get_entry_point(self) -> QPointF:
#         if self.orientation == "horizontal":
#             return QPointF(0.0, float(self.height() / 2 + self.label_h / 2))
#         return QPointF(float(self.width() / 2), 0.0)
#
#     def get_exit_point(self) -> QPointF:
#         if self.orientation == "horizontal":
#             return QPointF(float(self.width()), float(self.height() / 2 + self.label_h / 2))
#         return QPointF(float(self.width() / 2), float(self.height()))
#
#     # --- 数据驱动接口 ---
#     def set_cells(self, cells: List[ConveyorCellState]):
#         """直接设置状态 (非时间轴模式)"""
#         self._cells = cells[: self.total_slots]
#         if len(self._cells) < self.total_slots:
#             self._cells.extend([ConveyorCellState(False, None)] * (self.total_slots - len(self._cells)))
#         self.update()
#
#     def set_frames(self, frames: List[Frame]):
#         """加载 CSV 时间序列数据"""
#         self.frames = frames
#         self.times = [f.sim_time for f in frames]
#         self._current_frame_idx = -1
#         self.update()
#
#     def set_time(self, t: float):
#         """主控调用：更新到指定时间 t 的状态"""
#         if not self.times:
#             return
#
#         # 二分查找最近的帧
#         idx = bisect.bisect_right(self.times, t)
#         idx = max(0, min(idx - 1, len(self.times) - 1))
#
#         if idx != self._current_frame_idx:
#             self._current_frame_idx = idx
#             frame = self.frames[idx]
#
#             # 将 Frame (dict[slot_id] -> SlotState) 同步到 self._cells (List[ConveyorCellState])
#             # 假设 CSV 中的 slot_id 对应列表索引
#             for i in range(self.total_slots):
#                 slot_data = frame.by_id.get(i)
#                 is_occupied = slot_data.occupied if slot_data else False
#
#                 if i < len(self._cells):
#                     self._cells[i].occupied = is_occupied
#                     # 如果需要显示 ID，可以: self._cells[i].group_id = ...
#
#             self.update()
#
#     def paintEvent(self, _):
#         try:
#             p = QPainter(self)
#             p.setRenderHint(QPainter.RenderHint.Antialiasing)
#
#             # 1. 背景
#             p.setBrush(QColor("#FAFAFA"))
#             p.setPen(QPen(QColor("#BDBDBD"), 1))
#             p.drawRect(self.rect().adjusted(1, 1, -1, -1))
#
#             # 2. ID
#             self.paint_id(p)
#
#             x0 = self.margin
#             y0 = self.margin + self.label_h
#
#             # 3. 绘制每个槽位
#             for i in range(self.total_slots):
#                 # 根据方向计算 Rect
#                 if self.orientation == "horizontal":
#                     rect = QRectF(x0 + i * (self.slot_short + self.gap), y0, self.slot_short, self.slot_long)
#                     color_occ = QColor("#FF9800")  # 橙色 (Batch风格)
#                 else:
#                     rect = QRectF(x0, y0 + i * (self.slot_short + self.gap), self.slot_long, self.slot_short)
#                     color_occ = QColor("#8BC34A")  # 绿色 (Conveyor风格)
#
#                 state = self._cells[i] if i < len(self._cells) else None
#
#                 p.setPen(QPen(QColor("#9E9E9E"), 1))
#                 if state and state.occupied:
#                     p.setBrush(color_occ)
#                     p.drawRect(rect)
#                     if state.group_id:
#                         p.setPen(Qt.GlobalColor.black)
#                         p.setFont(QFont("Arial", 6))
#                         p.drawText(rect, Qt.AlignmentFlag.AlignCenter, str(state.group_id)[:4])
#                 else:
#                     p.setBrush(Qt.BrushStyle.NoBrush)  # 空白
#                     p.drawRect(rect)
#
#             p.end()
#         except Exception:
#             traceback.print_exc()
#
#
# # =========================
# # 配置驱动的物理面板
# # =========================
# class PhysicalPanel(QWidget):
#     def __init__(self, config_data: Dict = None, parent=None):
#         super().__init__(parent)
#         self.setStyleSheet("background-color: #EEF2F5;")
#         self.devices: Dict[str, QWidget] = {}
#         self.links: List[Dict[str, Any]] = []
#
#         self.outer_widget: Optional[RackSlotsWidget] = None
#         self.inner_widget: Optional[InnerRackWidget] = None
#
#         if config_data:
#             self.build_from_config(config_data)
#
#     def build_from_config(self, config: Dict):
#         try:
#             self.links = config.get("links", [])
#
#             # 1) Racks (outer/storage)
#             for rack_key in ("outer_rack", "storage_rack"):
#                 for cfg in config.get(rack_key, []):
#                     wid = cfg.get("id")
#                     total = cfg.get("total_slots", 10)
#
#                     w = RackSlotsWidget(wid, total, self)
#
#                     init_up = cfg.get("init_upper", 0)
#                     init_low = max(0, total - init_up)
#                     w.set_state(init_up, init_low)
#                     w.set_limits(cfg.get("upper_min"), cfg.get("upper_cap"))
#
#                     self.devices[wid] = w
#                     if rack_key == "outer_rack" and self.outer_widget is None:
#                         self.outer_widget = w
#
#             # 2) Inner Rack
#             for cfg in config.get("inner_rack", []):
#                 wid = cfg.get("id")
#                 w = InnerRackWidget(wid, cfg.get("total_slots", 10), self)
#                 self.devices[wid] = w
#                 if self.inner_widget is None:
#                     self.inner_widget = w
#
#             # 3) Conveyors (默认垂直)
#             for cfg in config.get("conveyors", []):
#                 wid = cfg.get("id")
#                 w = ContinuousConveyorWidget(wid, cfg.get("n_slots", 10), orientation="vertical", parent=self)
#                 self.devices[wid] = w
#
#             # 4) Batch Devices -> 映射为 水平 Conveyor
#             for cfg in config.get("batchputgetdevices", []):
#                 wid = cfg.get("id")
#                 # 映射 capacity -> total_slots
#                 cap = cfg.get("capacity", 1)
#                 w = ContinuousConveyorWidget(wid, total_slots=cap, orientation="vertical", parent=self)
#                 self.devices[wid] = w
#
#             # 5) Ports (Marker setup)
#             for link in self.links:
#                 from_id = link.get("from_id")
#                 to_id = link.get("to_id")
#                 params = link.get("params", {})
#
#                 if to_id in self.devices and isinstance(self.devices[to_id], InnerRackWidget):
#                     if "pickup_position" in params:
#                         self.devices[to_id].set_port_marker(int(params["pickup_position"]), "P")
#
#                 if from_id in self.devices and isinstance(self.devices[from_id], InnerRackWidget):
#                     if "rack_drop_pos" in params:
#                         self.devices[from_id].set_port_marker(int(params["rack_drop_pos"]), "D")
#
#             self.perform_auto_layout()
#
#         except Exception:
#             print("Error building UI from config")
#             traceback.print_exc()
#
#     def perform_auto_layout(self):
#         """
#         V2.9 (简化版) 自动布局
#         - 保留：阶段1 (货架布局)
#         - 保留：阶段2 (Inner Rack下方的首排传送带)
#         - 删除：阶段3 & 4 (递归布局下游设备 & 特殊Case)
#         - 保留：阶段5 (未布局设备统一放置)
#         """
#         x_margin, y_margin = 20, 2
#         gap_between_racks = 20
#         placed_ids: Set[str] = set()
#
#         # =========================
#         # 1) 主列：Outer / Inner Racks
#         # =========================
#         cur_x = x_margin
#         cur_y = y_margin
#
#         # 放置 Outer Rack
#         if self.outer_widget:
#             self.outer_widget.move(cur_x, cur_y)
#             self.outer_widget.show()
#             placed_ids.add(self.outer_widget.dev_id)
#             cur_x += self.outer_widget.width() + gap_between_racks
#
#         # 放置 Inner Rack
#         if self.inner_widget:
#             self.inner_widget.move(cur_x, cur_y)
#             self.inner_widget.show()
#             placed_ids.add(self.inner_widget.dev_id)
#             cur_x += self.inner_widget.width() + gap_between_racks
#
#         # =========================
#         # 2) Inner -> Head Conveyors（仅处理直连Inner的第一层传送带）
#         # =========================
#         head_conveyors: List[str] = []
#         # 简单查找直连 Inner Rack 的传送带
#         for link in self.links:
#             fid, tid = link.get("from_id"), link.get("to_id")
#             if (
#                     isinstance(self.devices.get(fid), InnerRackWidget)
#                     and isinstance(self.devices.get(tid), ContinuousConveyorWidget)
#                     and tid not in head_conveyors
#             ):
#                 head_conveyors.append(tid)
#
#         # 居中放置这些 Head Conveyors
#         if self.inner_widget and head_conveyors:
#             conveyor_gap_x = 30
#             conveyor_y = self.inner_widget.pos().y() + self.inner_widget.height() + 40
#             inner_center_x = self.inner_widget.pos().x() + self.inner_widget.width() / 2
#
#             widths = [self.devices[tid].width() for tid in head_conveyors]
#             total_w = sum(widths) + conveyor_gap_x * (len(widths) - 1)
#             start_x = inner_center_x - total_w / 2
#
#             x_cursor = start_x
#             for tid in head_conveyors:
#                 dev = self.devices[tid]
#                 dev.move(int(x_cursor), int(conveyor_y))
#                 dev.show()
#                 placed_ids.add(tid)
#                 x_cursor += dev.width() + conveyor_gap_x
#
#         # =========================
#         # [已删除] 阶段 3 & 4
#         # 原有的递归 layout loop 和特殊 case 处理已移除
#         # =========================
#
#         # =========================
#         # 5) Orphans (剩余所有设备)
#         # =========================
#         # 因为删除了中间的递归逻辑，所有下游设备都会落入这里
#         orphan_y = y_margin + 450
#         orphan_x = x_margin
#
#         for dev_id, dev in self.devices.items():
#             if dev_id not in placed_ids:
#                 dev.move(orphan_x, orphan_y)
#                 dev.show()
#                 # 简单的横向排列，防止重叠
#                 orphan_x += dev.width() + 50
#
#     def paintEvent(self, event):
#         """
#         绘制连线
#         """
#         super().paintEvent(event)
#         try:
#             p = QPainter(self)
#             p.setRenderHint(QPainter.RenderHint.Antialiasing)
#
#             # 使用虚线 + 橙色
#             pen = QPen(QColor("#FF5722"), 1, Qt.PenStyle.DashLine)
#             p.setPen(pen)
#
#             for link in self.links:
#                 from_id = link.get("from_id")
#                 to_id = link.get("to_id")
#
#                 w_from = self.devices.get(from_id)
#                 w_to = self.devices.get(to_id)
#
#                 if not w_from or not w_to:
#                     continue
#
#                 params = link.get("params", {})
#
#                 # --- 计算起点 ---
#                 start_pos = QPointF(float(w_from.pos().x()), float(w_from.pos().y()))
#                 if hasattr(w_from, "get_exit_point"):
#                     if isinstance(w_from, InnerRackWidget) and "rack_drop_pos" in params:
#                         try:
#                             start_pos += w_from.get_anchor_by_slot(int(params["rack_drop_pos"]))
#                         except:
#                             start_pos += w_from.get_exit_point()
#                     else:
#                         start_pos += w_from.get_exit_point()
#                 else:
#                     start_pos += QPointF(float(w_from.width()), float(w_from.height() / 2))
#
#                 # --- 计算终点 ---
#                 end_pos = QPointF(float(w_to.pos().x()), float(w_to.pos().y()))
#                 if hasattr(w_to, "get_entry_point"):
#                     if isinstance(w_to, InnerRackWidget) and "pickup_position" in params:
#                         try:
#                             end_pos += w_to.get_anchor_by_slot(int(params["pickup_position"]))
#                         except:
#                             end_pos += w_to.get_entry_point()
#                     else:
#                         end_pos += w_to.get_entry_point()
#                 else:
#                     end_pos += QPointF(0.0, float(w_to.height() / 2))
#
#                 self.draw_connection(p, start_pos, end_pos)
#
#             p.end()
#         except Exception as e:
#             print("Error in paintEvent (Lines):")
#             traceback.print_exc()
#
#     def draw_connection(self, p: QPainter, start: QPointF, end: QPointF):
#         try:
#             p.drawLine(start, end)
#             dx, dy = end.x() - start.x(), end.y() - start.y()
#             if abs(dx) < 1 and abs(dy) < 1:
#                 return
#             angle = math.atan2(dy, dx)
#             arrow_size = 5
#             p1 = end - QPointF(math.cos(angle + math.pi / 6) * arrow_size, math.sin(angle + math.pi / 6) * arrow_size)
#             p2 = end - QPointF(math.cos(angle - math.pi / 6) * arrow_size, math.sin(angle - math.pi / 6) * arrow_size)
#             old_brush = p.brush()
#             p.setBrush(QColor("#FF5722"))
#             p.drawPolygon(QPolygonF([end, p1, p2]))
#             p.setBrush(old_brush)
#         except Exception:
#             pass
#
#
#
#
#
#
#
#
#
#
# ==============
# AII_qt_v2.10.py
# 布局更新：Inner在Outer1右侧，传送带垂直放置于Inner下方并居中对齐
# ==============
from __future__ import annotations
import math
import bisect
import traceback
import sys
import json
from dataclasses import dataclass
from typing import List, Dict, Optional, Any, Set
from pathlib import Path

import pandas as pd
from PyQt6.QtCore import Qt, QPointF, QRectF
from PyQt6.QtGui import QPainter, QPen, QBrush, QColor, QFont, QPolygonF
from PyQt6.QtWidgets import QWidget, QApplication, QMainWindow, QScrollArea


# =========================
# 1. 辅助函数 & 数据结构 (保持不变)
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


@dataclass
class ConveyorCellState:
    occupied: bool
    group_id: Optional[str]


def load_frames_long(csv_path: Path) -> List[Frame]:
    if not csv_path.exists():
        return []
    try:
        df = pd.read_csv(csv_path)
        if "slot_id" not in df.columns or "sim_time" not in df.columns:
            return []
        df = df.copy()
        df["slot_id"] = pd.to_numeric(df["slot_id"], errors="coerce").fillna(0).astype(int)
        df["position"] = pd.to_numeric(df["position"], errors="coerce").fillna(0).astype(int)
        df["occupied"] = df["occupied"].apply(lambda v: str(v).lower() in ("true", "1", "yes", "t"))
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
    except Exception:
        print(f"Error loading CSV: {csv_path}")
        traceback.print_exc()
        return []


def smoothstep(u: float) -> float:
    return u * u * (3 - 2 * u)


def shortest_step_delta(p0: int, p1: int, n: int) -> int:
    diff = (p1 - p0) % n
    return diff if diff <= n // 2 else diff - n


def _short_item_text(s: str) -> str:
    ss = str(s)
    tail = ss.split("_")[-1]
    return tail[-3:]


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
        self.upper_items_head: List[str] = []
        self._last_drop_id: Optional[str] = None
        self._drop_ttl: float = 0.0
        self.upper_min: Optional[int] = None
        self.upper_cap: Optional[int] = None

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
        h = self.margin_y * 2 + (2 * self.radius) * 2 + self.row_gap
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

    def set_state(self, upper: int, lower: int):
        self.upper_level = int(upper)
        self.lower_level = int(lower)
        self.update()

    def set_items_head(self, items: List[str]):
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

            y_up = self.margin_y + self.radius
            y_low = y_up + 2 * self.radius + self.row_gap

            self._draw_lane(p, y_up, "Upper", self.upper_level, self.upper_items_head)
            self._draw_lane(p, y_low, "Lower", self.lower_level, None)
            self._draw_traffic_light(p, y_up, y_low)

            if self._drop_ttl > 0 and self._last_drop_id:
                p.setPen(QColor("#D32F2F"))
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

    def _draw_lane(self, p: QPainter, y: float, label: str, count: int, items_head: Optional[List[str]]):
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
        mapping: Dict[int, str] = {}
        if items_head and "Upper" in label and filled_indices:
            for j, idx in enumerate(reversed(filled_indices)):
                if j >= len(items_head):
                    break
                mapping[idx] = str(items_head[j])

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
                if f0:
                    st0 = f0.by_id.get(sid)
                    if not st0:
                        continue
                    st1 = f1.by_id.get(sid, st0) if f1 else st0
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
                if i < len(self._cells):
                    self._cells[i].occupied = is_occupied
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
                    color_occ = QColor("#FF9800")
                else:
                    rect = QRectF(x0, y0 + i * (self.slot_short + self.gap), self.slot_long, self.slot_short)
                    color_occ = QColor("#8BC34A")

                state = self._cells[i] if i < len(self._cells) else None

                p.setPen(QPen(QColor("#9E9E9E"), 1))
                if state and state.occupied:
                    p.setBrush(color_occ)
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
# =========================
# 3. 物理面板 (含特定布局逻辑)
# =========================
class PhysicalPanel(QWidget):
    def __init__(self, config_data: Dict = None, parent=None):
        super().__init__(parent)
        # 设置面板背景颜色为浅灰蓝色，护眼且专业
        self.setStyleSheet("background-color: #EEF2F5;")

        # 存储所有设备组件的字典 {device_id: Widget对象}
        self.devices: Dict[str, QWidget] = {}
        # 存储连线关系的列表
        self.links: List[Dict[str, Any]] = []

        # 核心设备引用，用于后续布局定位计算
        self.outer_widget: Optional[RackSlotsWidget] = None  # 第一个外循环 (入库端)
        self.inner_widget: Optional[InnerRackWidget] = None  # 内循环 (核心交换区)
        self.outer2_widget: Optional[RackSlotsWidget] = None  # 第二个外循环 (出库/拣选端)

        # 如果初始化时传入了配置数据，立即构建界面
        if config_data:
            self.build_from_config(config_data)

    def build_from_config(self, config: Dict):
        """
        根据 JSON 配置数据构建所有 UI 组件 (货架、传送带、内循环等)
        """
        try:
            self.links = config.get("links", [])
            self.devices = {}
            self.outer_widget = None
            self.inner_widget = None
            self.outer2_widget = None

            # --- 1) 构建货架 (Racks) ---
            # 遍历 outer_rack 和 storage_rack 两种类型的配置
            for rack_key in ("outer_rack", "storage_rack"):
                for cfg in config.get(rack_key, []):
                    wid = cfg.get("id")
                    total = cfg.get("total_slots", 10)

                    # 实例化直货架组件
                    w = RackSlotsWidget(wid, total, self)

                    # 初始化上下层货位数量
                    init_up = cfg.get("init_upper", 0)
                    init_low = max(0, total - init_up)
                    w.set_state(init_up, init_low)

                    # 设置容量限制 (Cap) 和最小库存限制 (Min)
                    w.set_limits(cfg.get("upper_min"), cfg.get("upper_cap"))
                    self.devices[wid] = w

                    # 自动识别关键货架组件，用于后续布局锚点
                    if "outer_1" in wid:
                        self.outer_widget = w
                    elif "outer_2" in wid:
                        self.outer2_widget = w
                    elif rack_key == "outer_rack" and not self.outer_widget:
                        self.outer_widget = w  # 如果没名字匹配，默认第一个 outer_rack 为入口
                    elif rack_key == "storage_rack" and not self.outer2_widget:
                        self.outer2_widget = w  # 默认第一个 storage_rack 为出口

            # --- 2) 构建内循环 (Inner Rack) ---
            for cfg in config.get("inner_rack", []):
                wid = cfg.get("id")
                # 实例化环形组件
                w = InnerRackWidget(wid, cfg.get("total_slots", 10), self)
                self.devices[wid] = w
                if self.inner_widget is None:
                    self.inner_widget = w

            # --- 3) 构建传送带 (Conveyors) ---
            # 默认为垂直方向 (Vertical)，稍后布局时可能会调整
            for cfg in config.get("conveyors", []):
                wid = cfg.get("id")
                w = ContinuousConveyorWidget(wid, cfg.get("n_slots", 10), orientation="vertical", parent=self)
                self.devices[wid] = w

            # --- 4) 构建 Batch 设备 (Batch Devices) ---
            # 这些设备逻辑上是批处理台，视觉上我们用短传送带表示
            for cfg in config.get("batchputgetdevices", []):
                wid = cfg.get("id")
                cap = cfg.get("capacity", 1)
                # 使用 total_slots=capacity 来模拟
                w = ContinuousConveyorWidget(wid, total_slots=cap, orientation="vertical", parent=self)
                self.devices[wid] = w

            # --- 5) 设置端口标记 (Ports/Markers) ---
            # 遍历连接关系，如果在 InnerRack 上有连接点，画上绿色(P)或红色(D)的小方块
            for link in self.links:
                from_id = link.get("from_id")
                to_id = link.get("to_id")
                params = link.get("params", {})

                # 如果连线指向 InnerRack -> 这是一个接货口 (Pickup)
                if to_id in self.devices and isinstance(self.devices[to_id], InnerRackWidget):
                    if "pickup_position" in params:
                        self.devices[to_id].set_port_marker(int(params["pickup_position"]), "P")

                # 如果连线来自 InnerRack -> 这是一个卸货口 (Drop)
                if from_id in self.devices and isinstance(self.devices[from_id], InnerRackWidget):
                    if "rack_drop_pos" in params:
                        self.devices[from_id].set_port_marker(int(params["rack_drop_pos"]), "D")

            # 所有组件创建完毕，执行自动布局算法
            self.perform_auto_layout()

        except Exception:
            print("Error building UI from config")
            traceback.print_exc()

    def _get_downstream(self, node_id: str) -> List[str]:
        """
        辅助函数：查找指定设备 ID 的所有直接下游设备 ID
        """
        targets = []
        for link in self.links:
            if link.get("from_id") == node_id:
                targets.append(link.get("to_id"))
        return targets

    def perform_auto_layout(self):
        """
        布局逻辑 V3 (紧凑与居中优化版):

        整体布局策略分为 5 个步骤：
        1. 顶层行：左侧放置 Outer1，紧挨着右侧放置 Inner1。
        2. 中间层：在 Inner1 下方放置连接的传送带组，计算总宽度后使其相对于 Inner1 水平居中。
        3. 右侧区：在 Inner1 的右侧放置 Outer2。
        4. 右下区：在 Outer2 下方放置出库支路，呈树状排列。
        5. 孤儿区：将没有任何连接关系的剩余设备放在底部，避免重叠。
        """
        placed_ids = set()  # 记录已布局的设备 ID，防止重复处理

        # =========================
        # 步骤 1: 顶层行 (Outer 1 & Inner 1)
        # =========================
        x_start = 5  # 起始 X 坐标 (非常靠左)
        y_top = 5  # 起始 Y 坐标 (非常靠顶)

        # --- 1.1 放置 Outer 1 (入口外循环) ---
        if self.outer_widget:
            self.outer_widget.move(x_start, y_top)
            self.outer_widget.show()
            placed_ids.add(self.outer_widget.dev_id)
            # 计算 Inner 的 X 坐标：紧贴 Outer1 右侧，间距仅 5px
            inner_x = x_start + self.outer_widget.width() + 5
        else:
            inner_x = x_start  # 如果没有 Outer1，Inner 就放在起始位

        # 用于后续计算居中和边界的变量
        inner_center_x = 0
        inner_bottom = 0

        # --- 1.2 放置 Inner 1 (核心内循环) ---
        if self.inner_widget:
            self.inner_widget.move(int(inner_x), int(y_top))
            self.inner_widget.show()
            placed_ids.add(self.inner_widget.dev_id)

            # 获取 Inner 的几何信息，用于后续对齐
            inner_rect = self.inner_widget.geometry()
            inner_center_x = inner_rect.center().x()  # 中心点 X
            inner_bottom = inner_rect.bottom()  # 底部 Y
            inner_right_edge = inner_rect.right()  # 右边界 X
        else:
            # 兜底逻辑：如果没 Inner，假设一个虚拟位置
            inner_right_edge = inner_x + 200
            inner_bottom = y_top + 200
            inner_center_x = inner_x + 100

        # =========================
        # 步骤 2: Inner 下方的传送带组 (水平并排，垂直居中)
        # =========================
        # 逻辑：找出从 Inner 出来的多条传送带链，计算它们的总宽度，
        # 然后把它们作为一个整体，放在 Inner 的正下方居中位置。

        if self.inner_widget:
            # 1. 找出所有从 Inner 直接出来的第一级设备
            start_nodes = self._get_downstream(self.inner_widget.dev_id)

            # 2. 追踪每一条链条 (Chain)，直到遇到 Outer2 或 结束
            # chains 是一个列表的列表，例如: [[Conv1, Conv2], [Conv3, Conv4]]
            chains = []
            max_chain_width = 0

            for node_id in start_nodes:
                current_chain = []
                curr = node_id
                # 顺藤摸瓜，向下游追踪
                while curr:
                    # 如果撞到了 Outer2，就停止，因为 Outer2 会单独布局
                    if self.outer2_widget and curr == self.outer2_widget.dev_id:
                        break
                    current_chain.append(curr)

                    next_nodes = self._get_downstream(curr)
                    if not next_nodes:
                        break
                    curr = next_nodes[0]  # 简单起见，假设是单链结构

                if current_chain:
                    chains.append(current_chain)

            # 3. 计算位置并放置
            if chains:
                # 设定链条之间的间距
                chain_spacing_x = 40
                # 估算设备宽度 (假设每个传送带组件宽约 50px)
                # 总宽度 = (链条数 * 单个宽) + (间隙数 * 间距)
                total_group_width = len(chains) * 50 + (len(chains) - 1) * chain_spacing_x

                # 计算这一组设备的起始 X 坐标，使其相对于 Inner 中心对称
                group_start_x = inner_center_x - (total_group_width / 2)

                for i, chain in enumerate(chains):
                    # 当前链条的 X 坐标
                    current_x = group_start_x + i * (50 + chain_spacing_x)
                    # 当前链条的起始 Y 坐标 (Inner 底部向下 40px)
                    current_y = inner_bottom + 40

                    # 垂直堆叠当前链条中的设备
                    for cid in chain:
                        w_dev = self.devices.get(cid)
                        if w_dev:
                            # 强制设为垂直方向，符合视觉逻辑
                            if isinstance(w_dev, ContinuousConveyorWidget):
                                w_dev.set_orientation("vertical")

                            w_dev.move(int(current_x), int(current_y))
                            w_dev.show()
                            placed_ids.add(cid)

                            # Y 轴累加，为下一个设备腾出空间
                            current_y += w_dev.height() + 10

                            # =========================
        # 步骤 3: Outer 2 (位于 Inner 1 右侧)
        # =========================
        # 为了保证不重叠，Outer2 放在 Inner 右边界向右 20px 的位置
        outer2_x = inner_right_edge + 20
        outer2_y = y_top  # 高度与 Inner 对齐

        if self.outer2_widget:
            self.outer2_widget.move(int(outer2_x), int(outer2_y))
            self.outer2_widget.show()
            placed_ids.add(self.outer2_widget.dev_id)

        # =========================
        # 步骤 4: Outer 2 下方的分支树 (Tree Layout)
        # =========================
        # 逻辑：Outer2 出来的设备通常是发货口，可能分叉，需要树状排列
        if self.outer2_widget:
            roots = self._get_downstream(self.outer2_widget.dev_id)

            # 起始 Y：Outer2 底部向下 5px
            root_y = self.outer2_widget.y() + self.outer2_widget.height() + 5
            # 中心 X：对齐 Outer2 的中心
            root_center_x = self.outer2_widget.x() + self.outer2_widget.width() / 2

            # 支路之间的间距 (控制分支的开散程度)
            level1_spacing = 80

            for i, root_id in enumerate(roots):
                # 计算偏移量，让多个分支左右对称分布
                offset_x = (i - (len(roots) - 1) / 2) * level1_spacing
                pos_x = root_center_x + offset_x - 20  # -20 是为了修正设备宽度的中心偏差
                pos_y = root_y

                # 深度优先遍历 (Stack) 放置这一支路的所有设备
                curr = root_id
                current_col_y = pos_y
                stack = [curr]

                while stack:
                    cid = stack.pop(0)
                    w_dev = self.devices.get(cid)
                    # 只有未放置过的才处理，避免死循环
                    if w_dev and cid not in placed_ids:
                        if isinstance(w_dev, ContinuousConveyorWidget):
                            w_dev.set_orientation("vertical")

                        w_dev.move(int(pos_x), int(current_col_y))
                        w_dev.show()
                        placed_ids.add(cid)

                        current_col_y += w_dev.height() + 10

                        # 查找下一级子设备压入栈中
                        children = self._get_downstream(cid)
                        for child in children:
                            stack.append(child)

        # =========================
        # 步骤 5: 孤儿设备 (Orphans)
        # =========================
        # 处理所有未被上述逻辑捕获的设备 (例如断开连接的、单独的测试设备)
        orphan_x = 20
        orphan_y = 800  # 放在很靠下的位置

        for dev_id, dev in self.devices.items():
            if dev_id not in placed_ids:
                dev.move(int(orphan_x), int(orphan_y))
                dev.show()
                # 横向排列
                orphan_x += dev.width() + 20

    def paintEvent(self, event):
        """
        绘制事件：用于在设备之间画连线 (虚线箭头)
        """
        super().paintEvent(event)
        try:
            p = QPainter(self)
            p.setRenderHint(QPainter.RenderHint.Antialiasing)

            # 设置画笔：橙色、虚线、宽度1
            pen = QPen(QColor("#FF5722"), 1, Qt.PenStyle.DashLine)
            p.setPen(pen)

            # 遍历所有连接关系
            for link in self.links:
                from_id = link.get("from_id")
                to_id = link.get("to_id")
                w_from = self.devices.get(from_id)
                w_to = self.devices.get(to_id)

                # 如果设备不存在则跳过
                if not w_from or not w_to:
                    continue

                params = link.get("params", {})

                # --- 计算起点 (Start Point) ---
                start_pos = QPointF(float(w_from.pos().x()), float(w_from.pos().y()))
                if hasattr(w_from, "get_exit_point"):
                    # 如果是 InnerRack，且指定了 drop_pos (卸货位)，则从具体某个角度的槽位连线
                    if isinstance(w_from, InnerRackWidget) and "rack_drop_pos" in params:
                        try:
                            start_pos += w_from.get_anchor_by_slot(int(params["rack_drop_pos"]))
                        except:
                            start_pos += w_from.get_exit_point()
                    else:
                        # 否则从默认出口点连线
                        start_pos += w_from.get_exit_point()
                else:
                    # 默认从右侧中心连线
                    start_pos += QPointF(float(w_from.width()), float(w_from.height() / 2))

                # --- 计算终点 (End Point) ---
                end_pos = QPointF(float(w_to.pos().x()), float(w_to.pos().y()))
                if hasattr(w_to, "get_entry_point"):
                    # 如果是 InnerRack，且指定了 pickup_pos (接货位)
                    if isinstance(w_to, InnerRackWidget) and "pickup_position" in params:
                        try:
                            end_pos += w_to.get_anchor_by_slot(int(params["pickup_position"]))
                        except:
                            end_pos += w_to.get_entry_point()
                    else:
                        end_pos += w_to.get_entry_point()
                else:
                    end_pos += QPointF(0.0, float(w_to.height() / 2))

                # 画带箭头的线
                self.draw_connection(p, start_pos, end_pos)

            p.end()
        except Exception:
            # 绘图错误通常不应崩溃程序，静默处理或打印日志
            pass

    def draw_connection(self, p: QPainter, start: QPointF, end: QPointF):
        """
        绘制带箭头的直线
        """
        p.drawLine(start, end)

        # 计算线段向量，用于确定箭头角度
        dx, dy = end.x() - start.x(), end.y() - start.y()
        if abs(dx) < 1 and abs(dy) < 1: return  # 距离太近不画箭头

        angle = math.atan2(dy, dx)
        arrow_size = 5  # 箭头大小

        # 计算箭头两翼的坐标
        p1 = end - QPointF(math.cos(angle + math.pi / 6) * arrow_size, math.sin(angle + math.pi / 6) * arrow_size)
        p2 = end - QPointF(math.cos(angle - math.pi / 6) * arrow_size, math.sin(angle - math.pi / 6) * arrow_size)

        # 填充三角形箭头
        old_brush = p.brush()
        p.setBrush(QColor("#FF5722"))
        p.drawPolygon(QPolygonF([end, p1, p2]))
        p.setBrush(old_brush)


