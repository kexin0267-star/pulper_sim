# ======================
# chain_app_components.py
# ======================
# 数据解析层 + 数据显示层 + 仿真分析层 + JSON/CSV 编辑层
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

# 引入 AII_qt 中的新解析器
from AII_qt_patched import load_frames_unified, SlotState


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
    items_head: List[str]


def load_outer_frames(csv_path: Path) -> Tuple[pd.DataFrame, List[OuterFrame]]:
    """
    更新版：使用 load_frames_unified 统一解析，然后转换为 OuterFrame
    逻辑：
    - upper = 占用数量
    - items_head = 占用槽位对应的 ball_id 列表
    """
    if not csv_path or not csv_path.exists():
        return pd.DataFrame(), []

    # 1. 调用通用解析 (支持 payload 解析)
    uni_frames = load_frames_unified(csv_path)

    # 为了返回 df，这里还是简单读一下原始 csv
    df_raw = pd.read_csv(csv_path) if csv_path.exists() else pd.DataFrame()

    if not uni_frames:
        return df_raw, []

    # 2. 转换数据
    outer_frames: List[OuterFrame] = []

    # 假设第一帧决定最大容量
    total_slots = uni_frames[0].n_slots if uni_frames else 10

    for uf in uni_frames:
        # 统计有货的 slot
        occupied_slots = [s for s in uf.by_id.values() if s.occupied]
        count = len(occupied_slots)

        # 提取 items_head
        # 这里假设按 position 倒序排列 (或者正序，取决于物理逻辑，这里暂定正序)
        occupied_slots.sort(key=lambda x: x.position)

        items_list = []
        for s in occupied_slots:
            if s.ball_id:
                items_list.append(s.ball_id)
            else:
                # 如果没有解析出 ID，暂存空或 slot_id
                # items_list.append(f"#{s.slot_id}")
                pass

        # 构造 OuterFrame
        # 默认全部算作 upper，lower=0 (除非有特殊的 position 分层逻辑)
        frame = OuterFrame(
            t=uf.sim_time,
            upper=count,
            lower=0,
            total=total_slots,
            stall=False,  # 通用 CSV 暂无 stall 列，默认为 False
            items_head=items_list
        )
        outer_frames.append(frame)

    return df_raw, outer_frames


@dataclass
class ConveyorFrame:
    t: float
    cells: list  # cells: List[ConveyorCellState]


def load_conveyor_frames(
        csv_path: Path,
        conveyor_name: str,
        ConveyorCellStateCls: Any,
) -> Tuple[pd.DataFrame, List[ConveyorFrame], List[float], int]:
    """
    更新版：使用 load_frames_unified 统一解析，然后转换为 ConveyorFrame
    """
    if not csv_path or not csv_path.exists():
        return pd.DataFrame(), [], [], 0

    # 1. 调用通用解析
    uni_frames = load_frames_unified(csv_path)

    # 读取原始 DF 用于表格显示
    df_raw = pd.read_csv(csv_path) if csv_path.exists() else pd.DataFrame()

    if not uni_frames:
        return df_raw, [], [], 0

    times = []
    conv_frames = []
    n_slots = uni_frames[0].n_slots

    for uf in uni_frames:
        # 初始化 cells
        cells = [ConveyorCellStateCls(False, None) for _ in range(n_slots)]

        for slot_id, state in uf.by_id.items():
            # 注意：ConveyorCellStateCls 构造函数是 (occupied, group_id)
            # state.position 是槽位索引
            idx = state.position
            if 0 <= idx < n_slots:
                # state.ball_id 就是解析出的 parent_roll
                cells[idx] = ConveyorCellStateCls(state.occupied, state.ball_id)

        conv_frames.append(ConveyorFrame(uf.sim_time, cells))
        times.append(uf.sim_time)

    # 排序
    # uni_frames 已经是按时间排序的，这里无需再排
    return df_raw, conv_frames, times, n_slots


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
# 可编辑的表格模型 (用于 CSV 编辑)
# =========================
class EditableDataFrameModel(QtCore.QAbstractTableModel):
    def __init__(self, df: pd.DataFrame = None):
        super().__init__()
        self._df = df if df is not None else pd.DataFrame()

    def set_df(self, df: pd.DataFrame):
        self.beginResetModel()
        self._df = df
        self.endResetModel()

    def get_df(self) -> pd.DataFrame:
        return self._df

    def rowCount(self, parent=None):
        return len(self._df)

    def columnCount(self, parent=None):
        return len(self._df.columns)

    def data(self, index, role=QtCore.Qt.ItemDataRole.DisplayRole):
        if not index.isValid():
            return None
        if role == QtCore.Qt.ItemDataRole.DisplayRole or role == QtCore.Qt.ItemDataRole.EditRole:
            val = self._df.iat[index.row(), index.column()]
            if pd.isna(val):
                return ""
            return str(val)
        return None

    def setData(self, index, value, role=QtCore.Qt.ItemDataRole.EditRole):
        if role == QtCore.Qt.ItemDataRole.EditRole:
            try:
                curr_val = self._df.iat[index.row(), index.column()]
                if isinstance(curr_val, bool):
                    new_val = str(value).lower() in ('true', '1', 'yes', 't')
                elif isinstance(curr_val, int):
                    new_val = int(value)
                elif isinstance(curr_val, float):
                    new_val = float(value)
                else:
                    new_val = value

                self._df.iat[index.row(), index.column()] = new_val
                self.dataChanged.emit(index, index, [role])
                return True
            except Exception:
                self._df.iat[index.row(), index.column()] = value
                self.dataChanged.emit(index, index, [role])
                return True
        return False

    def headerData(self, section, orientation, role=QtCore.Qt.ItemDataRole.DisplayRole):
        if role == QtCore.Qt.ItemDataRole.DisplayRole:
            if orientation == QtCore.Qt.Orientation.Horizontal:
                return str(self._df.columns[section])
            if orientation == QtCore.Qt.Orientation.Vertical:
                return str(section + 1)
        return None

    def flags(self, index):
        return QtCore.Qt.ItemFlag.ItemIsSelectable | QtCore.Qt.ItemFlag.ItemIsEnabled | QtCore.Qt.ItemFlag.ItemIsEditable

    def add_row(self):
        self.beginInsertRows(QtCore.QModelIndex(), len(self._df), len(self._df))
        new_row = pd.DataFrame([[None] * len(self._df.columns)], columns=self._df.columns)
        if self._df.empty:
            self._df = new_row
        else:
            self._df = pd.concat([self._df, new_row], ignore_index=True)
        self.endInsertRows()

    def remove_row(self, row_idx):
        if 0 <= row_idx < len(self._df):
            self.beginRemoveRows(QtCore.QModelIndex(), row_idx, row_idx)
            self._df.drop(self._df.index[row_idx], inplace=True)
            self._df.reset_index(drop=True, inplace=True)
            self.endRemoveRows()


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
# JSON 编辑层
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
    saved = QtCore.pyqtSignal(str)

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


# =========================
# CSV 编辑层
# =========================
class CsvEditorPage(QtWidgets.QWidget):
    saved = QtCore.pyqtSignal(str)

    def __init__(self, csv_path: Path, input_dir: Path, parent=None):
        super().__init__(parent)
        self.csv_path = Path(csv_path)
        self.input_dir = Path(input_dir)
        self.model = EditableDataFrameModel()

        layout = QtWidgets.QVBoxLayout(self)
        layout.setContentsMargins(12, 12, 12, 12)
        layout.setSpacing(10)

        top_row = QtWidgets.QHBoxLayout()
        self.lbl_path = QtWidgets.QLabel(str(self.csv_path))
        self.lbl_path.setStyleSheet("color:#444; font-family: monospace; font-weight:bold;")
        top_row.addWidget(self.lbl_path, 1)

        self.btn_reload = QtWidgets.QPushButton("↻ Reload")
        self.btn_reload.clicked.connect(self.reload_from_disk)
        top_row.addWidget(self.btn_reload, 0)
        layout.addLayout(top_row)

        self.table_view = QtWidgets.QTableView()
        self.table_view.setModel(self.model)
        self.table_view.setAlternatingRowColors(True)
        self.table_view.horizontalHeader().setSectionResizeMode(QtWidgets.QHeaderView.ResizeMode.Interactive)
        self.table_view.setSelectionBehavior(QtWidgets.QAbstractItemView.SelectionBehavior.SelectRows)
        layout.addWidget(self.table_view, 1)

        edit_row = QtWidgets.QHBoxLayout()
        btn_add = QtWidgets.QPushButton("➕ Add Row")
        btn_add.clicked.connect(self.on_add_row)
        edit_row.addWidget(btn_add)
        btn_del = QtWidgets.QPushButton("➖ Remove Selected Row")
        btn_del.clicked.connect(self.on_remove_row)
        edit_row.addWidget(btn_del)
        edit_row.addStretch(1)
        layout.addLayout(edit_row)

        bottom_row = QtWidgets.QHBoxLayout()
        bottom_row.addStretch(1)

        self.btn_save = QtWidgets.QPushButton("💾 Save CSV")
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

    def reload_from_disk(self):
        if not self.csv_path.exists():
            QtWidgets.QMessageBox.warning(self, "Error", "文件不存在")
            return
        try:
            df = pd.read_csv(self.csv_path)
            self.model.set_df(df)
            self.lbl_path.setText(str(self.csv_path))
            self.table_view.resizeColumnsToContents()
        except Exception as e:
            QtWidgets.QMessageBox.critical(self, "读取失败", f"CSV 解析错误:\n{e}")

    def on_add_row(self):
        self.model.add_row()
        self.table_view.scrollToBottom()

    def on_remove_row(self):
        selection = self.table_view.selectionModel().selectedRows()
        if not selection:
            QtWidgets.QMessageBox.information(self, "提示", "请先点击行号选中一行")
            return
        rows = sorted([x.row() for x in selection], reverse=True)
        for r in rows:
            self.model.remove_row(r)

    def on_save(self):
        df = self.model.get_df()
        try:
            df.to_csv(self.csv_path, index=False, encoding="utf-8")
            self.saved.emit(str(self.csv_path))
            QtWidgets.QMessageBox.information(self, "保存成功", f"已保存：\n{self.csv_path}")
        except Exception as e:
            QtWidgets.QMessageBox.critical(self, "保存失败", str(e))

    def on_save_as(self):
        df = self.model.get_df()
        default_dir = str(self.input_dir) if self.input_dir.exists() else str(Path.cwd())
        fn, _ = QtWidgets.QFileDialog.getSaveFileName(
            self,
            "另存为 CSV",
            str(Path(default_dir) / self.csv_path.name),
            "CSV Files (*.csv);;All Files (*)",
        )
        if not fn:
            return
        new_path = Path(fn)
        if new_path.suffix.lower() != ".csv":
            new_path = new_path.with_suffix(".csv")

        try:
            df.to_csv(new_path, index=False, encoding="utf-8")
            self.csv_path = new_path
            self.lbl_path.setText(str(self.csv_path))
            self.saved.emit(str(self.csv_path))
            QtWidgets.QMessageBox.information(self, "另存成功", f"已另存为：\n{self.csv_path}")
        except Exception as e:
            QtWidgets.QMessageBox.critical(self, "另存失败", str(e))