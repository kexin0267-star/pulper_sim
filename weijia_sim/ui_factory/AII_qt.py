#
# # AII_qt.py  V2.5
# from __future__ import annotations
#
# import math
# import bisect
# import traceback
# from dataclasses import dataclass
# from typing import List, Dict, Optional, Any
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
#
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
#             by_id = {}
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
#     """
#     外循环组件：
#     - 包含 Upper/Lower 轨道
#     - [新增] 红绿灯 (Stall Light)
#     """
#
#     def __init__(self, dev_id: str, total_slots: int = 10, parent=None):
#         super().__init__(dev_id, parent)
#         self.total_slots = max(1, int(total_slots))
#         self.upper_level = 0
#         self.lower_level = 0
#
#         # [新增] 阻塞状态 flag
#         self.is_stalled = False
#
#         self.margin_x = 30
#         self.margin_y = 15
#         self.text_width = 40
#         self.radius = 8
#         self.gap = 8
#         self.row_gap = 40  # 稍微增加一点间距给红绿灯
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
#         if total != self.total_slots:
#             self.total_slots = max(1, int(total))
#             self.update_geometry_size()
#             self.update()
#
#     def set_state(self, upper: int, lower: int):
#         self.upper_level = upper
#         self.lower_level = lower
#         self.update()
#
#     # [新增] 设置红绿灯状态方法
#     def set_stall_status(self, is_stalled: bool):
#         if self.is_stalled != is_stalled:
#             self.is_stalled = is_stalled
#             self.update()
#
#     def tick_anim(self):
#         pass
#
#     def transfer_one_from_right(self):
#         pass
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
#             # 1. 绘制轨道
#             self._draw_lane(p, y_up, "Upper", self.upper_level)
#             self._draw_lane(p, y_low, "Lower", self.lower_level)
#
#             # 2. [新增] 绘制中间的红绿灯
#             self._draw_traffic_light(p, y_up, y_low)
#
#             p.end()
#         except Exception:
#             traceback.print_exc()
#
#     def _draw_traffic_light(self, p: QPainter, y_top, y_bottom):
#         """在上下轨道中间绘制红绿灯"""
#         center_y = (y_top + y_bottom) / 2 + self.radius
#         center_x = self.margin_x + self.text_width / 2  # 放在文字标签列的中间
#
#         light_radius = 6
#
#         # 绘制灯体背景
#         p.setPen(Qt.PenStyle.NoPen)
#         color = QColor("#F44336") if self.is_stalled else QColor("#4CAF50")  # 红/绿
#         p.setBrush(color)
#         p.drawEllipse(QPointF(center_x, center_y), float(light_radius), float(light_radius))
#
#         # 绘制发光效果 (简单的同心圆)
#         p.setBrush(QColor(255, 255, 255, 100))
#         p.drawEllipse(QPointF(center_x - 2, center_y - 2), 2.0, 2.0)
#
#         # 绘制文字
#         p.setPen(color)
#         p.setFont(QFont("Arial", 7, QFont.Weight.Bold))
#         text = "STOP" if self.is_stalled else "GO"
#         p.drawText(
#             QRectF(center_x + 10, center_y - 10, 40, 20),
#             Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter,
#             text,
#         )
#
#     def _draw_lane(self, p, y, label, count):
#         p.setPen(Qt.GlobalColor.black)
#         p.setFont(QFont("Arial", 8))
#         p.drawText(
#             QRectF(0, y - 15, self.text_width + self.margin_x, 30),
#             Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter,
#             label,
#         )
#         step_x = 2 * self.radius + self.gap
#         start_x = self.margin_x + self.text_width + self.radius
#         p.setPen(QPen(QColor("#BDBDBD"), 2))
#         p.drawLine(
#             int(start_x),
#             int(y + self.radius + 5),
#             int(start_x + (self.total_slots - 1) * step_x),
#             int(y + self.radius + 5),
#         )
#         threshold = self.total_slots - count
#         for i in range(self.total_slots):
#             is_filled = (i >= threshold)
#             cx = start_x + i * step_x
#             if is_filled:
#                 p.setPen(Qt.GlobalColor.black)
#                 p.setBrush(QColor("#2196F3") if "Lower" in label else QColor("#757575"))
#             else:
#                 p.setPen(Qt.PenStyle.DashLine)
#                 p.setBrush(Qt.BrushStyle.NoBrush)
#             p.drawEllipse(QPointF(cx, y), float(self.radius), float(self.radius))
#
#
# class InnerRackWidget(BaseDeviceWidget):
#     def __init__(self, dev_id: str, total_slots: int = 10, parent=None):
#         super().__init__(dev_id, parent)
#         self.total_slots = max(1, total_slots)
#         self.frames = []
#         self.times = []
#         self._k = 0
#         self._u = 0.0
#         self.orbit_r = 60
#         self.dot_r = 8
#         self.center_offset = 80
#         self.port_markers = {}
#         s = self.center_offset * 2
#         self.setFixedSize(s, s)
#
#     def set_port_marker(self, slot_idx: int, label: str):
#         self.port_markers[slot_idx] = label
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
#             # 绘制 ID
#             self.paint_id(p)
#
#             # 绘制轨道线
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
#     def __init__(self, dev_id: str, total_slots: int = 10, orientation: str = "vertical", parent=None):
#         super().__init__(dev_id, parent)
#         self.total_slots = max(1, int(total_slots))
#         self.orientation = "vertical"
#         self._reverse = False
#
#         # === 尺寸参数 (ID在内部顶部，紧凑型) ===
#         self.margin = 5
#         self.label_h = 15  # 顶部预留文字高度
#         self.slot_w = 30  # 槽位宽
#         self.slot_h = 12  # 槽位高 (紧凑)
#         self.gap = 3.5  # 间距
#
#         self._cells = [ConveyorCellState(False, None) for _ in range(self.total_slots)]
#         self.update_geometry_size()
#
#     def set_reverse(self, reverse: bool):
#         self._reverse = bool(reverse)
#         self.update()
#
#     def update_geometry_size(self):
#         step_y = self.slot_h + self.gap
#         w = self.margin * 2 + self.slot_w
#         # 高度包含顶部的 label_h
#         h = self.margin * 2 + self.label_h + self.total_slots * step_y
#         self.setFixedSize(int(w), int(h))
#
#     def set_total_slots(self, total: int):
#         self.total_slots = max(1, int(total))
#         self.update_geometry_size()
#         self.update()
#
#     def set_cells(self, cells: List[ConveyorCellState]):
#         self._cells = cells[: self.total_slots]
#         if len(self._cells) < self.total_slots:
#             self._cells.extend([ConveyorCellState(False, None)] * (self.total_slots - len(self._cells)))
#         self.update()
#
#     def clear(self):
#         self._cells = [ConveyorCellState(False, None) for _ in range(self.total_slots)]
#         self.update()
#
#     def get_entry_point(self) -> QPointF:
#         # 入口在顶部中心
#         return QPointF(float(self.width() / 2), 0.0)
#
#     def get_exit_point(self) -> QPointF:
#         # 出口在底部中心
#         return QPointF(float(self.width() / 2), float(self.height()))
#
#     def paintEvent(self, _):
#         try:
#             p = QPainter(self)
#             p.setRenderHint(QPainter.RenderHint.Antialiasing)
#
#             # 绘制整体背景框
#             p.setBrush(QColor("#F5F5F5"))
#             p.setPen(QPen(QColor("#BDBDBD"), 1))
#             p.drawRect(self.rect().adjusted(1, 1, -1, -1))
#
#             # 绘制顶部 ID
#             self.paint_id(p)
#
#             # 绘制槽位
#             x0 = self.margin
#             # y0 起始点要避开顶部的 ID 区域
#             y0 = self.margin + self.label_h
#
#             for i in range(self.total_slots):
#                 rect = QRectF(x0, y0 + i * (self.slot_h + self.gap), self.slot_w, self.slot_h)
#                 self._draw_cell(p, rect, self._cells[i])
#
#             p.end()
#         except Exception:
#             traceback.print_exc()
#
#     def _draw_cell(self, p: QPainter, rect: QRectF, cell: ConveyorCellState):
#         p.setPen(QPen(QColor("#9E9E9E"), 1))
#         if cell.occupied:
#             p.setBrush(QColor("#8BC34A"))
#             p.drawRect(rect)
#             if cell.group_id and rect.height() > 10:
#                 p.setPen(Qt.GlobalColor.black)
#                 p.setFont(QFont("Arial", 6))
#                 p.drawText(rect, Qt.AlignmentFlag.AlignCenter, cell.group_id[:4])
#         else:
#             p.setBrush(Qt.BrushStyle.NoBrush)
#             p.drawRect(rect)
#
#
# # =========================
# # 5. 配置驱动的物理面板
# # =========================
# class PhysicalPanel(QWidget):
#     def __init__(self, config_data: Dict = None, parent=None):
#         super().__init__(parent)
#         self.setStyleSheet("background-color: #EEF2F5;")
#         self.devices: Dict[str, QWidget] = {}
#         self.links: List[Dict[str, Any]] = []
#
#         self.outer_widget = None
#         self.inner_widget = None
#
#         if config_data:
#             self.build_from_config(config_data)
#
#     def build_from_config(self, config: Dict):
#         try:
#             self.links = config.get("links", [])
#
#             # 1. 创建 Outer Rack
#             for cfg in config.get("outer_rack", []):
#                 wid = cfg.get("id")
#                 total = cfg.get("total_slots", 10)
#                 w = RackSlotsWidget(wid, total, self)
#                 init_up = cfg.get("init_upper", 0)
#                 init_low = max(0, total - init_up)
#                 w.set_state(init_up, init_low)
#                 self.devices[wid] = w
#                 if not self.outer_widget:
#                     self.outer_widget = w
#
#             # 2. 创建 Inner Rack
#             for cfg in config.get("inner_rack", []):
#                 wid = cfg.get("id")
#                 w = InnerRackWidget(wid, cfg.get("total_slots", 10), self)
#                 self.devices[wid] = w
#                 if not self.inner_widget:
#                     self.inner_widget = w
#
#             # 3. 创建 Conveyors
#             for cfg in config.get("conveyors", []):
#                 wid = cfg.get("id")
#                 w = ContinuousConveyorWidget(wid, cfg.get("n_slots", 10), "vertical", self)
#                 self.devices[wid] = w
#
#             # 4. 端口标记
#             for link in self.links:
#                 from_id = link.get("from_id")
#                 to_id = link.get("to_id")
#                 params = link.get("params", {})
#                 if to_id in self.devices and isinstance(self.devices[to_id], InnerRackWidget):
#                     if "pickup_position" in params:
#                         self.devices[to_id].set_port_marker(int(params["pickup_position"]), "P")
#                 if from_id in self.devices and isinstance(self.devices[from_id], InnerRackWidget):
#                     if "rack_drop_pos" in params:
#                         self.devices[from_id].set_port_marker(int(params["rack_drop_pos"]), "D")
#
#             # 5. 执行布局
#             self.perform_auto_layout()
#
#         except Exception:
#             print("Error building UI from config")
#             traceback.print_exc()
#
#     def perform_auto_layout(self):
#         """
#         布局逻辑（简化版）：
#         1) Outer Rack：左上
#         2) Inner Rack：紧贴 Outer 右侧
#         3) 所有 Inner -> Conveyor 的“头传送带”：放在同一纵坐标 y 上，横向排开（避免重叠）
#         4) Conveyor -> Conveyor：同一列向下级联（位于上游传送带正下方）
#         5) 其它孤立组件：放到下方
#         """
#         x_margin, y_margin = 20, 2
#         gap_between_racks = 20
#
#         placed_ids = set()
#
#         # --- 1. 放置 Outer Rack (基准) ---
#         current_x = x_margin
#         current_y = y_margin
#
#         outer_ids = [k for k, v in self.devices.items() if isinstance(v, RackSlotsWidget)]
#         for oid in outer_ids:
#             w = self.devices[oid]
#             w.move(current_x, current_y)
#             w.show()
#             placed_ids.add(oid)
#             current_x += w.width() + gap_between_racks
#
#         # --- 2. 放置 Inner Rack (紧贴 Outer 右侧) ---
#         inner_ids = [k for k, v in self.devices.items() if isinstance(v, InnerRackWidget)]
#         inner_widget = None
#         for iid in inner_ids:
#             w_inner = self.devices[iid]
#             w_inner.move(current_x, current_y)
#             w_inner.show()
#             placed_ids.add(iid)
#             inner_widget = w_inner
#             current_x += w_inner.width() + gap_between_racks
#
#         # --- 3. 头传送带：同一纵坐标，横向排列（按 links 出现顺序；从右往左放；整排居中对齐 inner 圆心x） ---
#         head_conveyors: List[str] = []
#         for link in self.links:
#             fid = link.get("from_id")
#             tid = link.get("to_id")
#             f_dev = self.devices.get(fid)
#             t_dev = self.devices.get(tid)
#             if isinstance(f_dev, InnerRackWidget) and isinstance(t_dev, ContinuousConveyorWidget):
#                 if tid not in head_conveyors:
#                     head_conveyors.append(tid)
#
#         conveyor_gap_x = 30
#
#         if inner_widget is not None and head_conveyors:
#             conveyor_y = inner_widget.pos().y() + inner_widget.height() + 40
#             inner_center_x = inner_widget.pos().x() + inner_widget.width() / 2.0
#
#             # 关键：从右往左摆放，但顺序来自 links
#             order = list(reversed(head_conveyors))  # links 越早出现 -> 越靠右
#
#             widths = []
#             for tid in order:
#                 t_dev = self.devices.get(tid)
#                 widths.append(t_dev.width() if isinstance(t_dev, ContinuousConveyorWidget) else 0)
#
#             total_w = sum(widths) + conveyor_gap_x * max(0, len(order) - 1)
#             start_x = inner_center_x - total_w / 2.0
#
#             x_cursor = start_x
#             for i, tid in enumerate(order):
#                 t_dev = self.devices.get(tid)
#                 if not isinstance(t_dev, ContinuousConveyorWidget):
#                     x_cursor += widths[i] + conveyor_gap_x
#                     continue
#
#                 if tid not in placed_ids:
#                     t_dev.move(int(x_cursor), int(conveyor_y))
#                     t_dev.show()
#                     placed_ids.add(tid)
#
#                 x_cursor += t_dev.width() + conveyor_gap_x
#
#         # --- 4. Conveyor -> Conveyor：同列向下级联 ---
#         vertical_gap_conveyors = 20
#         max_loops = len(self.devices)
#         for _ in range(max_loops):
#             changes_made = False
#             for link in self.links:
#                 fid = link.get("from_id")
#                 tid = link.get("to_id")
#
#                 if tid in placed_ids:
#                     continue
#                 if fid not in placed_ids:
#                     continue
#
#                 f_dev = self.devices.get(fid)
#                 t_dev = self.devices.get(tid)
#
#                 if isinstance(f_dev, ContinuousConveyorWidget) and isinstance(t_dev, ContinuousConveyorWidget):
#                     parent_center_x = f_dev.pos().x() + (f_dev.width() / 2)
#                     target_x = parent_center_x - (t_dev.width() / 2)
#                     target_y = f_dev.pos().y() + f_dev.height() + vertical_gap_conveyors
#                     t_dev.move(int(target_x), int(target_y))
#                     t_dev.show()
#                     placed_ids.add(tid)
#                     changes_made = True
#
#             if not changes_made:
#                 break
#
#         # --- 5. 处理孤立组件 ---
#         orphan_y = current_y + 400
#         orphan_x = x_margin
#
#         remaining = [k for k in self.devices.keys() if k not in placed_ids]
#         for rid in remaining:
#             w = self.devices[rid]
#             w.move(orphan_x, orphan_y)
#             w.show()
#             orphan_x += w.width() + 50
#
#     def paintEvent(self, event):
#         super().paintEvent(event)
#         try:
#             p = QPainter(self)
#             p.setRenderHint(QPainter.RenderHint.Antialiasing)
#             pen = QPen(QColor("#FF5722"), 1, Qt.PenStyle.DashLine)
#             p.setPen(pen)
#
#             for link in self.links:
#                 from_id = link.get("from_id")
#                 to_id = link.get("to_id")
#                 if from_id not in self.devices or to_id not in self.devices:
#                     continue
#
#                 w_from = self.devices[from_id]
#                 w_to = self.devices[to_id]
#                 params = link.get("params", {})
#
#                 # 计算连线起点
#                 start_pos = QPointF(float(w_from.pos().x()), float(w_from.pos().y()))
#                 if hasattr(w_from, "get_exit_point"):
#                     if isinstance(w_from, InnerRackWidget) and "rack_drop_pos" in params:
#                         try:
#                             start_pos += w_from.get_anchor_by_slot(int(params["rack_drop_pos"]))
#                         except Exception:
#                             start_pos += w_from.get_exit_point()
#                     else:
#                         start_pos += w_from.get_exit_point()
#                 else:
#                     start_pos += QPointF(float(w_from.width()), float(w_from.height() / 2))
#
#                 # 计算连线终点
#                 end_pos = QPointF(float(w_to.pos().x()), float(w_to.pos().y()))
#                 if hasattr(w_to, "get_entry_point"):
#                     if isinstance(w_to, InnerRackWidget) and "pickup_position" in params:
#                         try:
#                             end_pos += w_to.get_anchor_by_slot(int(params["pickup_position"]))
#                         except Exception:
#                             end_pos += w_to.get_entry_point()
#                     else:
#                         end_pos += w_to.get_entry_point()
#                 else:
#                     end_pos += QPointF(0.0, float(w_to.height() / 2))
#
#                 self.draw_connection(p, start_pos, end_pos)
#
#             p.end()
#         except Exception:
#             pass
#
#     def draw_connection(self, p: QPainter, start: QPointF, end: QPointF):
#         try:
#             p.drawLine(start, end)
#             dx, dy = end.x() - start.x(), end.y() - start.y()
#             if abs(dx) < 1 and abs(dy) < 1:
#                 return
#             angle = math.atan2(dy, dx)
#             arrow_size = 5
#             p1 = end - QPointF(
#                 math.cos(angle + math.pi / 6) * arrow_size,
#                 math.sin(angle + math.pi / 6) * arrow_size,
#             )
#             p2 = end - QPointF(
#                 math.cos(angle - math.pi / 6) * arrow_size,
#                 math.sin(angle - math.pi / 6) * arrow_size,
#             )
#             p.setBrush(QColor("#FF5722"))
#             p.drawPolygon(QPolygonF([end, p1, p2]))
#         except Exception:
#             pass


# ==============
# AII_qt.py  V2.5 (patched)
# ==============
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
            by_id = {}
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
    # 保守：最多显示 3 个字符，避免挤爆
    return tail[-3:]


# =========================
# 组件类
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
    """
    外循环组件：
    - 包含 Upper/Lower 轨道
    - 红绿灯 (Stall Light)
    - [新增] upper 的 items_head 显示：items_head[0] 显示在最右侧(从右向左排)
    - [新增] 掉球事件显示：transfer_one_from_right(drop_id)
    """

    def __init__(self, dev_id: str, total_slots: int = 10, parent=None):
        super().__init__(dev_id, parent)
        self.total_slots = max(1, int(total_slots))
        self.upper_level = 0
        self.lower_level = 0

        self.is_stalled = False

        # === 新增：upper 的队头列表（用于 ID 从右向左显示） ===
        self.upper_items_head: List[str] = []

        # === 新增：掉球提示（轻量可视化，不做复杂动画） ===
        self._last_drop_id: Optional[str] = None
        self._drop_ttl: float = 0.0  # 秒（由 tick_anim 递减）

        self.margin_x = 30
        self.margin_y = 15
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
        if total != self.total_slots:
            self.total_slots = max(1, int(total))
            self.update_geometry_size()
            self.update()

    def set_state(self, upper: int, lower: int):
        self.upper_level = upper
        self.lower_level = lower
        self.update()

    def set_items_head(self, items: List[str]):
        self.upper_items_head = list(items) if items else []
        self.update()

    def set_stall_status(self, is_stalled: bool):
        if self.is_stalled != is_stalled:
            self.is_stalled = is_stalled
            self.update()

    def tick_anim(self):
        # 轻量：只做掉球提示的 ttl 递减（外部 16ms tick 调用）
        if self._drop_ttl > 0:
            self._drop_ttl = max(0.0, self._drop_ttl - 0.016)
            self.update()

    def transfer_one_from_right(self, drop_id: Optional[str] = None):
        # 记录一次掉球（不改变 upper_items_head；upper_items_head 由 CSV 帧驱动）
        self._last_drop_id = drop_id
        self._drop_ttl = 1.0  # 显示 1 秒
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

            # 掉球提示（靠近 Upper 右侧出口）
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

        threshold = self.total_slots - int(count)
        filled_indices = [i for i in range(self.total_slots) if i >= threshold]

        # Upper 的 ID 显示规则：items_head[0] 放在“最右侧filled”，从右向左排
        mapping: Dict[int, str] = {}
        if items_head and "Upper" in label and filled_indices:
            for j, idx in enumerate(reversed(filled_indices)):  # 右 -> 左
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
        self.orientation = "vertical"
        self._reverse = False

        self.margin = 5
        self.label_h = 15
        self.slot_w = 30
        self.slot_h = 12
        self.gap = 3.5

        self._cells = [ConveyorCellState(False, None) for _ in range(self.total_slots)]
        self.update_geometry_size()

    def set_reverse(self, reverse: bool):
        self._reverse = bool(reverse)
        self.update()

    def update_geometry_size(self):
        step_y = self.slot_h + self.gap
        w = self.margin * 2 + self.slot_w
        h = self.margin * 2 + self.label_h + self.total_slots * step_y
        self.setFixedSize(int(w), int(h))

    def set_total_slots(self, total: int):
        self.total_slots = max(1, int(total))
        self.update_geometry_size()
        self.update()

    def set_cells(self, cells: List[ConveyorCellState]):
        self._cells = cells[: self.total_slots]
        if len(self._cells) < self.total_slots:
            self._cells.extend([ConveyorCellState(False, None)] * (self.total_slots - len(self._cells)))
        self.update()

    def clear(self):
        self._cells = [ConveyorCellState(False, None) for _ in range(self.total_slots)]
        self.update()

    def get_entry_point(self) -> QPointF:
        return QPointF(float(self.width() / 2), 0.0)

    def get_exit_point(self) -> QPointF:
        return QPointF(float(self.width() / 2), float(self.height()))

    def paintEvent(self, _):
        try:
            p = QPainter(self)
            p.setRenderHint(QPainter.RenderHint.Antialiasing)

            p.setBrush(QColor("#F5F5F5"))
            p.setPen(QPen(QColor("#BDBDBD"), 1))
            p.drawRect(self.rect().adjusted(1, 1, -1, -1))

            self.paint_id(p)

            x0 = self.margin
            y0 = self.margin + self.label_h

            for i in range(self.total_slots):
                rect = QRectF(x0, y0 + i * (self.slot_h + self.gap), self.slot_w, self.slot_h)
                self._draw_cell(p, rect, self._cells[i])

            p.end()
        except Exception:
            traceback.print_exc()

    def _draw_cell(self, p: QPainter, rect: QRectF, cell: ConveyorCellState):
        p.setPen(QPen(QColor("#9E9E9E"), 1))
        if cell.occupied:
            p.setBrush(QColor("#8BC34A"))
            p.drawRect(rect)
            if cell.group_id and rect.height() > 10:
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
        self.devices: Dict[str, QWidget] = {}
        self.links: List[Dict[str, Any]] = []

        self.outer_widget = None
        self.inner_widget = None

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
                if not self.outer_widget:
                    self.outer_widget = w

            # 2. 创建 Inner Rack
            for cfg in config.get("inner_rack", []):
                wid = cfg.get("id")
                w = InnerRackWidget(wid, cfg.get("total_slots", 10), self)
                self.devices[wid] = w
                if not self.inner_widget:
                    self.inner_widget = w

            # 3. 创建 Conveyors
            for cfg in config.get("conveyors", []):
                wid = cfg.get("id")
                w = ContinuousConveyorWidget(wid, cfg.get("n_slots", 10), "vertical", self)
                self.devices[wid] = w

            # 4. 端口标记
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

            # 5. 执行布局
            self.perform_auto_layout()

        except Exception:
            print("Error building UI from config")
            traceback.print_exc()

    def perform_auto_layout(self):
        """
        布局逻辑（简化版）：
        1) Outer Rack：左上
        2) Inner Rack：紧贴 Outer 右侧
        3) 所有 Inner -> Conveyor 的“头传送带”：放在同一纵坐标 y 上，横向排开（避免重叠）
        4) Conveyor -> Conveyor：同一列向下级联（位于上游传送带正下方）
        5) 其它孤立组件：放到下方
        """
        x_margin, y_margin = 20, 2
        gap_between_racks = 20

        placed_ids = set()

        # --- 1. 放置 Outer Rack (基准) ---
        current_x = x_margin
        current_y = y_margin

        outer_ids = [k for k, v in self.devices.items() if isinstance(v, RackSlotsWidget)]
        for oid in outer_ids:
            w = self.devices[oid]
            w.move(current_x, current_y)
            w.show()
            placed_ids.add(oid)
            current_x += w.width() + gap_between_racks

        # --- 2. 放置 Inner Rack (紧贴 Outer 右侧) ---
        inner_ids = [k for k, v in self.devices.items() if isinstance(v, InnerRackWidget)]
        inner_widget = None
        for iid in inner_ids:
            w_inner = self.devices[iid]
            w_inner.move(current_x, current_y)
            w_inner.show()
            placed_ids.add(iid)
            inner_widget = w_inner
            current_x += w_inner.width() + gap_between_racks

        # --- 3. 头传送带：同一纵坐标，横向排列（按 links 出现顺序；从右往左放；整排居中对齐 inner 圆心x） ---
        head_conveyors: List[str] = []
        for link in self.links:
            fid = link.get("from_id")
            tid = link.get("to_id")
            f_dev = self.devices.get(fid)
            t_dev = self.devices.get(tid)
            if isinstance(f_dev, InnerRackWidget) and isinstance(t_dev, ContinuousConveyorWidget):
                if tid not in head_conveyors:
                    head_conveyors.append(tid)

        conveyor_gap_x = 30

        if inner_widget is not None and head_conveyors:
            conveyor_y = inner_widget.pos().y() + inner_widget.height() + 40
            inner_center_x = inner_widget.pos().x() + inner_widget.width() / 2.0

            order = list(reversed(head_conveyors))  # links 越早出现 -> 越靠右

            widths = []
            for tid in order:
                t_dev = self.devices.get(tid)
                widths.append(t_dev.width() if isinstance(t_dev, ContinuousConveyorWidget) else 0)

            total_w = sum(widths) + conveyor_gap_x * max(0, len(order) - 1)
            start_x = inner_center_x - total_w / 2.0

            x_cursor = start_x
            for i, tid in enumerate(order):
                t_dev = self.devices.get(tid)
                if not isinstance(t_dev, ContinuousConveyorWidget):
                    x_cursor += widths[i] + conveyor_gap_x
                    continue

                if tid not in placed_ids:
                    t_dev.move(int(x_cursor), int(conveyor_y))
                    t_dev.show()
                    placed_ids.add(tid)

                x_cursor += t_dev.width() + conveyor_gap_x

        # --- 4. Conveyor -> Conveyor：同列向下级联 ---
        vertical_gap_conveyors = 20
        max_loops = len(self.devices)
        for _ in range(max_loops):
            changes_made = False
            for link in self.links:
                fid = link.get("from_id")
                tid = link.get("to_id")

                if tid in placed_ids:
                    continue
                if fid not in placed_ids:
                    continue

                f_dev = self.devices.get(fid)
                t_dev = self.devices.get(tid)

                if isinstance(f_dev, ContinuousConveyorWidget) and isinstance(t_dev, ContinuousConveyorWidget):
                    parent_center_x = f_dev.pos().x() + (f_dev.width() / 2)
                    target_x = parent_center_x - (t_dev.width() / 2)
                    target_y = f_dev.pos().y() + f_dev.height() + vertical_gap_conveyors
                    t_dev.move(int(target_x), int(target_y))
                    t_dev.show()
                    placed_ids.add(tid)
                    changes_made = True

            if not changes_made:
                break

        # --- 5. 处理孤立组件 ---
        orphan_y = current_y + 400
        orphan_x = x_margin

        remaining = [k for k in self.devices.keys() if k not in placed_ids]
        for rid in remaining:
            w = self.devices[rid]
            w.move(orphan_x, orphan_y)
            w.show()
            orphan_x += w.width() + 50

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
                if from_id not in self.devices or to_id not in self.devices:
                    continue

                w_from = self.devices[from_id]
                w_to = self.devices[to_id]
                params = link.get("params", {})

                # 起点
                start_pos = QPointF(float(w_from.pos().x()), float(w_from.pos().y()))
                if hasattr(w_from, "get_exit_point"):
                    if isinstance(w_from, InnerRackWidget) and "rack_drop_pos" in params:
                        try:
                            start_pos += w_from.get_anchor_by_slot(int(params["rack_drop_pos"]))
                        except Exception:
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
                        except Exception:
                            end_pos += w_to.get_entry_point()
                    else:
                        end_pos += w_to.get_entry_point()
                else:
                    end_pos += QPointF(0.0, float(w_to.height() / 2))

                self.draw_connection(p, start_pos, end_pos)

            p.end()
        except Exception:
            pass

    def draw_connection(self, p: QPainter, start: QPointF, end: QPointF):
        try:
            p.drawLine(start, end)
            dx, dy = end.x() - start.x(), end.y() - start.y()
            if abs(dx) < 1 and abs(dy) < 1:
                return
            angle = math.atan2(dy, dx)
            arrow_size = 5
            p1 = end - QPointF(math.cos(angle + math.pi / 6) * arrow_size, math.sin(angle + math.pi / 6) * arrow_size)
            p2 = end - QPointF(math.cos(angle - math.pi / 6) * arrow_size, math.sin(angle - math.pi / 6) * arrow_size)
            p.setBrush(QColor("#FF5722"))
            p.drawPolygon(QPolygonF([end, p1, p2]))
        except Exception:
            pass
