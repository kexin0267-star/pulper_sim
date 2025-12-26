# # chain_app_components.py
# # 数据解析层 + 数据显示层 + 仿真分析层 + JSON 编辑层（从主文件拆出）
# from __future__ import annotations
#
# import io
# import ast
# import bisect
# import json
# from contextlib import redirect_stdout
# from dataclasses import dataclass
# from pathlib import Path
# from typing import List, Tuple, Optional, Any, Dict
#
# import pandas as pd
# from PyQt6 import QtCore, QtWidgets
# from PyQt6.QtGui import QFont
#
#
# # =========================
# # 数据解析层
# # =========================
# @dataclass
# class OuterFrame:
#     t: float
#     upper: int
#     lower: int
#     total: int
#     stall: bool
#
#
# def load_outer_frames(csv_path: Path) -> Tuple[pd.DataFrame, List[OuterFrame]]:
#     if not csv_path or not csv_path.exists():
#         return pd.DataFrame(), []
#
#     df = pd.read_csv(csv_path)
#     if df is None or len(df) == 0:
#         return pd.DataFrame(), []
#
#     d = df.copy()
#
#     col_map = {
#         "upper_level": ["upper"],
#         "lower_level": ["lower"],
#         "total_slots": ["total"],
#         "sim_time": ["time", "ts", "timestamp"],
#         "stall_status": ["stall", "is_stalled", "blocked", "outer_1_stall"],
#     }
#     for k, v_list in col_map.items():
#         if k not in d.columns:
#             for v in v_list:
#                 found = next((c for c in d.columns if v.lower() in c.lower()), None)
#                 if found:
#                     d.rename(columns={found: k}, inplace=True)
#                     break
#
#     if "sim_time" not in d.columns:
#         d["sim_time"] = range(len(d))
#     if "total_slots" not in d.columns:
#         d["total_slots"] = 10
#
#     if "stall_status" not in d.columns:
#         d["stall_status"] = False
#     else:
#         d["stall_status"] = d["stall_status"].apply(lambda x: str(x).lower() in ["true", "1", "yes", "t"])
#
#     d["upper_level"] = pd.to_numeric(d.get("upper_level", 0), errors="coerce").fillna(0).astype(int)
#     d["lower_level"] = pd.to_numeric(d.get("lower_level", 0), errors="coerce").fillna(0).astype(int)
#     d.sort_values("sim_time", inplace=True)
#
#     frames = [
#         OuterFrame(
#             float(r["sim_time"]),
#             int(r["upper_level"]),
#             int(r["lower_level"]),
#             int(r["total_slots"]),
#             bool(r["stall_status"]),
#         )
#         for _, r in d.iterrows()
#     ]
#     return d, frames
#
#
# @dataclass
# class ConveyorFrame:
#     t: float
#     cells: list  # cells: List[ConveyorCellState]，由主文件传入类构造
#
#
# def _parse_group_id(item: str, payload_str: str) -> str:
#     s = (payload_str or "").strip()
#     if s and s.lower() != "nan":
#         try:
#             d = ast.literal_eval(s)
#             if isinstance(d, dict) and d.get("parent_roll"):
#                 return str(d["parent_roll"])
#         except Exception:
#             pass
#
#     it = (item or "").strip()
#     if "_cut" in it:
#         return it
#     if "_seg" in it:
#         return it.split("_seg")[0]
#     return it if it else "paper"
#
#
# def load_conveyor_frames(
#     csv_path: Path,
#     conveyor_name: str,
#     ConveyorCellStateCls: Any,  # 从主文件传入 AII_qt.ConveyorCellState
# ) -> Tuple[pd.DataFrame, List[ConveyorFrame], List[float], int]:
#     if not csv_path or not csv_path.exists():
#         return pd.DataFrame(), [], [], 0
#
#     df = pd.read_csv(csv_path)
#     if df is None or df.empty:
#         return pd.DataFrame(), [], [], 0
#
#     required = {"sim_time", "position", "occupied"}
#     missing = required - set(df.columns)
#     if missing:
#         raise ValueError(f"{conveyor_name} CSV 缺少必要列：{sorted(missing)}")
#
#     d = df.copy()
#     d["sim_time"] = pd.to_numeric(d["sim_time"], errors="coerce").fillna(0).astype(float)
#     d["position"] = pd.to_numeric(d["position"], errors="coerce").fillna(0).astype(int)
#
#     def to_bool(v):
#         s = str(v).strip().lower()
#         return s in ("true", "1", "yes", "t", "y")
#
#     d["occupied"] = d["occupied"].apply(to_bool)
#     if "item" not in d.columns:
#         d["item"] = ""
#     if "payload" not in d.columns:
#         d["payload"] = ""
#
#     n_slots = int(d["position"].max()) + 1 if len(d) else 0
#     n_slots = max(1, n_slots)
#
#     frames: List[ConveyorFrame] = []
#     times: List[float] = []
#
#     for t, g in d.groupby("sim_time", sort=True):
#         cells = [ConveyorCellStateCls(False, None) for _ in range(n_slots)]
#         for _, r in g.iterrows():
#             pos = int(r["position"])
#             if not (0 <= pos < n_slots):
#                 continue
#             if bool(r["occupied"]):
#                 gid = _parse_group_id(str(r.get("item", "")), str(r.get("payload", "")))
#                 cells[pos] = ConveyorCellStateCls(True, gid)
#             else:
#                 cells[pos] = ConveyorCellStateCls(False, None)
#         frames.append(ConveyorFrame(float(t), cells))
#         times.append(float(t))
#
#     frames.sort(key=lambda f: f.t)
#     times.sort()
#     return df, frames, times, n_slots
#
#
# def pick_conveyor_frame(frames: List[ConveyorFrame], times: List[float], t: float) -> Optional[ConveyorFrame]:
#     if not frames or not times:
#         return None
#     i = bisect.bisect_right(times, t) - 1
#     i = max(0, min(i, len(frames) - 1))
#     return frames[i]
#
#
# # =========================
# # 数据显示层（Raw Data Tables）
# # =========================
# class DataFrameModel(QtCore.QAbstractTableModel):
#     def __init__(self, df: pd.DataFrame | None = None):
#         super().__init__()
#         self._df = df if df is not None else pd.DataFrame()
#
#     def rowCount(self, parent=None):
#         return len(self._df)
#
#     def columnCount(self, parent=None):
#         return len(self._df.columns)
#
#     def data(self, index, role=QtCore.Qt.ItemDataRole.DisplayRole):
#         if role == QtCore.Qt.ItemDataRole.DisplayRole:
#             return str(self._df.iat[index.row(), index.column()])
#         return None
#
#     def headerData(self, section, orientation, role=QtCore.Qt.ItemDataRole.DisplayRole):
#         if role == QtCore.Qt.ItemDataRole.DisplayRole and orientation == QtCore.Qt.Orientation.Horizontal:
#             return str(self._df.columns[section])
#         return None
#
#     def set_df(self, df: pd.DataFrame | None):
#         self.beginResetModel()
#         self._df = df if df is not None else pd.DataFrame()
#         self.endResetModel()
#
#
# # =========================
# # 仿真分析层（Run Simulation Worker）
# # =========================
# class SimulationWorker(QtCore.QThread):
#     log_signal = QtCore.pyqtSignal(str)
#     finished_signal = QtCore.pyqtSignal()
#     error_signal = QtCore.pyqtSignal(str)
#
#     def __init__(self, scenario_name: str, duration: int):
#         super().__init__()
#         self.scenario_name = scenario_name
#         self.duration = duration
#
#     def run(self):
#         try:
#             # 在 worker 内部惰性导入，避免主 UI 因缺模块崩溃
#             try:
#                 from weijia_sim.common.config_loader import load_scenario
#                 from weijia_sim.common.data_config import SimMonitorConfig, SimManagerConfig
#                 from weijia_sim.sim_factory.logger import get_logger
#                 from weijia_sim.sim_factory.sim_manager import SimManager
#             except Exception:
#                 self.error_signal.emit("weijia_sim 模块未正确导入。")
#                 return
#
#             f = io.StringIO()
#             with redirect_stdout(f):
#                 self.log_signal.emit(f"🚀 开始运行场景: {self.scenario_name} (时长: {self.duration}s)")
#                 scenario = load_scenario(self.scenario_name)
#                 get_logger(filename=self.scenario_name)
#                 manager = SimManager(
#                     scenario_cfg=scenario,
#                     monitor_cfg=SimMonitorConfig(interval=1, enable_log=True),
#                     manager_cfg=SimManagerConfig(until=self.duration),
#                 )
#                 manager.run()
#                 self.log_signal.emit("仿真完成，正在保存数据到 output/ ...")
#                 save_path = manager.save_info()
#                 print("records saved:", save_path)
#                 self.log_signal.emit(f.getvalue())
#                 self.finished_signal.emit()
#
#         except PermissionError:
#             self.error_signal.emit(
#                 "❌ 保存失败：权限被拒绝！\n"
#                 "原因：目标 CSV 文件可能正在被 Excel 或其他程序占用。\n"
#                 "解决：请关闭所有已打开的 output 目录下的 CSV 文件，然后重试。"
#             )
#         except Exception:
#             import traceback
#             self.error_signal.emit(traceback.format_exc())
#
#
# # =========================
# # JSON 编辑层（顶层 Tab 页）
# # =========================
# class ZoomPlainTextEdit(QtWidgets.QPlainTextEdit):
#     def __init__(self, parent=None):
#         super().__init__(parent)
#         self._font_pt = 12
#         f = QFont("Consolas")
#         f.setPointSize(self._font_pt)
#         self.setFont(f)
#
#     def wheelEvent(self, e):
#         if e.modifiers() & QtCore.Qt.KeyboardModifier.ControlModifier:
#             delta = e.angleDelta().y()
#             if delta > 0:
#                 self._font_pt = min(40, self._font_pt + 1)
#             elif delta < 0:
#                 self._font_pt = max(7, self._font_pt - 1)
#             f = self.font()
#             f.setPointSize(self._font_pt)
#             self.setFont(f)
#             e.accept()
#             return
#         super().wheelEvent(e)
#
#
# class JsonEditorPage(QtWidgets.QWidget):
#     saved = QtCore.pyqtSignal(str)  # path str
#
#     def __init__(self, json_path: Path, input_dir: Path, parent=None):
#         super().__init__(parent)
#         self.json_path = Path(json_path)
#         self.input_dir = Path(input_dir)
#
#         layout = QtWidgets.QVBoxLayout(self)
#         layout.setContentsMargins(12, 12, 12, 12)
#         layout.setSpacing(10)
#
#         top_row = QtWidgets.QHBoxLayout()
#         self.lbl_path = QtWidgets.QLabel(str(self.json_path))
#         self.lbl_path.setStyleSheet("color:#444; font-family: monospace;")
#         top_row.addWidget(self.lbl_path, 1)
#
#         self.btn_reload = QtWidgets.QPushButton("↻ Reload")
#         self.btn_reload.clicked.connect(self.reload_from_disk)
#         top_row.addWidget(self.btn_reload, 0)
#         layout.addLayout(top_row)
#
#         self.editor = ZoomPlainTextEdit()
#         self.editor.setStyleSheet(
#             "QPlainTextEdit{background:#FFFFFF; color:#111; border:1px solid #D0D7DE; border-radius:8px; padding:10px;}"
#         )
#         self.editor.setLineWrapMode(QtWidgets.QPlainTextEdit.LineWrapMode.NoWrap)
#         layout.addWidget(self.editor, 1)
#
#         hint = QtWidgets.QLabel("提示：Ctrl + 鼠标滚轮 可放大/缩小字体；普通滚轮为滚动。")
#         hint.setStyleSheet("color:#666; font-size:11px;")
#         layout.addWidget(hint, 0)
#
#         bottom_row = QtWidgets.QHBoxLayout()
#         bottom_row.addStretch(1)
#
#         self.btn_save = QtWidgets.QPushButton("💾 Save")
#         self.btn_save.setFixedHeight(34)
#         self.btn_save.setStyleSheet("background:#4CAF50; color:white; font-weight:bold; border-radius:4px; padding:6px 14px;")
#         self.btn_save.clicked.connect(self.on_save)
#
#         self.btn_save_as = QtWidgets.QPushButton("📝 Save As...")
#         self.btn_save_as.setFixedHeight(34)
#         self.btn_save_as.setStyleSheet("background:#673AB7; color:white; font-weight:bold; border-radius:4px; padding:6px 14px;")
#         self.btn_save_as.clicked.connect(self.on_save_as)
#
#         bottom_row.addWidget(self.btn_save)
#         bottom_row.addWidget(self.btn_save_as)
#         layout.addLayout(bottom_row)
#
#         self.reload_from_disk()
#
#     def _validate_json_text(self, text: str) -> Optional[dict]:
#         try:
#             return json.loads(text)
#         except Exception as e:
#             QtWidgets.QMessageBox.critical(self, "JSON 格式错误", f"当前文本不是合法 JSON：\n{e}")
#             return None
#
#     def reload_from_disk(self):
#         if not self.json_path.exists():
#             self.editor.setPlainText("")
#             self.lbl_path.setText(f"{self.json_path}  (NOT FOUND)")
#             return
#         try:
#             raw = self.json_path.read_text(encoding="utf-8")
#             try:
#                 obj = json.loads(raw)
#                 pretty = json.dumps(obj, ensure_ascii=False, indent=2)
#                 self.editor.setPlainText(pretty)
#             except Exception:
#                 self.editor.setPlainText(raw)
#             self.lbl_path.setText(str(self.json_path))
#         except Exception as e:
#             QtWidgets.QMessageBox.critical(self, "读取失败", str(e))
#
#     def on_save(self):
#         obj = self._validate_json_text(self.editor.toPlainText())
#         if obj is None:
#             return
#         try:
#             self.json_path.write_text(json.dumps(obj, ensure_ascii=False, indent=2), encoding="utf-8")
#             self.saved.emit(str(self.json_path))
#             QtWidgets.QMessageBox.information(self, "保存成功", f"已保存：\n{self.json_path}")
#         except Exception as e:
#             QtWidgets.QMessageBox.critical(self, "保存失败", str(e))
#
#     def on_save_as(self):
#         obj = self._validate_json_text(self.editor.toPlainText())
#         if obj is None:
#             return
#
#         default_dir = str(self.input_dir) if self.input_dir.exists() else str(Path.cwd())
#         fn, _ = QtWidgets.QFileDialog.getSaveFileName(
#             self,
#             "另存为 JSON",
#             str(Path(default_dir) / self.json_path.name),
#             "JSON Files (*.json);;All Files (*)",
#         )
#         if not fn:
#             return
#         new_path = Path(fn)
#         if new_path.suffix.lower() != ".json":
#             new_path = new_path.with_suffix(".json")
#
#         try:
#             new_path.write_text(json.dumps(obj, ensure_ascii=False, indent=2), encoding="utf-8")
#             self.json_path = new_path
#             self.lbl_path.setText(str(self.json_path))
#             self.saved.emit(str(self.json_path))
#             QtWidgets.QMessageBox.information(self, "另存成功", f"已另存为：\n{self.json_path}")
#         except Exception as e:
#             QtWidgets.QMessageBox.critical(self, "另存失败", str(e))


# ======================
# chain_app_components.py
# ======================
# 数据解析层 + 数据显示层 + 仿真分析层 + JSON 编辑层（从主文件拆出）
from __future__ import annotations

import io
import ast
import bisect
import json
from contextlib import redirect_stdout
from dataclasses import dataclass
from pathlib import Path
from typing import List, Tuple, Optional, Any, Dict

import pandas as pd
from PyQt6 import QtCore, QtWidgets
from PyQt6.QtGui import QFont


# =========================
# 数据解析层
# =========================
@dataclass
class OuterFrame:
    t: float
    upper: int
    lower: int
    total: int
    stall: bool
    items_head: List[str]  # 新增：用于“从右向左显示ID + 从右开始掉落(队头items_head[0])”


def _parse_items_head(v) -> List[str]:
    if v is None:
        return []
    s = str(v).strip()
    if not s or s.lower() == "nan":
        return []
    # 兼容 CSV 中写成 "['i_roll_0', 'i_roll_1']"
    try:
        x = ast.literal_eval(s)
        if isinstance(x, list):
            return [str(i) for i in x]
    except Exception:
        pass
    # 兜底：当作单个字符串
    return [s]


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
        "items_head": ["items_head", "items", "head_items", "upper_items", "items"],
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

    if "items_head" not in d.columns:
        d["items_head"] = ""

    d["upper_level"] = pd.to_numeric(d.get("upper_level", 0), errors="coerce").fillna(0).astype(int)
    d["lower_level"] = pd.to_numeric(d.get("lower_level", 0), errors="coerce").fillna(0).astype(int)
    d["sim_time"] = pd.to_numeric(d.get("sim_time", 0), errors="coerce").fillna(0).astype(float)
    d["total_slots"] = pd.to_numeric(d.get("total_slots", 10), errors="coerce").fillna(10).astype(int)

    d.sort_values("sim_time", inplace=True)

    frames: List[OuterFrame] = []
    for _, r in d.iterrows():
        frames.append(
            OuterFrame(
                float(r["sim_time"]),
                int(r["upper_level"]),
                int(r["lower_level"]),
                int(r["total_slots"]),
                bool(r["stall_status"]),
                _parse_items_head(r.get("items_head", "")),
            )
        )
    return d, frames


@dataclass
class ConveyorFrame:
    t: float
    cells: list  # cells: List[ConveyorCellState]，由主文件传入类构造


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


def load_conveyor_frames(
    csv_path: Path,
    conveyor_name: str,
    ConveyorCellStateCls: Any,  # 从主文件传入 AII_qt.ConveyorCellState
) -> Tuple[pd.DataFrame, List[ConveyorFrame], List[float], int]:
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
        cells = [ConveyorCellStateCls(False, None) for _ in range(n_slots)]
        for _, r in g.iterrows():
            pos = int(r["position"])
            if not (0 <= pos < n_slots):
                continue
            if bool(r["occupied"]):
                gid = _parse_group_id(str(r.get("item", "")), str(r.get("payload", "")))
                cells[pos] = ConveyorCellStateCls(True, gid)
            else:
                cells[pos] = ConveyorCellStateCls(False, None)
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
# 数据显示层（Raw Data Tables）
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
# 仿真分析层（Run Simulation Worker）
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
            # 在 worker 内部惰性导入，避免主 UI 因缺模块崩溃
            try:
                from weijia_sim.common.config_loader import load_scenario
                from weijia_sim.common.data_config import SimMonitorConfig, SimManagerConfig
                from weijia_sim.sim_factory.logger import get_logger
                from weijia_sim.sim_factory.sim_manager import SimManager
            except Exception:
                self.error_signal.emit("weijia_sim 模块未正确导入。")
                return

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
                save_path = manager.save_info()
                print("records saved:", save_path)
                self.log_signal.emit(f.getvalue())
                self.finished_signal.emit()

        except PermissionError:
            self.error_signal.emit(
                "❌ 保存失败：权限被拒绝！\n"
                "原因：目标 CSV 文件可能正在被 Excel 或其他程序占用。\n"
                "解决：请关闭所有已打开的 output 目录下的 CSV 文件，然后重试。"
            )
        except Exception:
            import traceback

            self.error_signal.emit(traceback.format_exc())


# =========================
# JSON 编辑层（顶层 Tab 页）
# =========================
class ZoomPlainTextEdit(QtWidgets.QPlainTextEdit):
    def __init__(self, parent=None):
        super().__init__(parent)
        self._font_pt = 12
        f = QFont("Consolas")
        f.setPointSize(self._font_pt)
        self.setFont(f)

    def wheelEvent(self, e):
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


class JsonEditorPage(QtWidgets.QWidget):
    saved = QtCore.pyqtSignal(str)  # path str

    def __init__(self, json_path: Path, input_dir: Path, parent=None):
        super().__init__(parent)
        self.json_path = Path(json_path)
        self.input_dir = Path(input_dir)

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
        self.btn_save.setStyleSheet(
            "background:#4CAF50; color:white; font-weight:bold; border-radius:4px; padding:6px 14px;"
        )
        self.btn_save.clicked.connect(self.on_save)

        self.btn_save_as = QtWidgets.QPushButton("📝 Save As...")
        self.btn_save_as.setFixedHeight(34)
        self.btn_save_as.setStyleSheet(
            "background:#673AB7; color:white; font-weight:bold; border-radius:4px; padding:6px 14px;"
        )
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

        default_dir = str(self.input_dir) if self.input_dir.exists() else str(Path.cwd())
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

