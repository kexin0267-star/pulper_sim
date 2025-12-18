# weijia_sim/ui_factory/pages/monitor_view.py
import os
import pandas as pd
import streamlit as st

from weijia_sim.common.paths import WEIJIA_BASE_DIR
from weijia_sim.ui_factory import st_factory as sf


def _list_monitor_csv(output_dir: str) -> list[str]:
    if not os.path.exists(output_dir):
        return []
    return sorted([f for f in os.listdir(output_dir) if f.endswith("_monitor.csv")])


def _load_monitor_df(path: str) -> pd.DataFrame:
    df = pd.read_csv(path)

    # 统一字段：你要求 filter 用 'target'
    rename_map = {
        "device_id": "target",      # 兼容旧数据
        "target": "target",
        "timestamp": "timestamp",
        "upper_level": "upper",
        "lower_level": "lower",
        "upper": "upper",
        "lower": "lower",
    }
    df = df.rename(columns={k: v for k, v in rename_map.items() if k in df.columns})

    # 排序
    if "sim_time" in df.columns:
        df["sim_time"] = pd.to_numeric(df["sim_time"], errors="coerce")
        df = df.dropna(subset=["sim_time"]).sort_values("sim_time")

    return df


def _render_monitor_tab():
    output_dir = os.path.join(WEIJIA_BASE_DIR, "output")
    csv_files = _list_monitor_csv(output_dir)

    if not csv_files:
        st.warning("No monitor CSV files found.")
        st.caption(f"Looked in: {output_dir}")
        return

    filename = sf.file_selector("Select monitor CSV", csv_files, key="monitor_file")
    path = os.path.join(output_dir, filename)

    df = _load_monitor_df(path)
    if df.empty:
        st.warning("CSV loaded but dataframe is empty.")
        return

    # meta row
    sim_range = "-"
    if "sim_time" in df.columns and not df.empty:
        sim_range = f"{df['sim_time'].min():.2f} → {df['sim_time'].max():.2f}"
    sf.meta_row({"File": filename, "Rows": len(df), "sim_time": sim_range})

    sf.divider()

    # filters (target + sim_time)
    fr = sf.monitor_filters_panel(df, target_col="target", time_col="sim_time", key_prefix="monitor")

    # chart
    numeric_cols = [c for c in ["upper", "lower"] if c in fr.df.columns]
    if numeric_cols and "sim_time" in fr.df.columns and not fr.df.empty:
        st.subheader("📈 Time Series")
        plot_df = fr.df[["sim_time", *numeric_cols]].copy().set_index("sim_time")
        sf.line_chart(plot_df, height=320, use_container_width=True)
    else:
        st.info("Need columns: sim_time + (upper/lower) to plot.")

    # table
    if fr.show_raw:
        st.subheader("📋 Records")
        sf.dataframe(fr.df, height=600, use_container_width=True)


def render():
    sf.header("SimMonitor Records", subtitle="Weijia monitor csv viewer", icon="📊")

    # ✅ wrap everything into a single tab (more tabs later)
    tabs = st.tabs(["📈 Monitor"])
    with tabs[0]:
        _render_monitor_tab()


render()
