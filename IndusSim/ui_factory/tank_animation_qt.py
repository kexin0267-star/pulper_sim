# tank_animation_qt.py
from __future__ import annotations

import os
import sys
from pathlib import Path
from typing import Optional

import numpy as np
import pyqtgraph as pg
from PyQt6.QtCore import Qt, QTimer
from PyQt6.QtWidgets import (
    QApplication,
    QMainWindow,
    QWidget,
    QVBoxLayout,
    QHBoxLayout,
    QPushButton,
    QFileDialog,
    QLabel,
    QSpinBox,
    QComboBox,
    QGroupBox,
    QSlider,
)

from animation_data import TankAnimationData, FrameData


class TankAnimationWidget(pg.PlotWidget):
    """
    使用 pyqtgraph 画柱状图 + min/max 线，并提供 set_frame() 接口。
    """

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setBackground("w")
        self.showGrid(x=True, y=True, alpha=0.3)

        self._bar_item = None
        self._min_lines = []
        self._max_lines = []
        self._value_texts = []  # 每个柱子的数值标签

        self.tank_ids = []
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
        if n <= max_labels:
            step = 1
        else:
            step = int(np.ceil(n / max_labels))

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


class MainWindow(QMainWindow):
    def __init__(self):
        super().__init__()
        self.setWindowTitle("Tank Level Bar Animation (PyQt)")

        self.data: Optional[TankAnimationData] = None
        self.current_index: int = 0

        self.start_index: int = 0
        self.end_index: int = 0

        self.timer = QTimer(self)
        self.timer.timeout.connect(self._on_timer)

        central = QWidget()
        self.setCentralWidget(central)
        main_layout = QVBoxLayout(central)

        # ===== 控制区 =====
        ctrl_group = QGroupBox("Controls")
        main_layout.addWidget(ctrl_group)

        ctrl_layout = QVBoxLayout()
        ctrl_group.setLayout(ctrl_layout)

        # 第一行：文件 / 模式 / 速度 / 帧数 / step / 播放控制 / 状态
        ctrl_row1 = QHBoxLayout()
        ctrl_layout.addLayout(ctrl_row1)

        self.btn_open = QPushButton("Open tank_recorder_*.csv")
        self.btn_open.clicked.connect(self.open_csv)
        ctrl_row1.addWidget(self.btn_open)

        self.mode_combo = QComboBox()
        self.mode_combo.addItems(["Autoplay", "Step"])
        ctrl_row1.addWidget(QLabel("Mode:"))
        ctrl_row1.addWidget(self.mode_combo)

        self.spin_interval = QSpinBox()
        self.spin_interval.setRange(10, 2000)
        self.spin_interval.setValue(200)
        ctrl_row1.addWidget(QLabel("Frame interval (ms):"))
        ctrl_row1.addWidget(self.spin_interval)

        self.spin_max_frames = QSpinBox()
        self.spin_max_frames.setRange(0, 1000000)
        self.spin_max_frames.setValue(0)  # 0 => full df
        ctrl_row1.addWidget(QLabel("Max frames (0 = full):"))
        ctrl_row1.addWidget(self.spin_max_frames)

        self.spin_step = QSpinBox()
        self.spin_step.setRange(1, 500)
        self.spin_step.setValue(1)
        ctrl_row1.addWidget(QLabel("Step size:"))
        ctrl_row1.addWidget(self.spin_step)

        self.btn_play = QPushButton("▶ Play")
        self.btn_play.clicked.connect(self.play)
        ctrl_row1.addWidget(self.btn_play)

        self.btn_pause = QPushButton("⏸ Pause")
        self.btn_pause.clicked.connect(self.pause)
        ctrl_row1.addWidget(self.btn_pause)

        self.btn_step = QPushButton("Step ▶")
        self.btn_step.clicked.connect(self.step_once)
        ctrl_row1.addWidget(self.btn_step)

        self.btn_reset = QPushButton("⏮ Reset")
        self.btn_reset.clicked.connect(self.reset)
        ctrl_row1.addWidget(self.btn_reset)

        self.label_status = QLabel("No data loaded.")
        ctrl_row1.addWidget(self.label_status)

        ctrl_row1.addStretch()

        # 第二行：时间过滤滑块（起始 / 结束）
        ctrl_row2 = QHBoxLayout()
        ctrl_layout.addLayout(ctrl_row2)

        self.slider_start = QSlider(Qt.Orientation.Horizontal)
        self.slider_end = QSlider(Qt.Orientation.Horizontal)
        self.slider_start.setEnabled(False)
        self.slider_end.setEnabled(False)

        self.slider_start.valueChanged.connect(self.on_start_slider_changed)
        self.slider_end.valueChanged.connect(self.on_end_slider_changed)

        ctrl_row2.addWidget(QLabel("Start frame:"))
        ctrl_row2.addWidget(self.slider_start)
        ctrl_row2.addWidget(QLabel("End frame:"))
        ctrl_row2.addWidget(self.slider_end)

        ctrl_row2.addStretch()

        # ===== 动画画布 =====
        self.anim_widget = TankAnimationWidget()
        main_layout.addWidget(self.anim_widget)

    # ---------- 文件加载 ----------
    def open_csv(self):
        from IndusSim.common.paths import PULP_BASE_DIR
        output_dir = os.path.join(PULP_BASE_DIR, "output")

        path, _ = QFileDialog.getOpenFileName(
            self,
            "Select tank_recorder_*.csv",
            output_dir,
            "CSV Files (*.csv);;All Files (*)",
        )
        if not path:
            return

        try:
            max_frames_val = self.spin_max_frames.value()
            max_frames = None if max_frames_val == 0 else max_frames_val

            self.data = TankAnimationData(path, max_frames=max_frames)
            self.current_index = 0

            total = len(self.data.frames)
            self.start_index = 0
            self.end_index = total - 1

            self.anim_widget.set_tank_ids(self.data.tank_ids)
            self._update_frame()
            self.anim_widget.apply_auto_range()

            self.slider_start.setRange(0, total - 1)
            self.slider_end.setRange(0, total - 1)
            self.slider_start.setValue(self.start_index)
            self.slider_end.setValue(self.end_index)
            self.slider_start.setEnabled(True)
            self.slider_end.setEnabled(True)

            if max_frames is None:
                self.spin_max_frames.setMaximum(max(self.spin_max_frames.maximum(), total))
                self.spin_max_frames.setValue(total)

            self.label_status.setText(
                f"Loaded {Path(path).name} | {len(self.data.frames)} frames"
            )

        except Exception as e:
            self.label_status.setText(f"Failed to load CSV: {e}")
            self.data = None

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

    # ---------- 更新图像 ----------
    def _update_frame(self):
        if not self.data:
            return

        frame = self.data.frames[self.current_index]
        self.anim_widget.set_frame(frame)

        if frame.timestamp_str is not None:
            time_part = f"timestamp={frame.timestamp_str}"
        else:
            time_part = f"sim_time={frame.sim_time:.2f}s"

        start_frame = self.data.frames[self.start_index]
        end_frame = self.data.frames[self.end_index]

        def ts_of(f: FrameData):
            if f.timestamp_str is not None:
                return f.timestamp_str
            return f"sim={f.sim_time:.2f}s"

        start_ts = ts_of(start_frame)
        end_ts = ts_of(end_frame)

        progress_text = (
            f"Frame {self.current_index + 1}/{len(self.data.frames)} "
            f"| {time_part} "
            f"| range=[{start_ts} → {end_ts}]"
        )

        self.label_status.setText(progress_text)


def main():
    app = QApplication(sys.argv)
    win = MainWindow()
    win.showMaximized()
    sys.exit(app.exec())


if __name__ == "__main__":
    main()
