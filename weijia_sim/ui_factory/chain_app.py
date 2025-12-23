
# chain_app.py

from __future__ import annotations
import sys
from pathlib import Path
from typing import List, Optional, Tuple
from dataclasses import dataclass
import pandas as pd
from PyQt6 import QtCore, QtGui, QtWidgets

# 指向你的 qt_ext (确保路径正确)
from weijia_sim.ui_factory.Rack_Inner_qt import RackSlotsWidget, InnerRackWidget, Frame, SlotState, \
    load_frames_long as load_inner_frames_raw

# 默认路径
WEIJIA_BASE_DIR = Path(__file__).parent.parent.parent  # 假设层级，请根据实际调整
OUTPUT_DIR = WEIJIA_BASE_DIR / "output"


# =========================
# 数据加载 (Outer)
# =========================
@dataclass
class OuterFrame:
    t: float
    upper: int
    lower: int
    total: int


def load_outer_frames(csv_path: Path) -> Tuple[pd.DataFrame, List[OuterFrame]]:
    df = pd.read_csv(csv_path)
    if df is None or len(df) == 0: return pd.DataFrame(), []
    d = df.copy()

    # 列名清洗
    col_map = {"upper_level": ["upper"], "lower_level": ["lower"], "total_slots": ["total"],
               "sim_time": ["time", "ts", "timestamp"]}
    for k, v_list in col_map.items():
        if k not in d.columns:
            for v in v_list:
                if v in d.columns: d.rename(columns={v: k}, inplace=True); break

    if "sim_time" not in d.columns: d["sim_time"] = range(len(d))
    if "total_slots" not in d.columns: d["total_slots"] = 10
    d["upper_level"] = pd.to_numeric(d.get("upper_level", 0), errors='coerce').fillna(0).astype(int)
    d["lower_level"] = pd.to_numeric(d.get("lower_level", 0), errors='coerce').fillna(0).astype(int)
    d.sort_values("sim_time", inplace=True)

    frames = [OuterFrame(float(r["sim_time"]), int(r["upper_level"]), int(r["lower_level"]), int(r["total_slots"])) for
              _, r in d.iterrows()]
    return d, frames


# =========================
# 模型：表格显示
# =========================
class DataFrameModel(QtCore.QAbstractTableModel):
    def __init__(self, df: pd.DataFrame = None):
        super().__init__()
        self._df = df if df is not None else pd.DataFrame()

    def rowCount(self, p=None):
        return len(self._df)

    def columnCount(self, p=None):
        return len(self._df.columns)

    def data(self, idx, role=QtCore.Qt.ItemDataRole.DisplayRole):
        if role == QtCore.Qt.ItemDataRole.DisplayRole:
            return str(self._df.iat[idx.row(), idx.column()])
        return None

    def headerData(self, sec, orient, role=QtCore.Qt.ItemDataRole.DisplayRole):
        if role == QtCore.Qt.ItemDataRole.DisplayRole and orient == QtCore.Qt.Orientation.Horizontal:
            return str(self._df.columns[sec])
        return None

    def set_df(self, df):
        self.beginResetModel()
        self._df = df
        self.endResetModel()


# =========================
# 关键：Unified Panel (物理对齐面板)
# =========================
class UnifiedPanel(QtWidgets.QWidget):
    """
    用来替代 QSplitter 的新容器。
    功能：
    1. 包含 RackSlotsWidget 和 InnerRackWidget
    2. 实现物理上的位置对齐
    3. 绘制连接线
    """

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setStyleSheet("background-color: #F5F5F5;")

        # 实例化子组件
        self.outer_widget = RackSlotsWidget(parent=self)
        self.inner_widget = InnerRackWidget(parent=self)

        # 参数
        self.gap_x = 60  # Outer出口到Inner入口的水平间距
        self.padding_top = 40
        self.padding_left = 20

    def resizeEvent(self, event):
        super().resizeEvent(event)

        # 1. 放置 Outer (左上角固定)
        self.outer_widget.move(self.padding_left, self.padding_top)

        # 2. 获取 Outer 的“出口点” (相对于 Outer 自身的坐标)
        pt_exit_local = self.outer_widget.get_exit_point()

        # 3. 获取 Inner 的“入口点” (相对于 Inner 自身的坐标)
        pt_entry_local = self.inner_widget.get_pickup_anchor_point()

        # 4. 计算 Inner 组件应该放置的 Top-Left 坐标
        # 目标：Global_Exit_X + gap = Global_Entry_X
        #       Global_Exit_Y       = Global_Entry_Y

        global_exit_x = self.outer_widget.x() + pt_exit_local.x()
        global_exit_y = self.outer_widget.y() + pt_exit_local.y()

        target_inner_x = global_exit_x + self.gap_x - pt_entry_local.x()
        target_inner_y = global_exit_y - pt_entry_local.y()

        self.inner_widget.move(int(target_inner_x), int(target_inner_y))

    def paintEvent(self, event):
        super().paintEvent(event)  # 画背景
        p = QtGui.QPainter(self)
        p.setRenderHint(QtGui.QPainter.RenderHint.Antialiasing)

        # 计算全局连接点
        p_out = self.outer_widget.pos() + self.outer_widget.get_exit_point().toPoint()
        p_in = self.inner_widget.pos() + self.inner_widget.get_pickup_anchor_point().toPoint()

        # 绘制虚线
        pen = QtGui.QPen(QtGui.QColor("#888"), 2, QtCore.Qt.PenStyle.DashLine)
        p.setPen(pen)
        p.drawLine(p_out, p_in)

        # 绘制流向箭头 (中间位置)
        mid = (p_out + p_in) / 2
        p.setPen(QtGui.QPen(QtGui.QColor("#666"), 2, QtCore.Qt.PenStyle.SolidLine))
        s = 5
        p.drawLine(int(mid.x() - s), int(mid.y() - s), int(mid.x()), int(mid.y()))
        p.drawLine(int(mid.x() - s), int(mid.y() + s), int(mid.x()), int(mid.y()))


# =========================
# Main Window (保留完整功能)
# =========================
class MainWindow(QtWidgets.QMainWindow):
    def __init__(self):
        super().__init__()
        self.setWindowTitle("Unified Sim: Outer & Inner (Features Restored)")
        self.resize(1200, 700)

        # 数据
        self.outer_frames = []
        self.inner_frames = []
        self.outer_df = None
        self.inner_df = None

        # 播放状态
        self.playing = False
        self.step_ms = 300
        self.acc_ms = 0.0
        self.k = 0
        self._prev_upper = None

        # --- 构建 UI ---
        self.tabs = QtWidgets.QTabWidget()
        self.setCentralWidget(self.tabs)

        self.tab_anim = self._build_anim_tab()
        self.tab_data = self._build_data_tab()

        self.tabs.addTab(self.tab_anim, "Animation (Physical View)")
        self.tabs.addTab(self.tab_data, "Data Tables")

        # 定时器
        self.timer = QtCore.QTimer(self)
        self.timer.timeout.connect(self._tick)
        self.timer.start(16)
        self.clock = QtCore.QElapsedTimer()
        self.clock.start()

    def _build_anim_tab(self):
        w = QtWidgets.QWidget()
        layout = QtWidgets.QVBoxLayout(w)

        # 1. 状态栏
        self.lbl_status = QtWidgets.QLabel("Status: Idle")
        layout.addWidget(self.lbl_status)

        # 2. 统一物理面板 (替代旧的 Splitter)
        # 使用 GroupBox 包裹，看起来更整洁
        grp = QtWidgets.QGroupBox("Physical Simulation")
        grp_layout = QtWidgets.QVBoxLayout(grp)
        self.unified_panel = UnifiedPanel()
        grp_layout.addWidget(self.unified_panel)
        layout.addWidget(grp, 1)  # Stretch 1，占据主要空间

        # 3. 控制条 (恢复所有按钮和滑块)
        ctrl = QtWidgets.QHBoxLayout()

        btn_load_out = QtWidgets.QPushButton("Load Outer CSV")
        btn_load_in = QtWidgets.QPushButton("Load Inner CSV")
        btn_play = QtWidgets.QPushButton("Play")
        btn_pause = QtWidgets.QPushButton("Pause")
        btn_step = QtWidgets.QPushButton("Step")
        btn_reset = QtWidgets.QPushButton("Reset")

        ctrl.addWidget(btn_load_out)
        ctrl.addWidget(btn_load_in)
        ctrl.addSpacing(20)
        ctrl.addWidget(btn_play)
        ctrl.addWidget(btn_pause)
        ctrl.addWidget(btn_step)
        ctrl.addWidget(btn_reset)

        ctrl.addSpacing(20)
        ctrl.addWidget(QtWidgets.QLabel("Speed:"))
        self.speed_slider = QtWidgets.QSlider(QtCore.Qt.Orientation.Horizontal)
        self.speed_slider.setRange(50, 2000)
        self.speed_slider.setValue(300)
        ctrl.addWidget(self.speed_slider)

        layout.addLayout(ctrl)

        # 4. 进度条
        self.frame_slider = QtWidgets.QSlider(QtCore.Qt.Orientation.Horizontal)
        self.lbl_time = QtWidgets.QLabel("t=0.00")
        self.lbl_time.setFixedWidth(80)

        row_prog = QtWidgets.QHBoxLayout()
        row_prog.addWidget(QtWidgets.QLabel("Frame:"))
        row_prog.addWidget(self.frame_slider)
        row_prog.addWidget(self.lbl_time)
        layout.addLayout(row_prog)

        # 信号绑定
        btn_load_out.clicked.connect(self.on_load_outer)
        btn_load_in.clicked.connect(self.on_load_inner)
        btn_play.clicked.connect(self.on_play)
        btn_pause.clicked.connect(self.on_pause)
        btn_step.clicked.connect(self.on_step)
        btn_reset.clicked.connect(self.on_reset)
        self.speed_slider.valueChanged.connect(lambda v: setattr(self, 'step_ms', v))
        self.frame_slider.valueChanged.connect(self.on_seek)

        return w

    def _build_data_tab(self):
        # 恢复数据查看功能
        w = QtWidgets.QWidget()
        layout = QtWidgets.QHBoxLayout(w)

        grp_out = QtWidgets.QGroupBox("Outer Data")
        l1 = QtWidgets.QVBoxLayout(grp_out)
        self.view_out = QtWidgets.QTableView()
        self.model_out = DataFrameModel()
        self.view_out.setModel(self.model_out)
        l1.addWidget(self.view_out)

        grp_in = QtWidgets.QGroupBox("Inner Data")
        l2 = QtWidgets.QVBoxLayout(grp_in)
        self.view_in = QtWidgets.QTableView()
        self.model_in = DataFrameModel()
        self.view_in.setModel(self.model_in)
        l2.addWidget(self.view_in)

        layout.addWidget(grp_out)
        layout.addWidget(grp_in)
        return w

    # --- 逻辑控制 ---

    def on_load_outer(self):
        p, _ = QtWidgets.QFileDialog.getOpenFileName(self, "Load Outer", str(OUTPUT_DIR), "CSV (*.csv)")
        if p:
            try:
                self.outer_df, self.outer_frames = load_outer_frames(Path(p))
                self.model_out.set_df(self.outer_df)
                self.view_out.resizeColumnsToContents()
                self.frame_slider.setMaximum(max(0, len(self.outer_frames) - 1))
                self.on_reset()
                self.lbl_status.setText(f"Outer Loaded: {len(self.outer_frames)} frames")

                # 初始化 Outer Widget 尺寸，并触发 UnifiedPanel 重新布局
                if self.outer_frames:
                    self.unified_panel.outer_widget.set_total_slots(self.outer_frames[0].total)
                    # 延时一点触发布局更新，确保 widget 尺寸已计算
                    QtCore.QTimer.singleShot(50, lambda: self.unified_panel.resizeEvent(None))
            except Exception as e:
                QtWidgets.QMessageBox.critical(self, "Error", str(e))

    def on_load_inner(self):
        p, _ = QtWidgets.QFileDialog.getOpenFileName(self, "Load Inner", str(OUTPUT_DIR), "CSV (*.csv)")
        if p:
            try:
                self.inner_frames = load_inner_frames_raw(Path(p))
                self.inner_df = pd.read_csv(p)
                self.model_in.set_df(self.inner_df)
                self.view_in.resizeColumnsToContents()

                self.unified_panel.inner_widget.set_frames(self.inner_frames)
                self.on_reset()

                # Inner 数据加载可能改变 Pickup 位置，触发重新布局
                QtCore.QTimer.singleShot(50, lambda: self.unified_panel.resizeEvent(None))
            except Exception as e:
                QtWidgets.QMessageBox.critical(self, "Error", str(e))

    def on_play(self):
        self.playing = True
        self.clock.restart()

    def on_pause(self):
        self.playing = False

    def on_reset(self):
        self.playing = False
        self.k = 0
        self.acc_ms = 0.0
        self._prev_upper = None
        self.frame_slider.setValue(0)
        self._render_scene()

    def on_step(self):
        self.playing = False
        if self.outer_frames and self.k < len(self.outer_frames) - 1:
            self.k += 1
            self.frame_slider.setValue(self.k)
            self._render_scene()

    def on_seek(self, val):
        self.playing = False
        self.k = val
        self._render_scene()

    def _tick(self):
        # 始终驱动 Outer 的掉落动画，保证流畅
        self.unified_panel.outer_widget.tick_anim()

        if not self.playing or not self.outer_frames: return

        dt = self.clock.restart()
        self.acc_ms += dt

        if self.acc_ms >= self.step_ms:
            steps = int(self.acc_ms // self.step_ms)
            self.acc_ms %= self.step_ms

            if self.k + steps < len(self.outer_frames):
                self.k += steps
            else:
                self.k = len(self.outer_frames) - 1
                self.playing = False

            self.frame_slider.blockSignals(True)
            self.frame_slider.setValue(self.k)
            self.frame_slider.blockSignals(False)

            self._render_scene(logic_step=True)
        else:
            # 平滑插值渲染
            self._render_scene(logic_step=False)

    def _render_scene(self, logic_step=False):
        if not self.outer_frames: return

        # 1. 计算时间
        f_curr = self.outer_frames[self.k]
        if self.k < len(self.outer_frames) - 1:
            f_next = self.outer_frames[self.k + 1]
            alpha = self.acc_ms / self.step_ms
            cur_time = f_curr.t + (f_next.t - f_curr.t) * alpha
        else:
            cur_time = f_curr.t

        self.lbl_time.setText(f"t={cur_time:.2f}")

        # 2. Outer 渲染
        # 检测下降沿触发掉落动画
        if logic_step:
            if self._prev_upper is not None and f_curr.upper < self._prev_upper:
                # 只有当确实是下降（且不是回退或重置）时触发
                self.unified_panel.outer_widget.transfer_one_from_right()
            self._prev_upper = f_curr.upper

        # 更新 Outer 状态 (如果是刚触发完动画，内部会暂存状态，等待动画结束)
        self.unified_panel.outer_widget.set_state(f_curr.upper, f_curr.lower)

        # 3. Inner 渲染
        if self.inner_frames:
            self.unified_panel.inner_widget.set_time(cur_time)


if __name__ == "__main__":
    app = QtWidgets.QApplication(sys.argv)
    win = MainWindow()
    win.show()
    sys.exit(app.exec())