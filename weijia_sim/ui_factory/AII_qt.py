# ======================
# AII_qt.py (V3.0 Final - Full Visual Upgrade)
# ======================
from __future__ import annotations
import math
import bisect
import traceback
import ast
import re
import hashlib
from dataclasses import dataclass
from typing import List, Dict, Optional, Any, Set
from pathlib import Path

import pandas as pd
from PyQt6.QtCore import Qt, QPointF, QRectF
from PyQt6.QtGui import QPainter, QPen, QBrush, QColor, QFont, QPolygonF
from PyQt6.QtWidgets import QWidget, QApplication, QMainWindow, QScrollArea


# =========================
# 1. 辅助函数 & 数据结构
# =========================
@dataclass
class SlotState:
    slot_id: int
    position: int
    occupied: bool
    ball_id: Optional[Any] = None


@dataclass
class Frame:
    sim_time: float
    by_id: Dict[int, SlotState]
    n_slots: int


@dataclass
class FolderFrame:
    """Folder machine (折叠机) state at a time."""
    sim_time: float
    working: bool
    # ball_id can be str or list/tuple of ids (batch-like); use _first_ball_id(...) for coloring
    ball_id: Optional[Any] = None
    # 兼容 chain_app_components 的字段
    is_working: bool = False
    last_ball_id: Optional[str] = None


@dataclass
class ConveyorCellState:
    occupied: bool
    group_id: Optional[str]  # 这里的 group_id 存储的是 ball_id


def smoothstep(u: float) -> float:
    # 限制范围，防止越界
    u = max(0.0, min(1.0, u))
    return u * u * (3.0 - 2.0 * u)


def shortest_step_delta(p0: int, p1: int, n: int) -> int:
    diff = (p1 - p0) % n
    return diff if diff <= n // 2 else diff - n


def _short_item_text(s: str) -> str:
    if not s: return ""
    ss = str(s)
    tail = ss.split("_")[-1]
    return tail[-3:]


def _first_ball_id(ball_id: Any) -> Optional[str]:
    """Return a stable single id for coloring when ball_id may be a list/tuple."""
    if ball_id is None:
        return None
    if isinstance(ball_id, (list, tuple)):
        for x in ball_id:
            if x:
                return str(x)
        return None
    s = str(ball_id)
    return s if s else None


def _parse_ball_ids_from_payload(payload_str: Any) -> List[str]:
    """
    从 payload 中提取一个或多个 parent_roll。
    """
    if pd.isna(payload_str) or payload_str == "":
        return []

    # Case 1: dict / object 结构（内存直接传递）
    if isinstance(payload_str, dict):
        if payload_str.get("is_batch") and isinstance(payload_str.get("items"), list):
            out: List[str] = []
            for it in payload_str.get("items", []):
                try:
                    if isinstance(it, dict):
                        pr = (it.get("payload") or {}).get("parent_roll")
                    else:
                        pr = getattr(getattr(it, "payload", None), "get", lambda _k, _d=None: None)("parent_roll", None) \
                            if getattr(it, "payload", None) is not None else None
                        if pr is None and hasattr(it, "payload") and isinstance(it.payload, dict):
                            pr = it.payload.get("parent_roll")
                    if pr:
                        out.append(str(pr))
                except Exception:
                    continue
            return out

        pr = payload_str.get("parent_roll")
        return [str(pr)] if pr else []

    # Case 2: 字符串（CSV payload）
    s = str(payload_str).strip()
    if not s or s.lower() == "nan":
        return []

    # 先用正则：一次抓取全部 parent_roll
    ids = re.findall(r"['\"]parent_roll['\"]\s*:\s*['\"]([^'\"]+)['\"]", s)
    if ids:
        return [str(x) for x in ids if x]

    # Case 3: 兜底 AST
    try:
        d = ast.literal_eval(s)
        if isinstance(d, dict):
            if d.get("is_batch") and isinstance(d.get("items"), list):
                out: List[str] = []
                for it in d.get("items", []):
                    if isinstance(it, dict):
                        pr = (it.get("payload") or {}).get("parent_roll")
                        if pr:
                            out.append(str(pr))
                return out
            pr = d.get("parent_roll")
            return [str(pr)] if pr else []
    except Exception:
        pass

    return []


def get_item_color(item_id: str) -> QColor:
    """
    根据字符串 ID 生成固定的高饱和度颜色 (Demo 风格)。
    """
    if not item_id:
        return QColor("#757575")

    hash_obj = hashlib.md5(str(item_id).encode('utf-8'))
    hash_int = int(hash_obj.hexdigest(), 16)
    hue = hash_int % 360
    sat = 180 + (hash_int % 50)
    val = 210 + (hash_int % 30)
    return QColor.fromHsv(hue, sat, val)


def load_frames_unified(csv_path: Path) -> List[Frame]:
    """
    统一解析 CSV (支持 Outer, Inner, Conveyor 所有设备)
    """
    if not csv_path.exists():
        return []

    try:
        df = pd.read_csv(csv_path)

        if "slot_id" not in df.columns and "position" in df.columns:
            df["slot_id"] = df["position"]

        required = {"sim_time", "slot_id", "position", "occupied"}
        if not required.issubset(df.columns):
            for col in df.columns:
                if "time" in col.lower(): df.rename(columns={col: "sim_time"}, inplace=True)
                if "occ" in col.lower(): df.rename(columns={col: "occupied"}, inplace=True)
                if "pos" in col.lower(): df.rename(columns={col: "position"}, inplace=True)
                if "slot" in col.lower(): df.rename(columns={col: "slot_id"}, inplace=True)

            if not required.issubset(df.columns):
                return []

        df["sim_time"] = pd.to_numeric(df["sim_time"], errors="coerce").fillna(0.0)
        df["slot_id"] = pd.to_numeric(df["slot_id"], errors="coerce").fillna(0).astype(int)
        df["position"] = pd.to_numeric(df["position"], errors="coerce").fillna(0).astype(int)

        def to_bool(v):
            return str(v).strip().lower() in ("1", "true", "yes", "t", "y")

        df["occupied"] = df["occupied"].apply(to_bool)
        if "payload" not in df.columns:
            df["payload"] = ""

        frames = []
        n_slots = int(df["slot_id"].max()) + 1 if not df.empty else 10
        n_slots = max(1, n_slots)

        for t, g in df.groupby("sim_time", sort=True):
            by_id = {}
            for _, r in g.iterrows():
                sid = int(r["slot_id"])
                occ = bool(r["occupied"])

                ball_id: Any = None
                if occ:
                    ids = _parse_ball_ids_from_payload(r["payload"])
                    if len(ids) == 1:
                        ball_id = ids[0]
                    elif len(ids) > 1:
                        ball_id = ids
                    else:
                        ball_id = None

                by_id[sid] = SlotState(
                    slot_id=sid,
                    position=int(r["position"]),
                    occupied=occ,
                    ball_id=ball_id,
                )
            frames.append(Frame(sim_time=float(t), by_id=by_id, n_slots=n_slots))

        frames.sort(key=lambda f: f.sim_time)
        return frames

    except Exception as e:
        print(f"Error parsing CSV {csv_path}: {e}")
        traceback.print_exc()
        return []


def load_folder_frames(csv_path: Path) -> List[FolderFrame]:
    """
    [完整版] Folder CSV 解析器
    支持：
    1. 状态快照模式 (含有 running/working 列)
    2. 事件日志模式 (含有 item_id/payload 列，你的新格式)
    """
    if not csv_path.exists():
        return []

    try:
        # 自动识别分隔符
        df = pd.read_csv(csv_path, sep=None, engine='python')

        # 标准化列名
        df.columns = [str(c).strip() for c in df.columns]

        # 模糊匹配 sim_time
        if "sim_time" not in df.columns:
            for c in df.columns:
                if "time" in c.lower():
                    df.rename(columns={c: "sim_time"}, inplace=True)
                    break

        if "sim_time" not in df.columns:
            return []

        df["sim_time"] = pd.to_numeric(df["sim_time"], errors="coerce").fillna(0.0)
        df.sort_values(by="sim_time", inplace=True)

        frames: List[FolderFrame] = []

        # 判断模式
        cols = df.columns.tolist()
        has_status_col = any(x in cols for x in ["running", "is_working", "working"])

        for _, r in df.iterrows():
            t = float(r["sim_time"])

            # --- 1. 解析 Working 状态 ---
            if has_status_col:
                # 状态模式：依赖列的值
                run = str(r.get("running", "True")).lower() in ("true", "1", "yes", "t")
                work = str(r.get("is_working", run)).lower() in ("true", "1", "yes", "t")
                brk = str(r.get("in_break", "False")).lower() in ("true", "1", "yes", "t")
                is_active = run and (not brk) and work
            else:
                # 事件模式：只要有日志记录，就视为机器在产出(工作)
                is_active = True

            # --- 2. 解析 Ball ID (payload) ---
            ball_id = None
            payload_raw = str(r.get("payload", "")).strip()

            # 优先从 payload 提取 parent_roll
            if payload_raw and payload_raw.lower() != "nan":
                # 方法A: 正则提取 (针对 {'parent_roll': 'xxx'} 格式)
                m = re.search(r"['\"]parent_roll['\"]\s*:\s*['\"]([^'\"]+)['\"]", payload_raw)
                if m:
                    ball_id = m.group(1)
                else:
                    # 方法B: AST 解析兜底
                    try:
                        d = ast.literal_eval(payload_raw)
                        if isinstance(d, dict):
                            ball_id = d.get("parent_roll")
                    except:
                        pass

            # 如果 payload 没拿到，尝试用 item_id
            if not ball_id and "item_id" in cols:
                val = str(r.get("item_id", "")).strip()
                if val and val.lower() != "nan":
                    ball_id = val

            # 如果还没拿到，尝试用 made_count
            if not ball_id and "made_count" in cols:
                mc = r.get("made_count")
                if pd.notna(mc):
                    ball_id = f"made_{int(mc)}"

            frames.append(FolderFrame(sim_time=t, working=is_active, ball_id=ball_id))

        return frames

    except Exception as e:
        print(f"Error parsing folder CSV {csv_path}: {e}")
        traceback.print_exc()
        return []

# =========================
# 2. 组件类
# =========================
class BaseDeviceWidget(QWidget):
    def __init__(self, dev_id: str, parent=None):
        super().__init__(parent)
        self.dev_id = dev_id
        self._speed_text: str = ""  # [新增] 用于存储速度显示文本

    def set_speed_label(self, text: str):
        """[新增] 设置显示的速度文本 (如 '110%')"""
        if text != self._speed_text:
            self._speed_text = text
            self.update()

    def paint_id(self, p: QPainter):
        """[修改] 绘制ID的同时，如果存在速度文本，也一并绘制"""
        # 1. 绘制设备 ID
        p.setPen(QColor("#37474F"))
        font = p.font()
        font.setBold(True)
        font.setPointSize(9)
        p.setFont(font)

        # ID 区域
        rect = self.rect().adjusted(6, 4, -4, -4)
        p.drawText(
            rect,
            Qt.AlignmentFlag.AlignTop | Qt.AlignmentFlag.AlignLeft,
            str(self.dev_id),
        )

        # 2. [新增] 绘制速度文本 (如果在运行且有值)
        if self._speed_text:

            p.setPen(QColor("#2E7D32"))  # 深绿色
            font_speed = p.font()
            font_speed.setPointSize(8)
            font_speed.setBold(True)
            p.setFont(font_speed)

            # 计算 ID 的宽度大概位置，简单的偏移绘制
            fm = p.fontMetrics()
            id_width = fm.horizontalAdvance(str(self.dev_id))

            speed_rect = QRectF(rect.x() + id_width + 8, rect.y(), 60, 20)
            p.drawText(
                speed_rect,
                Qt.AlignmentFlag.AlignTop | Qt.AlignmentFlag.AlignLeft,
                self._speed_text
            )


# =========================================================================
# 集成了 Demo 中的视觉风格和基于时间窗口的轨迹回溯动画
# =========================================================================
class FolderMachineWidget(BaseDeviceWidget):
    """折叠机（Folder Machine）
    - 视觉：Demo 风格（节拍器 + 箭头喷嘴 + 干净背景）。
    - 动画：基于时间轴回溯。根据当前时间 t，查找过去 1.6秒 内的所有产出记录，
      计算它们的飞行位置，从而形成连续的下落和飞出动画。
    """

    def __init__(self, dev_id: str, parent=None):
        super().__init__(dev_id, parent)
        self.frames: List[FolderFrame] = []
        self.times: List[float] = []

        self._t: float = 0.0
        self.working: bool = False

        # 动画参数
        self._ball_life = 1.6  # 小球在屏幕上的存活时间(秒)

        # 设置一个稍微大一点的尺寸以容纳动画
        self.setFixedSize(220, 160)

    def set_frames(self, frames: List[FolderFrame]):
        self.frames = frames or []
        # 提取时间轴，方便二分查找
        self.times = [f.sim_time for f in self.frames]
        self.update()

    def set_time(self, t: float):
        self._t = float(t)

        # 更新 working 状态用于驱动节拍器旋转
        if self.times:
            idx = bisect.bisect_right(self.times, t)
            idx = max(0, min(idx - 1, len(self.times) - 1))
            f = self.frames[idx]

            # 兼容各种字段名
            w_val = getattr(f, "working", None)
            if w_val is None:
                w_val = getattr(f, "is_working", False)
            self.working = bool(w_val)

        self.update()

    def get_entry_point(self) -> QPointF:
        return QPointF(0.0, float(self.height() / 2))

    def get_exit_point(self) -> QPointF:
        # 出料口大致在右下侧
        return QPointF(float(self.width()), float(self.height() - 40))

    def paintEvent(self, _):
        try:
            p = QPainter(self)
            p.setRenderHint(QPainter.RenderHint.Antialiasing)

            W, H = self.width(), self.height()

            # 绘制设备ID
            self.paint_id(p)

            # 2. 布局定位
            # 节拍器中心
            cx = 50
            cy = 50
            dial_r = 24.0

            # 喷嘴位置 (相对节拍器向右)
            nozzle_gap = 35
            nozzle_x = cx + dial_r + nozzle_gap
            nozzle_y = cy - 10

            # 3. 绘制节拍器 (Metronome Dial)
            p.setPen(QPen(QColor("#94A3B8"), 2))
            p.setBrush(Qt.BrushStyle.NoBrush)
            p.drawEllipse(QPointF(cx, cy), dial_r, dial_r)

            # 内部弧线
            arc_rect = QRectF(cx - dial_r + 4, cy - dial_r + 4, (dial_r - 4) * 2, (dial_r - 4) * 2)
            p.setPen(QPen(QColor("#334155"), 3, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap))

            # 旋转角度 (基于时间 t, 6.0 rad/s)
            rot_angle = (self._t * 6.0) % (2 * math.pi) if self.working else 0.0
            base_deg = -90 + math.degrees(rot_angle)

            for k in range(3):
                start = base_deg + k * 120
                span = 55
                p.drawArc(arc_rect, int(start * 16), int(span * 16))

            # 中心蓝点
            p.setPen(Qt.PenStyle.NoPen)
            p.setBrush(QColor("#0EA5E9"))
            p.drawEllipse(QPointF(cx, cy), 4, 4)

            # 4. 绘制喷嘴 (Nozzle Arrow)
            p.setPen(QPen(QColor("#64748B"), 3, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap))
            # 喷管
            p.drawLine(QPointF(nozzle_x - 30, nozzle_y), QPointF(nozzle_x + 10, nozzle_y))

            # 箭头头
            p.setBrush(QColor("#64748B"))
            p.setPen(Qt.PenStyle.NoPen)
            arrow = QPolygonF([
                QPointF(nozzle_x + 10, nozzle_y),
                QPointF(nozzle_x - 4, nozzle_y - 7),
                QPointF(nozzle_x - 4, nozzle_y + 7),
            ])
            p.drawPolygon(arrow)

            # 5. [关键] 绘制小球动画 (基于时间窗口回溯)
            # 我们需要找到所有出生时间在 [self._t - 1.6, self._t] 之间的记录

            if not self.times:
                p.end()
                return

            # 轨迹关键点
            mouth = QPointF(nozzle_x + 6, nozzle_y)  # 出生点
            drop_to = QPointF(nozzle_x + 6, nozzle_y + 40)  # 下落点
            fly_to = QPointF(nozzle_x + 90, nozzle_y + 40)  # 飞出点

            # 画轨迹虚线提示
            p.setPen(QPen(QColor(0, 0, 0, 20), 1, Qt.PenStyle.DashLine))
            p.drawLine(mouth, drop_to)
            p.drawLine(drop_to, fly_to)

            # 查找当前时间点的索引
            curr_idx = bisect.bisect_right(self.times, self._t) - 1

            # 向前回溯，直到时间超出 lifespan
            # 限制回溯步数防止极端情况卡顿 (比如一帧里有1000个球)
            search_limit = 50

            for i in range(curr_idx, max(-1, curr_idx - search_limit), -1):
                born_t = self.times[i]
                age = self._t - born_t

                if age > self._ball_life:
                    break  # 太老了，后面的肯定更老，不用找了

                if age < 0:
                    continue  # 未来发生的事，不画

                # 获取这一帧的数据
                f = self.frames[i]

                # 获取球 ID (兼容性读取)
                bid = _first_ball_id(getattr(f, "ball_id", None))
                if not bid:
                    bid = getattr(f, "last_ball_id", None)

                # 如果这一帧其实是空转或者没有产出 ID，就不画球
                if not bid:
                    continue

                # --- 计算位置 (复用 Demo 的数学逻辑) ---
                alpha = 255
                # 尾部淡出
                if age > 1.20:
                    u_fade = (age - 1.20) / max(1e-6, (self._ball_life - 1.20))
                    alpha = int(255 * (1.0 - smoothstep(u_fade)))

                if age <= 0.45:
                    # 阶段1: 下落 (0 ~ 0.45s)
                    u = smoothstep(age / 0.45)
                    bx = mouth.x() + (drop_to.x() - mouth.x()) * u
                    by = mouth.y() + (drop_to.y() - mouth.y()) * u
                else:
                    # 阶段2: 飞出 (0.45s ~ end)
                    u = smoothstep((age - 0.45) / 0.75)
                    bx = drop_to.x() + (fly_to.x() - drop_to.x()) * u
                    by = drop_to.y() + (fly_to.y() - drop_to.y()) * u

                # --- 绘制小球 ---
                c = get_item_color(str(bid))
                c.setAlpha(alpha)

                p.setPen(QPen(QColor(20, 20, 20, max(40, alpha // 3)), 1))
                p.setBrush(c)
                r = 9.0
                p.drawEllipse(QPointF(bx, by), r, r)

                # 绘制文字
                p.setPen(QColor(255, 255, 255, alpha))
                p.setFont(QFont("Arial", 6, QFont.Weight.Bold))
                p.drawText(
                    QRectF(bx - r, by - r, 2 * r, 2 * r),
                    Qt.AlignmentFlag.AlignCenter,
                    _short_item_text(str(bid)),
                )

            p.end()
        except Exception:
            traceback.print_exc()


class RackSlotsWidget(BaseDeviceWidget):
    def __init__(self, dev_id: str, total_slots: int = 10, parent=None):
        super().__init__(dev_id, parent)
        self.total_slots = max(1, int(total_slots))
        self.upper_level = 0
        self.lower_level = 0
        self.is_stalled = False
        self.upper_items_head: List[Any] = []
        self._last_drop_id: Optional[str] = None
        self._drop_ttl: float = 0.0
        self.upper_min: Optional[int] = None
        self.upper_cap: Optional[int] = None

        self.upper_layers = 1
        self.upper_row_gap = 14

        self.margin_x = 30
        self.margin_y = 20
        self.text_width = 40
        self.radius = 8
        self.gap = 8
        self.row_gap = 40
        self.update_geometry_size()

    def update_geometry_size(self):
        ball_area_w = self.total_slots * (2 * self.radius + self.gap)
        w = self.margin_x + self.text_width + ball_area_w + self.margin_x
        upper_block_h = self.upper_layers * (2 * self.radius) + (self.upper_layers - 1) * self.upper_row_gap
        h = self.margin_y * 2 + upper_block_h + self.row_gap + (2 * self.radius)
        self.setFixedSize(int(w), int(h))

    def get_exit_point(self) -> QPointF:
        step_x = 2 * self.radius + self.gap
        start_x = self.margin_x + self.text_width
        last_center_x = start_x + self.radius + (self.total_slots - 1) * step_x
        return QPointF(float(last_center_x + self.radius), float(self.margin_y + self.radius + 5))

    def get_entry_point(self) -> QPointF:
        return QPointF(0.0, float(self.margin_y + self.radius))

    def set_total_slots(self, total: int):
        total = max(1, int(total))
        if total != self.total_slots:
            self.total_slots = total
            self.update_geometry_size()
            self.update()

    def set_upper_layers(self, n: int):
        n = max(1, int(n))
        if n != getattr(self, "upper_layers", 1):
            self.upper_layers = n
            self.update_geometry_size()
            self.update()

    def set_state(self, upper: int, lower: int):
        self.upper_level = int(upper)
        self.lower_level = int(lower)
        self.update()

    def set_items_head(self, items: List[Any]):
        self.upper_items_head = list(items) if items else []
        self.update()

    def set_stall_status(self, is_stalled: bool):
        if self.is_stalled != bool(is_stalled):
            self.is_stalled = bool(is_stalled)
            self.update()

    def set_limits(self, upper_min: Optional[int], upper_cap: Optional[int]):
        self.upper_min = None if upper_min is None else int(upper_min)
        self.upper_cap = None if upper_cap is None else int(upper_cap)
        self.update()

    def tick_anim(self):
        if self._drop_ttl > 0:
            self._drop_ttl = max(0.0, self._drop_ttl - 0.016)
            self.update()

    def transfer_one_from_right(self, drop_id: Optional[str] = None):
        self._last_drop_id = drop_id
        self._drop_ttl = 1.0
        self.update()

    def paintEvent(self, _):
        try:
            p = QPainter(self)
            p.setRenderHint(QPainter.RenderHint.Antialiasing)
            self.paint_id(p)

            y_up0 = self.margin_y + self.radius
            y_low = y_up0 + (self.upper_layers - 1) * (2 * self.radius + self.upper_row_gap) + (
                        2 * self.radius + self.row_gap)

            per_layer = max(0, min(self.total_slots, int(self.upper_level)))
            base_items = self.upper_items_head[:per_layer] if self.upper_items_head else []

            for li in range(self.upper_layers):
                layer_items: List[Optional[str]] = []
                for x in base_items:
                    if isinstance(x, (list, tuple)):
                        layer_items.append(str(x[li]) if li < len(x) and x[li] else None)
                    else:
                        layer_items.append(str(x) if x else None)

                y_up = y_up0 + li * (2 * self.radius + self.upper_row_gap)
                label = f"Upper{li + 1}" if self.upper_layers > 1 else "Upper"
                self._draw_lane(p, y_up, label, per_layer, layer_items)

            self._draw_lane(p, y_low, "Lower", self.lower_level, None)
            self._draw_traffic_light(p, y_up0, y_low)

            if self._drop_ttl > 0 and self._last_drop_id:
                p.setPen(get_item_color(self._last_drop_id))
                p.setFont(QFont("Arial", 8, QFont.Weight.Bold))
                txt = f"DROP: {_short_item_text(self._last_drop_id)}"
                p.drawText(
                    QRectF(self.width() - 90, 2, 88, 18),
                    Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter,
                    txt,
                )
            p.end()
        except Exception:
            traceback.print_exc()

    def _draw_traffic_light(self, p: QPainter, y_top, y_bottom):
        center_y = (y_top + y_bottom) / 2 + self.radius
        center_x = self.margin_x + self.text_width / 2
        light_radius = 6
        p.setPen(Qt.PenStyle.NoPen)
        color = QColor("#F44336") if self.is_stalled else QColor("#4CAF50")
        p.setBrush(color)
        p.drawEllipse(QPointF(center_x, center_y), float(light_radius), float(light_radius))
        p.setBrush(QColor(255, 255, 255, 100))
        p.drawEllipse(QPointF(center_x - 2, center_y - 2), 2.0, 2.0)
        p.setPen(color)
        p.setFont(QFont("Arial", 7, QFont.Weight.Bold))
        text = "STOP" if self.is_stalled else "GO"
        p.drawText(
            QRectF(center_x + 10, center_y - 10, 40, 20),
            Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter,
            text,
        )

    def _draw_lane(self, p: QPainter, y: float, label: str, count: int, items_head: Optional[List[Any]]):
        p.setPen(Qt.GlobalColor.black)
        p.setFont(QFont("Arial", 8))
        p.drawText(
            QRectF(0, y - 15, self.text_width + self.margin_x, 30),
            Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter,
            label,
        )
        step_x = 2 * self.radius + self.gap
        start_x = self.margin_x + self.text_width + self.radius

        p.setPen(QPen(QColor("#BDBDBD"), 2))
        p.drawLine(
            int(start_x),
            int(y + self.radius + 5),
            int(start_x + (self.total_slots - 1) * step_x),
            int(y + self.radius + 5),
        )

        def x_line_for_threshold(thr: int) -> float:
            thr = max(0, min(self.total_slots, int(thr)))
            return start_x + thr * step_x - step_x / 2.0

        if "Upper" in label and (self.upper_min is not None or self.upper_cap is not None):
            y0 = y - self.radius - 6
            y1 = y + self.radius + 16
            if self.upper_cap is not None:
                thr_cap = self.total_slots - int(self.upper_cap)
                x = x_line_for_threshold(thr_cap)
                p.setPen(QPen(QColor("#D32F2F"), 2))
                p.drawLine(int(x), int(y0), int(x), int(y1))
                p.setPen(QColor("#D32F2F"))
                p.setFont(QFont("Arial", 7, QFont.Weight.Bold))
                p.drawText(QRectF(x - 18, y0 - 14, 36, 12), Qt.AlignmentFlag.AlignCenter, "CAP")
            if self.upper_min is not None:
                thr_min = self.total_slots - int(self.upper_min)
                x = x_line_for_threshold(thr_min)
                p.setPen(QPen(QColor("#2E7D32"), 2))
                p.drawLine(int(x), int(y0), int(x), int(y1))
                p.setPen(QColor("#2E7D32"))
                p.setFont(QFont("Arial", 7, QFont.Weight.Bold))
                p.drawText(QRectF(x - 18, y0 - 14, 36, 12), Qt.AlignmentFlag.AlignCenter, "MIN")

        threshold = self.total_slots - int(count)
        filled_indices = [i for i in range(self.total_slots) if i >= threshold]

        mapping: Dict[int, str] = {}
        if items_head and "Upper" in label and filled_indices:
            for j, idx in enumerate(reversed(filled_indices)):
                if j >= len(items_head):
                    break
                val = items_head[j]
                if val:
                    mapping[idx] = str(val)

        for i in range(self.total_slots):
            is_filled = (i >= threshold)
            cx = start_x + i * step_x

            if is_filled:
                p.setPen(Qt.GlobalColor.black)
                if i in mapping:
                    ball_id = mapping[i]
                    p.setBrush(get_item_color(ball_id))
                else:
                    p.setBrush(QColor("#2196F3") if "Lower" in label else QColor("#757575"))
            else:
                p.setPen(Qt.PenStyle.DashLine)
                p.setBrush(Qt.BrushStyle.NoBrush)

            p.drawEllipse(QPointF(cx, y), float(self.radius), float(self.radius))

            if is_filled and i in mapping:
                p.setPen(Qt.GlobalColor.white)
                p.setFont(QFont("Arial", 6, QFont.Weight.Bold))
                txt = _short_item_text(mapping[i])
                p.drawText(
                    QRectF(cx - self.radius, y - self.radius, self.radius * 2, self.radius * 2),
                    Qt.AlignmentFlag.AlignCenter,
                    txt,
                )


class InnerRackWidget(BaseDeviceWidget):
    def __init__(self, dev_id: str, total_slots: int = 10, parent=None):
        super().__init__(dev_id, parent)
        self.total_slots = max(1, total_slots)
        self.frames: List[Frame] = []
        self.times: List[float] = []
        self._k = 0
        self._u = 0.0
        self.orbit_r = 60
        self.dot_r = 8
        self.center_offset = 80
        self.port_markers: Dict[int, str] = {}
        s = self.center_offset * 2
        self.setFixedSize(s, s)

    def set_port_marker(self, slot_idx: int, label: str):
        self.port_markers[int(slot_idx)] = str(label)
        self.update()

    def get_anchor_by_slot(self, slot_idx: int) -> QPointF:
        n = self.total_slots
        angle = 2 * math.pi * (slot_idx % n) / n - math.pi / 2
        r_anchor = self.orbit_r + 20
        px = self.center_offset + r_anchor * math.cos(angle)
        py = self.center_offset + r_anchor * math.sin(angle)
        return QPointF(float(px), float(py))

    def get_pickup_anchor_point(self) -> QPointF:
        return QPointF(10.0, float(self.center_offset))

    def get_drop_anchor_point(self) -> QPointF:
        return QPointF(float(self.width() - 10), float(self.center_offset))

    def set_frames(self, frames: List[Frame]):
        self.frames = frames
        self.times = [f.sim_time for f in frames]
        if frames:
            self.total_slots = frames[0].n_slots
        self.update()

    def set_time(self, t: float):
        if not self.times:
            return
        idx = bisect.bisect_right(self.times, t)
        self._k = max(0, min(idx - 1, len(self.times) - 2))
        t0 = self.times[self._k]
        t1 = self.times[self._k + 1] if self._k + 1 < len(self.times) else t0
        self._u = (t - t0) / (t1 - t0) if t1 > t0 else 0.0
        self.update()

    def paintEvent(self, _):
        try:
            p = QPainter(self)
            p.setRenderHint(QPainter.RenderHint.Antialiasing)
            cx, cy = self.center_offset, self.center_offset

            self.paint_id(p)
            p.setPen(QPen(QColor("#CCC"), 2))
            p.setBrush(Qt.BrushStyle.NoBrush)
            p.drawEllipse(QPointF(cx, cy), float(self.orbit_r), float(self.orbit_r))

            if self.frames:
                f0 = self.frames[self._k]
                f1 = self.frames[self._k + 1] if self._k + 1 < len(self.frames) else f0
                uu = smoothstep(self._u)
                n = f0.n_slots
            else:
                f0 = None
                f1 = None
                uu = 0.0
                n = self.total_slots

            for i in range(n):
                sid = i
                ball_text = None
                ball_id_str = None

                if f0:
                    st0 = f0.by_id.get(sid)
                    if not st0:
                        st0 = SlotState(sid, 0, False)

                    st1 = f1.by_id.get(sid, st0) if f1 else st0
                    p0, p1 = st0.position % n, st1.position % n
                    diff = shortest_step_delta(p0, p1, n)
                    pos_f = (p0 + uu * diff) % n
                    occ = st0.occupied
                    if occ and st0.ball_id:
                        ball_id_str = _first_ball_id(st0.ball_id)
                        ball_text = ball_id_str
                else:
                    pos_f = float(i)
                    occ = False

                ang = 2 * math.pi * pos_f / n - math.pi / 2
                bx = cx + self.orbit_r * math.cos(ang)
                by = cy + self.orbit_r * math.sin(ang)

                p.setPen(Qt.PenStyle.NoPen)

                if occ:
                    if ball_id_str:
                        p.setBrush(get_item_color(ball_id_str))
                    else:
                        p.setBrush(QColor("#424242"))
                else:
                    p.setBrush(QColor("#E0E0E0"))

                p.drawEllipse(QPointF(bx, by), float(self.dot_r), float(self.dot_r))

                p.setPen(Qt.GlobalColor.white if occ else Qt.GlobalColor.black)
                p.setFont(QFont("Arial", 7, QFont.Weight.Bold))

                disp_text = _short_item_text(ball_text) if ball_text else str(sid)
                p.drawText(QRectF(bx - 10, by - 10, 20, 20), Qt.AlignmentFlag.AlignCenter, disp_text)

            for slot_idx, label in self.port_markers.items():
                self._draw_port_marker(p, slot_idx, label)
            p.end()
        except Exception:
            traceback.print_exc()

    def _draw_port_marker(self, p: QPainter, slot_idx: int, label: str):
        n = self.total_slots
        angle = 2 * math.pi * (slot_idx % n) / n - math.pi / 2
        r_marker = self.orbit_r + 22
        mx = self.center_offset + r_marker * math.cos(angle)
        my = self.center_offset + r_marker * math.sin(angle)
        rect = QRectF(mx - 8, my - 8, 16, 16)
        color = QColor("#4CAF50") if "P" in label else QColor("#F44336")
        p.setBrush(color)
        p.setPen(Qt.GlobalColor.black)
        p.drawRect(rect)
        p.setPen(Qt.GlobalColor.white)
        p.setFont(QFont("Arial", 7, QFont.Weight.Bold))
        p.drawText(rect, Qt.AlignmentFlag.AlignCenter, label)


# class ContinuousConveyorWidget(BaseDeviceWidget):
#     def __init__(self, dev_id: str, total_slots: int = 10, orientation: str = "vertical", parent=None):
#         super().__init__(dev_id, parent)
#         self.total_slots = max(1, int(total_slots))
#         self.orientation = orientation.lower()
#         self._reverse = False
#         self.is_cutter = False
#         self.is_cutter = False
#
#         self.margin = 6
#         self.label_h = 16
#         self.slot_long = 30
#         self.slot_short = 14
#         self.gap = 4
#
#         self._cells: List[ConveyorCellState] = [ConveyorCellState(False, None) for _ in range(self.total_slots)]
#         self.frames: List[Frame] = []
#         self.times: List[float] = []
#         self._current_frame_idx = -1
#         self.update_geometry_size()
#
#     def set_orientation(self, orientation: str):
#         ori = orientation.lower()
#         if ori in ("horizontal", "vertical") and ori != self.orientation:
#             self.orientation = ori
#             self.update_geometry_size()
#             self.update()
#
#     def set_reverse(self, reverse: bool):
#         self._reverse = bool(reverse)
#         self.update()
#
#     def update_geometry_size(self):
#         if self.orientation == "horizontal":
#             w = self.margin * 2 + self.total_slots * (self.slot_short + self.gap) - self.gap
#             h = self.margin * 2 + self.label_h + self.slot_long
#         else:
#             w = self.margin * 2 + self.slot_long
#             h = self.margin * 2 + self.label_h + self.total_slots * (self.slot_short + self.gap) - self.gap
#         self.setFixedSize(int(w), int(h))
#
#     def set_total_slots(self, total: int):
#         self.total_slots = max(1, int(total))
#         self._cells = [ConveyorCellState(False, None) for _ in range(self.total_slots)]
#         self.update_geometry_size()
#         self.update()
#
#     def clear(self):
#         self._cells = [ConveyorCellState(False, None) for _ in range(self.total_slots)]
#         self.update()
#
#     def get_entry_point(self) -> QPointF:
#         if self.orientation == "horizontal":
#             return QPointF(0.0, float(self.height() / 2 + self.label_h / 2))
#         return QPointF(float(self.width() / 2), 0.0)
#
#     def get_exit_point(self) -> QPointF:
#         if self.orientation == "horizontal":
#             return QPointF(float(self.width()), float(self.height() / 2 + self.label_h / 2))
#         return QPointF(float(self.width() / 2), float(self.height()))
#
#     def set_cells(self, cells: List[ConveyorCellState]):
#         self._cells = cells[: self.total_slots]
#         if len(self._cells) < self.total_slots:
#             self._cells.extend([ConveyorCellState(False, None)] * (self.total_slots - len(self._cells)))
#         self.update()
#
#     def set_frames(self, frames: List[Frame]):
#         self.frames = frames
#         self.times = [f.sim_time for f in frames]
#         self._current_frame_idx = -1
#         self.update()
#
#     def set_time(self, t: float):
#         if not self.times:
#             return
#         idx = bisect.bisect_right(self.times, t)
#         idx = max(0, min(idx - 1, len(self.times) - 1))
#         if idx != self._current_frame_idx:
#             self._current_frame_idx = idx
#             frame = self.frames[idx]
#             for i in range(self.total_slots):
#                 slot_data = frame.by_id.get(i)
#                 is_occupied = slot_data.occupied if slot_data else False
#
#                 # 如果这一帧有数据，更新 cells
#                 ball_id = _first_ball_id(slot_data.ball_id) if (slot_data and slot_data.occupied) else None
#
#                 if i < len(self._cells):
#                     self._cells[i].occupied = is_occupied
#                     self._cells[i].group_id = ball_id
#             self.update()
#
#     def paintEvent(self, _):
#         try:
#             p = QPainter(self)
#             p.setRenderHint(QPainter.RenderHint.Antialiasing)
#             p.setBrush(QColor("#FAFAFA"))
#             p.setPen(QPen(QColor("#BDBDBD"), 1))
#             p.drawRect(self.rect().adjusted(1, 1, -1, -1))
#             self.paint_id(p)
#
#             x0 = self.margin
#             y0 = self.margin + self.label_h
#
#             for i in range(self.total_slots):
#                 if self.orientation == "horizontal":
#                     rect = QRectF(x0 + i * (self.slot_short + self.gap), y0, self.slot_short, self.slot_long)
#                     # 默认橙色 (备用)
#                     default_color = QColor("#FF9800")
#                 else:
#                     rect = QRectF(x0, y0 + i * (self.slot_short + self.gap), self.slot_long, self.slot_short)
#                     # 默认绿色 (备用)
#                     default_color = QColor("#8BC34A")
#
#                 state = self._cells[i] if i < len(self._cells) else None
#
#                 p.setPen(QPen(QColor("#9E9E9E"), 1))
#                 if state and state.occupied:
#                     # --- [修改] 传送带颜色 ---
#                     if state.group_id:  # 这里的 group_id 其实就是 ball_id
#                         p.setBrush(get_item_color(state.group_id))
#                     else:
#                         p.setBrush(default_color)
#
#                     p.drawRect(rect)
#                 else:
#                     p.setBrush(Qt.BrushStyle.NoBrush)
#                     p.drawRect(rect)
#             # # 👇 新增：如果这条带子是裁切带，在终点画一个剪刀图标
#             # if getattr(self, "is_cutter", False):
#             #
#             #     # 根据方向，确定“终点”的位置
#             #     if self.orientation == "vertical":
#             #         # 竖向带：终点在右侧中间
#             #         cx = self.width() - 14
#             #         cy = self.height() / 2
#             #     else:
#             #         # 横向带：终点在下侧中间
#             #         cx = self.width() / 2
#             #         cy = self.height() - 14
#             #
#             #     p.setPen(QColor("#D32F2F"))  # 深红色剪刀（你喜欢也可以换纯黑）
#             #     font = QFont("Arial", 20, QFont.Weight.Bold)
#             #     p.setFont(font)
#             #
#             #     # 画剪刀符号，无背景
#             #     p.drawText(
#             #         QRectF(cx - 20, cy+6, 20, 20),
#             #         Qt.AlignmentFlag.AlignCenter,
#             #         "✂"
#             #     )
#             if getattr(self, "is_cutter", False):
#                 # 剪刀大小（你可以自己调）
#                 scissor_size = 18
#
#                 # 👇 固定放在传送带控件的左下角
#                 cx = 12  # 距离左边 12 像素
#                 cy = self.height() - 12  # 距离底部 12 像素
#
#                 p.setPen(QColor("#00E676"))  # 剪刀颜色，你也可以用黑色 QColor(0,0,0)
#                 font = QFont("Arial", scissor_size, QFont.Weight.Bold)
#                 p.setFont(font)
#
#                 # 根据大小给一点包围框，方便居中绘制
#                 box = scissor_size + 6
#
#                 p.drawText(
#                     QRectF(cx - box / 2, cy - (box / 2) +5, box, box),
#                     Qt.AlignmentFlag.AlignCenter,
#                     "✂"
#                 )
#
#             p.end()
#         except Exception:
#             traceback.print_exc()
class ContinuousConveyorWidget(BaseDeviceWidget):
    def __init__(self, dev_id: str, total_slots: int = 10, orientation: str = "vertical", parent=None):
        super().__init__(dev_id, parent)
        self.total_slots = max(1, int(total_slots))
        self.orientation = orientation.lower()
        self._reverse = False

        self.margin = 6
        self.label_h = 16
        self.slot_long = 30
        self.slot_short = 14
        self.gap = 4

        self._cells: List[ConveyorCellState] = [ConveyorCellState(False, None) for _ in range(self.total_slots)]
        self.frames: List[Frame] = []
        self.times: List[float] = []
        self._current_frame_idx = -1

        # -------- 剪刀状态（裁切机）--------
        self._has_cutter: bool = False
        self._cutter_enabled: bool = False
        self._cutter_in_break: bool = False
        self._cutter_working: bool = False

        self.update_geometry_size()

    # 让外部（MainWindow）可以设置当前剪刀状态
    def set_cutter_state(self, has_cutter: bool, enabled: bool, in_break: bool, is_working: bool):
        has_cutter = bool(has_cutter)
        enabled = bool(enabled)
        in_break = bool(in_break)
        is_working = bool(is_working)

        if (
            has_cutter != self._has_cutter
            or enabled != self._cutter_enabled
            or in_break != self._cutter_in_break
            or is_working != self._cutter_working
        ):
            self._has_cutter = has_cutter
            self._cutter_enabled = enabled
            self._cutter_in_break = in_break
            self._cutter_working = is_working
            self.update()

    def set_orientation(self, orientation: str):
        ori = orientation.lower()
        if ori in ("horizontal", "vertical") and ori != self.orientation:
            self.orientation = ori
            self.update_geometry_size()
            self.update()

    def set_reverse(self, reverse: bool):
        self._reverse = bool(reverse)
        self.update()

    def update_geometry_size(self):
        if self.orientation == "horizontal":
            w = self.margin * 2 + self.total_slots * (self.slot_short + self.gap) - self.gap
            h = self.margin * 2 + self.label_h + self.slot_long
        else:
            w = self.margin * 2 + self.slot_long
            h = self.margin * 2 + self.label_h + self.total_slots * (self.slot_short + self.gap) - self.gap
        self.setFixedSize(int(w), int(h))

    def set_total_slots(self, total: int):
        self.total_slots = max(1, int(total))
        self._cells = [ConveyorCellState(False, None) for _ in range(self.total_slots)]
        self.update_geometry_size()
        self.update()

    def clear(self):
        self._cells = [ConveyorCellState(False, None) for _ in range(self.total_slots)]
        self.update()

    def get_entry_point(self) -> QPointF:
        if self.orientation == "horizontal":
            return QPointF(0.0, float(self.height() / 2 + self.label_h / 2))
        return QPointF(float(self.width() / 2), 0.0)

    def get_exit_point(self) -> QPointF:
        if self.orientation == "horizontal":
            return QPointF(float(self.width()), float(self.height() / 2 + self.label_h / 2))
        return QPointF(float(self.width() / 2), float(self.height()))

    def set_cells(self, cells: List[ConveyorCellState]):
        self._cells = cells[: self.total_slots]
        if len(self._cells) < self.total_slots:
            self._cells.extend([ConveyorCellState(False, None)] * (self.total_slots - len(self._cells)))
        self.update()

    def set_frames(self, frames: List[Frame]):
        self.frames = frames
        self.times = [f.sim_time for f in frames]
        self._current_frame_idx = -1
        self.update()

    def set_time(self, t: float):
        if not self.times:
            return
        idx = bisect.bisect_right(self.times, t)
        idx = max(0, min(idx - 1, len(self.times) - 1))
        if idx != self._current_frame_idx:
            self._current_frame_idx = idx
            frame = self.frames[idx]
            for i in range(self.total_slots):
                slot_data = frame.by_id.get(i)
                is_occupied = slot_data.occupied if slot_data else False

                # 如果这一帧有数据，更新 cells
                ball_id = _first_ball_id(slot_data.ball_id) if (slot_data and slot_data.occupied) else None

                if i < len(self._cells):
                    self._cells[i].occupied = is_occupied
                    self._cells[i].group_id = ball_id
            self.update()

    def _draw_cutter_icon(self, p: QPainter):
        """
        剪刀画法（用 ✂ 字符）：
        - 只要 _has_cutter 为 True，就在『当前传送带的正下方、水平居中』画一把剪刀
        - 剪刀不和传送带重叠，刚好在它下面（相当于当前带与下一条带之间）
        - 不再旋转字体，让系统自己渲染 ✂，保证真的是“剪刀”而不是奇怪图形
        颜色：
            enabled = False             → 灰色
            enabled = True & in_break   → 红色（休息）
            enabled = True & working    → 绿色（工作）
        """
        if not getattr(self, "_has_cutter", False):
            return

        # ===== 颜色逻辑 =====
        if not self._cutter_enabled:
            color = QColor("#9E9E9E")  # 灰：关机/未启用
        elif self._cutter_in_break:
            color = QColor("#D32F2F")  # 🔴 红：休息
        elif self._cutter_working:
            color = QColor("#00C853")  # 🟢 绿：工作
        else:
            color = QColor("#9E9E9E")  # 兜底：灰

        # ===== 剪刀大小 =====
        icon_size = 18  # ← 想更大/更小就改这里，例如 14 / 20 / 24
        box = icon_size + 6

        # ===== 传送带底边位置，按方向算 =====
        x0 = self.margin
        y0 = self.margin + self.label_h

        if self.orientation == "horizontal":
            # 横向带：高度基本就是 slot_long
            belt_bottom = y0 + self.slot_long
        else:
            # 竖向带：高度 = total_slots * (slot_short + gap) - gap
            belt_bottom = y0 + self.total_slots * (self.slot_short + self.gap) - self.gap

        # ===== 剪刀中心位置：在传送带正下方、水平居中 =====
        cx = self.width() / 2.0

        # 在传送带下方留一点间距，避免压在带上
        offset = 4  # ← 想离传送带远一点就把 4 改大，例如 8/12
        cy = belt_bottom + icon_size / 2.0 + offset

        # 防止画出 widget 边界外（底边）
        max_cy = self.height() - self.margin - icon_size / 2.0 - 1
        cy = min(cy, max_cy)

        # ===== 绘剪刀 ✂（不旋转字体，保证是清楚的剪刀符号）=====
        p.save()
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        p.setPen(color)

        # 字体可以用系统默认，也可以指定一个表情/符号字体
        font = QFont("Arial", icon_size, QFont.Weight.Bold)
        p.setFont(font)

        p.drawText(
            QRectF(cx - box / 2, cy - box / 2, box, box),
            Qt.AlignmentFlag.AlignCenter,
            "✂"
        )

        p.restore()

    def paintEvent(self, _):
        try:
            p = QPainter(self)
            p.setRenderHint(QPainter.RenderHint.Antialiasing)
            p.setBrush(QColor("#FAFAFA"))
            p.setPen(QPen(QColor("#BDBDBD"), 1))
            p.drawRect(self.rect().adjusted(1, 1, -1, -1))
            self.paint_id(p)

            x0 = self.margin
            y0 = self.margin + self.label_h

            for i in range(self.total_slots):
                if self.orientation == "horizontal":
                    rect = QRectF(x0 + i * (self.slot_short + self.gap), y0, self.slot_short, self.slot_long)
                    # 默认橙色 (备用)
                    default_color = QColor("#FF9800")
                else:
                    rect = QRectF(x0, y0 + i * (self.slot_short + self.gap), self.slot_long, self.slot_short)
                    # 默认绿色 (备用)
                    default_color = QColor("#8BC34A")

                state = self._cells[i] if i < len(self._cells) else None

                p.setPen(QPen(QColor("#9E9E9E"), 1))
                if state and state.occupied:
                    # 有货：根据 group_id 上色
                    if state.group_id:
                        p.setBrush(get_item_color(str(state.group_id)))
                    else:
                        p.setBrush(default_color)
                else:
                    p.setBrush(QColor("#EEEEEE"))

                p.drawRoundedRect(rect, 3, 3)

            # 画剪刀
            self._draw_cutter_icon(p)

            p.end()
        except Exception:
            traceback.print_exc()


# =========================
# 3. 物理面板 (含特定布局逻辑)
# =========================
class PhysicalPanel(QWidget):
    def __init__(self, config_data: Dict = None, parent=None):
        super().__init__(parent)
        self.setStyleSheet("background-color: #EEF2F5;")
        self.devices: Dict[str, QWidget] = {}
        self.links: List[Dict[str, Any]] = []

        self.outer_widget: Optional[RackSlotsWidget] = None
        self.inner_widget: Optional[InnerRackWidget] = None
        self.outer2_widget: Optional[RackSlotsWidget] = None
        self.cutter_conveyors: set[str] = set()  # 👈 新增：哪些 conveyor 挂了裁切机

        if config_data:
            self.build_from_config(config_data)

    def build_from_config(self, config: Dict):
        try:
            self.links = config.get("links", [])
            self.devices = {}
            self.outer_widget = None
            self.inner_widget = None
            self.outer2_widget = None
            # 👇 新增：先把挂刀的传送带 id 统计出来
            self.cutter_conveyors = set()
            for ed in config.get("end_devices", []) or []:
                if ed.get("type") == "KnifeEnd":
                    for cid in ed.get("hook_device_ids", []) or []:
                        self.cutter_conveyors.add(str(cid))

            for rack_key in ("outer_rack", "storage_rack"):
                for cfg in config.get(rack_key, []):
                    wid = cfg.get("id")
                    total = cfg.get("total_slots", 10)
                    w = RackSlotsWidget(wid, total, self)

                    # storage_rack: params.batch_size => upper layers
                    if rack_key == "storage_rack":
                        params = cfg.get("params", {}) or {}
                        bs = params.get("batch_size", cfg.get("batch_size", 1))
                        try:
                            bs = int(bs)
                        except Exception:
                            bs = 1
                        w.set_upper_layers(max(1, bs))

                    init_up = int(cfg.get("init_upper", 0))  # per-layer init fill (all layers same)
                    init_low = max(0, total - init_up)
                    w.set_state(init_up, init_low)
                    w.set_limits(cfg.get("upper_min"), cfg.get("upper_cap"))
                    self.devices[wid] = w

                    if "outer_1" in wid:
                        self.outer_widget = w
                    elif "outer_2" in wid:
                        self.outer2_widget = w
                    elif rack_key == "outer_rack" and not self.outer_widget:
                        self.outer_widget = w
                    elif rack_key == "storage_rack" and not self.outer2_widget:
                        self.outer2_widget = w

            for cfg in config.get("inner_rack", []):
                wid = cfg.get("id")
                w = InnerRackWidget(wid, cfg.get("total_slots", 10), self)
                self.devices[wid] = w
                if self.inner_widget is None:
                    self.inner_widget = w

            # folder_machine (折叠机)
            for cfg in (config.get("folder_machine", []) or []) + (config.get("folder_machines", []) or []):
                wid = cfg.get("id")
                if not wid:
                    continue
                w = FolderMachineWidget(wid, parent=self)
                self.devices[wid] = w

            for cfg in config.get("conveyors", []):
                wid = cfg.get("id")
                w = ContinuousConveyorWidget(wid, cfg.get("n_slots", 10), orientation="vertical", parent=self)
                # 👇 新增：如果这条带子被 KnifeEnd 挂了，就标记为裁切带
                if wid in self.cutter_conveyors:
                    w.is_cutter = True
                self.devices[wid] = w

            for cfg in config.get("batchputgetdevices", []):
                wid = cfg.get("id")
                cap = cfg.get("capacity", 1)
                w = ContinuousConveyorWidget(wid, total_slots=cap, orientation="vertical", parent=self)
                self.devices[wid] = w

            for link in self.links:
                from_id = link.get("from_id")
                to_id = link.get("to_id")
                params = link.get("params", {})
                if to_id in self.devices and isinstance(self.devices[to_id], InnerRackWidget):
                    if "pickup_position" in params:
                        self.devices[to_id].set_port_marker(int(params["pickup_position"]), "P")
                if from_id in self.devices and isinstance(self.devices[from_id], InnerRackWidget):
                    if "rack_drop_pos" in params:
                        self.devices[from_id].set_port_marker(int(params["rack_drop_pos"]), "D")

            self.perform_auto_layout()

        except Exception:
            print("Error building UI from config")
            traceback.print_exc()

    def _get_downstream(self, node_id: str) -> List[str]:
        targets = []
        for link in self.links:
            if link.get("from_id") == node_id:
                targets.append(link.get("to_id"))
        return targets

    def _get_upstream(self, node_id: str) -> List[str]:
        sources: List[str] = []
        for link in self.links:
            if link.get("to_id") == node_id:
                sources.append(link.get("from_id"))
        return sources

    def perform_auto_layout(self):
        placed_ids = set()
        x_start = 5
        y_top = 5

        # If there are folder_machines feeding into outer_1, place them above outer_1 first.
        outer_y = y_top
        if self.outer_widget:
            upstream = []
            for uid in self._get_upstream(self.outer_widget.dev_id):
                w_u = self.devices.get(uid)
                if w_u and isinstance(w_u, FolderMachineWidget):
                    upstream.append(uid)

            if upstream:
                print(">>> 正在执行折叠机排版逻辑 <<<")
                cur_y = y_top
                for uid in upstream:
                    w_f = self.devices.get(uid)
                    w_f.move(int(x_start), int(cur_y))
                    w_f.show()
                    placed_ids.add(uid)
                    cur_y += w_f.height()- 80
                outer_y = int(cur_y)

            self.outer_widget.move(int(x_start), int(outer_y))
            self.outer_widget.show()
            placed_ids.add(self.outer_widget.dev_id)
            inner_x = x_start + self.outer_widget.width()-10
            print(1)
        else:
            inner_x = x_start
        print(inner_x)

        inner_center_x = 0
        inner_bottom = 0
        inner_right_edge = 0

        if self.inner_widget:
            self.inner_widget.move(int(inner_x), int(outer_y))
            self.inner_widget.show()
            placed_ids.add(self.inner_widget.dev_id)
            inner_rect = self.inner_widget.geometry()
            inner_center_x = inner_rect.center().x()
            inner_bottom = inner_rect.bottom()
            inner_right_edge = inner_rect.right()
        else:
            inner_right_edge = inner_x + 200
            inner_bottom = y_top + 200
            inner_center_x = inner_x + 100

        if self.inner_widget:
            start_nodes = self._get_downstream(self.inner_widget.dev_id)
            chains = []
            for node_id in start_nodes:
                current_chain = []
                curr = node_id
                while curr:
                    if self.outer2_widget and curr == self.outer2_widget.dev_id:
                        break
                    current_chain.append(curr)
                    next_nodes = self._get_downstream(curr)
                    if not next_nodes:
                        break
                    curr = next_nodes[0]
                if current_chain:
                    chains.append(current_chain)

            if chains:
                chain_spacing_x = 40
                total_group_width = len(chains) * 50 + (len(chains) - 1) * chain_spacing_x
                group_start_x = inner_center_x - (total_group_width / 2)

                for i, chain in enumerate(chains):
                    current_x = group_start_x + i * (50 + chain_spacing_x)
                    current_y = inner_bottom + 15
                    for cid in chain:
                        w_dev = self.devices.get(cid)
                        if w_dev:
                            if isinstance(w_dev, ContinuousConveyorWidget):
                                w_dev.set_orientation("vertical")
                            w_dev.move(int(current_x), int(current_y))
                            w_dev.show()
                            placed_ids.add(cid)
                            current_y += w_dev.height() + 10

        outer2_x = inner_right_edge + 0
        outer2_y = y_top
        if self.outer2_widget:
            self.outer2_widget.move(int(outer2_x), int(outer2_y))
            self.outer2_widget.show()
            placed_ids.add(self.outer2_widget.dev_id)

        if self.outer2_widget:
            roots = self._get_downstream(self.outer2_widget.dev_id)
            root_y = self.outer2_widget.y() + self.outer2_widget.height() + 5
            root_center_x = self.outer2_widget.x() + self.outer2_widget.width() / 2
            level1_spacing = 80
            for i, root_id in enumerate(roots):
                offset_x = (i - (len(roots) - 1) / 2) * level1_spacing
                pos_x = root_center_x + offset_x - 20
                pos_y = root_y
                curr = root_id
                current_col_y = pos_y
                stack = [curr]
                while stack:
                    cid = stack.pop(0)
                    w_dev = self.devices.get(cid)
                    if w_dev and cid not in placed_ids:
                        if isinstance(w_dev, ContinuousConveyorWidget):
                            w_dev.set_orientation("vertical")
                        w_dev.move(int(pos_x), int(current_col_y))
                        w_dev.show()
                        placed_ids.add(cid)
                        current_col_y += w_dev.height() + 10
                        children = self._get_downstream(cid)
                        for child in children:
                            stack.append(child)

        orphan_x = 20
        orphan_y = 800
        for dev_id, dev in self.devices.items():
            if dev_id not in placed_ids:
                dev.move(int(orphan_x), int(orphan_y))
                dev.show()
                orphan_x += dev.width() + 20

    def paintEvent(self, event):
        super().paintEvent(event)
        try:
            p = QPainter(self)
            p.setRenderHint(QPainter.RenderHint.Antialiasing)
            pen = QPen(QColor("#FF5722"), 1, Qt.PenStyle.DashLine)
            p.setPen(pen)

            for link in self.links:
                from_id = link.get("from_id")
                to_id = link.get("to_id")
                w_from = self.devices.get(from_id)
                w_to = self.devices.get(to_id)
                if not w_from or not w_to:
                    continue
                params = link.get("params", {})
                start_pos = QPointF(float(w_from.pos().x()), float(w_from.pos().y()))
                if hasattr(w_from, "get_exit_point"):
                    if isinstance(w_from, InnerRackWidget) and "rack_drop_pos" in params:
                        try:
                            start_pos += w_from.get_anchor_by_slot(int(params["rack_drop_pos"]))
                        except:
                            start_pos += w_from.get_exit_point()
                    else:
                        start_pos += w_from.get_exit_point()
                else:
                    start_pos += QPointF(float(w_from.width()), float(w_from.height() / 2))

                end_pos = QPointF(float(w_to.pos().x()), float(w_to.pos().y()))
                if hasattr(w_to, "get_entry_point"):
                    if isinstance(w_to, InnerRackWidget) and "pickup_position" in params:
                        try:
                            end_pos += w_to.get_anchor_by_slot(int(params["pickup_position"]))
                        except:
                            end_pos += w_to.get_entry_point()
                    else:
                        end_pos += w_to.get_entry_point()
                else:
                    end_pos += QPointF(0.0, float(w_to.height() / 2))

                self.draw_connection(p, start_pos, end_pos)
            p.end()
        except Exception:
            pass

    # def draw_connection(self, p: QPainter, start: QPointF, end: QPointF):
    #     p.drawLine(start, end)
    #     dx, dy = end.x() - start.x(), end.y() - start.y()
    #     if abs(dx) < 1 and abs(dy) < 1: return
    #     angle = math.atan2(dy, dx)
    #     arrow_size = 5
    #     p1 = end - QPointF(math.cos(angle + math.pi / 6) * arrow_size, math.sin(angle + math.pi / 6) * arrow_size)
    #     p2 = end - QPointF(math.cos(angle - math.pi / 6) * arrow_size, math.sin(angle - math.pi / 6) * arrow_size)
    #     old_brush = p.brush()
    #     p.setBrush(QColor("#FF5722"))
    #     p.drawPolygon(QPolygonF([end, p1, p2]))
    #     p.setBrush(old_brush)

