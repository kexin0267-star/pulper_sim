from __future__ import annotations

import json
import os
import traceback
from dataclasses import asdict
from typing import Any, Dict, Optional

import pandas as pd
from PyQt6.QtCore import Qt, QAbstractTableModel, QModelIndex, QThread, pyqtSignal, QTimer
from PyQt6.QtWidgets import (
    QApplication, QMainWindow, QWidget, QTabWidget, QVBoxLayout, QHBoxLayout,
    QPushButton, QTextEdit, QLabel, QFileDialog, QMessageBox, QLineEdit,
    QTableView, QSplitter, QSlider
)
from contourpy.array import outer_offsets_from_list_of_offsets

# ---- your project imports ----
from weijia_sim.common.paths import WEIJIA_BASE_DIR
from weijia_sim.common.data_config import (
    OuterRackConfig, FolderMachineConfig,
    SimMonitorConfig, SimManagerConfig, InnerRackConfig
)
from weijia_sim.common.config_loader import load_scenario, ScenarioConfig  # 你已有的 loader
from weijia_sim.sim_factory.sim_manager import SimManager               # 按你的实际路径改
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

    # 你已有的约束（可继续加）
    r = raw["outer_rack"]
    if not (r["upper_min"] <= r["init_upper"] <= r["upper_cap"]):
        raise ValueError("rack 校验失败：upper_min <= init_upper <= upper_cap")
    if not (r["upper_cap"] <= r["total_slots"]):
        raise ValueError("rack 校验失败：upper_cap <= total_slots")


def run_simulation(scenario:ScenarioConfig, log_fn=print) -> pd.DataFrame:
    """
    你只需要把这一段对齐你现有 SimManager 的接口即可。
    """


    # 这两个如果你也想进 JSON，后面可以扩展 raw["monitor"], raw["manager"]
    monitor_cfg = SimMonitorConfig(interval=1.0, enable_log=True)
    manager_cfg = SimManagerConfig(until=10)

    log_fn(f"Running scenario={scenario.name} ...")
    manager = SimManager(
        outer_rack_cfg=scenario.outer_rack_cfg,
        inner_rack_cfg=getattr(scenario, "inner_rack_cfg", InnerRackConfig()),
        folder_cfg=scenario.folder_cfg,
        monitor_cfg=getattr(scenario, "monitor_cfg", SimMonitorConfig(interval=1.0, enable_log=True)),
        manager_cfg=getattr(scenario, "manager_cfg", SimManagerConfig(until=10)),
    )
    # 你项目里应该有类似 run() / start() / env.run(until=...) 的入口
    manager.run()  # 如果不是这个方法名，改成你实际的

    # ---- get results ----
    # A) 如果你 monitor 有 to_df()
    if hasattr(manager, "monitor") and hasattr(manager.monitor, "to_df"):
        df = manager.monitor.to_df(target='outer_rack')
        log_fn(f"Loaded results from manager.monitor.to_df(), rows={len(df)}")
        return df

    # B) 否则：读 CSV（假设你 monitor 写了 output/{scenario}_monitor.csv）
    csv_path = os.path.join(OUTPUT_DIR, f"monitor_outer_rack.csv")
    if os.path.exists(csv_path):
        df = pd.read_csv(csv_path)
        log_fn(f"Loaded results from CSV: {csv_path}, rows={len(df)}")
        return df

    # C) 实在没有：空表
    log_fn("No results found, returning empty DataFrame")
    return pd.DataFrame()


# =========================
# Main UI
# =========================
class MainWindow(QMainWindow):
    def __init__(self):
        super().__init__()
        self.setWindowTitle("WEIJIA Scenario Editor & Simulator")
        self.resize(1200, 800)

        self._scenario = None  # 保存 load_scenario() 返回的 dataclass

        self.current_path: Optional[str] = None
        self.current_scenario_name: str = "scenario_001"

        self.tabs = QTabWidget()
        self.setCentralWidget(self.tabs)

        self.tab_editor = self._build_editor_tab()
        self.tab_run = self._build_run_tab()
        self.tab_result = self._build_result_tab()
        self.tab_sim = self._build_sim_tab()
        self.tabs.addTab(self.tab_sim, "仿真动画")

        self.tabs.addTab(self.tab_editor, "Scenario 编辑")
        self.tabs.addTab(self.tab_run, "运行仿真")
        self.tabs.addTab(self.tab_result, "结果表格")

        self._bound_upper_min = None
        self._bound_upper_cap = None
        self._bound_total_slots = None

        # init load default
        self._load_from_input_dir(self.current_scenario_name)

    # ---------- Tabs ----------
    # ---------- Tabs ----------
    def _build_sim_tab(self) -> QWidget:
        w = QWidget()
        layout = QVBoxLayout(w)

        # ✅ 顶部：summary（会在 _render_frame 里实时更新）
        self.sim_summary = QLabel("upper=0  lower=0  upper_bound=[?, ?]  slots=?")
        layout.addWidget(self.sim_summary)

        # ✅ 上面：动画画布
        self.rack_view = RackSlotsWidget(total_slots=10)

        # ✅ 把 scenario 的 upper bound 先塞进去（如果还没加载 scenario，就显示 ?）
        umin = getattr(self, "_bound_upper_min", None)
        umax = getattr(self, "_bound_upper_cap", None)
        if hasattr(self.rack_view, "set_upper_bound"):
            self.rack_view.set_upper_bound(umin, umax)

        layout.addWidget(self.rack_view)

        # 下面：播放控件
        # 下面：播放控件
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

        # timer 播放
        self._play_timer = QTimer(self)
        self._play_timer.setInterval(120)
        self._play_timer.timeout.connect(self._on_tick)

        self.btn_play.clicked.connect(self._on_play)
        self.btn_pause.clicked.connect(self._on_pause)
        self.btn_step.clicked.connect(self._on_step)
        self.btn_stop.clicked.connect(self._on_stop)
        self.btn_reset.clicked.connect(self._on_reset)

        self.slider.valueChanged.connect(self._on_slider)

        # timer 播放
        self._play_timer = QTimer(self)
        self._play_timer.setInterval(120)  # 播放速度（ms）
        self._play_timer.timeout.connect(self._on_tick)

        self.btn_play.clicked.connect(lambda: self._play_timer.start())
        self.btn_pause.clicked.connect(lambda: self._play_timer.stop())
        self.slider.valueChanged.connect(self._on_slider)

        # 内部状态：回放用的 df
        self._sim_df = None
        self._sim_index = 0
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

        self.result_label = QLabel("结果：尚未运行")
        layout.addWidget(self.result_label)

        self.table = QTableView()
        self.df_model = DataFrameModel(pd.DataFrame())
        self.table.setModel(self.df_model)
        layout.addWidget(self.table)

        return w

    # ---------- Helpers ----------
    def _append_log(self, s: str):
        self.log_edit.append(s)

    def _read_json_from_editor(self) -> Dict[str, Any]:
        txt = self.json_edit.toPlainText().strip()
        if not txt:
            raise ValueError("JSON 编辑器为空")
        return json.loads(txt)

    def _set_json_editor(self, raw: Dict[str, Any]):
        self.json_edit.setPlainText(json.dumps(raw, ensure_ascii=False, indent=2))

    def _load_from_input_dir(self, name: str):
        scenario = load_scenario(name)  # 你已有函数：input/xxx.json -> dataclass
        self._scenario = scenario
        # dataclass -> dict -> editor
        raw = scenario.raw
        self.current_scenario_name = scenario.name
        self.scenario_name_edit.setText(scenario.name)
        self._set_json_editor(raw)
        self._append_log(f"Loaded scenario from input/: {scenario.name}")

        self._bound_upper_min = scenario.outer_rack_cfg.upper_min
        self._bound_upper_cap = scenario.outer_rack_cfg.upper_cap
        self._bound_total_slots = scenario.outer_rack_cfg.total_slots

        # 如果你的 RackSlotsWidget 支持 set_upper_bound
        if hasattr(self.rack_view, "set_upper_bound"):
            self.rack_view.set_upper_bound(self._bound_upper_min, self._bound_upper_cap)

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
        try:

            scenario_name = self.scenario_name_edit.text().strip() or "scenario_001"
            scenario_name = scenario_name.replace(".json", "")
        except Exception as e:
            QMessageBox.critical(self, "无法运行", str(e))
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

        # 1) 表格
        self.df_model.set_df(df)
        self.result_label.setText(f"结果：rows={len(df)}, cols={len(df.columns)}")

        # 2) 动画数据
        rack_df = self._extract_rack_df(df)
        if len(rack_df) > 0:
            self._sim_df = rack_df.reset_index(drop=True)
            self._sim_index = 0
            self.slider.setMinimum(0)
            self.slider.setMaximum(max(0, len(self._sim_df) - 1))
            self._render_frame(0)
            self.tabs.setCurrentWidget(self.tab_sim)   # ✅ 自动跳到动画 tab
        else:
            self._append_log("No rack columns found for animation (need upper_level).")
            self.tabs.setCurrentWidget(self.tab_result)


    def on_run_err(self, msg: str):
        self.btn_run.setEnabled(True)
        self._append_log("---- finished ERROR ----")
        QMessageBox.critical(self, "仿真失败", msg)


    # ---------- Simulation playback helpers ----------
    def _extract_rack_df(self, df: pd.DataFrame) -> pd.DataFrame:
        """
        从仿真结果 df 里抽取外纸架记录，并统一列名为：
          - timestamp
          - upper_level
          - lower_level（若缺失，用 total_slots-upper 推）
          - total_slots（可选）
        """
        if df is None or len(df) == 0:
            return pd.DataFrame()

        d = df.copy()

        # 尝试选 target 行：优先 outer_rack，其次包含 rack 字样
        if "target" in d.columns:
            if (d["target"] == "outer_rack").any():
                d = d[d["target"] == "outer_rack"]
            else:
                mask = d["target"].astype(str).str.contains("rack", case=False, na=False)
                if mask.any():
                    d = d[mask]

        d = d.reset_index(drop=True)

        # 列名容错映射
        def first_col(cands):
            for c in cands:
                if c in d.columns:
                    return c
            return None

        ts_col = first_col(["timestamp", "ts", "time"])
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

        # 最低要求：必须有 upper_level
        if "upper_level" not in d.columns:
            return pd.DataFrame()

        # total_slots：优先来自列，否则来自 widget 默认
        total_slots = int(d["total_slots"].iloc[0]) if "total_slots" in d.columns else getattr(self.rack_view, "total_slots", 10)

        # lower_level 缺失则推导
        if "lower_level" not in d.columns:
            d["lower_level"] = total_slots - d["upper_level"]

        # 确保 int
        d["upper_level"] = d["upper_level"].astype(int)
        d["lower_level"] = d["lower_level"].astype(int)
        if "timestamp" not in d.columns:
            d["timestamp"] = list(range(len(d)))

        if "total_slots" not in d.columns:
            d["total_slots"] = total_slots

        return d

    def _render_frame(self, idx: int):
        if self._sim_df is None or len(self._sim_df) == 0:
            return

        idx = max(0, min(int(idx), len(self._sim_df) - 1))
        row = self._sim_df.iloc[idx]

        ts = row["timestamp"]
        upper = int(row["upper_level"])
        lower = int(row["lower_level"])
        total = int(row["total_slots"]) if "total_slots" in row.index else getattr(self.rack_view, "total_slots", 10)

        self.rack_view.set_total_slots(total)
        self.rack_view.set_state(upper_level=upper, lower_level=lower)
        umin = self._bound_upper_min
        ucap = self._bound_upper_cap
        bound_txt = f"[{umin}, {ucap}]" if (umin is not None and ucap is not None) else "[?, ?]"

        self.sim_summary.setText(
            f"upper={upper}  lower={lower}  upper_bound={bound_txt}  slots={total}"
        )

        self.lbl.setText(f"t={ts}")
        self.slider.blockSignals(True)
        self.slider.setValue(idx)
        self.slider.blockSignals(False)

    def _on_slider(self, v: int):
        self._sim_index = int(v)
        self._render_frame(self._sim_index)

    def _on_tick(self):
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
        """前进一步（不自动播放）"""
        self._play_timer.stop()
        if self._sim_df is None or len(self._sim_df) == 0:
            return
        self._sim_index = min(self._sim_index + 1, len(self._sim_df) - 1)
        self._render_frame(self._sim_index)

    def _on_stop(self):
        """停止并停在当前帧（不回到起点）"""
        self._play_timer.stop()

    def _on_reset(self):
        """停止并回到第 0 帧"""
        self._play_timer.stop()
        if self._sim_df is None or len(self._sim_df) == 0:
            # 没数据时也把 UI 复位一下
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
