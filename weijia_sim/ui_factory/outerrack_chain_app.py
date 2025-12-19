


from __future__ import annotations
import json
import os
import traceback
import bisect
from typing import Any, Dict, Optional, Set, List
import pandas as pd
from PyQt6.QtCore import Qt, QAbstractTableModel, QModelIndex, QThread, pyqtSignal, QTimer
from PyQt6.QtWidgets import (
    QApplication, QMainWindow, QWidget, QTabWidget, QVBoxLayout, QHBoxLayout,
    QPushButton, QTextEdit, QLabel, QFileDialog, QMessageBox, QLineEdit,
    QTableView, QSplitter, QSlider
)

# ---- your project imports ----
from weijia_sim.common.paths import WEIJIA_BASE_DIR
from weijia_sim.common.data_config import (
    OuterRackConfig,
    SimMonitorConfig, SimManagerConfig, InnerRackConfig
)
from weijia_sim.common.config_loader import load_scenario, ScenarioConfig
from weijia_sim.sim_factory.sim_manager import SimManager
from weijia_sim.ui_factory.qt_ext import RackSlotsWidget

INPUT_DIR = os.path.join(WEIJIA_BASE_DIR, "input")
OUTPUT_DIR = os.path.join(WEIJIA_BASE_DIR, "output")


# =========================
# DataFrame -> Qt TableModel
# =========================
class DataFrameModel(QAbstractTableModel):
    def __init__(self, df: pd.DataFrame):
        super().__init__()
        self._df = df

    def rowCount(self, parent: QModelIndex = QModelIndex()) -> int:
        return 0 if self._df is None else len(self._df)

    def columnCount(self, parent: QModelIndex = QModelIndex()) -> int:
        return 0 if self._df is None else len(self._df.columns)

    def data(self, index: QModelIndex, role: int = Qt.ItemDataRole.DisplayRole):
        if not index.isValid() or self._df is None:
            return None
        if role in (Qt.ItemDataRole.DisplayRole, Qt.ItemDataRole.EditRole):
            val = self._df.iat[index.row(), index.column()]
            return "" if pd.isna(val) else str(val)
        return None

    def headerData(self, section: int, orientation: Qt.Orientation, role: int = Qt.ItemDataRole.DisplayRole):
        if self._df is None or role != Qt.ItemDataRole.DisplayRole:
            return None
        if orientation == Qt.Orientation.Horizontal:
            return str(self._df.columns[section])
        return str(section)

    def set_df(self, df: pd.DataFrame):
        self.beginResetModel()
        self._df = df
        self.endResetModel()


# =========================
# Simulation worker thread
# =========================
class SimWorker(QThread):
    log = pyqtSignal(str)
    finished_ok = pyqtSignal(object)  # emits pandas.DataFrame
    finished_err = pyqtSignal(str)

    def __init__(self, scenario: ScenarioConfig, parent=None):
        super().__init__(parent)
        self.scenario = scenario

    def run(self):
        try:
            df = run_simulation(self.scenario, self.log.emit)
            self.finished_ok.emit(df)
        except Exception as e:
            tb = traceback.format_exc()
            self.finished_err.emit(f"{e}\n\n{tb}")


# =========================
# Core: JSON -> configs -> SimManager -> result df
# =========================
def validate_raw(raw: Dict[str, Any]) -> None:
    if "rack" not in raw or "folder_machine" not in raw:
        raise ValueError("JSON 必须包含顶层键：rack 和 folder_machine")

    r = raw["rack"]
    if not (r["upper_min"] <= r["init_upper"] <= r["upper_cap"]):
        raise ValueError("rack 校验失败：upper_min <= init_upper <= upper_cap")
    if not (r["upper_cap"] <= r["total_slots"]):
        raise ValueError("rack 校验失败：upper_cap <= total_slots")


def run_simulation(scenario: ScenarioConfig, log_fn=print) -> pd.DataFrame:
    monitor_cfg = SimMonitorConfig(interval=1.0, enable_log=True)
    manager_cfg = SimManagerConfig(until=10)

    log_fn(f"Running scenario={scenario.name} ...")
    manager = SimManager(
        outer_rack_cfg=scenario.outer_rack_cfg,
        inner_rack_cfg=getattr(scenario, "inner_rack_cfg", InnerRackConfig()),
        folder_cfg=scenario.folder_cfg,
        monitor_cfg=getattr(scenario, "monitor_cfg", monitor_cfg),
        manager_cfg=getattr(scenario, "manager_cfg", manager_cfg),
    )
    manager.run()

    if hasattr(manager, "monitor") and hasattr(manager.monitor, "to_df"):
        try:
            df = manager.monitor.to_df()
            log_fn(f"Loaded ALL results from monitor, rows={len(df)}")
            return df
        except TypeError:
            df = manager.monitor.to_df(target="outer_rack")
            log_fn(f"Loaded Outer results, rows={len(df)}")
            return df

    df_list = []
    csv_outer = os.path.join(OUTPUT_DIR, "monitor_outer_rack.csv")
    if os.path.exists(csv_outer):
        df_list.append(pd.read_csv(csv_outer))
        log_fn(f"Found CSV: {csv_outer}")

    csv_inner = os.path.join(OUTPUT_DIR, "monitor_inner_rack.csv")
    if os.path.exists(csv_inner):
        df_list.append(pd.read_csv(csv_inner))
        log_fn(f"Found CSV: {csv_inner}")

    if df_list:
        df = pd.concat(df_list, ignore_index=True)
        if "sim_time" in df.columns:
            df.sort_values("sim_time", inplace=True)
        log_fn(f"Combined CSV results, total rows={len(df)}")
        return df

    log_fn("No results found, returning empty DataFrame")
    return pd.DataFrame()


# =========================
# Main UI
# =========================
class MainWindow(QMainWindow):
    def __init__(self):
        super().__init__()
        self.setWindowTitle("WEIJIA Scenario Editor & Simulator (Fixed Inner)")
        self.resize(1200, 800)

        self._scenario = None
        self.current_path: Optional[str] = None
        self.current_scenario_name: str = "scenario_001"

        # 动画：外循环上一帧状态
        self._prev_upper = None
        self._prev_lower = None

        # 动画：内循环数据
        # _inner_timeline: {time_float: {slot_id: {pos, item}}}
        self._inner_timeline: Dict[float, Dict[int, Any]] = {}
        # _inner_times: 排序后的时间列表，用于二分查找
        self._inner_times: List[float] = []

        # [逻辑变更] 记录上一帧哪些 slot_id 是 occupied 的
        self._prev_inner_slot_ids: Set[int] = set()

        # bounds
        self._bound_upper_min = None
        self._bound_upper_cap = None
        self._bound_total_slots = None

        # 结果表格 A/B 文件路径（可选）
        self._table_a_path: Optional[str] = None
        self._table_b_path: Optional[str] = None

        # 动画数据 (外循环)
        self._sim_df = None
        self._sim_index = 0

        self.tabs = QTabWidget()
        self.setCentralWidget(self.tabs)

        self.tab_sim = self._build_sim_tab()
        self.tab_editor = self._build_editor_tab()
        self.tab_run = self._build_run_tab()
        self.tab_result = self._build_result_tab()

        self.tabs.addTab(self.tab_sim, "仿真动画")
        self.tabs.addTab(self.tab_editor, "Scenario 编辑")
        self.tabs.addTab(self.tab_run, "运行仿真")
        self.tabs.addTab(self.tab_result, "结果表格")

        self._load_from_input_dir(self.current_scenario_name)

    # ---------- Tabs ----------
    def _build_sim_tab(self) -> QWidget:
        w = QWidget()
        layout = QVBoxLayout(w)

        self.sim_summary = QLabel("upper=0  lower=0  upper_bound=[?, ?]  slots=?")
        layout.addWidget(self.sim_summary)

        self.rack_view = RackSlotsWidget(total_slots=10)

        umin = getattr(self, "_bound_upper_min", None)
        umax = getattr(self, "_bound_upper_cap", None)
        if hasattr(self.rack_view, "set_upper_bound"):
            self.rack_view.set_upper_bound(umin, umax)

        layout.addWidget(self.rack_view)

        row = QHBoxLayout()
        self.btn_play = QPushButton("Play")
        self.btn_pause = QPushButton("Pause")
        self.btn_step = QPushButton("Step")
        self.btn_stop = QPushButton("Stop")
        self.btn_reset = QPushButton("Reset")

        self.slider = QSlider(Qt.Orientation.Horizontal)
        self.slider.setMinimum(0)
        self.slider.setMaximum(0)
        self.lbl = QLabel("t=0")

        row.addWidget(self.btn_play)
        row.addWidget(self.btn_pause)
        row.addWidget(self.btn_step)
        row.addWidget(self.btn_stop)
        row.addWidget(self.btn_reset)
        row.addWidget(self.slider, 1)
        row.addWidget(self.lbl)
        layout.addLayout(row)

        self._play_timer = QTimer(self)
        self._play_timer.setInterval(120)
        self._play_timer.timeout.connect(self._on_tick)

        self.btn_play.clicked.connect(self._on_play)
        self.btn_pause.clicked.connect(self._on_pause)
        self.btn_step.clicked.connect(self._on_step)
        self.btn_stop.clicked.connect(self._on_stop)
        self.btn_reset.clicked.connect(self._on_reset)
        self.slider.valueChanged.connect(self._on_slider)

        return w

    def _build_editor_tab(self) -> QWidget:
        w = QWidget()
        layout = QVBoxLayout(w)

        top = QHBoxLayout()
        self.scenario_name_edit = QLineEdit(self.current_scenario_name)
        self.scenario_name_edit.setPlaceholderText("scenario_001（不带 .json 也行）")
        btn_load = QPushButton("从 input/ 加载")
        btn_save = QPushButton("保存到 input/")
        btn_load_file = QPushButton("打开任意 JSON…")
        btn_save_as = QPushButton("另存为…")

        btn_load.clicked.connect(self.on_load_input)
        btn_save.clicked.connect(self.on_save_input)
        btn_load_file.clicked.connect(self.on_open_any)
        btn_save_as.clicked.connect(self.on_save_as)

        top.addWidget(QLabel("Scenario:"))
        top.addWidget(self.scenario_name_edit, 2)
        top.addWidget(btn_load)
        top.addWidget(btn_save)
        top.addWidget(btn_load_file)
        top.addWidget(btn_save_as)
        layout.addLayout(top)

        splitter = QSplitter(Qt.Orientation.Horizontal)

        left = QWidget()
        left_l = QVBoxLayout(left)
        left_l.addWidget(QLabel("JSON（可直接编辑）:"))
        self.json_edit = QTextEdit()
        self.json_edit.setLineWrapMode(QTextEdit.LineWrapMode.NoWrap)
        left_l.addWidget(self.json_edit)

        right = QWidget()
        right_l = QVBoxLayout(right)
        right_l.addWidget(QLabel("提示：建议固定 snapshot schema（字段稳定），CSV/表格最省心。"))
        right_l.addWidget(QLabel(f"INPUT_DIR = {INPUT_DIR}"))
        right_l.addWidget(QLabel(f"OUTPUT_DIR = {OUTPUT_DIR}"))
        splitter.addWidget(left)
        splitter.addWidget(right)
        splitter.setStretchFactor(0, 4)
        splitter.setStretchFactor(1, 2)

        layout.addWidget(splitter)
        return w

    def _build_run_tab(self) -> QWidget:
        w = QWidget()
        layout = QVBoxLayout(w)

        row = QHBoxLayout()
        self.btn_run = QPushButton("Run Simulation")
        self.btn_run.clicked.connect(self.on_run)
        row.addWidget(self.btn_run)
        row.addStretch(1)
        layout.addLayout(row)

        layout.addWidget(QLabel("运行日志："))
        self.log_edit = QTextEdit()
        self.log_edit.setReadOnly(True)
        self.log_edit.setLineWrapMode(QTextEdit.LineWrapMode.NoWrap)
        layout.addWidget(self.log_edit)

        return w

    def _build_result_tab(self) -> QWidget:
        w = QWidget()
        layout = QVBoxLayout(w)

        self.result_label = QLabel("结果：尚未加载")
        layout.addWidget(self.result_label)

        bar = QHBoxLayout()
        self.btn_load_table_a = QPushButton("Load Table A…")
        self.btn_load_table_b = QPushButton("Load Table B…")
        self.btn_toggle_b = QPushButton("Show/Hide B")

        bar.addWidget(self.btn_load_table_a)
        bar.addWidget(self.btn_load_table_b)
        bar.addWidget(self.btn_toggle_b)
        bar.addStretch(1)
        layout.addLayout(bar)

        self.table_a = QTableView()
        self.table_b = QTableView()

        self.df_model_a = DataFrameModel(pd.DataFrame())
        self.df_model_b = DataFrameModel(pd.DataFrame())

        self.table_a.setModel(self.df_model_a)
        self.table_b.setModel(self.df_model_b)

        self.result_splitter = QSplitter(Qt.Orientation.Horizontal)
        self.result_splitter.addWidget(self.table_a)
        self.result_splitter.addWidget(self.table_b)
        self.result_splitter.setStretchFactor(0, 1)
        self.result_splitter.setStretchFactor(1, 1)
        layout.addWidget(self.result_splitter, 1)

        self.table_b.hide()

        self.btn_load_table_a.clicked.connect(self.on_load_table_a)
        self.btn_load_table_b.clicked.connect(self.on_load_table_b)
        self.btn_toggle_b.clicked.connect(self.on_toggle_table_b)

        # 兼容
        self.table = self.table_a
        self.df_model = self.df_model_a

        return w

    # ---------- Helpers ----------
    def _append_log(self, s: str):
        if hasattr(self, "log_edit") and self.log_edit is not None:
            self.log_edit.append(s)

    def _read_json_from_editor(self) -> Dict[str, Any]:
        txt = self.json_edit.toPlainText().strip()
        if not txt:
            raise ValueError("JSON 编辑器为空")
        return json.loads(txt)

    def _set_json_editor(self, raw: Dict[str, Any]):
        self.json_edit.setPlainText(json.dumps(raw, ensure_ascii=False, indent=2))

    def _load_from_input_dir(self, name: str):
        scenario = load_scenario(name)
        self._scenario = scenario

        raw = scenario.raw
        self.current_scenario_name = scenario.name
        self.scenario_name_edit.setText(scenario.name)
        self._set_json_editor(raw)
        self._append_log(f"Loaded scenario from input/: {scenario.name}")

        self._bound_upper_min = scenario.outer_rack_cfg.upper_min
        self._bound_upper_cap = scenario.outer_rack_cfg.upper_cap
        self._bound_total_slots = scenario.outer_rack_cfg.total_slots

        if hasattr(self.rack_view, "set_upper_bound"):
            self.rack_view.set_upper_bound(self._bound_upper_min, self._bound_upper_cap)

    def _pick_csv(self, title: str) -> Optional[str]:
        path, _ = QFileDialog.getOpenFileName(self, title, OUTPUT_DIR, "CSV Files (*.csv)")
        return path or None

    def _update_result_label(self):
        a = os.path.basename(self._table_a_path) if self._table_a_path else "None"
        b = os.path.basename(self._table_b_path) if self._table_b_path else "None"

        dfa = getattr(self.df_model_a, "_df", None)
        dfb = getattr(self.df_model_b, "_df", None)

        a_info = f"rows={len(dfa)} cols={len(dfa.columns)}" if dfa is not None else "empty"
        b_info = f"rows={len(dfb)} cols={len(dfb.columns)}" if dfb is not None else "empty"

        self.result_label.setText(f"A: {a} ({a_info})   |   B: {b} ({b_info})")

    # ---------- Result tab actions ----------
    def on_load_table_a(self):
        path = self._pick_csv("选择表格 A（CSV）")
        if not path:
            return
        try:
            df = pd.read_csv(path)
        except Exception as e:
            QMessageBox.critical(self, "CSV 读取失败", str(e))
            return

        self._table_a_path = path
        self.df_model_a.set_df(df)
        self.table_a.resizeColumnsToContents()
        self._update_result_label()
        self.tabs.setCurrentWidget(self.tab_result)

    def on_load_table_b(self):
        path = self._pick_csv("选择表格 B（CSV）")
        if not path:
            return
        try:
            df = pd.read_csv(path)
        except Exception as e:
            QMessageBox.critical(self, "CSV 读取失败", str(e))
            return

        self._table_b_path = path
        self.df_model_b.set_df(df)
        self.table_b.resizeColumnsToContents()
        self.table_b.show()
        self._update_result_label()
        self.tabs.setCurrentWidget(self.tab_result)

    def on_toggle_table_b(self):
        dfb = getattr(self.df_model_b, "_df", None)
        if dfb is None or len(dfb) == 0:
            QMessageBox.information(self, "提示", "Table B 为空，请先 Load Table B…")
            return
        self.table_b.setVisible(not self.table_b.isVisible())

    # ---------- Actions ----------
    def on_load_input(self):
        name = self.scenario_name_edit.text().strip() or "scenario_001"
        try:
            self._load_from_input_dir(name)
        except Exception as e:
            QMessageBox.critical(self, "加载失败", str(e))

    def on_save_input(self):
        name = self.scenario_name_edit.text().strip() or "scenario_001"
        if not name.endswith(".json"):
            filename = name + ".json"
        else:
            filename = name
            name = os.path.splitext(name)[0]

        try:
            raw = self._read_json_from_editor()

            path = os.path.join(INPUT_DIR, filename)
            os.makedirs(INPUT_DIR, exist_ok=True)
            with open(path, "w", encoding="utf-8") as f:
                json.dump(raw, f, ensure_ascii=False, indent=2)

            self.current_path = path
            self.current_scenario_name = name
            self._append_log(f"Saved to: {path}")

            self._bound_upper_min = int(raw["rack"]["upper_min"])
            self._bound_upper_cap = int(raw["rack"]["upper_cap"])
            self._bound_total_slots = int(raw["rack"]["total_slots"])
            if hasattr(self.rack_view, "set_upper_bound"):
                self.rack_view.set_upper_bound(self._bound_upper_min, self._bound_upper_cap)
        except Exception as e:
            QMessageBox.critical(self, "保存失败", str(e))

    def on_open_any(self):
        path, _ = QFileDialog.getOpenFileName(self, "选择 JSON", INPUT_DIR, "JSON Files (*.json)")
        if not path:
            return
        try:
            self._scenario: ScenarioConfig = load_scenario(path)
            with open(path, "r", encoding="utf-8") as f:
                raw = json.load(f)

            outer_rack_cfg: OuterRackConfig = self._scenario.outer_rack_cfg
            self._bound_upper_min = outer_rack_cfg.upper_min
            self._bound_upper_cap = outer_rack_cfg.upper_cap
            self._bound_total_slots = outer_rack_cfg.total_slots
            if hasattr(self.rack_view, "set_upper_bound"):
                self.rack_view.set_upper_bound(self._bound_upper_min, self._bound_upper_cap)

            self.current_path = path
            self._set_json_editor(raw)
            self._append_log(f"Opened: {path}")
        except Exception as e:
            QMessageBox.critical(self, "打开失败", str(e))

    def on_save_as(self):
        path, _ = QFileDialog.getSaveFileName(self, "另存为 JSON", INPUT_DIR, "JSON Files (*.json)")
        if not path:
            return
        if not path.endswith(".json"):
            path += ".json"

        try:
            raw = self._read_json_from_editor()
            validate_raw(raw)
            os.makedirs(os.path.dirname(path), exist_ok=True)
            with open(path, "w", encoding="utf-8") as f:
                json.dump(raw, f, ensure_ascii=False, indent=2)
            self.current_path = path
            self._append_log(f"Saved as: {path}")
        except Exception as e:
            QMessageBox.critical(self, "另存失败", str(e))

    def on_run(self):
        if self._scenario is None:
            QMessageBox.critical(self, "无法运行", "请先加载 Scenario")
            return

        self.btn_run.setEnabled(False)
        self._append_log("---- start ----")

        self.worker = SimWorker(self._scenario)
        self.worker.log.connect(self._append_log)
        self.worker.finished_ok.connect(self.on_run_ok)
        self.worker.finished_err.connect(self.on_run_err)
        self.worker.start()

    def on_run_ok(self, df: pd.DataFrame):
        self.btn_run.setEnabled(True)
        self._append_log("---- finished OK ----")

        # 1) 结果表格：默认写入 Table A
        self._table_a_path = "from_simulation"
        self.df_model_a.set_df(df)
        self.table_a.resizeColumnsToContents()
        self._update_result_label()

        # 2) 提取数据
        rack_df = self._extract_rack_df(df)
        # [修复] 提取内循环并排序时间轴
        self._inner_timeline = self._extract_inner_data(df)
        self._inner_times = sorted(self._inner_timeline.keys())

        if len(self._inner_timeline) > 0:
            self._append_log(f"Inner Data Ready: {len(self._inner_timeline)} frames caught.")
        else:
            self._append_log("WARNING: Inner Data is EMPTY. Check if 'inner_rack' is in result.")

        if len(rack_df) > 0:
            self._sim_df = rack_df.reset_index(drop=True)
            self._sim_index = 0

            self.slider.setMinimum(0)
            self.slider.setMaximum(max(0, len(self._sim_df) - 1))

            self._prev_upper = None
            self._prev_lower = None
            # [Fix] 初始化 inner slot 历史
            self._prev_inner_slot_ids = set()

            self._render_frame(0)
            self.tabs.setCurrentWidget(self.tab_sim)
        else:
            self._append_log("No rack columns found for animation (need upper_level).")
            self.tabs.setCurrentWidget(self.tab_result)

    def on_run_err(self, msg: str):
        self.btn_run.setEnabled(True)
        self._append_log("---- finished ERROR ----")
        QMessageBox.critical(self, "仿真失败", msg)

    # ---------- Simulation playback helpers ----------
    def _extract_rack_df(self, df: pd.DataFrame) -> pd.DataFrame:
        """提取外循环数据，并对列进行标准化"""
        if df is None or len(df) == 0:
            return pd.DataFrame()

        d = df.copy()

        # [防御性] 去除列名空格
        d.columns = [str(c).strip() for c in d.columns]

        if "target" in d.columns:
            if (d["target"] == "outer_rack").any():
                d = d[d["target"] == "outer_rack"]
            else:
                mask = d["target"].astype(str).str.contains("rack", case=False, na=False)
                mask = mask & (~d["target"].astype(str).str.contains("inner", case=False, na=False))
                if mask.any():
                    d = d[mask]

        d = d.reset_index(drop=True)

        def first_col(cands):
            for c in cands:
                if c in d.columns:
                    return c
            return None

        ts_col = first_col(["sim_time", "timestamp", "ts", "time"])
        upper_col = first_col(["upper_level", "upper", "upper_lvl", "upperLevel"])
        lower_col = first_col(["lower_level", "lower", "lower_lvl", "lowerLevel"])
        total_col = first_col(["total_slots", "total", "slots"])

        if ts_col and ts_col != "timestamp":
            d.rename(columns={ts_col: "timestamp"}, inplace=True)
        if upper_col and upper_col != "upper_level":
            d.rename(columns={upper_col: "upper_level"}, inplace=True)
        if lower_col and lower_col != "lower_level":
            d.rename(columns={lower_col: "lower_level"}, inplace=True)
        if total_col and total_col != "total_slots":
            d.rename(columns={total_col: "total_slots"}, inplace=True)

        if "upper_level" not in d.columns:
            return pd.DataFrame()

        total_slots = int(d["total_slots"].iloc[0]) if "total_slots" in d.columns else getattr(self.rack_view,
                                                                                               "total_slots", 10)

        if "lower_level" not in d.columns:
            d["lower_level"] = total_slots - d["upper_level"]

        d["upper_level"] = d["upper_level"].astype(int)
        d["lower_level"] = d["lower_level"].astype(int)

        if "timestamp" in d.columns:
            d["timestamp"] = pd.to_numeric(d["timestamp"], errors='coerce').fillna(0)
        else:
            d["timestamp"] = list(range(len(d)))

        if "total_slots" not in d.columns:
            d["total_slots"] = total_slots

        return d

    def _extract_inner_data(self, df: pd.DataFrame) -> Dict[float, Dict[str, Any]]:
        """
        返回: { time: { 'slots': {id: {pos, item}}, 'slot0_pos': int } }
        """
        if df is None or len(df) == 0: return {}

        df_clean = df.copy()
        df_clean.columns = [str(c).strip() for c in df_clean.columns]
        if "target" not in df_clean.columns: return {}

        mask = df_clean["target"].astype(str).str.contains("inner", case=False, na=False)
        sub = df_clean[mask].copy()
        if len(sub) == 0: return {}

        sub["occupied"] = pd.to_numeric(sub["occupied"], errors='coerce').fillna(0)
        sub["position"] = pd.to_numeric(sub["position"], errors='coerce').fillna(-1)
        sub["slot_id"] = pd.to_numeric(sub["slot_id"], errors='coerce').fillna(-1)

        timeline = {}
        for t, group in sub.groupby("sim_time"):
            slots_state = {}
            slot0_pos = 0  # Default

            # 我们需要遍历所有行，哪怕 occupied=0，也要找到 Slot 0 的位置
            # 但通常 CSV 只记录 occupied=1?
            # 如果 CSV 是稀疏的 (只记录有货的)，那我们可能找不到 Slot 0 的位置。
            # [修正] 根据你提供的 CSV，每一帧都有 Slot 0-4 的记录（哪怕 occupied=0）。
            # 所以我们可以放心地找。

            for _, row in group.iterrows():
                try:
                    sid = int(row["slot_id"])
                    pos = int(row["position"])
                    occ = int(row["occupied"])
                    item = str(row["item"]) if occ > 0 else ""

                    if sid == 0:
                        slot0_pos = pos

                    if occ > 0:
                        slots_state[sid] = {'pos': pos, 'item': item}
                except:
                    continue

            timeline[float(t)] = {'slots': slots_state, 'slot0_pos': slot0_pos}

        return timeline

    def _render_frame(self, idx: int):
        if self._sim_df is None or len(self._sim_df) == 0: return

        idx = max(0, min(int(idx), len(self._sim_df) - 1))
        row = self._sim_df.iloc[idx]

        # 1. Outer State
        ts = float(row["timestamp"])
        upper = int(row["upper_level"])
        lower = int(row["lower_level"])
        total = int(row["total_slots"]) if "total_slots" in row.index else getattr(self.rack_view, "total_slots", 10)

        self.rack_view.set_total_slots(total)

        if self._prev_upper is None or self._prev_lower is None or idx == 0:
            self.rack_view.set_state(upper_level=upper, lower_level=lower)
        else:
            pu, pl = self._prev_upper, self._prev_lower
            if upper == pu - 1 and lower == pl + 1:
                self.rack_view.set_state(upper_level=pu, lower_level=pl)
                self.rack_view.transfer_one_from_right()
            else:
                self.rack_view.set_state(upper_level=upper, lower_level=lower)

        self._prev_upper = upper
        self._prev_lower = lower

        # 2. Inner State
        current_data = {'slots': {}, 'slot0_pos': 0}
        if self._inner_times:
            i = bisect.bisect_right(self._inner_times, ts + 0.0001)
            if i > 0:
                current_data = self._inner_timeline.get(self._inner_times[i - 1], {})

        current_slots = current_data.get('slots', {})
        current_slot0_pos = current_data.get('slot0_pos', 0)

        # 转换 UI 格式: {Pos: Item}
        ui_state = {v['pos']: v['item'] for k, v in current_slots.items()}

        # [关键] 传入 slot0_pos 驱动旋转
        self.rack_view.set_inner_state(ui_state, slot0_pos=current_slot0_pos, total_slots=5)

        # 3. Drop Detection (Check if any SLOT ID newly acquired an item)
        prev_slots_keys = getattr(self, "_prev_inner_slot_ids", set())
        current_slots_keys = set(current_slots.keys())
        new_slot_ids = current_slots_keys - prev_slots_keys

        if new_slot_ids:
            target_sid = list(new_slot_ids)[0]
            target_info = current_slots[target_sid]
            target_pos = target_info['pos']
            self.rack_view.inner_drop_to(target_pos)

        self._prev_inner_slot_ids = current_slots_keys

        # 4. UI Text
        self.sim_summary.setText(f"t={ts:.2f} | Outer: U={upper} L={lower} | Inner: {len(ui_state)} items")
        self.lbl.setText(f"t={ts:.1f}")

        self.slider.blockSignals(True)
        self.slider.setValue(idx)
        self.slider.blockSignals(False)

    def _on_slider(self, v: int):
        self._prev_upper = None
        self._prev_lower = None
        self._prev_inner_slot_ids = set()  # Clear inner history
        self._sim_index = int(v)
        self._render_frame(self._sim_index)

    def _on_tick(self):
        if getattr(self.rack_view, "_anim_phase", None) is not None:
            return

        if self._sim_df is None or len(self._sim_df) == 0:
            self._play_timer.stop()
            return

        self._sim_index += 1
        if self._sim_index >= len(self._sim_df):
            self._sim_index = len(self._sim_df) - 1
            self._play_timer.stop()

        self._render_frame(self._sim_index)

    def _on_play(self):
        if self._sim_df is None or len(self._sim_df) == 0:
            return
        self._play_timer.start()

    def _on_pause(self):
        self._play_timer.stop()

    def _on_step(self):
        self._play_timer.stop()
        if self._sim_df is None or len(self._sim_df) == 0:
            return
        self._sim_index = min(self._sim_index + 1, len(self._sim_df) - 1)
        self._render_frame(self._sim_index)

    def _on_stop(self):
        self._play_timer.stop()

    def _on_reset(self):
        self._play_timer.stop()
        self._prev_upper = None
        self._prev_lower = None
        self._prev_inner_slot_ids = set()

        if self._sim_df is None or len(self._sim_df) == 0:
            self._sim_index = 0
            self.slider.blockSignals(True)
            self.slider.setValue(0)
            self.slider.blockSignals(False)
            self.lbl.setText("t=0")
            return

        self._sim_index = 0
        self._render_frame(0)


def main():
    app = QApplication([])
    win = MainWindow()
    win.show()
    app.exec()


if __name__ == "__main__":
    main()



