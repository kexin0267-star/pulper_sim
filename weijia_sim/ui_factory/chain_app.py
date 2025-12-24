
# chain_app.py
# 在你现有版本基础上：把“连续纸条传送带动画”整合进原来的物理面板播放流程
from __future__ import annotations
import sys
import bisect
import ast
from pathlib import Path
from typing import List, Tuple, Dict, Optional
from dataclasses import dataclass

import pandas as pd
from PyQt6 import QtCore, QtWidgets

from weijia_sim.ui_factory.Rack_Inner_qt import (
    PhysicalPanel,
    Frame,
    load_frames_long as load_inner_frames_raw,
    ConveyorCellState,  # 新增
)

WEIJIA_BASE_DIR = Path(__file__).parent.parent.parent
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
    if df is None or len(df) == 0:
        return pd.DataFrame(), []
    d = df.copy()

    col_map = {
        "upper_level": ["upper"],
        "lower_level": ["lower"],
        "total_slots": ["total"],
        "sim_time": ["time", "ts", "timestamp"],
    }
    for k, v_list in col_map.items():
        if k not in d.columns:
            for v in v_list:
                if v in d.columns:
                    d.rename(columns={v: k}, inplace=True)
                    break

    if "sim_time" not in d.columns:
        d["sim_time"] = range(len(d))
    if "total_slots" not in d.columns:
        d["total_slots"] = 10

    d["upper_level"] = pd.to_numeric(d.get("upper_level", 0), errors="coerce").fillna(0).astype(int)
    d["lower_level"] = pd.to_numeric(d.get("lower_level", 0), errors="coerce").fillna(0).astype(int)
    d.sort_values("sim_time", inplace=True)

    frames = [
        OuterFrame(
            float(r["sim_time"]),
            int(r["upper_level"]),
            int(r["lower_level"]),
            int(r["total_slots"]),
        )
        for _, r in d.iterrows()
    ]
    return d, frames


# =========================
# Conveyor 数据结构/加载
# =========================
@dataclass
class ConveyorFrame:
    t: float
    cells: List[ConveyorCellState]  # len = n_slots


def _parse_group_id(item: str, payload_str: str) -> str:
    # 1) payload dict 里 parent_roll
    s = (payload_str or "").strip()
    if s and s.lower() != "nan":
        try:
            d = ast.literal_eval(s)
            if isinstance(d, dict) and d.get("parent_roll"):
                return str(d["parent_roll"])
        except Exception:
            pass

    # 2) fallback: item 形如 xxx_seg3 => xxx
    it = (item or "").strip()
    if "_seg" in it:
        return it.split("_seg")[0]
    return it if it else "paper"


def load_conveyor_frames(csv_path: Path, conveyor_name: str) -> Tuple[pd.DataFrame, List[ConveyorFrame], List[float], int]:
    df = pd.read_csv(csv_path)
    if df is None or df.empty:
        return pd.DataFrame(), [], [], 0

    required = {"sim_time", "position", "occupied"}
    missing = required - set(df.columns)
    if missing:
        raise ValueError(f"{conveyor_name} CSV 缺少必要列：{sorted(missing)}")

    d = df.copy()
    d["sim_time"] = pd.to_numeric(d["sim_time"], errors="coerce").fillna(0).astype(float)
    d["position"] = pd.to_numeric(d["position"], errors="coerce").fillna(0).astype(int)

    def to_bool(v):
        s = str(v).strip().lower()
        return s in ("true", "1", "yes", "t", "y")

    d["occupied"] = d["occupied"].apply(to_bool)

    if "item" not in d.columns:
        d["item"] = ""
    if "payload" not in d.columns:
        d["payload"] = ""

    # 如果有 conveyor 列：检查文件是否混入别的 conveyor
    if "conveyor" in d.columns:
        d["conveyor"] = d["conveyor"].astype(str)
        bad = d.loc[d["conveyor"] != conveyor_name]
        if not bad.empty:
            raise ValueError(f"{conveyor_name} CSV 中包含非 {conveyor_name} 的行，请确认文件是否对应正确传送带。")

    # 槽位数：用 position max + 1（你的 CSV position 就是槽位索引）
    n_slots = int(d["position"].max()) + 1 if len(d) else 0
    n_slots = max(1, n_slots)

    frames: List[ConveyorFrame] = []
    times: List[float] = []

    # 逐 time 构造完整槽状态（如果某些 position 缺行，保持默认空）
    for t, g in d.groupby("sim_time", sort=True):
        cells = [ConveyorCellState(False, None) for _ in range(n_slots)]
        for _, r in g.iterrows():
            pos = int(r["position"])
            if not (0 <= pos < n_slots):
                continue
            if bool(r["occupied"]):
                gid = _parse_group_id(str(r.get("item", "")), str(r.get("payload", "")))
                cells[pos] = ConveyorCellState(True, gid)
            else:
                cells[pos] = ConveyorCellState(False, None)
        frames.append(ConveyorFrame(float(t), cells))
        times.append(float(t))

    frames.sort(key=lambda f: f.t)
    times.sort()
    return df, frames, times, n_slots


def pick_conveyor_frame(frames: List[ConveyorFrame], times: List[float], t: float) -> Optional[ConveyorFrame]:
    if not frames or not times:
        return None
    i = bisect.bisect_right(times, t) - 1
    i = max(0, min(i, len(frames) - 1))
    return frames[i]


# =========================
# 表格模型
# =========================
class DataFrameModel(QtCore.QAbstractTableModel):
    def __init__(self, df: pd.DataFrame | None = None):
        super().__init__()
        self._df = df if df is not None else pd.DataFrame()

    def rowCount(self, parent=None):
        return len(self._df)

    def columnCount(self, parent=None):
        return len(self._df.columns)

    def data(self, index, role=QtCore.Qt.ItemDataRole.DisplayRole):
        if role == QtCore.Qt.ItemDataRole.DisplayRole:
            return str(self._df.iat[index.row(), index.column()])
        return None

    def headerData(self, section, orientation, role=QtCore.Qt.ItemDataRole.DisplayRole):
        if role == QtCore.Qt.ItemDataRole.DisplayRole and orientation == QtCore.Qt.Orientation.Horizontal:
            return str(self._df.columns[section])
        return None

    def set_df(self, df: pd.DataFrame | None):
        self.beginResetModel()
        self._df = df if df is not None else pd.DataFrame()
        self.endResetModel()


# =========================
# 主窗口
# =========================
class MainWindow(QtWidgets.QMainWindow):
    def __init__(self):
        super().__init__()
        self.setWindowTitle("Unified Sim: Outer & Inner + Conveyors")
        self.resize(1300, 750)

        # --- 数据 ---
        self.outer_frames: List[OuterFrame] = []
        self.inner_frames: List[Frame] = []
        self.outer_df: pd.DataFrame | None = None
        self.inner_df: pd.DataFrame | None = None

        self.conv1_df: pd.DataFrame | None = None
        self.conv2_df: pd.DataFrame | None = None
        self.conv1_frames: List[ConveyorFrame] = []
        self.conv2_frames: List[ConveyorFrame] = []
        self.conv1_times: List[float] = []
        self.conv2_times: List[float] = []
        self.conv1_n = 0
        self.conv2_n = 0
        self.conv3_df: pd.DataFrame | None = None
        self.conv3_frames: List[ConveyorFrame] = []
        self.conv3_times: List[float] = []
        self.conv3_n = 0

        # --- 播放状态 ---
        self.playing = False
        self.step_ms = 300
        self.acc_ms = 0.0
        self.k = 0
        self._prev_upper = None

        # --- UI ---
        self.tabs = QtWidgets.QTabWidget()
        self.setCentralWidget(self.tabs)

        self.tab_anim = self._build_anim_tab()
        self.tab_data = self._build_data_tab()

        self.tabs.addTab(self.tab_anim, "Animation (Physical View)")
        self.tabs.addTab(self.tab_data, "Data Tables")

        # --- 定时器 ---
        self.timer = QtCore.QTimer(self)
        self.timer.timeout.connect(self._tick)
        self.timer.start(16)
        self.clock = QtCore.QElapsedTimer()
        self.clock.start()

    # -------------------------
    # Animation Tab
    # -------------------------
    def _build_anim_tab(self):
        w = QtWidgets.QWidget()
        layout = QtWidgets.QVBoxLayout(w)

        self.lbl_status = QtWidgets.QLabel("Status: Idle")
        layout.addWidget(self.lbl_status)

        grp = QtWidgets.QGroupBox("Physical Simulation")
        grp_layout = QtWidgets.QVBoxLayout(grp)

        self.phys_panel = PhysicalPanel()
        grp_layout.addWidget(self.phys_panel)

        layout.addWidget(grp, 1)

        ctrl = QtWidgets.QHBoxLayout()

        btn_load_out = QtWidgets.QPushButton("Load Outer CSV")
        btn_load_in = QtWidgets.QPushButton("Load Inner CSV")
        btn_load_c1 = QtWidgets.QPushButton("Load Conveyor1 CSV")
        btn_load_c2 = QtWidgets.QPushButton("Load Conveyor2 CSV")
        # 新增 按钮3
        btn_load_c3 = QtWidgets.QPushButton("Load Conveyor3 CSV")

        btn_play = QtWidgets.QPushButton("Play")
        btn_pause = QtWidgets.QPushButton("Pause")
        btn_step = QtWidgets.QPushButton("Step")
        btn_reset = QtWidgets.QPushButton("Reset")

        ctrl.addWidget(btn_load_out)
        ctrl.addWidget(btn_load_in)
        ctrl.addWidget(btn_load_c1)
        ctrl.addWidget(btn_load_c2)
        #新增
        ctrl.addWidget(btn_load_c3)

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

        self.frame_slider = QtWidgets.QSlider(QtCore.Qt.Orientation.Horizontal)
        self.lbl_time = QtWidgets.QLabel("t=0.00")
        self.lbl_time.setFixedWidth(90)

        row_prog = QtWidgets.QHBoxLayout()
        row_prog.addWidget(QtWidgets.QLabel("Frame:"))
        row_prog.addWidget(self.frame_slider)
        row_prog.addWidget(self.lbl_time)
        layout.addLayout(row_prog)

        btn_load_out.clicked.connect(self.on_load_outer)
        btn_load_in.clicked.connect(self.on_load_inner)
        btn_load_c1.clicked.connect(self.on_load_conv1)
        btn_load_c2.clicked.connect(self.on_load_conv2)
        #新增
        btn_load_c3.clicked.connect(self.on_load_conv3)

        btn_play.clicked.connect(self.on_play)
        btn_pause.clicked.connect(self.on_pause)
        btn_step.clicked.connect(self.on_step)
        btn_reset.clicked.connect(self.on_reset)

        self.speed_slider.valueChanged.connect(lambda v: setattr(self, "step_ms", v))
        self.frame_slider.valueChanged.connect(self.on_seek)

        return w

    # -------------------------
    # Data Tables Tab
    # -------------------------
    def _build_data_tab(self):
        w = QtWidgets.QWidget()
        layout = QtWidgets.QVBoxLayout(w)

        self.data_tabs = QtWidgets.QTabWidget()
        layout.addWidget(self.data_tabs, 1)

        # Outer Tab
        self.view_out = QtWidgets.QTableView()
        self.model_out = DataFrameModel()
        self.view_out.setModel(self.model_out)
        tab_out = QtWidgets.QWidget()
        lo = QtWidgets.QVBoxLayout(tab_out)
        lo.addWidget(self.view_out)
        self.data_tabs.addTab(tab_out, "Outer")

        # Inner Tab
        self.view_in = QtWidgets.QTableView()
        self.model_in = DataFrameModel()
        self.view_in.setModel(self.model_in)
        tab_in = QtWidgets.QWidget()
        li = QtWidgets.QVBoxLayout(tab_in)
        li.addWidget(self.view_in)
        self.data_tabs.addTab(tab_in, "Inner")

        # Conveyor1 Tab
        self.view_c1 = QtWidgets.QTableView()
        self.model_c1 = DataFrameModel()
        self.view_c1.setModel(self.model_c1)
        tab_c1 = QtWidgets.QWidget()
        lc1 = QtWidgets.QVBoxLayout(tab_c1)
        lc1.addWidget(self.view_c1)
        self.data_tabs.addTab(tab_c1, "Conveyor1")

        # Conveyor2 Tab
        self.view_c2 = QtWidgets.QTableView()
        self.model_c2 = DataFrameModel()
        self.view_c2.setModel(self.model_c2)
        tab_c2 = QtWidgets.QWidget()
        lc2 = QtWidgets.QVBoxLayout(tab_c2)
        lc2.addWidget(self.view_c2)
        self.data_tabs.addTab(tab_c2, "Conveyor2")

        # Conveyor3 Tab
        self.view_c3 = QtWidgets.QTableView()
        self.model_c3 = DataFrameModel()
        self.view_c3.setModel(self.model_c3)
        tab_c3 = QtWidgets.QWidget()
        lc3 = QtWidgets.QVBoxLayout(tab_c3)
        lc3.addWidget(self.view_c3)

        self.data_tabs.addTab(tab_c3, "Conveyor3")

        return w

    # =========================
    # Loaders
    # =========================
    def on_load_outer(self):
        p, _ = QtWidgets.QFileDialog.getOpenFileName(self, "Load Outer", str(OUTPUT_DIR), "CSV (*.csv)")
        if not p:
            return
        try:
            self.outer_df, self.outer_frames = load_outer_frames(Path(p))
            self.model_out.set_df(self.outer_df)
            self.view_out.resizeColumnsToContents()

            self.frame_slider.setMaximum(max(0, len(self.outer_frames) - 1))
            self.on_reset()
            self.lbl_status.setText(f"Outer Loaded: {len(self.outer_frames)} frames")

            if self.outer_frames:
                self.phys_panel.outer_widget.set_total_slots(self.outer_frames[0].total)
                QtCore.QTimer.singleShot(50, lambda: self.phys_panel.resizeEvent(None))
        except Exception as e:
            QtWidgets.QMessageBox.critical(self, "Error", str(e))

    def on_load_inner(self):
        p, _ = QtWidgets.QFileDialog.getOpenFileName(self, "Load Inner", str(OUTPUT_DIR), "CSV (*.csv)")
        if not p:
            return
        try:
            self.inner_frames = load_inner_frames_raw(Path(p))
            self.inner_df = pd.read_csv(p)

            self.model_in.set_df(self.inner_df)
            self.view_in.resizeColumnsToContents()

            self.phys_panel.inner_widget.set_frames(self.inner_frames)
            self.on_reset()

            QtCore.QTimer.singleShot(50, lambda: self.phys_panel.resizeEvent(None))
            self.lbl_status.setText(f"Inner Loaded: {len(self.inner_frames)} frames")
        except Exception as e:
            QtWidgets.QMessageBox.critical(self, "Error", str(e))

    def on_load_conv1(self):
        p, _ = QtWidgets.QFileDialog.getOpenFileName(self, "Load Conveyor1", str(OUTPUT_DIR), "CSV (*.csv)")
        if not p:
            return
        try:
            df, frames, times, n = load_conveyor_frames(Path(p), "conv_1")
            self.conv1_df, self.conv1_frames, self.conv1_times, self.conv1_n = df, frames, times, n
            self.model_c1.set_df(self.conv1_df)
            self.view_c1.resizeColumnsToContents()
            self.lbl_status.setText(f"Conveyor1 Loaded: {len(self.conv1_df)} rows")
            self.data_tabs.setCurrentIndex(2)

            if n > 0:
                self.phys_panel.conv1_widget.set_total_slots(n)
                QtCore.QTimer.singleShot(50, lambda: self.phys_panel.resizeEvent(None))

            self._render_scene(logic_step=False)
        except Exception as e:
            QtWidgets.QMessageBox.critical(self, "Error", str(e))

    def on_load_conv2(self):
        p, _ = QtWidgets.QFileDialog.getOpenFileName(self, "Load Conveyor2", str(OUTPUT_DIR), "CSV (*.csv)")
        if not p:
            return
        try:
            df, frames, times, n = load_conveyor_frames(Path(p), "cutter_1")
            self.conv2_df, self.conv2_frames, self.conv2_times, self.conv2_n = df, frames, times, n
            self.model_c2.set_df(self.conv2_df)
            self.view_c2.resizeColumnsToContents()
            self.lbl_status.setText(f"Conveyor2 Loaded: {len(self.conv2_df)} rows")
            self.data_tabs.setCurrentIndex(3)

            if n > 0:
                self.phys_panel.conv2_widget.set_total_slots(n)
                QtCore.QTimer.singleShot(50, lambda: self.phys_panel.resizeEvent(None))

            self._render_scene(logic_step=False)
        except Exception as e:
            QtWidgets.QMessageBox.critical(self, "Error", str(e))

    def on_load_conv3(self):
        p, _ = QtWidgets.QFileDialog.getOpenFileName(
            self, "Load Conveyor3", str(OUTPUT_DIR), "CSV (*.csv)"
        )
        if not p:
            return
        try:
            df, frames, times, n = load_conveyor_frames(Path(p), "conv_2")
            self.conv3_df, self.conv3_frames, self.conv3_times, self.conv3_n = df, frames, times, n
            self.model_c3.set_df(self.conv3_df)
            self.view_c3.resizeColumnsToContents()
            self.lbl_status.setText(f"Conveyor3 Loaded: {len(self.conv3_df)} rows")
            self.data_tabs.setCurrentIndex(4)

            if n > 0:
                self.phys_panel.conv3_widget.set_total_slots(n)
                QtCore.QTimer.singleShot(50, lambda: self.phys_panel.resizeEvent(None))

            self._render_scene(logic_step=False)
        except Exception as e:
            QtWidgets.QMessageBox.critical(self, "Error", str(e))

    # =========================
    # Playback controls
    # =========================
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

        # 清掉 conveyor 显示（可选）
        self.phys_panel.conv1_widget.clear()
        self.phys_panel.conv2_widget.clear()

        self._render_scene(logic_step=False)

    def on_step(self):
        self.playing = False
        if self.outer_frames and self.k < len(self.outer_frames) - 1:
            self.k += 1
            self.frame_slider.setValue(self.k)
            self._render_scene(logic_step=True)

    def on_seek(self, val: int):
        self.playing = False
        self.k = val
        self._render_scene(logic_step=False)

    # =========================
    # Tick / Render
    # =========================
    def _tick(self):
        # 外循环自身掉落动画
        self.phys_panel.outer_widget.tick_anim()

        if not self.playing or not self.outer_frames:
            return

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
            self._render_scene(logic_step=False)

    def _render_scene(self, logic_step: bool = False):
        if not self.outer_frames:
            return

        f_curr = self.outer_frames[self.k]
        if self.k < len(self.outer_frames) - 1:
            f_next = self.outer_frames[self.k + 1]
            alpha = self.acc_ms / self.step_ms if self.step_ms > 1e-9 else 0.0
            cur_time = f_curr.t + (f_next.t - f_curr.t) * alpha
        else:
            cur_time = f_curr.t

        self.lbl_time.setText(f"t={cur_time:.2f}")

        # 下降沿触发掉落动画
        if logic_step:
            if self._prev_upper is not None and f_curr.upper < self._prev_upper:
                self.phys_panel.outer_widget.transfer_one_from_right()
            self._prev_upper = f_curr.upper

        # Outer 状态刷新
        self.phys_panel.outer_widget.set_state(f_curr.upper, f_curr.lower)

        # Inner 时间刷新
        if self.inner_frames:
            self.phys_panel.inner_widget.set_time(cur_time)

        # Conveyor：按 cur_time 取最近 <= 的帧并刷新连续纸条
        fr1 = pick_conveyor_frame(self.conv1_frames, self.conv1_times, cur_time)
        if fr1 is not None:
            self.phys_panel.conv1_widget.set_cells(fr1.cells)

        fr2 = pick_conveyor_frame(self.conv2_frames, self.conv2_times, cur_time)
        if fr2 is not None:
            self.phys_panel.conv2_widget.set_cells(fr2.cells)

        # === 新增：Conv3 ===
        fr3 = pick_conveyor_frame(self.conv3_frames, self.conv3_times, cur_time)
        if fr3 is not None:
            self.phys_panel.conv3_widget.set_cells(fr3.cells)



def main():
    app = QtWidgets.QApplication(sys.argv)
    win = MainWindow()
    win.show()
    sys.exit(app.exec())


if __name__ == "__main__":
    main()






