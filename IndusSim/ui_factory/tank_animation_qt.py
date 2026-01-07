# IndusSim/ui_factory/tank_animation_qt.py
from __future__ import annotations

import datetime
import os
import sys
import json
import math
from pathlib import Path
from typing import Optional, Dict, List, Set, Any, Tuple
import numpy as np

import pandas as pd
import pyqtgraph as pg
# 保持多线程引用，防止卡死
from PyQt6.QtCore import Qt, QTimer, QAbstractTableModel, QModelIndex, QPointF, QRectF, QThread, pyqtSignal
from PyQt6.QtGui import QPainter, QPen, QColor, QBrush, QPainterPath, QFont, QPolygonF, QFontMetrics
from PyQt6.QtWidgets import (
    QApplication,
    QMainWindow,
    QWidget,
    QVBoxLayout,
    QHBoxLayout,
    QSplitter,
    QTabWidget,
    QTableView,
    QGroupBox,
    QLabel,
    QComboBox,
    QListWidget,
    QListWidgetItem,
    QAbstractItemView,
    QProgressDialog,
    QSlider,
    QLineEdit,
    QFileDialog,
    QMessageBox,
    QGraphicsView,
    QGraphicsScene,
    QGraphicsItem,
    QGraphicsRectItem,
    QGraphicsPathItem,
    QGraphicsTextItem, QPushButton
)

# 统一从本地 qt_factory 导入所有函数
try:
    from qt_factory import (
        create_file_group,
        create_playback_group,
        create_time_filter_group,
        create_info_group,

    )
except ImportError:
    from IndusSim.ui_factory.qt_factory import (
        create_file_group,
        create_playback_group,
        create_time_filter_group,
        create_info_group,

    )

from animation_data import TankAnimationData, FrameData


# ============================ 0. 后台加载线程 (Worker Thread) ============================

class CsvLoaderThread(QThread):
    """
    后台线程：专门负责读取 CSV 和 解析 TankAnimationData
    防止主界面卡死 (Not Responding)
    """
    progress_signal = pyqtSignal(int, int, str)
    finished_signal = pyqtSignal(object, object)
    error_signal = pyqtSignal(str)

    def __init__(self, file_path: str, max_frames: Optional[int] = None):
        super().__init__()
        self.file_path = file_path
        self.max_frames = max_frames

    def run(self):
        try:
            def thread_callback(curr, tot, stage):
                self.progress_signal.emit(curr, tot, stage)

            # 1. 加载动画数据
            thread_callback(0, 0, "Parsing animation frames...")
            anim_data = TankAnimationData(
                self.file_path,
                max_frames=self.max_frames,
                progress_callback=thread_callback
            )

            # 2. 加载表格数据
            thread_callback(0, 0, "Reading full data table...")
            df = pd.read_csv(self.file_path)

            # 3. 预处理时间戳
            if "timestamp" in df.columns:
                df["timestamp_dt"] = pd.to_datetime(df["timestamp"], errors="coerce")

            # 4. 完成
            thread_callback(100, 100, "Finalizing...")
            self.finished_signal.emit(anim_data, df)

        except Exception as e:
            self.error_signal.emit(str(e))


# ============================ 1. 拓扑图组件 (Topology Widget) ============================

class NodeItem(QGraphicsItem):
    """
    表示一个设备的图形节点
    """

    def __init__(self, device_id: str, x: float, y: float, w: float = 120, h: float = 70):
        super().__init__()
        self.device_id = device_id
        self.width = w
        self.height = h
        self.setPos(x, y)

        self.current_level = 0.0
        self.max_ref_level = 10.0

        self.setFlag(QGraphicsItem.GraphicsItemFlag.ItemIsMovable)
        self.setFlag(QGraphicsItem.GraphicsItemFlag.ItemIsSelectable)
        self.setFlag(QGraphicsItem.GraphicsItemFlag.ItemSendsGeometryChanges)

        # 配色
        self.brush_bg = QBrush(QColor(255, 255, 255))
        self.brush_water = QBrush(QColor(100, 180, 255, 180))  # 经典水蓝色
        self.pen = QPen(QColor(60, 60, 60), 2)
        self.text_color = QColor(0, 0, 0)

    def boundingRect(self) -> QRectF:
        return QRectF(-self.width / 2, -self.height / 2, self.width, self.height)

    def update_data(self, level: float, max_ref: float = None):
        self.current_level = level
        if max_ref is not None and max_ref > 0:
            self.max_ref_level = max_ref
        self.update()

    def paint(self, painter: QPainter, option, widget):
        rect = self.boundingRect()

        path = QPainterPath()
        path.addRoundedRect(rect, 8, 8)

        painter.save()
        painter.setClipPath(path)

        # 背景
        painter.setBrush(self.brush_bg)
        painter.setPen(Qt.PenStyle.NoPen)
        painter.drawRect(rect)

        # 水位
        if self.max_ref_level > 0:
            ratio = min(1.0, max(0.0, self.current_level / self.max_ref_level))
            water_h = self.height * ratio
            water_rect = QRectF(
                -self.width / 2,
                self.height / 2 - water_h,
                self.width,
                water_h
            )
            painter.setBrush(self.brush_water)
            painter.drawRect(water_rect)

        painter.restore()

        # 边框
        painter.setPen(self.pen)
        painter.setBrush(Qt.BrushStyle.NoBrush)
        painter.drawPath(path)

        # 文字
        painter.setPen(self.text_color)
        font_id = QFont("Arial", 9, QFont.Weight.Bold)
        font_val = QFont("Arial", 8)

        painter.setFont(font_id)
        rect_top = QRectF(rect.x(), rect.y() + 5, rect.width(), rect.height() / 2)
        painter.drawText(rect_top, Qt.AlignmentFlag.AlignHCenter | Qt.AlignmentFlag.AlignTop, self.device_id)

        painter.setFont(font_val)
        val_str = f"{self.current_level:.2f}"
        rect_bottom = QRectF(rect.x(), rect.y() + rect.height() / 2, rect.width(), rect.height() / 2 - 5)
        painter.drawText(rect_bottom, Qt.AlignmentFlag.AlignHCenter | Qt.AlignmentFlag.AlignBottom, val_str)


class LinkItem(QGraphicsPathItem):
    """
    表示连接两个设备的连线
    【恢复版本】使用第一版的简单灰色线条 + 白底黑字标签
    """

    def __init__(self, start_item: NodeItem, end_item: NodeItem, flow_rate: float = 0.0):
        super().__init__()
        self.start_item = start_item
        self.end_item = end_item
        self.flow_rate = flow_rate

        # 经典灰色线条
        self.setPen(QPen(QColor(120, 120, 120), 2, Qt.PenStyle.SolidLine))
        self.setZValue(-1)
        self.update_position()

    def update_position(self):
        start_pos = self.start_item.scenePos()
        end_pos = self.end_item.scenePos()

        path = QPainterPath()
        path.moveTo(start_pos)

        ctrl_x = (start_pos.x() + end_pos.x()) / 2
        path.cubicTo(
            QPointF(ctrl_x, start_pos.y()),
            QPointF(ctrl_x, end_pos.y()),
            end_pos
        )
        self.setPath(path)

    def paint(self, painter: QPainter, option, widget):
        super().paint(painter, option, widget)

        path = self.path()
        if path.elementCount() < 1: return

        # 1. 绘制箭头
        end_pos = path.pointAtPercent(1.0)
        ctrl_pos = path.pointAtPercent(0.95)
        angle = math.atan2(end_pos.y() - ctrl_pos.y(), end_pos.x() - ctrl_pos.x())

        arrow_size = 10
        arrow_p1 = end_pos - QPointF(math.cos(angle + math.pi / 6) * arrow_size,
                                     math.sin(angle + math.pi / 6) * arrow_size)
        arrow_p2 = end_pos - QPointF(math.cos(angle - math.pi / 6) * arrow_size,
                                     math.sin(angle - math.pi / 6) * arrow_size)

        arrow_poly = QPolygonF([end_pos, arrow_p1, arrow_p2])
        painter.setBrush(QColor(120, 120, 120))
        painter.setPen(Qt.PenStyle.NoPen)
        painter.drawPolygon(arrow_poly)

        # 2. 绘制流速文字 (恢复为白底半透明方框 + 黑字)
        # 即使流速为 0 也显示，保持第一版的逻辑
        mid_pos = path.pointAtPercent(0.5)
        text = f"{self.flow_rate} m³/s"
        if self.flow_rate < 0.001:
            text = "0 m³/s"

        painter.setFont(QFont("Arial", 8))
        fm = painter.fontMetrics()
        w = fm.horizontalAdvance(text)
        h = fm.height()

        # 绘制文字背景(半透明白)，防止文字和线条重叠看不清
        bg_rect = QRectF(mid_pos.x() - w / 2 - 2, mid_pos.y() - h / 2, w + 4, h)
        painter.setBrush(QColor(255, 255, 255, 200))
        painter.setPen(Qt.PenStyle.NoPen)
        painter.drawRoundedRect(bg_rect, 3, 3)

        # 绘制文字 (深灰色)
        painter.setPen(QColor(50, 50, 50))
        painter.drawText(bg_rect, Qt.AlignmentFlag.AlignCenter, text)


class DeviceTopologyWidget(QGraphicsView):
    """
    TBB 页面：显示设备连接拓扑图 + 实时动画
    """

    def __init__(self, parent=None):
        super().__init__(parent)
        self.scene = QGraphicsScene(self)
        self.setScene(self.scene)
        self.setRenderHint(QPainter.RenderHint.Antialiasing)
        self.setDragMode(QGraphicsView.DragMode.ScrollHandDrag)
        self.setBackgroundBrush(QBrush(QColor(240, 240, 245)))

        self.nodes: Dict[str, NodeItem] = {}
        self.links: List[LinkItem] = []

    def clear_graph(self):
        self.scene.clear()
        self.nodes.clear()
        self.links.clear()

    def update_graph(self, device_ids: Set[str], links_data: List[Dict]):
        """根据 ID 和 连接规则重绘整个图"""
        self.clear_graph()
        if not device_ids: return

        # 1. 筛选有效连接并提取流速
        valid_links = []
        for link in links_data:
            u, v = link.get("from"), link.get("to")
            rate = link.get("flow_rate", 0.0)  # 获取流速
            if u in device_ids and v in device_ids:
                valid_links.append((u, v, rate))

        # 2. 自动布局 (分层)
        active_nodes = set(device_ids)
        adj = {u: [] for u in active_nodes}
        in_degree = {u: 0 for u in active_nodes}

        for u, v, _ in valid_links:
            adj[u].append(v)
            in_degree[v] = in_degree.get(v, 0) + 1

        levels = {}
        queue = [u for u in active_nodes if in_degree[u] == 0]
        if not queue and active_nodes: queue = [next(iter(active_nodes))]

        lvl = 0
        while queue:
            next_q = []
            for u in queue:
                if u in levels: continue
                levels[u] = lvl
                for v in adj[u]:
                    in_degree[v] -= 1
                    if in_degree[v] <= 0: next_q.append(v)
            queue = next_q
            lvl += 1

        for u in active_nodes:
            if u not in levels: levels[u] = lvl

        # 3. 创建节点
        level_groups = {}
        for u, l in levels.items():
            level_groups.setdefault(l, []).append(u)

        node_w, node_h = 120, 70
        x_gap, y_gap = 220, 120

        for l in sorted(level_groups.keys()):
            group = sorted(level_groups[l])
            start_y = -(len(group) - 1) * y_gap / 2
            for i, uid in enumerate(group):
                x = l * x_gap
                y = start_y + i * y_gap
                node = NodeItem(uid, x, y, node_w, node_h)
                self.scene.addItem(node)
                self.nodes[uid] = node

        # 4. 创建连线 (传入流速)
        for u, v, rate in valid_links:
            if u in self.nodes and v in self.nodes:
                link = LinkItem(self.nodes[u], self.nodes[v], flow_rate=rate)
                self.scene.addItem(link)
                self.links.append(link)

        self.scene.changed.connect(self._on_scene_changed)
        self.fit_view()

    def update_levels(self, node_data_map: Dict[str, Tuple[float, float]]):
        for uid, (lvl, cap) in node_data_map.items():
            if uid in self.nodes:
                self.nodes[uid].update_data(lvl, cap)

    def _on_scene_changed(self, region):
        for link in self.links: link.update_position()

    def fit_view(self):
        rect = self.scene.itemsBoundingRect()
        self.scene.setSceneRect(rect.adjusted(-50, -50, 50, 50))
        self.fitInView(self.scene.sceneRect(), Qt.AspectRatioMode.KeepAspectRatio)

    def wheelEvent(self, event):
        if event.angleDelta().y() > 0:
            self.scale(1.1, 1.1)
        else:
            self.scale(0.9, 0.9)


# ============================ DataFrame → Table model ============================

class DataFrameModel(QAbstractTableModel):
    def __init__(self, df: Optional[pd.DataFrame] = None, parent=None):
        super().__init__(parent)
        self._df = df if df is not None else pd.DataFrame()

    def set_dataframe(self, df: pd.DataFrame):
        self.beginResetModel()
        self._df = df.copy()
        self.endResetModel()

    def rowCount(self, parent: QModelIndex = QModelIndex()) -> int:
        if parent.isValid(): return 0
        return len(self._df.index)

    def columnCount(self, parent: QModelIndex = QModelIndex()) -> int:
        if parent.isValid(): return 0
        return len(self._df.columns)

    def data(self, index: QModelIndex, role: int = Qt.ItemDataRole.DisplayRole):
        if not index.isValid(): return None
        if role == Qt.ItemDataRole.DisplayRole:
            value = self._df.iat[index.row(), index.column()]
            return "" if pd.isna(value) else str(value)
        return None

    def headerData(self, section: int, orientation: Qt.Orientation, role: int = Qt.ItemDataRole.DisplayRole):
        if role != Qt.ItemDataRole.DisplayRole: return None
        if orientation == Qt.Orientation.Horizontal:
            try:
                return str(self._df.columns[section])
            except (IndexError,):
                return None
        else:
            return str(section + 1)


# ============================ Plot widget ============================

class TankAnimationWidget(pg.PlotWidget):
    def __init__(self, parent=None):
        super().__init__(parent)
        self.setBackground("w")
        self.showGrid(x=True, y=True, alpha=0.3)

        self._bar_item = None
        self._min_lines: list = []
        self._max_lines: list = []
        self._value_texts: list = []

        self.tank_ids: list[str] = []
        self.current_frame: Optional[FrameData] = None

        ax = self.getAxis("bottom")
        ax.setLabel("Tank ID")
        self.getAxis("left").setLabel("Tank Level (m³)")

    def set_tank_ids(self, tank_ids):
        self.tank_ids = list(tank_ids)
        n = len(self.tank_ids)
        if n == 0:
            self.getAxis("bottom").setTicks([])
            return

        max_labels = 20
        step = 1 if n <= max_labels else int(np.ceil(n / max_labels))
        ticks = [(i, self.tank_ids[i]) for i in range(0, n, step)]
        self.getAxis("bottom").setTicks([ticks])

    def set_frame(self, frame: FrameData):
        self.current_frame = frame
        self.clear()
        self._value_texts = []

        n = len(frame.levels)
        if n == 0: return

        x = np.arange(n)
        target_visible = 20
        bar_width = target_visible * 0.8 / n
        bar_width = max(0.2, min(0.8, bar_width))

        bar_item = pg.BarGraphItem(
            x=x, height=frame.levels, width=bar_width,
            brush=(100, 150, 250), pen=(50, 50, 150),
        )
        self.addItem(bar_item)
        self._bar_item = bar_item

        self._min_lines = []
        self._max_lines = []
        for i in range(n):
            if frame.min_levels[i] is not None:
                y = frame.min_levels[i]
                line = pg.PlotDataItem(
                    x=[i - bar_width / 2, i + bar_width / 2], y=[y, y],
                    pen=pg.mkPen(color=(0, 180, 0), width=2, style=Qt.PenStyle.DashLine),
                )
                self.addItem(line)
                self._min_lines.append(line)

            if frame.max_levels[i] is not None:
                y = frame.max_levels[i]
                line = pg.PlotDataItem(
                    x=[i - bar_width / 2, i + bar_width / 2], y=[y, y],
                    pen=pg.mkPen(color=(220, 140, 0), width=2, style=Qt.PenStyle.DashLine),
                )
                self.addItem(line)
                self._max_lines.append(line)

        offset = frame.capacity * 0.02 if frame.capacity else 0.05
        for i, level in enumerate(frame.levels):
            text = f"{level:.2f}"
            text_item = pg.TextItem(
                html=f'<div style="text-align:center; color:black; font-size:10pt;">{text}</div>',
                anchor=(0.5, 1.0),
            )
            text_item.setPos(i, level + offset)
            self.addItem(text_item)
            self._value_texts.append(text_item)

    def apply_auto_range(self):
        if self.current_frame is None: return
        n = len(self.current_frame.levels)
        if n == 0: return
        self.setXRange(-0.5, n - 0.5, padding=0.02)
        self.setYRange(0, self.current_frame.capacity * 1.1)


# ============================ Main Window ============================

class MainWindow(QMainWindow):
    def __init__(self):
        super().__init__()
        self.setWindowTitle("IndusSim Tank Dashboard (PyQt Animation)")

        self.data: Optional[TankAnimationData] = None
        self.current_index: int = 0
        self.start_index: int = 0
        self.end_index: int = 0

        self.csv_df: Optional[pd.DataFrame] = None
        self.csv_model = DataFrameModel()

        self.selected_device_ids: Optional[list[str]] = None

        self.timer = QTimer(self)
        self.timer.timeout.connect(self._on_timer)

        # 线程占位
        self.loader_thread: Optional[CsvLoaderThread] = None

        central = QWidget()
        self.setCentralWidget(central)
        root_layout = QHBoxLayout(central)

        # ===== 左侧 Sidebar =====
        self.sidebar = QWidget()
        sidebar_layout = QVBoxLayout(self.sidebar)
        sidebar_layout.setContentsMargins(8, 8, 8, 8)
        sidebar_layout.setSpacing(10)

        # 1. Simulation Output
        (
            file_group,
            self.btn_open_csv,
            self.label_csv,
            self.btn_open_json,
            self.label_json
        ) = create_file_group(
            self,
            self.open_csv,
            self.open_json
        )
        sidebar_layout.addWidget(file_group)

        # 2. Playback Settings
        playback_group, playback_widgets = create_playback_group(
            self,
            on_play=self.play,
            on_pause=self.pause,
            on_step=self.step_once,
            on_reset=self.reset,
        )
        sidebar_layout.addWidget(playback_group)

        # ===== 录帧（Record Frames）=====
        self.recording = False
        self.record_frame_idx = 0
        self.record_dir: Optional[Path] = None

        record_group = QGroupBox("7. Record Frames", self)
        rg = QVBoxLayout(record_group)

        self.btn_record_start = QPushButton("⏺ Start Recording", record_group)
        self.btn_record_stop = QPushButton("⏹ Stop Recording", record_group)
        self.btn_record_stop.setEnabled(False)

        self.label_record = QLabel("Not recording.", record_group)
        self.label_record.setWordWrap(True)

        self.btn_record_start.clicked.connect(self.start_recording)
        self.btn_record_stop.clicked.connect(self.stop_recording)

        rg.addWidget(self.btn_record_start)
        rg.addWidget(self.btn_record_stop)
        rg.addWidget(self.label_record)

        sidebar_layout.addWidget(record_group)


        self.mode_combo = playback_widgets["mode_combo"]
        self.spin_interval = playback_widgets["spin_interval"]
        self.spin_max_frames = playback_widgets["spin_max_frames"]
        self.spin_step = playback_widgets["spin_step"]
        self.btn_play = playback_widgets["btn_play"]
        self.btn_pause = playback_widgets["btn_pause"]
        self.btn_step = playback_widgets["btn_step"]
        self.btn_reset = playback_widgets["btn_reset"]

        # 3. Time / Frame Filter
        (time_group, self.edit_start, self.slider_end, self.label_time_range) = create_time_filter_group(
            self,
            on_start_text_apply=self.on_start_text_apply,
            on_end_changed=self.on_end_slider_changed,
        )
        sidebar_layout.addWidget(time_group)

        # 4. Device Filter
        device_group = QGroupBox("5. Device Filter (tank_id)", self)
        dev_layout = QVBoxLayout(device_group)
        dev_layout.addWidget(QLabel("Select device_id(s):", self))
        self.list_device_ids = QListWidget(self)
        self.list_device_ids.setSelectionMode(QAbstractItemView.SelectionMode.MultiSelection)
        self.list_device_ids.itemSelectionChanged.connect(self.on_device_filter_changed)
        dev_layout.addWidget(self.list_device_ids)
        sidebar_layout.addWidget(device_group)

        # 5. Table Filters
        table_filter_group = QGroupBox("6. Table Filters", self)
        tf_layout = QVBoxLayout(table_filter_group)
        row_device_type = QHBoxLayout()
        row_device_type.addWidget(QLabel("device_type:", self))
        self.combo_device_type = QComboBox(self)
        self.combo_device_type.addItem("All")
        self.combo_device_type.currentIndexChanged.connect(self.on_device_filter_changed_table_only)
        row_device_type.addWidget(self.combo_device_type)
        row_device_type.addStretch()
        tf_layout.addLayout(row_device_type)
        sidebar_layout.addWidget(table_filter_group)

        # 6. Info
        info_group, self.label_status, self.label_summary = create_info_group(self)
        sidebar_layout.addWidget(info_group)
        sidebar_layout.addStretch()

        # ===== 右侧：Tabs =====
        right_panel = QWidget()
        right_layout = QVBoxLayout(right_panel)
        right_layout.setContentsMargins(0, 0, 0, 0)

        self.tabs = QTabWidget()

        # Tab 1: Animation
        self.anim_widget = TankAnimationWidget()
        self.tabs.addTab(self.anim_widget, "Animation")

        # Tab 2: CSV Table
        self.table_view = QTableView()
        self.table_view.setSortingEnabled(True)
        self.table_view.setModel(self.csv_model)
        self.tabs.addTab(self.table_view, "Table")

        # Tab 3: TBB (Device Topology)
        self.tbb_page = DeviceTopologyWidget()
        self.tabs.addTab(self.tbb_page, "TBB (Topology)")

        right_layout.addWidget(self.tabs)

        splitter = QSplitter(Qt.Orientation.Horizontal)
        splitter.addWidget(self.sidebar)
        splitter.addWidget(right_panel)
        splitter.setStretchFactor(0, 0)
        splitter.setStretchFactor(1, 1)
        splitter.setSizes([320, 1000])
        root_layout.addWidget(splitter)

    # ----------------------------------------------------------------------
    # 功能函数
    # ----------------------------------------------------------------------

    def open_json(self):
        """加载 JSON 并更新 TBB 拓扑图"""
        if not self.data or not self.data.tank_ids:
            QMessageBox.warning(self, "Warning", "Please load a CSV file first to get Device IDs!")
            return

        from IndusSim.common.paths import PULP_BASE_DIR
        input_dir = os.path.join(PULP_BASE_DIR, "input")

        path, _ = QFileDialog.getOpenFileName(
            self, "Select JSON File (links config)", input_dir, "JSON Files (*.json);;All Files (*)"
        )
        if not path: return

        try:
            with open(path, 'r', encoding='utf-8') as f:
                json_data = json.load(f)

            links = []
            if isinstance(json_data, dict) and "links" in json_data:
                links = json_data["links"]
            elif isinstance(json_data, list):
                links = json_data
            else:
                raise ValueError("JSON does not contain 'links' list.")

            csv_device_ids = set(self.data.tank_ids)

            # 更新拓扑结构
            self.tbb_page.update_graph(csv_device_ids, links)

            # 更新一次液位显示(显示第0帧)
            if len(self.data.frames) > 0:
                self._sync_topology_data(self.data.frames[self.current_index])

            self.label_json.setText(f"Loaded: {os.path.basename(path)}")
            self.tabs.setCurrentWidget(self.tbb_page)

        except Exception as e:
            QMessageBox.critical(self, "Error", f"Failed to load JSON:\n{str(e)}")

    def open_csv(self):
        """
        [多线程版] 加载 CSV
        """
        from IndusSim.common.paths import PULP_BASE_DIR
        output_dir = os.path.join(PULP_BASE_DIR, "output")
        path, _ = QFileDialog.getOpenFileName(self, "Select CSV", output_dir, "CSV (*.csv)")
        if not path: return

        # 1. 创建进度对话框
        self.progress_dlg = QProgressDialog("Loading CSV...", None, 0, 100, self)
        self.progress_dlg.setWindowTitle("Loading tank_recorder CSV")
        self.progress_dlg.setCancelButton(None)  # 不允许取消
        self.progress_dlg.setAutoClose(False)
        self.progress_dlg.setAutoReset(False)
        self.progress_dlg.setMinimumDuration(0)
        self.progress_dlg.setModal(True)  # 模态窗口，阻塞用户操作
        self.progress_dlg.show()

        # 2. 准备参数
        max_frames = self.spin_max_frames.value() or None

        # 3. 创建并启动线程
        self.loader_thread = CsvLoaderThread(path, max_frames)
        self.loader_thread.progress_signal.connect(self._on_csv_progress)
        self.loader_thread.finished_signal.connect(self._on_csv_finished)
        self.loader_thread.error_signal.connect(self._on_csv_error)

        # 存储 path 用于最后显示文件名
        self._temp_loading_path = path

        self.loader_thread.start()

    def _on_csv_progress(self, curr, tot, msg):
        """线程回调：更新进度条"""
        if not self.progress_dlg: return

        self.progress_dlg.setLabelText(msg)
        if tot > 0:
            if self.progress_dlg.maximum() != tot:
                self.progress_dlg.setRange(0, tot)
            self.progress_dlg.setValue(curr)
        else:
            # 不确定进度的模式
            self.progress_dlg.setRange(0, 0)

    def _on_csv_finished(self, anim_data, df):
        """线程回调：加载完成"""
        self.progress_dlg.close()
        self.progress_dlg = None
        self.loader_thread = None

        self.data = anim_data
        self.csv_df = df
        path = self._temp_loading_path

        # 初始化播放器状态
        self.current_index = 0
        total = len(self.data.frames)
        self.start_index = 0
        self.end_index = total - 1

        self.anim_widget.set_tank_ids(self.data.tank_ids)
        self._update_frame()
        self.anim_widget.apply_auto_range()

        self.slider_end.setRange(0, self.end_index)
        self.slider_end.setValue(self.end_index)
        self.slider_end.setEnabled(True)
        self.label_csv.setText(f"Loaded: {Path(path).name}")

        # 更新过滤器
        self._update_filters_from_df(df)

        # Reset Topology if loaded
        if hasattr(self, 'tbb_page'):
            self.tbb_page.clear_graph()
            self.tbb_page.scene.addText("Please load JSON to see topology.")

        QMessageBox.information(self, "Success", "CSV loaded successfully!")

    def _on_csv_error(self, err_msg):
        """线程回调：发生错误"""
        if self.progress_dlg:
            self.progress_dlg.close()
            self.progress_dlg = None
        self.loader_thread = None

        self.label_status.setText(f"Error: {err_msg}")
        QMessageBox.critical(self, "Load Error", f"Failed to load CSV:\n{err_msg}")

        # 清理状态
        self.data = None
        self.csv_df = None
        self.csv_model.set_dataframe(pd.DataFrame())
        self.table_view.setModel(self.csv_model)

    def _update_filters_from_df(self, df):
        # Update combo box
        self.combo_device_type.blockSignals(True)
        self.combo_device_type.clear()
        self.combo_device_type.addItem("All")
        if "device_type" in df.columns:
            for t in sorted(df["device_type"].dropna().unique()):
                self.combo_device_type.addItem(str(t))
        self.combo_device_type.blockSignals(False)

        # Update list widget
        self.list_device_ids.blockSignals(True)
        self.list_device_ids.clear()
        ids = sorted(df["tank_id"].dropna().astype(str).unique()) if "tank_id" in df.columns else self.data.tank_ids
        for dev in ids:
            item = QListWidgetItem(dev, self.list_device_ids)
            item.setSelected(True)
            self.list_device_ids.addItem(item)
        self.list_device_ids.blockSignals(False)
        self.selected_device_ids = ids

    def on_start_text_apply(self):
        if not self.data: return
        try:
            parts = [int(x) for x in self.edit_start.text().strip().split(":")]
            sec = sum(x * 60 ** (len(parts) - 1 - i) for i, x in enumerate(parts))
        except:
            return

        best_i = min(range(len(self.data.frames)), key=lambda i: abs(float(self.data.frames[i].sim_time) - sec))
        self.start_index = best_i
        self.current_index = best_i
        self._update_frame()
        self._apply_table_filter()

    def on_end_slider_changed(self, value):
        self.end_index = value
        if self.current_index > value: self.current_index = value
        self._update_frame()
        self._apply_table_filter()

    def on_device_filter_changed(self):
        sel = [i.text() for i in self.list_device_ids.selectedItems()]
        self.selected_device_ids = sel if sel else None
        self._update_frame()
        self._apply_table_filter()

    def on_device_filter_changed_table_only(self, idx):
        self._apply_table_filter()

    def play(self):
        if self.data:
            self.mode_combo.setCurrentText("Autoplay")
            self.timer.start(self.spin_interval.value())

    def pause(self):
        self.timer.stop()

    def reset(self):
        self.timer.stop()
        self.current_index = self.start_index
        self._update_frame()

    def step_once(self):
        if self.data:
            self.current_index = min(self.current_index + self.spin_step.value(), self.end_index)
            self._update_frame()

    def _on_timer(self):
        if not self.data:
            self.timer.stop()
            return
        self.current_index += 1
        if self.current_index > self.end_index:
            self.timer.stop()
            self.current_index = self.end_index
        self._update_frame()

    def _apply_table_filter(self):
        if self.csv_df is None: return
        df = self.csv_df
        mask = pd.Series(True, index=df.index)

        dtype = self.combo_device_type.currentText()
        if dtype != "All" and "device_type" in df.columns:
            mask &= (df["device_type"] == dtype)

        if self.selected_device_ids and "tank_id" in df.columns:
            mask &= df["tank_id"].astype(str).isin(self.selected_device_ids)

        if self.data:
            s_time = float(self.data.frames[self.start_index].sim_time)
            e_time = float(self.data.frames[self.end_index].sim_time)
            if "sim_time" in df.columns:
                mask &= (df["sim_time"] >= s_time) & (df["sim_time"] <= e_time)

        self.csv_model.set_dataframe(df[mask].reset_index(drop=True))

    def _update_frame(self):
        """核心更新函数：同时更新 Animation Bar 和 Topology Graph"""
        if not self.data: return
        base_frame = self.data.frames[self.current_index]

        # 1. 更新 Animation Tab
        indices = [i for i, t in enumerate(self.data.tank_ids) if
                   not self.selected_device_ids or t in self.selected_device_ids]
        if indices:
            class F:
                pass

            f = F()
            f.levels = [base_frame.levels[i] for i in indices]
            f.min_levels = [base_frame.min_levels[i] for i in indices]
            f.max_levels = [base_frame.max_levels[i] for i in indices]
            f.capacity = base_frame.capacity
            self.anim_widget.set_tank_ids([self.data.tank_ids[i] for i in indices])
            self.anim_widget.set_frame(f)
        else:
            self.anim_widget.clear()

        # 2. 更新 Topology Tab
        self._sync_topology_data(base_frame)

        ts = base_frame.timestamp_str if base_frame.timestamp_str else f"{base_frame.sim_time:.2f}s"
        self.label_status.setText(f"Frame {self.current_index + 1}/{len(self.data.frames)} | {ts}")
        self._update_summary()
        self._update_time_range_label()
        self._capture_frame()


    def _sync_topology_data(self, frame: FrameData):
        if not hasattr(self, 'tbb_page'): return

        topo_data = {}
        for i, tid in enumerate(self.data.tank_ids):
            level = frame.levels[i]
            max_ref = 10.0
            if frame.max_levels[i] is not None:
                max_ref = frame.max_levels[i]
            elif frame.capacity > 0:
                max_ref = frame.capacity

            topo_data[tid] = (level, max_ref)

        self.tbb_page.update_levels(topo_data)

    def _update_summary(self):
        if not self.data: return
        self.label_summary.setText(f"Frames: {len(self.data.frames)} | Tanks: {len(self.data.tank_ids)}")

    def _update_time_range_label(self):
        if not self.data: return
        s = self.data.frames[self.start_index].sim_time
        e = self.data.frames[self.end_index].sim_time
        self.label_time_range.setText(f"Range: [{s:.1f}s → {e:.1f}s]")

    def _sec_to_hms(self, sec):
        return f"{int(sec) // 3600:02d}:{(int(sec) % 3600) // 60:02d}:{int(sec) % 60:02d}"

    def start_recording(self):
        # 输出目录：和脚本同级 / demo_frames_YYYYmmdd_HHMMSS
        ts = datetime.datetime.now().strftime("%Y%m%d_%H%M%S")
        self.record_dir = Path.cwd() / f"demo_frames_{ts}"
        self.record_dir.mkdir(parents=True, exist_ok=True)

        self.recording = True
        self.record_frame_idx = 0
        self.btn_record_start.setEnabled(False)
        self.btn_record_stop.setEnabled(True)
        self.label_record.setText(f"Recording to: {self.record_dir}")

        # 立即抓一帧（可选）
        self._capture_frame()

    def stop_recording(self):
        self.recording = False
        self.btn_record_start.setEnabled(True)
        self.btn_record_stop.setEnabled(False)
        if self.record_dir:
            self.label_record.setText(f"Stopped. Frames saved in: {self.record_dir}")
        else:
            self.label_record.setText("Stopped.")

    def _capture_frame(self):
        if not self.recording or not self.record_dir:
            return

        # 抓整个窗口（包含 tabs / sidebar / topology / pyqtgraph）
        pm = self.grab()
        fname = self.record_dir / f"frame_{self.record_frame_idx:05d}.png"
        pm.save(str(fname))
        self.record_frame_idx += 1


def main():
    app = QApplication(sys.argv)
    win = MainWindow()
    win.showMaximized()
    sys.exit(app.exec())


if __name__ == "__main__":
    main()
