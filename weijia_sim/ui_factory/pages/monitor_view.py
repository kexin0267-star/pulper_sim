import os
import pandas as pd
import streamlit as st

from weijia_sim.common.paths import WEIJIA_BASE_DIR
from weijia_sim.ui_factory import st_factory as sf  # 你指定的 import 方式


def _load_csv_if_exists(filename: str) -> pd.DataFrame:
    output_dir = os.path.join(WEIJIA_BASE_DIR, "output")
    path = os.path.join(output_dir, filename)
    if not os.path.exists(path):
        return pd.DataFrame()
    df = pd.read_csv(path)

    # 兼容旧字段：device_id -> target
    if "device_id" in df.columns and "target" not in df.columns:
        df = df.rename(columns={"device_id": "target"})

    # sim_time 排序（有的话）
    if "sim_time" in df.columns:
        df["sim_time"] = pd.to_numeric(df["sim_time"], errors="coerce")
        df = df.dropna(subset=["sim_time"]).sort_values("sim_time")

    return df


def _apply_column_hints(df: pd.DataFrame, hints: list[str]) -> pd.DataFrame:
    if df.empty:
        return df
    cols = set(df.columns)
    keep = [c for c in hints if c in cols]
    # 兜底：如果 hints 一个都匹配不到，就别裁剪，原样返回
    return df[keep] if keep else df


def _render_tab(title: str, filename: str, hints: list[str]):
    df = _load_csv_if_exists(filename)

    if df.empty:
        st.warning(f"CSV not found or empty: {filename}")
        st.caption(f"Looked in: {os.path.join(WEIJIA_BASE_DIR, 'output')}")
        return

    sim_range = "-"
    if "sim_time" in df.columns and not df.empty:
        sim_range = f"{df['sim_time'].min():.2f} → {df['sim_time'].max():.2f}"

    sf.meta_row({"File": filename, "Rows": len(df), "sim_time": sim_range})
    sf.divider()

    # 可选：保留一个时间滑条（针对单 target 很实用）
    if "sim_time" in df.columns and not df.empty:
        t_min = float(df["sim_time"].min())
        t_max = float(df["sim_time"].max())
        t0, t1 = st.slider(
            "Sim Time",
            min_value=t_min,
            max_value=t_max,
            value=(t_min, t_max),
            key=f"time_{filename}",
        )
        df = df[df["sim_time"].between(t0, t1)]

    # ✅ tab 已经决定 outer/inner：直接按 hints 裁剪列
    view_df = _apply_column_hints(df, hints)

    st.subheader("📋 Records")
    sf.dataframe(view_df, height=650, use_container_width=True)


def render():
    sf.header("SimMonitor Records", subtitle="Two CSV tabs (inner / outter)", icon="📊")

    tabs = st.tabs(["🧱 Inner Rack", "📦 Outter Rack"])

    with tabs[0]:
        _render_tab(
            title="Inner Rack",
            filename="monitor_inner_rack.csv",
            hints=getattr(sf, "INNER_COLUMN_HINTS", []),
        )

    with tabs[1]:
        _render_tab(
            title="Outer Rack",
            filename="monitor_outer_rack.csv",
            hints=getattr(sf, "OUTER_COLUMN_HINTS", []),
        )


render()
