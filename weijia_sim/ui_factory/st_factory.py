# weijia_sim/sim_factory/st_factory.py
from __future__ import annotations

from dataclasses import dataclass
from typing import Iterable, Optional, Tuple, Dict, Any, List

import pandas as pd
import streamlit as st


# -----------------------------
# Basic UI atoms
# -----------------------------
def header(title: str, subtitle: str | None = None, icon: str | None = None) -> None:
    if icon:
        st.header(f"{icon} {title}")
    else:
        st.header(title)
    if subtitle:
        st.caption(subtitle)


def divider() -> None:
    st.divider()


def meta_row(items: Dict[str, Any]) -> None:
    """
    Show a compact 3-4 column meta row.
    """
    cols = st.columns(len(items))
    for c, (k, v) in zip(cols, items.items()):
        c.caption(f"**{k}**: `{v}`")


def file_selector(label: str, options: List[str], key: str | None = None) -> str:
    return st.selectbox(label, options, key=key)


def dataframe(df: pd.DataFrame, *, height: int = 600, use_container_width: bool = True) -> None:
    st.dataframe(df, height=height, use_container_width=use_container_width)


def line_chart(df: pd.DataFrame, *, height: int = 320, use_container_width: bool = True) -> None:
    st.line_chart(df, height=height, use_container_width=use_container_width)


# -----------------------------
# Filters (monitor page)
# -----------------------------
@dataclass
class MonitorFilterResult:
    df: pd.DataFrame
    show_raw: bool
    selected_targets: List[str]
    time_range: Optional[Tuple[float, float]]


def monitor_filters_panel(
    df: pd.DataFrame,
    *,
    target_col: str = "target",
    time_col: str = "sim_time",
    expander_label: str = "🔍 Filters",
    key_prefix: str = "monitor",
    default_show_raw: bool = True,
) -> MonitorFilterResult:
    """
    Standard filter panel for monitor-style data.
    - target multiselect
    - sim_time range slider
    - show_raw checkbox
    """
    working = df.copy()
    selected_targets: List[str] = []
    time_range: Optional[Tuple[float, float]] = None

    with st.expander(expander_label, expanded=True):
        c1, c2, c3 = st.columns(3)

        # target filter
        if target_col in working.columns:
            targets = sorted(working[target_col].dropna().astype(str).unique().tolist())
            selected_targets = c1.multiselect(
                "Target",
                targets,
                default=targets,
                key=f"{key_prefix}_targets",
            )
            if selected_targets:
                working = working[working[target_col].astype(str).isin(selected_targets)]
        else:
            c1.info(f"No '{target_col}' column")

        # time filter
        if time_col in working.columns and not working.empty:
            t_min = float(pd.to_numeric(working[time_col], errors="coerce").min())
            t_max = float(pd.to_numeric(working[time_col], errors="coerce").max())
            if pd.notna(t_min) and pd.notna(t_max):
                t_sel = c2.slider(
                    "Sim Time",
                    min_value=t_min,
                    max_value=t_max,
                    value=(t_min, t_max),
                    key=f"{key_prefix}_time",
                )
                time_range = (t_sel[0], t_sel[1])
                working = working[pd.to_numeric(working[time_col], errors="coerce").between(t_sel[0], t_sel[1])]
        else:
            c2.info(f"No '{time_col}' column")

        show_raw = c3.checkbox("Show raw table", value=default_show_raw, key=f"{key_prefix}_show_raw")

    return MonitorFilterResult(
        df=working,
        show_raw=show_raw,
        selected_targets=selected_targets,
        time_range=time_range,
    )

from typing import Any, Optional, Sequence
import pandas as pd

# ✅ 直接 import config，用它们来“生成 hints”
# 你按真实路径改这一行即可
from weijia_sim.common.data_config import OuterRackConfig, InnerRackConfig  # <-- 改成你项目真实路径


# -----------------------------
# Introspect config fields
# -----------------------------
def _get_model_fields(model_cls: Any) -> set[str]:
    """
    Return field names for dataclass / pydantic / normal class.
    """
    # dataclass
    try:
        import dataclasses
        if dataclasses.is_dataclass(model_cls):
            return {f.name for f in dataclasses.fields(model_cls)}
    except Exception:
        pass

    # pydantic v2
    if hasattr(model_cls, "model_fields"):
        try:
            return set(model_cls.model_fields.keys())
        except Exception:
            pass

    # pydantic v1
    if hasattr(model_cls, "__fields__"):
        try:
            return set(model_cls.__fields__.keys())
        except Exception:
            pass

    # fallback: annotations
    if hasattr(model_cls, "__annotations__"):
        try:
            return set(model_cls.__annotations__.keys())
        except Exception:
            pass

    return set()


def _cfg_to_target_id(cfg: Any) -> Optional[str]:
    """
    从 cfg 实例里提取 target id。
    这里优先用常见字段：target/target_id/id/name/rack_id/device_id
    你们如果字段固定，建议只保留一个（更快更准）。
    """
    if cfg is None:
        return None

    keys = ["target", "target_id", "id", "name", "rack_id", "device_id"]
    for k in keys:
        if hasattr(cfg, k):
            v = getattr(cfg, k)
            if v is None:
                continue
            if hasattr(v, "value"):  # Enum
                v = v.value
            return str(v)

    if isinstance(cfg, dict):
        for k in keys:
            if k in cfg and cfg[k] is not None:
                v = cfg[k]
                if hasattr(v, "value"):
                    v = v.value
                return str(v)

    return None


def build_target_kind_map(outer_cfgs: Any = None, inner_cfgs: Any = None) -> dict[str, str]:
    """
    { target_id: "outer" | "inner" }
    outer_cfgs/inner_cfgs 支持 list 或单个 cfg
    """
    def _ensure_list(x: Any) -> list[Any]:
        if x is None:
            return []
        if isinstance(x, (list, tuple, set)):
            return list(x)
        return [x]

    m: dict[str, str] = {}
    for cfg in _ensure_list(outer_cfgs):
        tid = _cfg_to_target_id(cfg)
        if tid:
            m[tid] = "outer"
    for cfg in _ensure_list(inner_cfgs):
        tid = _cfg_to_target_id(cfg)
        if tid:
            m[tid] = "inner"
    return m


# -----------------------------
# Column hints generated from Config
# -----------------------------
_ALWAYS_KEEP = ["target", "sim_time", "timestamp", "action", "source", "source_id", "device_type"]

_OUTER_FIELDS = _get_model_fields(OuterRackConfig)
_INNER_FIELDS = _get_model_fields(InnerRackConfig)

# 你也可以加一些“监控数据里常见但不在 config 里”的列
_OUTER_EXTRA = {"upper", "lower", "upper_min", "upper_cap", "lower_min", "lower_max", "total", "n_slots"}
_INNER_EXTRA = {"slot_id", "position", "occupied", "item", "n_slots", "upper", "lower"}

OUTER_COLUMN_HINTS = list(dict.fromkeys(_ALWAYS_KEEP + sorted(_OUTER_FIELDS) + sorted(_OUTER_EXTRA)))
INNER_COLUMN_HINTS = list(dict.fromkeys(_ALWAYS_KEEP + sorted(_INNER_FIELDS) + sorted(_INNER_EXTRA)))


def filter_columns_by_selected_targets(
    df: pd.DataFrame,
    selected_targets: Sequence[str],
    *,
    outer_cfgs: Any = None,
    inner_cfgs: Any = None,
    mode: str = "auto",
) -> pd.DataFrame:
    """
    用 selected targets + (Outer/Inner cfg) 来隐藏无关 columns。

    mode:
      - "auto": 只选到一种kind -> 只显示该 kind 的 columns；混选 -> union
      - "union": 永远 outer+inner 的并集
      - "intersection": 只显示两者交集（更干净但可能太少）
    """
    if df is None or df.empty:
        return df

    cols = set(df.columns)

    kind_map = build_target_kind_map(outer_cfgs=outer_cfgs, inner_cfgs=inner_cfgs)
    kinds = {kind_map.get(str(t)) for t in selected_targets}
    kinds.discard(None)

    # 如果无法根据 cfg 判断种类，就不裁剪（避免把数据裁没）
    if not kinds:
        return df

    outer_cols = [c for c in OUTER_COLUMN_HINTS if c in cols]
    inner_cols = [c for c in INNER_COLUMN_HINTS if c in cols]

    if mode == "auto":
        if len(kinds) == 1:
            wanted = outer_cols if "outer" in kinds else inner_cols
        else:
            wanted = list(dict.fromkeys(outer_cols + inner_cols))
    elif mode == "intersection":
        wanted = [c for c in outer_cols if c in set(inner_cols)]
        # 兜底保留关键列
        for must in ["target", "sim_time", "timestamp"]:
            if must in cols and must not in wanted:
                wanted.insert(0, must)
    else:  # union
        wanted = list(dict.fromkeys(outer_cols + inner_cols))

    # 最后兜底：至少保留 target
    if "target" in cols and "target" not in wanted:
        wanted.insert(0, "target")

    # 如果 wanted 为空（极端情况），不裁剪
    if not wanted:
        return df

    return df[wanted]
