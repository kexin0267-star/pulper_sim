# ======================
# chain_app_components.py
# ======================
# 数据解析层 + 数据显示层 + 仿真分析层 + JSON/CSV 编辑层
from __future__ import annotations

import io
import ast
import re  # [新增] 用于正则解析 payload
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
try:
    from .AII_qt import load_frames_unified, SlotState
except ImportError:
    from AII_qt import load_frames_unified, SlotState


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


def load_outer_frames(csv_path: Path, override_total: Optional[int] = None) -> Tuple[pd.DataFrame, List[OuterFrame]]:
    """
    更新版：
    1. 支持 override_total：强制使用 JSON 配置的总槽数。
    2. 自动计算 lower：lower = total - upper，用于显示蓝色的回流空位。
    """
    if not csv_path or not csv_path.exists():
        return pd.DataFrame(), []

    # 1. 调用通用解析
    uni_frames = load_frames_unified(csv_path)
    df_raw = pd.read_csv(csv_path) if csv_path.exists() else pd.DataFrame()

    if not uni_frames:
        return df_raw, []

    # 2. 转换数据
    outer_frames: List[OuterFrame] = []

    # --- [需求2关键] ---
    # 获取 CSV 中的最大槽位数
    csv_max_slots = uni_frames[0].n_slots if uni_frames else 10

    # 如果提供了 override_total (来自JSON)，则优先使用，否则使用 CSV 解析出的
    final_total_slots = int(override_total) if override_total is not None else csv_max_slots
    # 确保不小于 CSV 里的实际数据范围，防止越界（可选）
    final_total_slots = max(final_total_slots, csv_max_slots)

    for uf in uni_frames:
        # 统计 Upper (有货)
        occupied_slots = [s for s in uf.by_id.values() if s.occupied]
        upper_count = len(occupied_slots)

        # 提取 items_head
        occupied_slots.sort(key=lambda x: x.position)
        items_list = []
        for s in occupied_slots:
            if s.ball_id:
                items_list.append(s.ball_id)

        lower_count = max(0, final_total_slots - upper_count)

        frame = OuterFrame(
            t=uf.sim_time,
            upper=upper_count,
            lower=lower_count,
            total=final_total_slots,
            stall=False,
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
            # state.position 是槽位索引
            idx = state.position
            if 0 <= idx < n_slots:
                cells[idx] = ConveyorCellStateCls(state.occupied, state.ball_id)

        conv_frames.append(ConveyorFrame(uf.sim_time, cells))
        times.append(uf.sim_time)

    return df_raw, conv_frames, times, n_slots


def pick_conveyor_frame(frames: List[ConveyorFrame], times: List[float], t: float) -> Optional[ConveyorFrame]:
    if not frames or not times:
        return None
    i = bisect.bisect_right(times, t) - 1
    i = max(0, min(i, len(frames) - 1))
    return frames[i]


# ==========================================
# Folder Machine (折叠机) [已更新适配新格式]
# ==========================================
@dataclass
class FolderMachineFrame:
    sim_time: float
    running: bool
    is_working: bool
    downstream_id: str
    downstream_can_put: bool
    made_count: int
    last_ball_id: Optional[str] = None  # <--- payload 解析出的球id
    blocked_reason: str = ""  # downstream_full 等


def _to_bool(v: Any) -> bool:
    return str(v).strip().lower() in ("1", "true", "yes", "t", "y")


def load_folder_machine_frames(csv_path: Path) -> Tuple[pd.DataFrame, List[FolderMachineFrame], List[float]]:
    """
    折叠机 CSV 解析器（智能适配版）：
    模式 A (状态型): 包含 running, is_working, downstream_can_put 等列。
    模式 B (事件型): 包含 item_id, payload (你的新格式)。
    """
    if not csv_path or not csv_path.exists():
        return pd.DataFrame(), [], []

    try:
        # 尝试读取 CSV，自动处理分隔符
        df_raw = pd.read_csv(csv_path, sep=None, engine='python')
    except Exception:
        return pd.DataFrame(), [], []

    if df_raw.empty:
        return df_raw, [], []

    # 1. 标准化列名 (去除空格，转小写兼容)
    df_raw.columns = [str(c).strip() for c in df_raw.columns]

    # 模糊匹配 sim_time
    if "sim_time" not in df_raw.columns:
        for c in df_raw.columns:
            if "time" in c.lower():
                df_raw.rename(columns={c: "sim_time"}, inplace=True)
                break

    if "sim_time" not in df_raw.columns:
        return df_raw, [], []

    df_raw["sim_time"] = pd.to_numeric(df_raw["sim_time"], errors="coerce").fillna(0.0)
    df_raw.sort_values("sim_time", inplace=True)

    frames: List[FolderMachineFrame] = []
    times: List[float] = []

    # ==========================================
    # 自动判断数据模式
    # ==========================================
    cols = df_raw.columns.tolist()
    has_payload = "payload" in cols
    # 只要有任何一个状态字段，就认为是状态模式，否则认为是事件日志模式
    has_status = any(c in cols for c in ["running", "is_working", "downstream_can_put"])

    # 辅助解析 payload 字符串的函数
    def extract_parent_roll(val):
        """从 payload 字符串 (如 "{'parent_roll': 'xxx'}") 中提取 id"""
        s = str(val).strip()
        if not s or s.lower() == 'nan':
            return None
        # 方法1: 正则提取 (最快且容错高)
        m = re.search(r"['\"]parent_roll['\"]\s*:\s*['\"]([^'\"]+)['\"]", s)
        if m:
            return m.group(1)
        # 方法2: ast 解析 (如果正则失败)
        try:
            d = ast.literal_eval(s)
            if isinstance(d, dict):
                return d.get("parent_roll")
        except:
            pass
        return None

    # ==========================================
    # 开始遍历生成帧
    # ==========================================
    for _, r in df_raw.iterrows():
        t = float(r["sim_time"])

        # --- 默认值 ---
        is_running = True  # 默认为 True
        is_working = True  # 默认为 True
        can_put = True  # 默认为 True
        blk_reason = ""
        made_cnt = 0
        final_ball_id = None

        # --- 分支逻辑 ---
        if has_status:
            # [模式 A] 状态型 CSV
            is_running = _to_bool(r.get("running", False))
            is_working = _to_bool(r.get("is_working", False))
            can_put = _to_bool(r.get("downstream_can_put", True))
            blk_reason = str(r.get("blocked_reason", "") or "")
            made_cnt = int(pd.to_numeric(r.get("made_count", 0), errors="coerce") or 0)

            # 尝试从 payload 拿球ID
            if has_payload:
                final_ball_id = extract_parent_roll(r.get("payload"))

            # 如果 payload 没有，看 item_id
            if not final_ball_id and "item_id" in cols:
                raw = str(r.get("item_id", "")).strip()
                if raw and raw.lower() != "nan":
                    final_ball_id = raw

        else:
            # [模式 B] 事件型 CSV (sim_time, item_id, payload)
            # 既然有这一行记录，说明机器在这个时间点产出了东西 -> 视为正在工作
            is_running = True
            is_working = True

            # 优先从 payload 提取 parent_roll
            if has_payload:
                final_ball_id = extract_parent_roll(r.get("payload"))

            # 如果 payload 里没解析出来，就用 item_id 列兜底
            if not final_ball_id and "item_id" in cols:
                raw_id = str(r.get("item_id", "")).strip()
                if raw_id and raw_id.lower() != "nan":
                    final_ball_id = raw_id

            # 兼容：如果都没有，尝试 made_count
            if not final_ball_id and "made_count" in cols:
                mc = r.get("made_count")
                if pd.notna(mc):
                    final_ball_id = f"made_{int(mc)}"

        # 构造帧对象
        frame = FolderMachineFrame(
            sim_time=t,
            running=is_running,
            is_working=is_working,
            downstream_id=str(r.get("target", "") or ""),  # 兼容 target 列
            downstream_can_put=can_put,
            made_count=made_cnt,
            last_ball_id=final_ball_id,
            blocked_reason=blk_reason,
        )

        frames.append(frame)
        times.append(t)

    return df_raw, frames, times


def pick_folder_machine_frame(frames: List[FolderMachineFrame], times: List[float], t: float) -> Optional[
    FolderMachineFrame]:
    if not frames or not times:
        return None
    i = bisect.bisect_right(times, t) - 1
    i = max(0, min(i, len(frames) - 1))
    return frames[i]


# ==========================================
# KnifeEnd / 设备状态 CSV 解析器
# 适配格式:
# sim_time,target,type,enabled,in_break,is_working,hook_device_ids
# ==========================================
@dataclass
class KnifeStateFrame:
    sim_time: float
    target: str
    enabled: bool
    in_break: bool
    is_working: bool


def load_knife_state_frames(
    csv_path: Path,
    dev_id: str | None = None,
) -> tuple[pd.DataFrame, list[KnifeStateFrame], list[float]]:
    """
    解析 KnifeEnd 设备状态 CSV，并按 hook_device_ids 过滤到指定传送带 dev_id。

    参数：
        csv_path : CSV 路径
        dev_id   : 需要筛选的下游设备 id（例如 'i_1_2'）

    返回：
        df_raw, frames, times
    """
    if not csv_path or not csv_path.exists():
        return pd.DataFrame(), [], []

    try:
        df_raw = pd.read_csv(csv_path)
    except Exception:
        return pd.DataFrame(), [], []

    if df_raw.empty:
        return df_raw, [], []

    # 标准化列名
    df_raw.columns = [str(c).strip() for c in df_raw.columns]
    cols = {c.lower(): c for c in df_raw.columns}

    def col(name: str) -> str | None:
        return cols.get(name.lower())

    # sim_time
    c_time = col("sim_time") or col("time")
    if not c_time:
        return df_raw, [], []

    df_raw[c_time] = pd.to_numeric(df_raw[c_time], errors="coerce").fillna(0.0)

    # 其他列名
    c_target = col("target")
    c_enabled = col("enabled")
    c_in_break = col("in_break")
    c_is_working = col("is_working")
    c_hook = col("hook_device_ids")

    frames: list[KnifeStateFrame] = []
    times: list[float] = []

    for _, r in df_raw.iterrows():
        t = float(r[c_time])

        # 按 hook_device_ids 过滤到相关传送带
        if dev_id and c_hook:
            raw = r.get(c_hook, "")
            ok = False
            if isinstance(raw, str):
                raw_s = raw.strip()
                if raw_s:
                    try:
                        lst = ast.literal_eval(raw_s)
                        if isinstance(lst, (list, tuple, set)):
                            ok = dev_id in [str(x) for x in lst]
                        else:
                            ok = dev_id == str(lst)
                    except Exception:
                        # 简单兜底：直接字符串包含
                        ok = dev_id in raw_s
            if not ok:
                continue

        target = str(r.get(c_target, "") or "")

        enabled = _to_bool(r.get(c_enabled, True)) if c_enabled else True
        in_break = _to_bool(r.get(c_in_break, False)) if c_in_break else False
        is_working = _to_bool(r.get(c_is_working, False)) if c_is_working else False

        frames.append(
            KnifeStateFrame(
                sim_time=t,
                target=target,
                enabled=enabled,
                in_break=in_break,
                is_working=is_working,
            )
        )
        times.append(t)

    return df_raw, frames, times


def pick_knife_state_frame(
    frames: list[KnifeStateFrame],
    times: list[float],
    t: float,
) -> KnifeStateFrame | None:
    """按时间从 KnifeStateFrame 列表中取最近一帧"""
    if not frames or not times:
        return None
    i = bisect.bisect_right(times, t) - 1
    i = max(0, min(i, len(frames) - 1))
    return frames[i]

# 在 KnifeStateFrame 那块附近加上（紧挨着就行）:contentReference[oaicite:6]{index=6}
@dataclass
class SmallPackStateFrame:
    t: float
    target: str | None
    end_type: str
    enabled: bool
    in_break: bool
    is_working: bool


def load_smallpack_state_frames(
    csv_path: Path,
    dev_id: str | None = None,
) -> tuple[pd.DataFrame, list[SmallPackStateFrame], list[float]]:
    """
    解析小包机状态 CSV，格式默认跟 KnifeEnd 一样：
    - sim_time
    - target
    - type
    - enabled
    - in_break
    - is_working
    - hook_device_ids
    如果 dev_id 不为空，则只保留 hook_device_ids 里包含该 dev_id 的行。
    """
    if not csv_path or not csv_path.exists():
        return pd.DataFrame(), [], []

    df_raw = pd.read_csv(csv_path)
    cols = df_raw.columns

    def _get(name: str, default=None):
        return df_raw[name] if name in cols else default

    t_col = _get("sim_time")
    target_col = _get("target")
    type_col = _get("type")
    enabled_col = _get("enabled")
    break_col = _get("in_break")
    working_col = _get("is_working")
    hook_col = _get("hook_device_ids")

    frames: list[SmallPackStateFrame] = []
    times: list[float] = []

    for _, row in df_raw.iterrows():
        try:
            t = float(row.get("sim_time", 0.0))
        except Exception:
            continue

        # 如果指定了 dev_id，就检查 hook_device_ids 是否包含它
        if dev_id and hook_col is not None:
            hooks = row.get("hook_device_ids", "")
            if isinstance(hooks, str):
                if dev_id not in hooks:
                    continue

        target = str(row.get("target", "")).strip() or None
        end_type = str(row.get("type", "")).strip() or "SmallPack"

        enabled = bool(row.get("enabled", False))
        in_break = bool(row.get("in_break", False))
        is_working = bool(row.get("is_working", False))

        frames.append(
            SmallPackStateFrame(
                t=t,
                target=target,
                end_type=end_type,
                enabled=enabled,
                in_break=in_break,
                is_working=is_working,
            )
        )
        times.append(t)

    return df_raw, frames, times


def pick_smallpack_state_frame(
    frames: list[SmallPackStateFrame],
    times: list[float],
    t: float,
) -> SmallPackStateFrame | None:
    """按时间从 SmallPackStateFrame 列表中取最近一帧"""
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

    def __init__(self, scenario_name: str, duration: int, run_id: str = 'r001'):
        super().__init__()
        self.scenario_name = scenario_name
        self.duration = duration
        self.run_id = run_id.strip()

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
                self.log_signal.emit(f"🚀 开始运行场景: {self.scenario_name} (时长: {self.duration}s)， id: {self.run_id}")
                scenario = load_scenario(self.scenario_name)
                get_logger(filename=self.scenario_name)

                manager_cfg_override = SimManagerConfig(
                    run_id=self.run_id,
                )
                manager = SimManager(
                    scenario_cfg=scenario,
                    manager_cfg_override=manager_cfg_override
                )

                manager.run()
                self.log_signal.emit("仿真完成，正在保存数据到 output/ ...")
                print()
                save_path = manager.save_info(output_others=True)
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

    # ==========================================
    # [新增] 速度配置 (Rate) 解析器
    # ==========================================
def load_device_rate_data(csv_path: Path) -> Tuple[pd.DataFrame, List[float], List[float]]:
    """
    加载速度配置文件。
    返回: (原始DataFrame, 时间列表, 对应的Interval列表)
    """
    if not csv_path or not csv_path.exists():
        return pd.DataFrame(), [], []

    try:
        df = pd.read_csv(csv_path)
        # 清洗列名
        df.columns = [c.strip().lower() for c in df.columns]

        # 必须包含 time 和 interval
        if 'time' not in df.columns or 'interval' not in df.columns:
            return pd.DataFrame(), [], []

        df['time'] = pd.to_numeric(df['time'], errors='coerce').fillna(0.0)
        df['interval'] = pd.to_numeric(df['interval'], errors='coerce').fillna(1.0)

        # 按时间排序
        df = df.sort_values(by='time').reset_index(drop=True)

        times = df['time'].tolist()
        intervals = df['interval'].tolist()

        return df, times, intervals
    except Exception as e:
        print(f"Error loading rate file {csv_path}: {e}")
        return pd.DataFrame(), [], []


