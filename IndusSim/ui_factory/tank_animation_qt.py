# tank_animation_qt.py
from __future__ import annotations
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

        self.tank_ids = []
        self.current_frame: Optional[FrameData] = None

        # X 轴显示 tank_id 文本
        ax = self.getAxis("bottom")
        ax.setLabel("Tank ID")
        self.getAxis("left").setLabel("Tank Level (m³)")

    def set_tank_ids(self, tank_ids):
        self.tank_ids = list(tank_ids)
        ticks = list(enumerate(self.tank_ids))
        self.getAxis("bottom").setTicks([ticks])

    def set_frame(self, frame: FrameData):
        """
        更新到某一帧：重画柱子和 min/max 线。
        """
        self.current_frame = frame
        self.clear()

        n = len(frame.levels)
        x = np.arange(n)

        # 柱状图
        bar_item = pg.BarGraphItem(
            x=x,
            height=frame.levels,
            width=0.6,
            brush=(100, 150, 250),
            pen=(50, 50, 150),
        )
        self.addItem(bar_item)
        self._bar_item = bar_item

        # Y 轴范围
        self.setYRange(0, frame.capacity * 1.1)

        # Min / Max 线
        self._min_lines = []
        self._max_lines = []
        for i in range(n):
            if frame.min_levels[i] is not None:
                y = frame.min_levels[i]
                # 在该 bar 的左右画一段小横线
                line = pg.PlotDataItem(
                    x=[i - 0.3, i + 0.3],
                    y=[y, y],
                    pen=pg.mkPen(color=(0, 180, 0), width=2, style=Qt.PenStyle.DashLine),
                )
                self.addItem(line)
                self._min_lines.append(line)

            if frame.max_levels[i] is not None:
                y = frame.max_levels[i]
                line = pg.PlotDataItem(
                    x=[i - 0.3, i + 0.3],
                    y=[y, y],
                    pen=pg.mkPen(color=(220, 140, 0), width=2, style=Qt.PenStyle.DashLine),
                )
                self.addItem(line)
                self._max_lines.append(line)


class MainWindow(QMainWindow):
    def __init__(self):
        super().__init__()
        self.setWindowTitle("Tank Level Bar Animation (PyQt)")

        self.data: Optional[TankAnimationData] = None
        self.current_index: int = 0

        self.timer = QTimer(self)
        self.timer.timeout.connect(self._on_timer)

        central = QWidget()
        self.setCentralWidget(central)
        main_layout = QVBoxLayout(central)

        # ===== 控制区 =====
        ctrl_group = QGroupBox("Controls")
        main_layout.addWidget(ctrl_group)
        ctrl_layout = QHBoxLayout(ctrl_group)

        # 选择文件
        self.btn_open = QPushButton("Open tank_recorder_*.csv")
        self.btn_open.clicked.connect(self.open_csv)
        ctrl_layout.addWidget(self.btn_open)

        # 模式：Autoplay / Step
        self.mode_combo = QComboBox()
        self.mode_combo.addItems(["Autoplay", "Step"])
        ctrl_layout.addWidget(QLabel("Mode:"))
        ctrl_layout.addWidget(self.mode_combo)

        # 帧间隔（ms）
        self.spin_interval = QSpinBox()
        self.spin_interval.setRange(10, 2000)
        self.spin_interval.setValue(200)
        ctrl_layout.addWidget(QLabel("Frame interval (ms):"))
        ctrl_layout.addWidget(self.spin_interval)

        # max frames（采样）
        self.spin_max_frames = QSpinBox()
        self.spin_max_frames.setRange(10, 1000)
        self.spin_max_frames.setValue(100)
        ctrl_layout.addWidget(QLabel("Max frames:"))
        ctrl_layout.addWidget(self.spin_max_frames)

        # Step 大小（只在 Step 模式用）
        self.spin_step = QSpinBox()
        self.spin_step.setRange(1, 500)
        self.spin_step.setValue(1)
        ctrl_layout.addWidget(QLabel("Step size:"))
        ctrl_layout.addWidget(self.spin_step)

        # 按钮：Play / Stop / Step / Reset
        self.btn_play = QPushButton("▶ Play")
        self.btn_play.clicked.connect(self.play)
        ctrl_layout.addWidget(self.btn_play)

        self.btn_stop = QPushButton("⏸ Stop")
        self.btn_stop.clicked.connect(self.stop)
        ctrl_layout.addWidget(self.btn_stop)

        self.btn_step = QPushButton("Step ▶")
        self.btn_step.clicked.connect(self.step_once)
        ctrl_layout.addWidget(self.btn_step)

        self.btn_reset = QPushButton("⏮ Reset")
        self.btn_reset.clicked.connect(self.reset)
        ctrl_layout.addWidget(self.btn_reset)

        # 当前帧信息
        self.label_status = QLabel("No data loaded.")
        ctrl_layout.addWidget(self.label_status)

        ctrl_layout.addStretch()

        # ===== 动画画布 =====
        self.anim_widget = TankAnimationWidget()
        main_layout.addWidget(self.anim_widget)

    # ---------- 文件加载 ----------
    def open_csv(self):
        path, _ = QFileDialog.getOpenFileName(
            self,
            "Select tank_recorder_*.csv",
            "",
            "CSV Files (*.csv);;All Files (*)",
        )
        if not path:
            return

        try:
            max_frames = self.spin_max_frames.value()
            self.data = TankAnimationData(path, max_frames=max_frames)
            self.current_index = 0

            self.anim_widget.set_tank_ids(self.data.tank_ids)
            self._update_frame()
            self.label_status.setText(
                f"Loaded {Path(path).name} | {len(self.data.frames)} frames | Tanks: {', '.join(self.data.tank_ids)}"
            )
        except Exception as e:
            self.label_status.setText(f"Failed to load CSV: {e}")
            self.data = None

    # ---------- 播放控制 ----------
    def play(self):
        if not self.data:
            return
        if self.mode_combo.currentText() != "Autoplay":
            # 切模式也可以想做别的，这里简单处理
            self.mode_combo.setCurrentText("Autoplay")
        interval = self.spin_interval.value()
        self.timer.start(interval)

    def stop(self):
        self.timer.stop()

    def reset(self):
        if not self.data:
            return
        self.current_index = 0
        self._update_frame()

    def step_once(self):
        if not self.data:
            return
        # Step 模式按 step_size 前进
        step = self.spin_step.value()
        self.current_index = min(
            self.current_index + step, len(self.data.frames) - 1
        )
        self._update_frame()

    def _on_timer(self):
        if not self.data:
            self.timer.stop()
            return
        self.current_index += 1
        if self.current_index >= len(self.data.frames):
            self.timer.stop()
            self.current_index = len(self.data.frames) - 1
        self._update_frame()

    # ---------- 更新图像 ----------
    def _update_frame(self):
        if not self.data:
            return
        frame = self.data.frames[self.current_index]
        self.anim_widget.set_frame(frame)
        self.label_status.setText(
            f"Frame {self.current_index+1}/{len(self.data.frames)} | sim_time={frame.sim_time:.2f}s"
        )


def main():
    app = QApplication(sys.argv)
    win = MainWindow()
    win.resize(1100, 700)
    win.show()
    sys.exit(app.exec())


if __name__ == "__main__":
    main()
