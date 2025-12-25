
# chain_app_new.py
# 最终修复版：支持 JSON 配置驱动 UI + [Step 单步] + 硬编码一键加载 + 权限保护 + 宽松CSV校验
from __future__ import annotations
import io
import sys
import bisect
import ast
import glob
import json  # ✨ 核心依赖
from contextlib import redirect_stdout
from pathlib import Path
from typing import List, Tuple, Dict, Optional
from dataclasses import dataclass
import pandas as pd
from PyQt6 import QtCore, QtWidgets, QtGui

# 引入仿真组件
from weijia_sim.common.config_loader import load_scenario
from weijia_sim.common.data_config import SimMonitorConfig, SimManagerConfig
from weijia_sim.sim_factory.logger import get_logger
from weijia_sim.sim_factory.sim_manager import SimManager

# ✨ 引入新的配置驱动版 PhysicalPanel
from weijia_sim.ui_factory.AII_qt import (
    PhysicalPanel,
    Frame,
    load_frames_long as load_inner_frames_raw,
    ConveyorCellState,
)

# ==========================================
# [配置] 路径配置
# ==========================================
WEIJIA_BASE_DIR = Path(__file__).parent.parent.parent

# 1. 输出目录 (CSV)
DEFAULT_CSV_DIR = WEIJIA_BASE_DIR / r"weijia_sim\output"
if not DEFAULT_CSV_DIR.exists():
    DEFAULT_CSV_DIR = Path.cwd() / "output"
    if not DEFAULT_CSV_DIR.exists():
        DEFAULT_CSV_DIR = Path.cwd()

# 2. 输入目录 (JSON Scenarios)
INPUT_DIR = WEIJIA_BASE_DIR / r"weijia_sim\input"
if not INPUT_DIR.exists():
    INPUT_DIR = Path.cwd() / "input"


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
    cells: List[ConveyorCellState]


def _parse_group_id(item: str, payload_str: str) -> str:
    s = (payload_str or "").strip()
    if s and s.lower() != "nan":
        try:
            d = ast.literal_eval(s)
            if isinstance(d, dict) and d.get("parent_roll"):
                return str(d["parent_roll"])
        except Exception:
            pass

    it = (item or "").strip()
    if "_cut" in it:
        return it
    if "_seg" in it:
        return it.split("_seg")[0]
    return it if it else "paper"


def load_conveyor_frames(csv_path: Path, conveyor_name: str) -> Tuple[
    pd.DataFrame, List[ConveyorFrame], List[float], int]:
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
    if "item" not in d.columns: d["item"] = ""
    if "payload" not in d.columns: d["payload"] = ""

    if "conveyor" in d.columns:
        d["conveyor"] = d["conveyor"].astype(str)
        # ✨ 修复点：注释掉严格的名称检查，允许文件名不完全匹配
        # bad = d.loc[d["conveyor"] != conveyor_name]
        # if not bad.empty:
        #     raise ValueError(f"{conveyor_name} CSV 中包含非 {conveyor_name} 的行。")

    n_slots = int(d["position"].max()) + 1 if len(d) else 0
    n_slots = max(1, n_slots)

    frames: List[ConveyorFrame] = []
    times: List[float] = []

    for t, g in d.groupby("sim_time", sort=True):
        cells = [ConveyorCellState(False, None) for _ in range(n_slots)]
        for _, r in g.iterrows():
            pos = int(r["position"])
            if not (0 <= pos < n_slots): continue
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
# 仿真 Worker 线程
# =========================
class SimulationWorker(QtCore.QThread):
    log_signal = QtCore.pyqtSignal(str)
    finished_signal = QtCore.pyqtSignal()
    error_signal = QtCore.pyqtSignal(str)

    def __init__(self, scenario_name, duration):
        super().__init__()
        self.scenario_name = scenario_name
        self.duration = duration

    def run(self):
        try:
            f = io.StringIO()
            with redirect_stdout(f):
                self.log_signal.emit(f"🚀 开始运行场景: {self.scenario_name} (时长: {self.duration}s)")
                scenario = load_scenario(self.scenario_name)
                get_logger(filename=self.scenario_name)
                manager = SimManager(
                    scenario_cfg=scenario,
                    monitor_cfg=SimMonitorConfig(interval=1, enable_log=True),
                    manager_cfg=SimManagerConfig(until=self.duration),
                )
                manager.run()
                self.log_signal.emit("仿真完成，正在保存数据到 output/ ...")
                try:
                    save_path = manager.save_info()
                    print("records head:", save_path)
                    self.log_signal.emit(f.getvalue())
                    self.finished_signal.emit()
                except PermissionError:
                    error_msg = (
                        "❌ 保存失败：权限被拒绝！\n"
                        "原因：目标 CSV 文件可能正在被 Excel 或其他程序占用。\n"
                        "解决：请关闭所有已打开的 output 目录下的 CSV 文件，然后重试。"
                    )
                    self.log_signal.emit(f.getvalue())
                    self.error_signal.emit(error_msg)

        except Exception as e:
            import traceback
            error_msg = traceback.format_exc()
            self.error_signal.emit(error_msg)


# =========================
# 主窗口 (修改了 UI 构建部分)
# =========================
class MainWindow(QtWidgets.QMainWindow):
    def __init__(self):
        super().__init__()
        self.setWindowTitle("Unified Sim: Control & Visualization (JSON Driven)")
        self.resize(1500, 900)

        # 数据存储
        self.outer_frames: List[OuterFrame] = []
        self.inner_frames: List[Frame] = []
        self.outer_df = None
        self.inner_df = None

        self.conv1_df = None
        self.conv2_df = None
        self.conv3_df = None
        self.conv1_frames, self.conv2_frames, self.conv3_frames = [], [], []
        self.conv1_times, self.conv2_times, self.conv3_times = [], [], []

        # 播放状态
        self.playing = False
        self.step_ms = 300
        self.acc_ms = 0.0
        self.k = 0
        self._prev_upper = None

        # 默认场景配置 (可以为空，稍后加载)
        self.current_scenario_config = {}

        # UI 构建
        self.tabs = QtWidgets.QTabWidget()
        self.setCentralWidget(self.tabs)

        # 预先加载一个默认场景用于初始化 UI
        self.load_default_scenario_config()

        self.tab_sim = self._build_simulation_tab()
        self.tab_data = self._build_data_tab()

        self.tabs.addTab(self.tab_sim, " Simulation (Run & View) ")
        self.tabs.addTab(self.tab_data, " Raw Data Tables ")

        # 定时器
        self.timer = QtCore.QTimer(self)
        self.timer.timeout.connect(self._tick)
        self.timer.start(16)
        self.clock = QtCore.QElapsedTimer()
        self.clock.start()

    def load_default_scenario_config(self):
        """尝试加载第一个可用的 json 配置文件"""
        json_files = sorted(glob.glob(str(INPUT_DIR / "*.json")))
        if json_files:
            try:
                with open(json_files[0], "r", encoding="utf-8") as f:
                    self.current_scenario_config = json.load(f)
                print(f"✅ Initialized UI with config: {Path(json_files[0]).name}")
            except Exception as e:
                print(f"⚠️ Failed to load default config: {e}")
        else:
            print("⚠️ No JSON files found in input directory.")

    def _build_simulation_tab(self):
        """构建 左控右显 布局"""
        wrapper = QtWidgets.QWidget()
        main_layout = QtWidgets.QHBoxLayout(wrapper)
        main_layout.setContentsMargins(0, 0, 0, 0)

        splitter = QtWidgets.QSplitter(QtCore.Qt.Orientation.Horizontal)
        splitter.setHandleWidth(5)
        splitter.setStyleSheet("QSplitter::handle { background-color: #DDD; }")
        main_layout.addWidget(splitter)

        # === 左侧：控制面板 ===
        left_panel = QtWidgets.QWidget()
        left_panel.setMinimumWidth(320)
        left_panel.setMaximumWidth(600)
        left_panel.setStyleSheet("background-color: #F8F9FA; border-right: 1px solid #DDD;")

        left_layout = QtWidgets.QVBoxLayout(left_panel)
        left_layout.setContentsMargins(15, 15, 15, 15)
        left_layout.setSpacing(15)

        # 1. Simulation Execution
        grp1 = QtWidgets.QGroupBox("1. Simulation Execution")
        grp1.setStyleSheet(
            "QGroupBox { font-weight: bold; border: 1px solid #CCC; border-radius: 6px; margin-top: 10px; } QGroupBox::title { subcontrol-origin: margin; left: 10px; padding: 0 5px; background-color: #F8F9FA;}")
        l1 = QtWidgets.QVBoxLayout(grp1)
        l1.setSpacing(10)
        l1.setContentsMargins(10, 20, 10, 10)

        l1.addWidget(QtWidgets.QLabel("Select Scenario (input/*.json):"))
        self.combo_scenarios = QtWidgets.QComboBox()
        self._refresh_scenarios()
        # ✨ 当选择改变时，重新加载 UI 布局
        self.combo_scenarios.currentTextChanged.connect(self.on_scenario_changed)
        l1.addWidget(self.combo_scenarios)

        time_layout = QtWidgets.QHBoxLayout()
        time_layout.addWidget(QtWidgets.QLabel("Duration (s):"))
        self.spin_duration = QtWidgets.QSpinBox()
        self.spin_duration.setRange(1, 99999)
        self.spin_duration.setValue(30)
        time_layout.addWidget(self.spin_duration)
        l1.addLayout(time_layout)

        self.btn_run_sim = QtWidgets.QPushButton("🚀 Run Simulation")
        self.btn_run_sim.setFixedHeight(40)
        self.btn_run_sim.setStyleSheet(
            "background-color: #4CAF50; color: white; font-weight: bold; border-radius: 4px;")
        self.btn_run_sim.clicked.connect(self.on_run_simulation)
        l1.addWidget(self.btn_run_sim)

        self.txt_sim_log = QtWidgets.QTextEdit()
        self.txt_sim_log.setPlaceholderText("Simulation logs will appear here...")
        self.txt_sim_log.setReadOnly(True)
        self.txt_sim_log.setStyleSheet(
            "background-color: #222; color: #00E676; font-family: monospace; font-size: 11px; border-radius: 4px;")
        l1.addWidget(self.txt_sim_log)

        left_layout.addWidget(grp1, 2)

        # 2. Load Data Sources
        grp2 = QtWidgets.QGroupBox("2. Load Data Sources")
        grp2.setStyleSheet(
            "QGroupBox { font-weight: bold; border: 1px solid #CCC; border-radius: 6px; margin-top: 10px; } QGroupBox::title { subcontrol-origin: margin; left: 10px; padding: 0 5px; background-color: #F8F9FA;}")
        l2 = QtWidgets.QVBoxLayout(grp2)
        l2.setSpacing(8)
        l2.setContentsMargins(10, 20, 10, 10)

        self.lbl_status = QtWidgets.QLabel("Status: No data loaded")
        self.lbl_status.setStyleSheet("color: #666; font-size: 11px;")
        l2.addWidget(self.lbl_status)

        self.btn_load_auto = self._create_styled_btn("⚡ 一键自动加载 (Auto Load)", "#673AB7")
        self.btn_load_auto.clicked.connect(self.on_load_hardcoded_files)
        l2.addWidget(self.btn_load_auto)

        line = QtWidgets.QFrame()
        line.setFrameShape(QtWidgets.QFrame.Shape.HLine)
        line.setStyleSheet("color: #DDD;")
        l2.addWidget(line)

        self.btn_load_out = self._create_styled_btn("📄 Load Outer Rack", "#4A90E2")
        self.btn_load_in = self._create_styled_btn("📄 Load Inner Rack", "#4A90E2")
        self.btn_load_c1 = self._create_styled_btn("📄 Load Conveyor 1", "#00BCD4")
        self.btn_load_c2 = self._create_styled_btn("📄 Load Conveyor 2", "#00BCD4")
        self.btn_load_c3 = self._create_styled_btn("📄 Load Conveyor 3", "#00BCD4")

        l2.addWidget(self.btn_load_out)
        l2.addWidget(self.btn_load_in)
        l2.addWidget(self.btn_load_c1)
        l2.addWidget(self.btn_load_c2)
        l2.addWidget(self.btn_load_c3)

        left_layout.addWidget(grp2, 1)

        # 3. Playback Controls
        grp3 = QtWidgets.QGroupBox("3. Playback Controls")
        grp3.setStyleSheet(
            "QGroupBox { font-weight: bold; border: 1px solid #CCC; border-radius: 6px; margin-top: 10px; } QGroupBox::title { subcontrol-origin: margin; left: 10px; padding: 0 5px; background-color: #F8F9FA;}")
        l3 = QtWidgets.QVBoxLayout(grp3)
        l3.setContentsMargins(10, 20, 10, 10)

        row_btns = QtWidgets.QHBoxLayout()
        self.btn_play = self._create_styled_btn("▶ Play", "#66BB6A")
        self.btn_pause = self._create_styled_btn("⏸ Pause", "#FFA726")
        self.btn_step = self._create_styled_btn("⏭ Step", "#78909C")
        self.btn_reset = self._create_styled_btn("↺ Reset", "#EF5350")

        row_btns.addWidget(self.btn_play)
        row_btns.addWidget(self.btn_pause)
        row_btns.addWidget(self.btn_step)
        row_btns.addWidget(self.btn_reset)
        l3.addLayout(row_btns)

        l3.addWidget(QtWidgets.QLabel("Speed (ms/step):"))
        self.speed_slider = QtWidgets.QSlider(QtCore.Qt.Orientation.Horizontal)
        self.speed_slider.setRange(50, 2000)
        self.speed_slider.setValue(300)
        l3.addWidget(self.speed_slider)

        left_layout.addWidget(grp3, 0)
        left_layout.addStretch()

        # === 右侧：可视化视图 (✨ 使用配置驱动的 Panel) ===
        right_panel = QtWidgets.QWidget()
        right_panel.setStyleSheet("background-color: white;")
        right_layout = QtWidgets.QVBoxLayout(right_panel)
        right_layout.setContentsMargins(10, 10, 10, 10)

        # 容器 Frame
        self.view_container = QtWidgets.QFrame()
        self.view_container.setStyleSheet("border: 1px solid #DDD; border-radius: 4px;")

        # 布局
        self.vc_layout = QtWidgets.QVBoxLayout(self.view_container)

        # ✨ 实例化新的 PhysicalPanel，传入配置
        self.phys_panel = PhysicalPanel(self.current_scenario_config)
        self.vc_layout.addWidget(self.phys_panel)

        bottom_bar = QtWidgets.QWidget()
        bottom_bar.setFixedHeight(50)
        bb_layout = QtWidgets.QHBoxLayout(bottom_bar)

        self.lbl_time = QtWidgets.QLabel("t=0.00")
        self.lbl_time.setFixedWidth(80)
        self.lbl_time.setStyleSheet("font-family: monospace; font-size: 14px; font-weight: bold; color: #333;")

        self.frame_slider = QtWidgets.QSlider(QtCore.Qt.Orientation.Horizontal)
        self.frame_slider.setStyleSheet("""
            QSlider::groove:horizontal { height: 8px; background: #E0E0E0; border-radius: 4px; }
            QSlider::handle:horizontal { background: #4A90E2; width: 16px; margin: -4px 0; border-radius: 8px; border: 1px solid #357ABD; }
            QSlider::sub-page:horizontal { background: #A4C6E9; border-radius: 4px; }
        """)

        bb_layout.addWidget(QtWidgets.QLabel("Timeline:"))
        bb_layout.addWidget(self.frame_slider)
        bb_layout.addWidget(self.lbl_time)

        right_layout.addWidget(self.view_container, 1)
        right_layout.addWidget(bottom_bar, 0)

        splitter.addWidget(left_panel)
        splitter.addWidget(right_panel)
        splitter.setSizes([350, 1150])

        # === 信号绑定 ===
        self.btn_load_out.clicked.connect(self.on_load_outer)
        self.btn_load_in.clicked.connect(self.on_load_inner)
        self.btn_load_c1.clicked.connect(self.on_load_conv1)
        self.btn_load_c2.clicked.connect(self.on_load_conv2)
        self.btn_load_c3.clicked.connect(self.on_load_conv3)

        self.btn_play.clicked.connect(self.on_play)
        self.btn_pause.clicked.connect(self.on_pause)
        self.btn_step.clicked.connect(self.on_step)
        self.btn_reset.clicked.connect(self.on_reset)
        self.speed_slider.valueChanged.connect(lambda v: setattr(self, "step_ms", v))
        self.frame_slider.valueChanged.connect(self.on_seek)

        # 手动触发一次，确保启动时加载默认选中的场景
        self.on_scenario_changed(self.combo_scenarios.currentText())

        return wrapper

    def _refresh_scenarios(self):
        self.combo_scenarios.clear()
        if not INPUT_DIR.exists():
            self.combo_scenarios.addItem("input folder not found")
            return
        files = glob.glob(str(INPUT_DIR / "*.json"))
        if not files:
            self.combo_scenarios.addItem("No .json files found")
        for f in files:
            self.combo_scenarios.addItem(Path(f).stem)

    def _create_styled_btn(self, text, base_color):
        btn = QtWidgets.QPushButton(text)
        btn.setStyleSheet(f"""
            QPushButton {{
                background-color: {base_color};
                color: white;
                border: none;
                padding: 6px;
                border-radius: 4px;
                font-weight: bold;
                text-align: left;
                padding-left: 15px;
            }}
            QPushButton:hover {{ background-color: {self._lighten_color(base_color)}; }}
            QPushButton:pressed {{ background-color: {self._darken_color(base_color)}; }}
        """)
        btn.setCursor(QtCore.Qt.CursorShape.PointingHandCursor)
        return btn

    def _lighten_color(self, hex_color):
        return hex_color + "DD"

    def _darken_color(self, hex_color):
        return "#555555"

    # =========================
    # ✨ 新增：场景切换联动逻辑
    # =========================
    def on_scenario_changed(self, text):
        """
        当下拉框选中的场景改变时，立刻读取对应的 JSON，
        更新内存配置，并刷新 UI 布局。
        """
        if not text or "not found" in text: return

        json_path = INPUT_DIR / f"{text}.json"
        if not json_path.exists():
            return

        try:
            # 1. 立即读取 JSON
            with open(json_path, "r", encoding="utf-8") as f:
                new_config = json.load(f)

            # 2. 更新程序的“记忆”
            self.current_scenario_config = new_config

            # 3. 立即刷新右侧的布局 (PhysicalPanel)
            if self.phys_panel:
                self.vc_layout.removeWidget(self.phys_panel)
                self.phys_panel.deleteLater()

            self.phys_panel = PhysicalPanel(new_config)
            self.vc_layout.addWidget(self.phys_panel)

            # 4. 顺便重置一下播放器状态
            self.on_reset()
            self.lbl_status.setText(f"Scenario switched to: {text}")
            print(f"✅ Switched context to: {text} (Ready to load data)")

        except Exception as e:
            print(f"⚠️ Failed to switch scenario: {e}")

    # =========================
    # 仿真运行
    # =========================
    def on_run_simulation(self):
        name = self.combo_scenarios.currentText()
        if not name or "not found" in name or "No .json" in name:
            QtWidgets.QMessageBox.warning(self, "提示", "请选择有效的场景文件。")
            return

        # 开始后台仿真
        self.btn_run_sim.setEnabled(False)
        self.btn_run_sim.setText("Running...")
        self.txt_sim_log.clear()
        self.sim_worker = SimulationWorker(name, self.spin_duration.value())
        self.sim_worker.log_signal.connect(self.update_sim_log)
        self.sim_worker.finished_signal.connect(self.on_sim_finished)
        self.sim_worker.error_signal.connect(self.on_sim_error)
        self.sim_worker.start()

    def update_sim_log(self, text):
        self.txt_sim_log.append(text)
        sb = self.txt_sim_log.verticalScrollBar()
        sb.setValue(sb.maximum())

    def on_sim_finished(self):
        self.btn_run_sim.setEnabled(True)
        self.btn_run_sim.setText("🚀 Run Simulation")
        self.txt_sim_log.append("\n✅ Simulation Completed.")
        QtWidgets.QMessageBox.information(self, "Done", "仿真已完成，请使用下方的 Auto Load 按钮加载数据。")

    def on_sim_error(self, err_msg):
        self.btn_run_sim.setEnabled(True)
        self.btn_run_sim.setText("🚀 Run Simulation")
        self.txt_sim_log.append(f"\n❌ Error:\n{err_msg}")
        QtWidgets.QMessageBox.critical(self, "Simulation Error", f"仿真出错 (文件可能被占用):\n{err_msg}")

    # =========================
    # 修复版：基于 JSON ID 的智能自动加载 + 自动重命名标签页
    # =========================
    def on_load_hardcoded_files(self):
        if not DEFAULT_CSV_DIR.exists():
            QtWidgets.QMessageBox.critical(self, "错误", f"默认文件夹不存在:\n{DEFAULT_CSV_DIR}")
            return

        cfg = self.current_scenario_config
        if not cfg:
            QtWidgets.QMessageBox.warning(self, "警告", "请先在上方下拉框选择并加载一个 Scenario (JSON)。")
            return

        self.lbl_status.setText("Auto matching files by JSON IDs...")
        loaded_list = []
        all_csvs = list(DEFAULT_CSV_DIR.glob("*.csv"))

        if not all_csvs:
            QtWidgets.QMessageBox.warning(self, "警告", "输出目录下没有找到任何 CSV 文件。\n请先运行仿真。")
            return

        def find_file_by_id(target_id):
            if not target_id: return None
            t = target_id.lower()
            for p in all_csvs:
                if t in p.name.lower():
                    return p
            return None

        # --- 1. 加载 Outer Rack ---
        outer_list = cfg.get("outer_rack", [])
        if outer_list:
            oid = outer_list[0].get("id")
            f_path = find_file_by_id(oid)
            if f_path:
                self._execute_load_outer(f_path)
                self.data_tabs.setTabText(0, oid)
                loaded_list.append(f"✅ Outer ({oid}): {f_path.name}")
            else:
                loaded_list.append(f"❌ Missing Outer: {oid}")

        # --- 2. 加载 Inner Rack ---
        inner_list = cfg.get("inner_rack", [])
        if inner_list:
            iid = inner_list[0].get("id")
            f_path = find_file_by_id(iid)
            if f_path:
                self._execute_load_inner(f_path)
                self.data_tabs.setTabText(1, iid)
                loaded_list.append(f"✅ Inner ({iid}): {f_path.name}")
            else:
                loaded_list.append(f"❌ Missing Inner: {iid}")

        # --- 3. 加载 Conveyors ---
        conv_configs = cfg.get("conveyors", [])

        # 定义 App 里的 3 个槽位 (Model, View, DataContainer, Widget, TabIndex)
        app_slots = [
            (self.model_c1, self.view_c1, 'conv1_frames', 'conv1_times', self.phys_panel.conv1_widget, 2),
            (self.model_c2, self.view_c2, 'conv2_frames', 'conv2_times', self.phys_panel.conv2_widget, 3),
            (self.model_c3, self.view_c3, 'conv3_frames', 'conv3_times', self.phys_panel.conv3_widget, 4),
        ]

        for i, c_cfg in enumerate(conv_configs):
            if i >= len(app_slots): break

            cid = c_cfg.get("id")
            f_path = find_file_by_id(cid)

            model, view, frame_attr, time_attr, _, tab_idx = app_slots[i]
            real_widget = self.phys_panel.devices.get(cid)

            if f_path and real_widget:
                try:
                    # 注意：这里传入真实的 cid
                    df, frames, times, n = load_conveyor_frames(f_path, cid)
                    model.set_df(df)
                    view.resizeColumnsToContents()

                    setattr(self, frame_attr, frames)
                    setattr(self, time_attr, times)
                    real_widget.set_total_slots(n)

                    if i == 0: self.phys_panel.conv1_widget = real_widget
                    if i == 1: self.phys_panel.conv2_widget = real_widget
                    if i == 2: self.phys_panel.conv3_widget = real_widget

                    self.data_tabs.setTabText(tab_idx, cid)
                    loaded_list.append(f"✅ Conv #{i + 1} ({cid}): {f_path.name}")
                except Exception as e:
                    print(e)
                    loaded_list.append(f"⚠️ Error loading {cid}: {e}")
            else:
                if not f_path:
                    loaded_list.append(f"❌ Missing CSV for: {cid}")
                if not real_widget:
                    loaded_list.append(f"❌ UI Widget not found for: {cid}")

        # 完成
        self.on_reset()
        QtCore.QTimer.singleShot(100, lambda: self.phys_panel.update())

        msg = "自动加载报告：\n\n" + "\n".join(loaded_list)
        if "❌" in msg:
            QtWidgets.QMessageBox.warning(self, "加载完成 (有缺失)", msg)
        else:
            QtWidgets.QMessageBox.information(self, "加载成功", msg)
            self.lbl_status.setText(f"Auto Load: Match by ID success.")

    # --- 辅助加载函数 (保持不变) ---
    def _get_file_path(self, title):
        p, _ = QtWidgets.QFileDialog.getOpenFileName(self, title, str(DEFAULT_CSV_DIR), "CSV (*.csv)")
        return Path(p) if p else None

    def on_load_outer(self):
        p = self._get_file_path("Load Outer")
        if p and self.phys_panel.outer_widget: self._execute_load_outer(p)

    def _execute_load_outer(self, path: Path):
        try:
            self.outer_df, self.outer_frames = load_outer_frames(path)
            self.model_out.set_df(self.outer_df)
            self.view_out.resizeColumnsToContents()
            self.frame_slider.setMaximum(max(0, len(self.outer_frames) - 1))
            self.on_reset()
            if self.outer_frames:
                self.phys_panel.outer_widget.set_total_slots(self.outer_frames[0].total)
                QtCore.QTimer.singleShot(50, lambda: self.phys_panel.update())
            self.lbl_status.setText(f"Loaded: Outer Rack")
        except Exception as e:
            print(f"Error loading Outer {path}: {e}")

    def on_load_inner(self):
        p = self._get_file_path("Load Inner")
        if p and self.phys_panel.inner_widget: self._execute_load_inner(p)

    def _execute_load_inner(self, path: Path):
        try:
            self.inner_frames = load_inner_frames_raw(path)
            self.inner_df = pd.read_csv(path)
            self.model_in.set_df(self.inner_df)
            self.view_in.resizeColumnsToContents()
            self.phys_panel.inner_widget.set_frames(self.inner_frames)
            self.on_reset()
            self.lbl_status.setText(f"Loaded: Inner Rack")
        except Exception as e:
            print(f"Error loading Inner {path}: {e}")

    def on_load_conv1(self):
        p = self._get_file_path("Load Conveyor 1")
        if p and self.phys_panel.conv1_widget:
            self._execute_load_conv(p, "conv_1", self.model_c1, self.view_c1,
                                    lambda df, fr, tm, n: setattr(self, 'conv1_frames', fr) or
                                                          setattr(self, 'conv1_times', tm) or
                                                          self.phys_panel.conv1_widget.set_total_slots(n))

    def on_load_conv2(self):
        p = self._get_file_path("Load Conveyor 2")
        if p and self.phys_panel.conv2_widget:
            self._execute_load_conv(p, "cutter_1", self.model_c2, self.view_c2,
                                    lambda df, fr, tm, n: setattr(self, 'conv2_frames', fr) or
                                                          setattr(self, 'conv2_times', tm) or
                                                          self.phys_panel.conv2_widget.set_total_slots(n))

    def on_load_conv3(self):
        p = self._get_file_path("Load Conveyor 3")
        if p and self.phys_panel.conv3_widget:
            self._execute_load_conv(p, "conv_2", self.model_c3, self.view_c3,
                                    lambda df, fr, tm, n: setattr(self, 'conv3_frames', fr) or
                                                          setattr(self, 'conv3_times', tm) or
                                                          self.phys_panel.conv3_widget.set_total_slots(n))

    def _execute_load_conv(self, path: Path, name_in_csv, model, view, setter_cb):
        try:
            df, frames, times, n = load_conveyor_frames(path, name_in_csv)
            model.set_df(df)
            view.resizeColumnsToContents()
            setter_cb(df, frames, times, n)
            QtCore.QTimer.singleShot(50, lambda: self.phys_panel.update())
            self._render_scene(logic_step=False)
            current_text = self.lbl_status.text()
            if "Auto" not in current_text:
                self.lbl_status.setText(f"Loaded: {name_in_csv}")
        except Exception as e:
            print(f"Error loading Conveyor {path}: {e}")

    # =========================
    # Playback Control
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
        if self.phys_panel.conv1_widget: self.phys_panel.conv1_widget.clear()
        if self.phys_panel.conv2_widget: self.phys_panel.conv2_widget.clear()
        if self.phys_panel.conv3_widget: self.phys_panel.conv3_widget.clear()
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

    def _tick(self):
        if self.phys_panel.outer_widget: self.phys_panel.outer_widget.tick_anim()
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
        if not self.outer_frames: return
        f_curr = self.outer_frames[self.k]
        if self.k < len(self.outer_frames) - 1:
            f_next = self.outer_frames[self.k + 1]
            alpha = self.acc_ms / self.step_ms if self.step_ms > 1e-9 else 0.0
            cur_time = f_curr.t + (f_next.t - f_curr.t) * alpha
        else:
            cur_time = f_curr.t

        self.lbl_time.setText(f"t={cur_time:.2f}")

        if self.phys_panel.outer_widget:
            if logic_step:
                if self._prev_upper is not None and f_curr.upper < self._prev_upper:
                    self.phys_panel.outer_widget.transfer_one_from_right()
                self._prev_upper = f_curr.upper
            self.phys_panel.outer_widget.set_state(f_curr.upper, f_curr.lower)

        if self.inner_frames and self.phys_panel.inner_widget:
            self.phys_panel.inner_widget.set_time(cur_time)

        if self.phys_panel.conv1_widget:
            fr1 = pick_conveyor_frame(self.conv1_frames, self.conv1_times, cur_time)
            if fr1: self.phys_panel.conv1_widget.set_cells(fr1.cells)

        if self.phys_panel.conv2_widget:
            fr2 = pick_conveyor_frame(self.conv2_frames, self.conv2_times, cur_time)
            if fr2: self.phys_panel.conv2_widget.set_cells(fr2.cells)

        if self.phys_panel.conv3_widget:
            fr3 = pick_conveyor_frame(self.conv3_frames, self.conv3_times, cur_time)
            if fr3: self.phys_panel.conv3_widget.set_cells(fr3.cells)

    def _build_data_tab(self):
        w = QtWidgets.QWidget();
        layout = QtWidgets.QVBoxLayout(w);
        self.data_tabs = QtWidgets.QTabWidget();
        layout.addWidget(self.data_tabs)

        def add_table_tab(name):
            view = QtWidgets.QTableView();
            model = DataFrameModel();
            view.setModel(model);
            view.setAlternatingRowColors(True)
            t = QtWidgets.QWidget();
            l = QtWidgets.QVBoxLayout(t);
            l.addWidget(view);
            self.data_tabs.addTab(t, name);
            return view, model

        self.view_out, self.model_out = add_table_tab("Outer")
        self.view_in, self.model_in = add_table_tab("Inner")
        self.view_c1, self.model_c1 = add_table_tab("Conveyor 1")
        self.view_c2, self.model_c2 = add_table_tab("Conveyor 2")
        self.view_c3, self.model_c3 = add_table_tab("Conveyor 3")
        return w


def main():
    app = QtWidgets.QApplication(sys.argv)
    win = MainWindow()
    win.show()
    sys.exit(app.exec())


if __name__ == "__main__":
    main()