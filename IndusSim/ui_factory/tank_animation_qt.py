from __future__ import annotations

import os
import sys
from pathlib import Path
from typing import Optional

import numpy as np
import pandas as pd
import pyqtgraph as pg
from PyQt6.QtCore import Qt, QTimer, QAbstractTableModel, QModelIndex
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
    QProgressDialog, QSlider, QLineEdit,
)

from IndusSim.ui_factory.qt_factory import create_time_filter_group_new
from animation_data import TankAnimationData, FrameData
from qt_factory import (
    create_file_group,
    create_playback_group,
    create_time_filter_group,
    create_info_group,
)


# ============================ DataFrame → Table model ============================

class DataFrameModel(QAbstractTableModel):
    """
    Read-only pandas.DataFrame → Qt model (PyQt6-compatible)
    """

    def __init__(self, df: Optional[pd.DataFrame] = None, parent=None):
        super().__init__(parent)
        self._df = df if df is not None else pd.DataFrame()

    def set_dataframe(self, df: pd.DataFrame):
        self.beginResetModel()
        self._df = df.copy()
        self.endResetModel()

    def rowCount(self, parent: QModelIndex = QModelIndex()) -> int:  # type: ignore[override]
        if parent.isValid():
            return 0
        return len(self._df.index)

    def columnCount(self, parent: QModelIndex = QModelIndex()) -> int:  # type: ignore[override]
        if parent.isValid():
            return 0
        return len(self._df.columns)

    def data(self, index: QModelIndex, role: int = Qt.ItemDataRole.DisplayRole):  # type: ignore[override]
        if not index.isValid():
            return None
        if role == Qt.ItemDataRole.DisplayRole:
            value = self._df.iat[index.row(), index.column()]
            return "" if pd.isna(value) else str(value)
        return None

    def headerData(  # type: ignore[override]
        self,
        section: int,
        orientation: Qt.Orientation,
        role: int = Qt.ItemDataRole.DisplayRole,
    ):
        if role != Qt.ItemDataRole.DisplayRole:
            return None

        if orientation == Qt.Orientation.Horizontal:
            try:
                return str(self._df.columns[section])
            except (IndexError, ):
                return None
        else:
            # 行号从 1 开始
            return str(section + 1)


# ============================ Plot widget ============================

class TankAnimationWidget(pg.PlotWidget):
    """
    使用 pyqtgraph 画柱状图 + min/max 线，并提供 set_frame() 接口。
    """

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setBackground("w")
        self.showGrid(x=True, y=True, alpha=0.3)

        self._bar_item = None
        self._min_lines: list = []
        self._max_lines: list = []
        self._value_texts: list = []  # 每个柱子的数值标签

        self.tank_ids: list[str] = []
        self.current_frame: Optional[FrameData] = None

        ax = self.getAxis("bottom")
        ax.setLabel("Tank ID")
        self.getAxis("left").setLabel("Tank Level (m³)")

    def set_tank_ids(self, tank_ids):
        """
        设置 tank_id，并自适应缩减 x 轴标签数量（防止太多 tank 名挤在一起）
        """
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
        """
        更新到某一帧：重画柱子、min/max 线和数值标签。
        不在这里强制设置 X/Y 范围，以免覆盖用户的缩放。
        """
        self.current_frame = frame
        self.clear()
        self._value_texts = []

        n = len(frame.levels)
        if n == 0:
            return

        x = np.arange(n)

        # 自适应柱宽：更多 tank -> 柱子变窄
        target_visible = 20
        bar_width = target_visible * 0.8 / n
        bar_width = max(0.2, min(0.8, bar_width))

        bar_item = pg.BarGraphItem(
            x=x,
            height=frame.levels,
            width=bar_width,
            brush=(100, 150, 250),
            pen=(50, 50, 150),
        )
        self.addItem(bar_item)
        self._bar_item = bar_item

        self._min_lines = []
        self._max_lines = []
        for i in range(n):
            if frame.min_levels[i] is not None:
                y = frame.min_levels[i]
                line = pg.PlotDataItem(
                    x=[i - bar_width / 2, i + bar_width / 2],
                    y=[y, y],
                    pen=pg.mkPen(color=(0, 180, 0), width=2, style=Qt.PenStyle.DashLine),
                )
                self.addItem(line)
                self._min_lines.append(line)

            if frame.max_levels[i] is not None:
                y = frame.max_levels[i]
                line = pg.PlotDataItem(
                    x=[i - bar_width / 2, i + bar_width / 2],
                    y=[y, y],
                    pen=pg.mkPen(color=(220, 140, 0), width=2, style=Qt.PenStyle.DashLine),
                )
                self.addItem(line)
                self._max_lines.append(line)

        # 数值标签：在每个柱子顶部显示 tank level
        offset = frame.capacity * 0.02 if frame.capacity else 0.05

        for i, level in enumerate(frame.levels):
            text = f"{level:.2f}"
            text_item = pg.TextItem(
                html=f'<div style="text-align:center; color:black; font-size:10pt;">{text}</div>',
                anchor=(0.5, 1.0),  # 文本底部中心对齐到点
            )
            # 如需文本不随缩放变化，可打开下一行：
            # text_item.setFlag(text_item.ItemIgnoresTransformations, True)

            text_item.setPos(i, level + offset)
            self.addItem(text_item)
            self._value_texts.append(text_item)

    def apply_auto_range(self):
        """
        根据当前帧自动设置 X/Y 范围。
        只在 open_csv / reset 时调用，不在每一帧调用。
        """
        if self.current_frame is None:
            return
        n = len(self.current_frame.levels)
        if n == 0:
            return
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

        self.csv_df: Optional[pd.DataFrame] = None  # full CSV
        self.csv_model = DataFrameModel()

        # 设备过滤（多个 tank_id）
        self.selected_device_ids: Optional[list[str]] = None

        self.timer = QTimer(self)
        self.timer.timeout.connect(self._on_timer)

        central = QWidget()
        self.setCentralWidget(central)
        root_layout = QHBoxLayout(central)

        # ===== 左侧 Sidebar =====
        self.sidebar = QWidget()
        sidebar_layout = QVBoxLayout(self.sidebar)
        sidebar_layout.setContentsMargins(8, 8, 8, 8)
        sidebar_layout.setSpacing(10)

        # 1. Simulation Output
        file_group, self.btn_open, self.label_file = create_file_group(
            self, self.open_csv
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

        self.mode_combo = playback_widgets["mode_combo"]
        self.spin_interval = playback_widgets["spin_interval"]
        self.spin_max_frames = playback_widgets["spin_max_frames"]
        self.spin_step = playback_widgets["spin_step"]
        self.btn_play = playback_widgets["btn_play"]
        self.btn_pause = playback_widgets["btn_pause"]
        self.btn_step = playback_widgets["btn_step"]
        self.btn_reset = playback_widgets["btn_reset"]

        # 3. Time / Frame Filter
        (time_group, self.edit_start, self.slider_end, self.label_time_range) = create_time_filter_group_new(
            self,
            on_start_text_apply=self.on_start_text_apply,
            on_end_changed=self.on_end_slider_changed,
        )

        sidebar_layout.addWidget(time_group)

        # 4. Device Filter (multiple tank_id)
        device_group = QGroupBox("5. Device Filter (tank_id)", self)
        dev_layout = QVBoxLayout(device_group)
        dev_layout.addWidget(QLabel("Select device_id(s):", self))

        self.list_device_ids = QListWidget(self)
        self.list_device_ids.setSelectionMode(
            QAbstractItemView.SelectionMode.MultiSelection
        )
        self.list_device_ids.itemSelectionChanged.connect(
            self.on_device_filter_changed
        )
        dev_layout.addWidget(self.list_device_ids)
        sidebar_layout.addWidget(device_group)

        # 5. Table Filters (device_type)
        table_filter_group = QGroupBox("6. Table Filters", self)
        tf_layout = QVBoxLayout(table_filter_group)

        row_device_type = QHBoxLayout()
        row_device_type.addWidget(QLabel("device_type:", self))
        self.combo_device_type = QComboBox(self)
        # 默认 All；真正选项在加载 CSV 时填充
        self.combo_device_type.addItem("All")
        self.combo_device_type.currentIndexChanged.connect(
            self.on_device_filter_changed_table_only
        )
        row_device_type.addWidget(self.combo_device_type)
        row_device_type.addStretch()
        tf_layout.addLayout(row_device_type)

        sidebar_layout.addWidget(table_filter_group)

        # 6. Info
        info_group, self.label_status, self.label_summary = create_info_group(self)
        sidebar_layout.addWidget(info_group)

        sidebar_layout.addStretch()

        # ===== 右侧：Tabs (Animation + Table) =====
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

        right_layout.addWidget(self.tabs)

        # Splitter: left controls + right tabs
        splitter = QSplitter(Qt.Orientation.Horizontal)
        splitter.addWidget(self.sidebar)
        splitter.addWidget(right_panel)
        splitter.setStretchFactor(0, 0)
        splitter.setStretchFactor(1, 1)
        splitter.setSizes([320, 1000])

        root_layout.addWidget(splitter)

    def on_start_text_apply(self):
        if not self.data or len(self.data.frames) == 0:
            return

        text = self.edit_start.text().strip()

        # 支持 "HH:MM:SS" / "MM:SS" / "SS"
        parts = text.split(":")
        try:
            if len(parts) == 3:
                h, m, s = [int(x) for x in parts]
                target_sec = h * 3600 + m * 60 + s
            elif len(parts) == 2:
                m, s = [int(x) for x in parts]
                target_sec = m * 60 + s
            elif len(parts) == 1:
                target_sec = int(parts[0])
            else:
                raise ValueError
        except Exception:
            self.label_status.setText(f"Invalid start time: '{text}' (use HH:MM:SS)")
            return

        # 找到最接近该秒数的 frame（按 sim_time）
        best_i = 0
        best_d = float("inf")
        for i, f in enumerate(self.data.frames):
            d = abs(float(f.sim_time) - float(target_sec))
            if d < best_d:
                best_d = d
                best_i = i

        self.start_index = best_i

        # 保证 start <= end
        if self.start_index > self.end_index:
            self.end_index = self.start_index
            self.slider_end.blockSignals(True)
            self.slider_end.setValue(self.end_index)
            self.slider_end.blockSignals(False)

        self.current_index = self.start_index
        self._update_frame()
        self._apply_table_filter()

    def _sec_to_hms(self, sec: int) -> str:
        sec = int(sec)
        h = sec // 3600
        m = (sec % 3600) // 60
        s = sec % 60
        return f"{h:02d}:{m:02d}:{s:02d}"

    # ---------- 文件加载 ----------
    def open_csv(self):
        from IndusSim.common.paths import PULP_BASE_DIR
        from PyQt6.QtWidgets import QFileDialog  # local import

        output_dir = os.path.join(PULP_BASE_DIR, "output")

        path, _ = QFileDialog.getOpenFileName(
            self,
            "Select tank_recorder_*.csv",
            output_dir,
            "CSV Files (*.csv);;All Files (*)",
        )
        if not path:
            return

        progress = QProgressDialog("Loading CSV...", None, 0, 0, self)
        progress.setWindowTitle("Loading tank_recorder CSV")
        progress.setCancelButton(None)
        progress.setAutoClose(False)
        progress.setAutoReset(False)
        progress.setMinimumDuration(0)
        progress.show()
        QApplication.processEvents()

        def update_progress(current: int, total: int, stage: str):
            if total > 0:
                if progress.maximum() != total:
                    progress.setRange(0, total)
                progress.setValue(current)
            else:
                progress.setRange(0, 0)
            progress.setLabelText(stage)
            QApplication.processEvents()

        try:
            max_frames_val = self.spin_max_frames.value()
            max_frames = None if max_frames_val == 0 else max_frames_val

            # 动画数据
            update_progress(0, 0, "Loading animation frames...")
            self.data = TankAnimationData(
                path,
                max_frames=max_frames,
                progress_callback=update_progress,
            )
            self.current_index = 0

            total = len(self.data.frames)
            self.start_index = 0
            self.end_index = total - 1

            self.anim_widget.set_tank_ids(self.data.tank_ids)
            self._update_frame()
            self.anim_widget.apply_auto_range()


            self.slider_end.setRange(0, total - 1)

            self.slider_end.setValue(self.end_index)

            self.slider_end.setEnabled(True)

            # 更新 max_frames 显示为当前帧数（方便查看）
            if max_frames is None:
                self.spin_max_frames.setMaximum(
                    max(self.spin_max_frames.maximum(), total)
                )
                self.spin_max_frames.setValue(total)

            self.label_file.setText(f"Loaded: {Path(path).name}")

            # 表格数据（整张 CSV）
            update_progress(0, 0, "Loading table data...")
            df = pd.read_csv(path)

            # 预处理 timestamp 列（如果存在）
            if "timestamp" in df.columns:
                df["timestamp_dt"] = pd.to_datetime(
                    df["timestamp"], errors="coerce"
                )

            self.csv_df = df

            # 填充 device_type 过滤选项
            if "device_type" in df.columns:
                types = sorted(df["device_type"].dropna().unique())
                self.combo_device_type.blockSignals(True)
                self.combo_device_type.clear()
                self.combo_device_type.addItem("All")
                for t in types:
                    self.combo_device_type.addItem(str(t))
                self.combo_device_type.blockSignals(False)
            else:
                # 没有 device_type 列，就只保留 All
                self.combo_device_type.blockSignals(True)
                self.combo_device_type.clear()
                self.combo_device_type.addItem("All")
                self.combo_device_type.blockSignals(False)

            # 填充设备（tank_id）多选列表
            self.list_device_ids.blockSignals(True)
            self.list_device_ids.clear()
            device_ids: list[str] = []

            if "tank_id" in df.columns:
                device_ids = sorted(df["tank_id"].dropna().astype(str).unique())
            elif self.data is not None:
                device_ids = list(self.data.tank_ids)

            for dev in device_ids:
                item = QListWidgetItem(dev, self.list_device_ids)
                item.setSelected(True)
                self.list_device_ids.addItem(item)

            self.list_device_ids.blockSignals(False)

            self.selected_device_ids = device_ids if device_ids else None

            # ===== Start filter: use min value but >= 00:00:14 =====
            DEFAULT_START_SEC = 14

            min_sec = int(float(self.data.frames[0].sim_time))
            start_sec = max(min_sec, DEFAULT_START_SEC)

            self.edit_start.setText(self._sec_to_hms(start_sec))
            self.on_start_text_apply()

            # 初次应用过滤并展示表格
            self._apply_table_filter()
            self._update_summary()
            self._update_time_range_label()

            final_max = progress.maximum() if progress.maximum() > 0 else 1
            update_progress(final_max, final_max, "Load complete")
        except Exception as e:
            self.label_status.setText(f"Failed to load CSV: {e}")
            self.data = None
            self.csv_df = None
            self.csv_model.set_dataframe(pd.DataFrame())
            self.table_view.setModel(self.csv_model)
        finally:
            progress.close()

    # ---------- 时间过滤滑块回调 ----------
    def on_start_slider_changed(self, value: int):
        if not self.data:
            return
        if value > self.end_index:
            self.end_index = value
            self.slider_end.blockSignals(True)
            self.slider_end.setValue(value)
            self.slider_end.blockSignals(False)
        self.start_index = value
        self.current_index = self.start_index
        self._update_frame()
        self._apply_table_filter()

    def on_end_slider_changed(self, value: int):
        if not self.data:
            return
        if value < self.start_index:
            self.start_index = value
            self.slider_start.blockSignals(True)
            self.slider_start.setValue(value)
            self.slider_start.blockSignals(False)
        self.end_index = value
        if self.current_index > self.end_index:
            self.current_index = self.end_index
        self._update_frame()
        self._apply_table_filter()

    # ---------- 设备过滤回调 ----------
    def on_device_filter_changed(self):
        """
        Sidebar 设备多选（tank_id）变化：应用到动画 + 表格。
        """
        if self.list_device_ids.count() == 0:
            self.selected_device_ids = None
        else:
            selected = [item.text() for item in self.list_device_ids.selectedItems()]
            # 如果一个都没选，就视为「全选」
            self.selected_device_ids = selected if selected else None

        self._update_frame()
        self._apply_table_filter()

    def on_device_filter_changed_table_only(self, _index: int):
        """
        device_type 下拉变化：只影响表格过滤。
        """
        self._apply_table_filter()

    # ---------- 播放控制 ----------
    def play(self):
        if not self.data:
            return
        if self.mode_combo.currentText() != "Autoplay":
            self.mode_combo.setCurrentText("Autoplay")
        interval = self.spin_interval.value()
        self.timer.start(interval)

    def pause(self):
        if not self.data:
            return
        self.timer.stop()

    def reset(self):
        if not self.data:
            return
        self.timer.stop()
        self.current_index = self.start_index
        self._update_frame()
        self.anim_widget.apply_auto_range()

    def step_once(self):
        if not self.data:
            return
        step = self.spin_step.value()
        self.current_index = min(self.current_index + step, self.end_index)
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

    # ---------- 表格过滤逻辑 ----------
    def _apply_table_filter(self):
        """
        根据：
        - 时间范围（start/end slider）
        - device_type 下拉
        - device_id 多选（tank_id）
        对 self.csv_df 做过滤，并更新 table_view。
        """
        if self.csv_df is None:
            self.csv_model.set_dataframe(pd.DataFrame())
            self.table_view.setModel(self.csv_model)
            return

        df = self.csv_df
        if df.empty:
            self.csv_model.set_dataframe(df)
            self.table_view.setModel(self.csv_model)
            return

        mask = pd.Series(True, index=df.index)

        # device_type 过滤
        dev_type = self.combo_device_type.currentText()
        if dev_type != "All" and "device_type" in df.columns:
            mask &= (df["device_type"] == dev_type)

        # device_id (tank_id) 过滤
        if self.selected_device_ids is not None and "tank_id" in df.columns:
            mask &= df["tank_id"].astype(str).isin(self.selected_device_ids)

        # 时间过滤：优先用 timestamp_dt，其次 sim_time
        if self.data is not None and len(self.data.frames) > 0:
            start_frame = self.data.frames[self.start_index]
            end_frame = self.data.frames[self.end_index]

            # 优先 timestamp_dt（如果存在并且帧有 timestamp_str）
            if (
                "timestamp_dt" in df.columns
                and start_frame.timestamp_str is not None
                and end_frame.timestamp_str is not None
            ):
                start_dt = pd.to_datetime(start_frame.timestamp_str, errors="coerce")
                end_dt = pd.to_datetime(end_frame.timestamp_str, errors="coerce")
                if pd.notna(start_dt) and pd.notna(end_dt):
                    mask &= df["timestamp_dt"].between(start_dt, end_dt)
            elif "sim_time" in df.columns:
                s = float(start_frame.sim_time)
                e = float(end_frame.sim_time)
                mask &= (df["sim_time"] >= s) & (df["sim_time"] <= e)

        df_filtered = df[mask].reset_index(drop=True)
        self.csv_model.set_dataframe(df_filtered)
        self.table_view.setModel(self.csv_model)
        self.table_view.resizeColumnsToContents()

    # ---------- 辅助 ----------
    def _update_summary(self):
        if not self.data:
            self.label_summary.setText("Frames: 0 | Tanks: 0")
            return
        total_frames = len(self.data.frames)
        tank_count = len(self.data.tank_ids)
        rows = self.csv_model.rowCount()
        self.label_summary.setText(
            f"Frames: {total_frames} | Tanks: {tank_count} | "
            f"Table rows (filtered): {rows} | "
            f"Range frames: [{self.start_index + 1} → {self.end_index + 1}]"
        )

    def _update_time_range_label(self):
        if not self.data:
            self.label_time_range.setText("Range: [N/A → N/A]")
            return

        start_frame = self.data.frames[self.start_index]
        end_frame = self.data.frames[self.end_index]

        def ts_of(f: FrameData):
            if f.timestamp_str is not None:
                return f.timestamp_str
            return f"sim={f.sim_time:.2f}s"

        start_ts = ts_of(start_frame)
        end_ts = ts_of(end_frame)
        self.label_time_range.setText(f"Range: [{start_ts} → {end_ts}]")

    # ---------- 更新图像 ----------
    def _update_frame(self):
        if not self.data:
            return

        base_frame = self.data.frames[self.current_index]

        # --- 设备过滤（在这里把 frame 切一下） ---
        if self.selected_device_ids is not None:
            # tank_id 顺序与 TankAnimationData.tank_ids 对齐
            indices = [
                i
                for i, tid in enumerate(self.data.tank_ids)
                if tid in self.selected_device_ids
            ]
        else:
            indices = list(range(len(self.data.tank_ids)))

        if not indices:
            # 没有任何设备被选中 -> 清空图 + 状态提示
            self.anim_widget.clear()
            self.label_status.setText("No device selected.")
            return

        # 构造一个“裁剪版” frame 传给绘图组件
        levels = [base_frame.levels[i] for i in indices]
        min_levels = [base_frame.min_levels[i] for i in indices]
        max_levels = [base_frame.max_levels[i] for i in indices]

        class _FilteredFrame:
            pass

        f = _FilteredFrame()
        f.levels = levels
        f.min_levels = min_levels
        f.max_levels = max_levels
        f.capacity = base_frame.capacity
        f.sim_time = base_frame.sim_time
        f.timestamp_str = base_frame.timestamp_str

        # 对应的 tank_id 列表
        filtered_tank_ids = [self.data.tank_ids[i] for i in indices]
        self.anim_widget.set_tank_ids(filtered_tank_ids)
        self.anim_widget.set_frame(f)  # type: ignore[arg-type]

        # 文本状态
        if base_frame.timestamp_str is not None:
            time_part = f"timestamp={base_frame.timestamp_str}"
        else:
            time_part = f"sim_time={base_frame.sim_time:.2f}s"

        start_frame = self.data.frames[self.start_index]
        end_frame = self.data.frames[self.end_index]

        def ts_of(fr: FrameData):
            if fr.timestamp_str is not None:
                return fr.timestamp_str
            return f"sim={fr.sim_time:.2f}s"

        start_ts = ts_of(start_frame)
        end_ts = ts_of(end_frame)

        dev_part = (
            "All"
            if self.selected_device_ids is None
            else ",".join(self.selected_device_ids)
        )

        progress_text = (
            f"Frame {self.current_index + 1}/{len(self.data.frames)} | "
            f"{time_part} | Range=[{start_ts} → {end_ts}] | "
            f"Devices=[{dev_part}]"
        )
        self.label_status.setText(progress_text)
        self._update_summary()
        self._update_time_range_label()


def main():
    app = QApplication(sys.argv)
    win = MainWindow()
    win.showMaximized()
    sys.exit(app.exec())


if __name__ == "__main__":
    main()
