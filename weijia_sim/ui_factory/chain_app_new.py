# chain_app_new.py  V2.5

from __future__ import annotations
import io
import sys
import bisect
import ast
import glob
import json
from contextlib import redirect_stdout
from pathlib import Path
from typing import List, Tuple, Dict, Optional, Any
from dataclasses import dataclass

import pandas as pd
from PyQt6 import QtCore, QtWidgets
from PyQt6.QtGui import QFont


# 引入你的仿真组件
try:
    from weijia_sim.common.config_loader import load_scenario
    from weijia_sim.common.data_config import SimMonitorConfig, SimManagerConfig
    from weijia_sim.sim_factory.logger import get_logger
    from weijia_sim.sim_factory.sim_manager import SimManager
except ImportError:
    print("⚠️ Warning: weijia_sim module not found. Simulation run might fail, but UI will open.")

# 引入配置驱动版 PhysicalPanel（AII_qt.py 同目录）
from AII_qt import (
    PhysicalPanel,
    Frame,
    load_frames_long as load_inner_frames_raw,
    ConveyorCellState,
)

# ==========================================
# [配置] 路径配置
# ==========================================
WEIJIA_BASE_DIR = Path(__file__).parent.parent.parent

DEFAULT_CSV_DIR = WEIJIA_BASE_DIR / r"weijia_sim\output"
if not DEFAULT_CSV_DIR.exists():
    DEFAULT_CSV_DIR = Path.cwd() / "output"
    if not DEFAULT_CSV_DIR.exists():
        DEFAULT_CSV_DIR = Path.cwd()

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
    stall: bool


def load_outer_frames(csv_path: Path) -> Tuple[pd.DataFrame, List[OuterFrame]]:
    if not csv_path or not csv_path.exists():
        return pd.DataFrame(), []

    df = pd.read_csv(csv_path)
    if df is None or len(df) == 0:
        return pd.DataFrame(), []

    d = df.copy()

    col_map = {
        "upper_level": ["upper"],
        "lower_level": ["lower"],
        "total_slots": ["total"],
        "sim_time": ["time", "ts", "timestamp"],
        "stall_status": ["stall", "is_stalled", "blocked", "outer_1_stall"],
    }
    for k, v_list in col_map.items():
        if k not in d.columns:
            for v in v_list:
                found = next((c for c in d.columns if v.lower() in c.lower()), None)
                if found:
                    d.rename(columns={found: k}, inplace=True)
                    break

    if "sim_time" not in d.columns:
        d["sim_time"] = range(len(d))
    if "total_slots" not in d.columns:
        d["total_slots"] = 10

    if "stall_status" not in d.columns:
        d["stall_status"] = False
    else:
        d["stall_status"] = d["stall_status"].apply(lambda x: str(x).lower() in ["true", "1", "yes", "t"])

    d["upper_level"] = pd.to_numeric(d.get("upper_level", 0), errors="coerce").fillna(0).astype(int)
    d["lower_level"] = pd.to_numeric(d.get("lower_level", 0), errors="coerce").fillna(0).astype(int)
    d.sort_values("sim_time", inplace=True)

    frames = [
        OuterFrame(
            float(r["sim_time"]),
            int(r["upper_level"]),
            int(r["lower_level"]),
            int(r["total_slots"]),
            bool(r["stall_status"]),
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


def load_conveyor_frames(csv_path: Path, conveyor_name: str) -> Tuple[pd.DataFrame, List[ConveyorFrame], List[float], int]:
    if not csv_path or not csv_path.exists():
        return pd.DataFrame(), [], [], 0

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

    n_slots = int(d["position"].max()) + 1 if len(d) else 0
    n_slots = max(1, n_slots)

    frames: List[ConveyorFrame] = []
    times: List[float] = []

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
# 仿真 Worker 线程
# =========================
class SimulationWorker(QtCore.QThread):
    log_signal = QtCore.pyqtSignal(str)
    finished_signal = QtCore.pyqtSignal()
    error_signal = QtCore.pyqtSignal(str)

    def __init__(self, scenario_name: str, duration: int):
        super().__init__()
        self.scenario_name = scenario_name
        self.duration = duration

    def run(self):
        try:
            f = io.StringIO()
            with redirect_stdout(f):
                self.log_signal.emit(f"🚀 开始运行场景: {self.scenario_name} (时长: {self.duration}s)")
                try:
                    scenario = load_scenario(self.scenario_name)
                    get_logger(filename=self.scenario_name)
                    manager = SimManager(
                        scenario_cfg=scenario,
                        monitor_cfg=SimMonitorConfig(interval=1, enable_log=True),
                        manager_cfg=SimManagerConfig(until=self.duration),
                    )
                    manager.run()
                    self.log_signal.emit("仿真完成，正在保存数据到 output/ ...")
                    save_path = manager.save_info()
                    print("records saved:", save_path)
                    self.log_signal.emit(f.getvalue())
                    self.finished_signal.emit()
                except NameError:
                    self.log_signal.emit("❌ 仿真模块导入失败，无法运行实际仿真。")
                    self.error_signal.emit("weijia_sim 模块未正确导入。")
        except PermissionError:
            error_msg = (
                "❌ 保存失败：权限被拒绝！\n"
                "原因：目标 CSV 文件可能正在被 Excel 或其他程序占用。\n"
                "解决：请关闭所有已打开的 output 目录下的 CSV 文件，然后重试。"
            )
            self.error_signal.emit(error_msg)
        except Exception:
            import traceback
            self.error_signal.emit(traceback.format_exc())


# =========================
# 支持 Ctrl+滚轮 缩放 的 JSON 编辑器
# =========================
class ZoomPlainTextEdit(QtWidgets.QPlainTextEdit):
    def __init__(self, parent=None):
        super().__init__(parent)
        self._font_pt = 12
        f = QFont("Consolas")
        f.setPointSize(self._font_pt)
        self.setFont(f)

    def wheelEvent(self, e):
        # Ctrl + 滚轮 => 缩放字体
        if e.modifiers() & QtCore.Qt.KeyboardModifier.ControlModifier:
            delta = e.angleDelta().y()
            if delta > 0:
                self._font_pt = min(40, self._font_pt + 1)
            elif delta < 0:
                self._font_pt = max(7, self._font_pt - 1)
            f = self.font()
            f.setPointSize(self._font_pt)
            self.setFont(f)
            e.accept()
            return
        super().wheelEvent(e)


# =========================
# 顶层 JSON 编辑页
# =========================
class JsonEditorPage(QtWidgets.QWidget):
    saved = QtCore.pyqtSignal(str)  # path str

    def __init__(self, json_path: Path, parent=None):
        super().__init__(parent)
        self.json_path = Path(json_path)

        layout = QtWidgets.QVBoxLayout(self)
        layout.setContentsMargins(12, 12, 12, 12)
        layout.setSpacing(10)

        top_row = QtWidgets.QHBoxLayout()
        self.lbl_path = QtWidgets.QLabel(str(self.json_path))
        self.lbl_path.setStyleSheet("color:#444; font-family: monospace;")
        top_row.addWidget(self.lbl_path, 1)

        self.btn_reload = QtWidgets.QPushButton("↻ Reload")
        self.btn_reload.clicked.connect(self.reload_from_disk)
        top_row.addWidget(self.btn_reload, 0)
        layout.addLayout(top_row)

        self.editor = ZoomPlainTextEdit()
        # ✅ 浅色主题
        self.editor.setStyleSheet(
            "QPlainTextEdit{background:#FFFFFF; color:#111; border:1px solid #D0D7DE; border-radius:8px; padding:10px;}"
        )
        self.editor.setLineWrapMode(QtWidgets.QPlainTextEdit.LineWrapMode.NoWrap)
        layout.addWidget(self.editor, 1)

        hint = QtWidgets.QLabel("提示：Ctrl + 鼠标滚轮 可放大/缩小字体；普通滚轮为滚动。")
        hint.setStyleSheet("color:#666; font-size:11px;")
        layout.addWidget(hint, 0)

        bottom_row = QtWidgets.QHBoxLayout()
        bottom_row.addStretch(1)

        self.btn_save = QtWidgets.QPushButton("💾 Save")
        self.btn_save.setFixedHeight(34)
        self.btn_save.setStyleSheet("background:#4CAF50; color:white; font-weight:bold; border-radius:4px; padding:6px 14px;")
        self.btn_save.clicked.connect(self.on_save)

        self.btn_save_as = QtWidgets.QPushButton("📝 Save As...")
        self.btn_save_as.setFixedHeight(34)
        self.btn_save_as.setStyleSheet("background:#673AB7; color:white; font-weight:bold; border-radius:4px; padding:6px 14px;")
        self.btn_save_as.clicked.connect(self.on_save_as)

        bottom_row.addWidget(self.btn_save)
        bottom_row.addWidget(self.btn_save_as)
        layout.addLayout(bottom_row)

        self.reload_from_disk()

    def _validate_json_text(self, text: str) -> Optional[dict]:
        try:
            return json.loads(text)
        except Exception as e:
            QtWidgets.QMessageBox.critical(self, "JSON 格式错误", f"当前文本不是合法 JSON：\n{e}")
            return None

    def reload_from_disk(self):
        if not self.json_path.exists():
            self.editor.setPlainText("")
            self.lbl_path.setText(f"{self.json_path}  (NOT FOUND)")
            return
        try:
            raw = self.json_path.read_text(encoding="utf-8")
            try:
                obj = json.loads(raw)
                pretty = json.dumps(obj, ensure_ascii=False, indent=2)
                self.editor.setPlainText(pretty)
            except Exception:
                self.editor.setPlainText(raw)
            self.lbl_path.setText(str(self.json_path))
        except Exception as e:
            QtWidgets.QMessageBox.critical(self, "读取失败", str(e))

    def on_save(self):
        obj = self._validate_json_text(self.editor.toPlainText())
        if obj is None:
            return
        try:
            self.json_path.write_text(json.dumps(obj, ensure_ascii=False, indent=2), encoding="utf-8")
            self.saved.emit(str(self.json_path))
            QtWidgets.QMessageBox.information(self, "保存成功", f"已保存：\n{self.json_path}")
        except Exception as e:
            QtWidgets.QMessageBox.critical(self, "保存失败", str(e))

    def on_save_as(self):
        obj = self._validate_json_text(self.editor.toPlainText())
        if obj is None:
            return

        default_dir = str(INPUT_DIR) if INPUT_DIR.exists() else str(Path.cwd())
        fn, _ = QtWidgets.QFileDialog.getSaveFileName(
            self,
            "另存为 JSON",
            str(Path(default_dir) / self.json_path.name),
            "JSON Files (*.json);;All Files (*)",
        )
        if not fn:
            return
        new_path = Path(fn)
        if new_path.suffix.lower() != ".json":
            new_path = new_path.with_suffix(".json")

        try:
            new_path.write_text(json.dumps(obj, ensure_ascii=False, indent=2), encoding="utf-8")
            self.json_path = new_path
            self.lbl_path.setText(str(self.json_path))
            self.saved.emit(str(self.json_path))
            QtWidgets.QMessageBox.information(self, "另存成功", f"已另存为：\n{self.json_path}")
        except Exception as e:
            QtWidgets.QMessageBox.critical(self, "另存失败", str(e))


# =========================
# 主窗口
# =========================
class MainWindow(QtWidgets.QMainWindow):
    def __init__(self):
        super().__init__()
        self.setWindowTitle("Unified Sim: Dynamic Control & Visualization (V2.5)")
        self.resize(1500, 900)

        self.conveyor_data: Dict[str, Any] = {}

        self.outer_frames: List[OuterFrame] = []
        self.outer_df = None
        self.inner_frames: List[Frame] = []
        self.inner_df = None

        self.playing = False
        self.step_ms = 300
        self.acc_ms = 0.0
        self.k = 0
        self._prev_upper = None

        self.current_scenario_config: Dict[str, Any] = {}

        self.tabs = QtWidgets.QTabWidget()
        self.tabs.setTabsClosable(True)
        self.tabs.tabCloseRequested.connect(self.on_top_tab_close_requested)
        self.setCentralWidget(self.tabs)

        self.tab_sim = self._build_simulation_tab()
        self.tab_data = self._build_data_tab()

        self.tabs.addTab(self.tab_sim, " Simulation (Run & View) ")
        self.tabs.addTab(self.tab_data, " Raw Data Tables ")
        self._hide_fixed_tab_close_buttons()

        self._refresh_scenarios()

        self.timer = QtCore.QTimer(self)
        self.timer.timeout.connect(self._tick)
        self.timer.start(16)
        self.clock = QtCore.QElapsedTimer()
        self.clock.start()

    def _hide_fixed_tab_close_buttons(self):
        bar = self.tabs.tabBar()
        for idx in (0, 1):
            bar.setTabButton(idx, QtWidgets.QTabBar.ButtonPosition.LeftSide, None)
            bar.setTabButton(idx, QtWidgets.QTabBar.ButtonPosition.RightSide, None)

    def on_top_tab_close_requested(self, index: int):
        if index in (0, 1):
            self._hide_fixed_tab_close_buttons()
            return
        w = self.tabs.widget(index)
        self.tabs.removeTab(index)
        if w is not None:
            w.deleteLater()
        self._hide_fixed_tab_close_buttons()

    def _open_selected_json_as_top_tab(self):
        scenario_name = self.combo_scenarios.currentText().strip()
        if not scenario_name or "not found" in scenario_name or "No .json" in scenario_name:
            QtWidgets.QMessageBox.warning(self, "提示", "请选择有效的场景文件。")
            return

        json_path = INPUT_DIR / f"{scenario_name}.json"
        if not json_path.exists():
            QtWidgets.QMessageBox.critical(self, "错误", f"文件不存在：\n{json_path}")
            return

        for i in range(2, self.tabs.count()):
            w = self.tabs.widget(i)
            if isinstance(w, JsonEditorPage) and Path(w.json_path) == json_path:
                self.tabs.setCurrentIndex(i)
                self._hide_fixed_tab_close_buttons()
                return

        page = JsonEditorPage(json_path)
        page.saved.connect(self._on_json_saved_refresh)

        idx = self.tabs.addTab(page, f" {json_path.stem}.json ")
        self.tabs.setCurrentIndex(idx)
        self._hide_fixed_tab_close_buttons()

    def _on_json_saved_refresh(self, saved_path_str: str):
        saved_path = Path(saved_path_str)
        self._refresh_scenarios()

        if saved_path.exists() and saved_path.suffix.lower() == ".json":
            try:
                if INPUT_DIR.exists() and saved_path.parent.resolve() == INPUT_DIR.resolve():
                    stem = saved_path.stem
                    idx = self.combo_scenarios.findText(stem)
                    if idx >= 0:
                        self.combo_scenarios.setCurrentIndex(idx)
                else:
                    QtWidgets.QMessageBox.information(
                        self,
                        "提示",
                        f"已保存：\n{saved_path}\n\n注意：只有放在 input 目录下的 JSON 才会出现在下拉框中。\n当前 input 目录：\n{INPUT_DIR}",
                    )
            except Exception:
                pass

    # -------------------------
    # Simulation Tab UI
    # -------------------------
    def _build_simulation_tab(self):
        wrapper = QtWidgets.QWidget()
        main_layout = QtWidgets.QHBoxLayout(wrapper)
        main_layout.setContentsMargins(0, 0, 0, 0)

        splitter = QtWidgets.QSplitter(QtCore.Qt.Orientation.Horizontal)
        splitter.setHandleWidth(5)
        splitter.setStyleSheet("QSplitter::handle { background-color: #DDD; }")
        main_layout.addWidget(splitter)

        left_panel = QtWidgets.QWidget()
        left_panel.setMinimumWidth(320)
        left_panel.setMaximumWidth(600)
        left_panel.setStyleSheet("background-color: #F8F9FA; border-right: 1px solid #DDD;")

        left_layout = QtWidgets.QVBoxLayout(left_panel)
        left_layout.setContentsMargins(15, 15, 15, 15)
        left_layout.setSpacing(15)

        grp1 = QtWidgets.QGroupBox("1. Simulation Execution")
        grp1.setStyleSheet(
            "QGroupBox { font-weight: bold; border: 1px solid #CCC; border-radius: 6px; margin-top: 10px; }"
            "QGroupBox::title { subcontrol-origin: margin; left: 10px; padding: 0 5px; background-color: #F8F9FA;}"
        )
        l1 = QtWidgets.QVBoxLayout(grp1)
        l1.setSpacing(10)
        l1.setContentsMargins(10, 20, 10, 10)

        l1.addWidget(QtWidgets.QLabel("Select Scenario (input/*.json):"))

        row_scn = QtWidgets.QHBoxLayout()
        self.combo_scenarios = QtWidgets.QComboBox()
        self.combo_scenarios.currentTextChanged.connect(self.on_scenario_changed)
        row_scn.addWidget(self.combo_scenarios, 1)

        self.btn_open_json = QtWidgets.QPushButton("📂 Open")
        self.btn_open_json.setFixedHeight(28)
        self.btn_open_json.setStyleSheet("background:#1976D2; color:white; font-weight:bold; border-radius:4px; padding:4px 10px;")
        self.btn_open_json.clicked.connect(self._open_selected_json_as_top_tab)
        row_scn.addWidget(self.btn_open_json, 0)
        l1.addLayout(row_scn)

        time_layout = QtWidgets.QHBoxLayout()
        time_layout.addWidget(QtWidgets.QLabel("Duration (s):"))
        self.spin_duration = QtWidgets.QSpinBox()
        self.spin_duration.setRange(1, 99999)
        self.spin_duration.setValue(30)
        time_layout.addWidget(self.spin_duration)
        l1.addLayout(time_layout)

        self.btn_run_sim = QtWidgets.QPushButton("🚀 Run Simulation")
        self.btn_run_sim.setFixedHeight(40)
        self.btn_run_sim.setStyleSheet("background-color: #4CAF50; color: white; font-weight: bold; border-radius: 4px;")
        self.btn_run_sim.clicked.connect(self.on_run_simulation)
        l1.addWidget(self.btn_run_sim)

        self.txt_sim_log = QtWidgets.QTextEdit()
        self.txt_sim_log.setPlaceholderText("Simulation logs will appear here...")
        self.txt_sim_log.setReadOnly(True)
        self.txt_sim_log.setMaximumHeight(500)
        self.txt_sim_log.setStyleSheet(
            "background-color: #222; color: #00E676; font-family: monospace; font-size: 11px; border-radius: 4px;"
        )
        l1.addWidget(self.txt_sim_log)

        left_layout.addWidget(grp1, 0)

        grp2 = QtWidgets.QGroupBox("2. Load Data Sources")
        grp2.setStyleSheet(
            "QGroupBox { font-weight: bold; border: 1px solid #CCC; border-radius: 6px; margin-top: 10px; }"
            "QGroupBox::title { subcontrol-origin: margin; left: 10px; padding: 0 5px; background-color: #F8F9FA;}"
        )
        l2 = QtWidgets.QVBoxLayout(grp2)
        l2.setSpacing(8)
        l2.setContentsMargins(10, 20, 10, 10)

        self.lbl_status = QtWidgets.QLabel("Status: No data loaded")
        self.lbl_status.setStyleSheet("color: #666; font-size: 11px;")
        l2.addWidget(self.lbl_status)

        self.btn_load_auto = self._create_styled_btn("⚡ 一键自动加载 (Auto Load)", "#673AB7")
        self.btn_load_auto.clicked.connect(self.on_load_hardcoded_files)
        l2.addWidget(self.btn_load_auto)
        left_layout.addWidget(grp2, 0)

        grp3 = QtWidgets.QGroupBox("3. Playback Controls")
        grp3.setStyleSheet(
            "QGroupBox { font-weight: bold; border: 1px solid #CCC; border-radius: 6px; margin-top: 10px; }"
            "QGroupBox::title { subcontrol-origin: margin; left: 10px; padding: 0 5px; background-color: #F8F9FA;}"
        )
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

        right_panel = QtWidgets.QWidget()
        right_panel.setStyleSheet("background-color: white;")
        right_layout = QtWidgets.QVBoxLayout(right_panel)
        right_layout.setContentsMargins(10, 10, 10, 10)

        self.view_container = QtWidgets.QFrame()
        self.view_container.setStyleSheet("border: 1px solid #DDD; border-radius: 4px;")
        self.vc_layout = QtWidgets.QVBoxLayout(self.view_container)

        self.phys_panel = QtWidgets.QLabel("Loading layout...")
        self.vc_layout.addWidget(self.phys_panel)

        bottom_bar = QtWidgets.QWidget()
        bottom_bar.setFixedHeight(50)
        bb_layout = QtWidgets.QHBoxLayout(bottom_bar)

        self.lbl_time = QtWidgets.QLabel("t=0.00")
        self.lbl_time.setFixedWidth(80)
        self.lbl_time.setStyleSheet("font-family: monospace; font-size: 14px; font-weight: bold; color: #333;")

        self.frame_slider = QtWidgets.QSlider(QtCore.Qt.Orientation.Horizontal)
        self.frame_slider.setStyleSheet(
            "QSlider::groove:horizontal { height: 8px; background: #E0E0E0; border-radius: 4px; }"
            "QSlider::handle:horizontal { background: #4A90E2; width: 16px; margin: -4px 0; border-radius: 8px; border: 1px solid #357ABD; }"
            "QSlider::sub-page:horizontal { background: #A4C6E9; border-radius: 4px; }"
        )

        bb_layout.addWidget(QtWidgets.QLabel("Timeline:"))
        bb_layout.addWidget(self.frame_slider)
        bb_layout.addWidget(self.lbl_time)

        right_layout.addWidget(self.view_container, 1)
        right_layout.addWidget(bottom_bar, 0)

        splitter.addWidget(left_panel)
        splitter.addWidget(right_panel)
        splitter.setSizes([350, 1150])

        self.btn_play.clicked.connect(self.on_play)
        self.btn_pause.clicked.connect(self.on_pause)
        self.btn_step.clicked.connect(self.on_step)
        self.btn_reset.clicked.connect(self.on_reset)
        self.speed_slider.valueChanged.connect(lambda v: setattr(self, "step_ms", v))
        self.frame_slider.valueChanged.connect(self.on_seek)

        return wrapper

    def _create_styled_btn(self, text, base_color):
        btn = QtWidgets.QPushButton(text)
        btn.setStyleSheet(
            f"QPushButton {{ background-color: {base_color}; color: white; border: none; padding: 6px; "
            f"border-radius: 4px; font-weight: bold; text-align: left; padding-left: 15px; }} "
            f"QPushButton:hover {{ background-color: {base_color}DD; }} "
            f"QPushButton:pressed {{ background-color: #555555; }}"
        )
        btn.setCursor(QtCore.Qt.CursorShape.PointingHandCursor)
        return btn

    def _refresh_scenarios(self):
        self.combo_scenarios.blockSignals(True)
        self.combo_scenarios.clear()

        if not INPUT_DIR.exists():
            self.combo_scenarios.addItem("input folder not found")
            self.combo_scenarios.blockSignals(False)
            return

        files = sorted(glob.glob(str(INPUT_DIR / "*.json")))
        if not files:
            self.combo_scenarios.addItem("No .json files found")
            self.combo_scenarios.blockSignals(False)
            return

        for f in files:
            self.combo_scenarios.addItem(Path(f).stem)

        self.combo_scenarios.blockSignals(False)

        if self.combo_scenarios.count() > 0:
            self.on_scenario_changed(self.combo_scenarios.currentText())

    def on_scenario_changed(self, scenario_name: str):
        if not scenario_name or "not found" in scenario_name or "No .json" in scenario_name:
            return

        json_path = INPUT_DIR / f"{scenario_name}.json"
        if not json_path.exists():
            return

        try:
            with open(json_path, "r", encoding="utf-8") as f:
                new_config = json.load(f)

            self.current_scenario_config = new_config

            if self.phys_panel:
                self.vc_layout.removeWidget(self.phys_panel)
                self.phys_panel.deleteLater()

            self.phys_panel = PhysicalPanel(new_config)
            self.vc_layout.addWidget(self.phys_panel)

            self.lbl_status.setText(f"Layout Updated: {scenario_name}")
            self.on_reset()
        except Exception as e:
            self.lbl_status.setText(f"Error loading layout: {e}")

    def on_run_simulation(self):
        name = self.combo_scenarios.currentText()
        if not name or "not found" in name or "No .json" in name:
            QtWidgets.QMessageBox.warning(self, "提示", "请选择有效的场景文件。")
            return

        self.btn_run_sim.setEnabled(False)
        self.btn_run_sim.setText("Running...")
        self.txt_sim_log.clear()

        self.sim_worker = SimulationWorker(name, self.spin_duration.value())
        self.sim_worker.log_signal.connect(self.update_sim_log)
        self.sim_worker.finished_signal.connect(self.on_sim_finished)
        self.sim_worker.error_signal.connect(self.on_sim_error)
        self.sim_worker.start()

    def update_sim_log(self, text: str):
        self.txt_sim_log.append(text)
        sb = self.txt_sim_log.verticalScrollBar()
        sb.setValue(sb.maximum())

    def on_sim_finished(self):
        self.btn_run_sim.setEnabled(True)
        self.btn_run_sim.setText("🚀 Run Simulation")
        self.txt_sim_log.append("\n✅ Simulation Completed.")
        QtWidgets.QMessageBox.information(self, "Done", "仿真已完成，请使用下方的 Auto Load 按钮加载数据。")

    def on_sim_error(self, err_msg: str):
        self.btn_run_sim.setEnabled(True)
        self.btn_run_sim.setText("🚀 Run Simulation")
        self.txt_sim_log.append(f"\n❌ Error:\n{err_msg}")
        QtWidgets.QMessageBox.critical(self, "Simulation Error", f"仿真出错:\n{err_msg}")

    def on_load_hardcoded_files(self):
        if not DEFAULT_CSV_DIR.exists():
            QtWidgets.QMessageBox.critical(self, "错误", f"默认文件夹不存在:\n{DEFAULT_CSV_DIR}")
            return

        cfg = self.current_scenario_config
        if not cfg:
            QtWidgets.QMessageBox.warning(self, "警告", "当前配置为空，请检查 JSON 文件。")
            return

        self.lbl_status.setText("Auto matching files dynamically...")
        loaded_list = []
        all_csvs = list(DEFAULT_CSV_DIR.glob("*.csv"))

        if not all_csvs:
            QtWidgets.QMessageBox.warning(self, "警告", "输出目录下没有找到任何 CSV 文件。\n请先运行仿真。")
            return

        def find_file_by_id(target_id):
            if not target_id:
                return None
            t = target_id.lower()
            for p in all_csvs:
                if t in p.name.lower():
                    return p
            return None

        outer_list = cfg.get("outer_rack", [])
        if outer_list:
            oid = outer_list[0].get("id")
            f_path = find_file_by_id(oid)
            if f_path:
                self._execute_load_outer(f_path)
                self.data_tabs.setTabText(0, oid)
                loaded_list.append(f"✅ Outer ({oid})")
            else:
                loaded_list.append(f"❌ Missing Outer: {oid}")

        inner_list = cfg.get("inner_rack", [])
        if inner_list:
            iid = inner_list[0].get("id")
            f_path = find_file_by_id(iid)
            if f_path:
                self._execute_load_inner(f_path)
                self.data_tabs.setTabText(1, iid)
                loaded_list.append(f"✅ Inner ({iid})")
            else:
                loaded_list.append(f"❌ Missing Inner: {iid}")

        while self.data_tabs.count() > 2:
            self.data_tabs.removeTab(2)
        self.conveyor_data.clear()

        conv_configs = cfg.get("conveyors", [])
        if not hasattr(self.phys_panel, "devices"):
            QtWidgets.QMessageBox.warning(self, "Error", "Physical Panel not ready.")
            return

        for c_cfg in conv_configs:
            cid = c_cfg.get("id")
            f_path = find_file_by_id(cid)
            real_widget = self.phys_panel.devices.get(cid)

            if f_path and real_widget:
                try:
                    df, frames, times, n = load_conveyor_frames(f_path, cid)
                    view, model = self._add_table_tab_dynamic(cid)
                    model.set_df(df)
                    view.resizeColumnsToContents()

                    real_widget.set_total_slots(n)

                    self.conveyor_data[cid] = {
                        "frames": frames,
                        "times": times,
                        "widget": real_widget,
                        "model": model,
                        "view": view,
                    }
                    loaded_list.append(f"✅ Conv ({cid})")
                except Exception as e:
                    loaded_list.append(f"⚠️ Error {cid}: {e}")
            else:
                if not f_path:
                    loaded_list.append(f"⚪ No CSV for: {cid} (Skipped)")
                elif not real_widget:
                    loaded_list.append(f"❌ Widget Missing: {cid}")

        self.on_reset()
        QtCore.QTimer.singleShot(100, lambda: self.phys_panel.update())

        msg = "动态加载报告：\n" + ", ".join(loaded_list)
        QtWidgets.QMessageBox.information(self, "加载成功", msg)
        self.lbl_status.setText(f"Loaded {len(self.conveyor_data)} conveyors dynamically.")

    def _execute_load_outer(self, path: Path):
        try:
            self.outer_df, self.outer_frames = load_outer_frames(path)
            self.model_out.set_df(self.outer_df)
            self.view_out.resizeColumnsToContents()
            self.frame_slider.setMaximum(max(0, len(self.outer_frames) - 1))
            self.on_reset()
            if self.outer_frames and hasattr(self.phys_panel, "outer_widget"):
                self.phys_panel.outer_widget.set_total_slots(self.outer_frames[0].total)
                QtCore.QTimer.singleShot(50, lambda: self.phys_panel.update())
        except Exception as e:
            print(f"Error loading Outer: {e}")

    def _execute_load_inner(self, path: Path):
        try:
            self.inner_frames = load_inner_frames_raw(path)
            self.inner_df = pd.read_csv(path)
            self.model_in.set_df(self.inner_df)
            self.view_in.resizeColumnsToContents()
            if hasattr(self.phys_panel, "inner_widget"):
                self.phys_panel.inner_widget.set_frames(self.inner_frames)
        except Exception as e:
            print(f"Error loading Inner: {e}")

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

        for _, data in self.conveyor_data.items():
            if data.get("widget"):
                data["widget"].clear()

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
        if hasattr(self.phys_panel, "outer_widget") and self.phys_panel.outer_widget:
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

        if hasattr(self.phys_panel, "outer_widget") and self.phys_panel.outer_widget:
            if logic_step:
                if self._prev_upper is not None and f_curr.upper < self._prev_upper:
                    self.phys_panel.outer_widget.transfer_one_from_right()
                self._prev_upper = f_curr.upper

            self.phys_panel.outer_widget.set_state(f_curr.upper, f_curr.lower)
            self.phys_panel.outer_widget.set_stall_status(f_curr.stall)

        if self.inner_frames and hasattr(self.phys_panel, "inner_widget") and self.phys_panel.inner_widget:
            self.phys_panel.inner_widget.set_time(cur_time)

        for _, data in self.conveyor_data.items():
            frames = data.get("frames")
            times = data.get("times")
            widget = data.get("widget")
            if widget and frames:
                fr = pick_conveyor_frame(frames, times, cur_time)
                if fr:
                    widget.set_cells(fr.cells)

    def _build_data_tab(self):
        w = QtWidgets.QWidget()
        layout = QtWidgets.QVBoxLayout(w)
        self.data_tabs = QtWidgets.QTabWidget()
        layout.addWidget(self.data_tabs)

        self.view_out, self.model_out = self._add_table_tab_helper("Outer")
        self.view_in, self.model_in = self._add_table_tab_helper("Inner")
        return w

    def _add_table_tab_helper(self, name: str):
        view = QtWidgets.QTableView()
        model = DataFrameModel()
        view.setModel(model)
        view.setAlternatingRowColors(True)
        t = QtWidgets.QWidget()
        l = QtWidgets.QVBoxLayout(t)
        l.addWidget(view)
        self.data_tabs.addTab(t, name)
        return view, model

    def _add_table_tab_dynamic(self, name: str):
        return self._add_table_tab_helper(name)


def main():
    app = QtWidgets.QApplication(sys.argv)
    win = MainWindow()
    win.show()
    sys.exit(app.exec())


if __name__ == "__main__":
    main()
