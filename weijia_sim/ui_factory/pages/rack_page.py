# ui_factory/pages/Fill_Ratio.py
from __future__ import annotations

from pathlib import Path
from typing import List

import pandas as pd
import streamlit as st

from weijia_sim.common.paths import WEIJIA_BASE_DIR


# ========= helpers =========
def _load_csv(path: Path) -> pd.DataFrame:
    df = pd.read_csv(path)

    # 兼容列名
    if "time" not in df.columns:
        for cand in ["simtime", "timestamp", "t"]:
            if cand in df.columns:
                df = df.rename(columns={cand: "time"})
                break

    if "fill_ratio" not in df.columns:
        for cand in ["ratio", "full_ratio", "fill", "fillRate"]:
            if cand in df.columns:
                df = df.rename(columns={cand: "fill_ratio"})
                break

    return df


def _paginate_df(df: pd.DataFrame, page: int, page_size: int) -> pd.DataFrame:
    if df.empty:
        return df
    page = max(1, int(page))
    page_size = max(1, int(page_size))
    start = (page - 1) * page_size
    end = start + page_size
    return df.iloc[start:end]


def _dedup_monitor_rows(df: pd.DataFrame) -> pd.DataFrame:
    """
    去重策略（业务语义）：
    认为以下字段完全相同 => 重复事件
    """
    preferred_keys = [
        "time",
        "action",
        "upper_level",
        "upper_cap",
        "fill_ratio",
        "status",
    ]
    keys = [c for c in preferred_keys if c in df.columns]
    if not keys:
        return df
    return df.drop_duplicates(subset=keys, keep="first")


# ========= UI =========
st.title("Fill Ratio Monitor")

output_dir = Path(WEIJIA_BASE_DIR) / "output"
output_dir.mkdir(exist_ok=True)

csv_files = sorted(output_dir.glob("monitor__*_fill_ratio.csv"))
if not csv_files:
    st.info(f"在 {output_dir} 没找到 monitor__*_fill_ratio.csv")
    st.stop()

default_idx = 0
for i, p in enumerate(csv_files):
    if p.name == "monitor__outer_1_fill_ratio.csv":
        default_idx = i
        break

picked = st.selectbox(
    "Pick a fill-ratio monitor CSV (from output/)",
    options=csv_files,
    index=default_idx,
    format_func=lambda p: p.name,
)

# ---- load ----
try:
    df_raw = _load_csv(picked)
except Exception as e:
    st.error(f"读取失败：{picked.name}\n\n{e}")
    st.stop()

need_cols = {"time", "action", "fill_ratio"}
missing = [c for c in need_cols if c not in df_raw.columns]
if missing:
    st.error(f"CSV 缺少关键列：{missing}\n现有列：{list(df_raw.columns)}")
    st.stop()

# ---- base normalize ----
df = df_raw.reset_index(drop=True)  # index = 事件序列

# ========= options =========
st.subheader("Options")

col_opt1, col_opt2 = st.columns([0.6, 0.4])

with col_opt1:
    remove_dup = st.toggle(
        "Remove duplicate rows (business-level)",
        value=True,
        help=(
            "基于 time/action/upper_level/upper_cap/fill_ratio/status 去重。\n"
            "关闭后将显示完全原始的 append-only 日志。"
        ),
    )

with col_opt2:
    st.caption("排序（按 index / 事件序列）")
    sort_asc = st.toggle("index asc", value=True)

# ---- optional dedup ----
before = len(df)
if remove_dup:
    df = _dedup_monitor_rows(df)
after = len(df)

# ========= filters =========
st.subheader("Filters")

col1, col2 = st.columns([0.6, 0.4], gap="large")

with col1:
    actions: List[str] = sorted(df["action"].dropna().astype(str).unique().tolist())
    picked_actions = st.multiselect(
        "action (unique)",
        options=actions,
        default=actions,
    )

with col2:
    if "status" in df.columns:
        statuses = sorted(df["status"].dropna().astype(str).unique().tolist())
        picked_status = st.multiselect(
            "status",
            options=statuses,
            default=statuses,
        )
    else:
        picked_status = None

# ---- apply filters ----
fdf = df.copy()
if picked_actions:
    fdf = fdf[fdf["action"].astype(str).isin(set(picked_actions))]
if picked_status is not None:
    fdf = fdf[fdf["status"].astype(str).isin(set(picked_status))]

# ---- sort by index (event order) ----
fdf = fdf.sort_index(ascending=sort_asc)

st.caption(
    f"Rows shown: {len(fdf)} | raw: {len(df_raw)} | "
    f"after_dedup: {after} | removed: {before - after if remove_dup else 0}"
)

# ========= plot =========
st.subheader("Plot: fill_ratio over time")

group_by_action = st.toggle(
    "Show separate lines by action",
    value=False,
)

if fdf.empty:
    st.info("过滤后没有数据。")
else:
    if group_by_action:
        pvt = (
            fdf[["time", "action", "fill_ratio"]]
            .assign(action=lambda x: x["action"].astype(str))
            .groupby(["time", "action"], as_index=False)["fill_ratio"]
            .mean()
            .pivot(index="time", columns="action", values="fill_ratio")
            .sort_index()
        )
        st.line_chart(pvt)
    else:
        series = (
            fdf[["time", "fill_ratio"]]
            .groupby("time", as_index=True)["fill_ratio"]
            .mean()
            .sort_index()
        )
        st.line_chart(series)

# ========= table =========
st.subheader("Table")

c1, c2, c3 = st.columns([0.25, 0.25, 0.5], gap="large")

with c1:
    page_size = st.number_input(
        "page size",
        min_value=10,
        max_value=5000,
        value=200,
        step=10,
    )

with c2:
    max_page = max(1, (len(fdf) + int(page_size) - 1) // int(page_size))
    page = st.number_input(
        "page",
        min_value=1,
        max_value=max_page,
        value=1,
        step=1,
    )

with c3:
    st.caption("Download (filtered)")
    st.download_button(
        label="Download CSV",
        data=fdf.to_csv(index=False).encode("utf-8"),
        file_name=f"filtered__{picked.name}",
        mime="text/csv",
    )

show_df = _paginate_df(fdf, int(page), int(page_size))

front = [
    c
    for c in ["time", "action", "fill_ratio", "upper_level", "upper_cap", "status"]
    if c in show_df.columns
]
rest = [c for c in show_df.columns if c not in front]
show_df = show_df[front + rest]

st.dataframe(show_df, use_container_width=True, height=520)
