# page_conveyor_first_slot_parent_roll.py
"""
Streamlit page:
- Load a conveyor monitor CSV (slot snapshot)
- Filter by time window
- ONLY use the first slot (slot_id=0 by default)
- Extract parent_roll from payload (supports JSON string OR python-dict string)
- Distinct parent_roll count == #items received (by your definition)
"""

import ast
import json
from pathlib import Path
from typing import Any, Optional, Tuple

import pandas as pd
import streamlit as st

try:
    from weijia_sim.common.paths import WEIJIA_BASE_DIR
except Exception:
    WEIJIA_BASE_DIR = "."


OUTPUT_DIR = Path(WEIJIA_BASE_DIR) / "output"
ARCHIVE_ROOT = Path(WEIJIA_BASE_DIR) / "out_1"


def _load_csv(path: Path) -> pd.DataFrame:
    df = pd.read_csv(path)

    # normalize time column to "time"
    if "time" not in df.columns:
        for cand in ["sim_time", "simtime", "timestamp", "t"]:
            if cand in df.columns:
                df = df.rename(columns={cand: "time"})
                break

    # normalize slot column
    if "slot_id" not in df.columns:
        for cand in ["slot", "slotId", "slot_index"]:
            if cand in df.columns:
                df = df.rename(columns={cand: "slot_id"})
                break

    return df


def _parse_payload(payload: Any) -> Optional[dict]:
    """
    payload might be:
      - dict
      - JSON string
      - python-dict string with single quotes (your case)
      - "{}"
    """
    if payload is None or (isinstance(payload, float) and pd.isna(payload)):
        return None

    if isinstance(payload, dict):
        return payload

    if isinstance(payload, str):
        s = payload.strip()
        if not s or s == "{}":
            return None

        # 1) try JSON
        try:
            obj = json.loads(s)
            return obj if isinstance(obj, dict) else None
        except Exception:
            pass

        # 2) try python literal (handles "{'parent_roll': 'xxx', ...}")
        try:
            obj = ast.literal_eval(s)
            return obj if isinstance(obj, dict) else None
        except Exception:
            return None

    return None


def extract_parent_roll(payload: Any) -> Optional[str]:
    """
    Extract parent_roll from payload.
    Supports:
      payload['parent_roll']
      payload['payload']['parent_roll']
      payload['meta']['parent_roll']
    """
    d = _parse_payload(payload)
    if not d:
        return None

    # direct
    v = d.get("parent_roll") or d.get("parentRoll")
    if v is not None and str(v).strip():
        return str(v).strip()

    # nested payload/meta (optional)
    p = d.get("payload")
    if isinstance(p, dict):
        v2 = p.get("parent_roll") or p.get("parentRoll")
        if v2 is not None and str(v2).strip():
            return str(v2).strip()

    meta = d.get("meta")
    if isinstance(meta, dict):
        v3 = meta.get("parent_roll") or meta.get("parentRoll")
        if v3 is not None and str(v3).strip():
            return str(v3).strip()

    return None

def pagenav_df(df: pd.DataFrame, *, key: str, page_size_default: int = 50):
    """
    Simple PageNav for Streamlit dataframe preview.
    - Keeps page index in st.session_state
    - Default page size = 50
    """
    if df is None or df.empty:
        st.info("DataFrame 为空。")
        return

    total = len(df)
    page_size = st.number_input(
        "Rows per page",
        min_value=10,
        max_value=500,
        value=int(page_size_default),
        step=10,
        key=f"{key}_page_size",
    )

    max_page = max(1, (total + page_size - 1) // page_size)

    # init state
    state_key = f"{key}_page"
    if state_key not in st.session_state:
        st.session_state[state_key] = 1

    c1, c2, c3, c4 = st.columns([1, 1, 2, 2])

    with c1:
        if st.button("⬅ Prev", key=f"{key}_prev", disabled=st.session_state[state_key] <= 1):
            st.session_state[state_key] -= 1

    with c2:
        if st.button("Next ➡", key=f"{key}_next", disabled=st.session_state[state_key] >= max_page):
            st.session_state[state_key] += 1

    with c3:
        page = st.number_input(
            "Page",
            min_value=1,
            max_value=max_page,
            value=int(st.session_state[state_key]),
            step=1,
            key=f"{key}_page_input",
        )
        # sync input -> state
        st.session_state[state_key] = int(page)

    with c4:
        st.caption(f"Total rows: {total} | Pages: {max_page}")

    p = int(st.session_state[state_key])
    start = (p - 1) * page_size
    end = min(total, start + page_size)

    st.dataframe(df.iloc[start:end], use_container_width=True, height=320)


def compute_arrival_rate_per_min(uniq_df, t1, t2):
    if uniq_df.empty:
        return 0.0, 0

    # count items inside window
    mask = (uniq_df["first_time"] >= t1) & (uniq_df["first_time"] <= t2)
    n_items = int(mask.sum())

    duration_min = (t2 - t1) / 60.0
    if duration_min <= 0:
        return 0.0, n_items

    rate = n_items / duration_min
    return rate, n_items


def count_received_items_from_first_slot(
    df: pd.DataFrame,
    *,
    slot_id: int,
    t_start: float,
    t_end: float,
    conveyor_id: Optional[str] = None,
    target_id: Optional[str] = None,
    only_occupied: bool = True,
) -> Tuple[int, pd.DataFrame, pd.DataFrame]:
    """
    Count received items by:
      - filter rows by time window
      - filter slot_id == slot_id (default 0)
      - optionally keep only occupied == 1 rows
      - extract parent_roll from payload
      - distinct parent_roll count == #items received (by your definition)

    Returns:
      - n_items: int
      - uniq_df: parent_roll + first_time
      - raw_df: filtered slot rows (debug)
    """
    d = df.copy()

    if "time" not in d.columns:
        raise ValueError(f"CSV missing time/sim_time column. Columns={list(d.columns)}")
    if "slot_id" not in d.columns:
        raise ValueError(f"CSV missing slot_id column. Columns={list(d.columns)}")

    d["time"] = pd.to_numeric(d["time"], errors="coerce")
    d["slot_id"] = pd.to_numeric(d["slot_id"], errors="coerce")
    d = d.dropna(subset=["time", "slot_id"]).reset_index(drop=True)

    if conveyor_id is not None and "conveyor" in d.columns:
        d = d[d["conveyor"].astype(str) == str(conveyor_id)]
    if target_id is not None and "target" in d.columns:
        d = d[d["target"].astype(str) == str(target_id)]

    sd = d[d["slot_id"].astype(int) == int(slot_id)].copy()
    sd = sd[(sd["time"] >= float(t_start)) & (sd["time"] <= float(t_end))].copy()

    if only_occupied and "occupied" in sd.columns:
        sd["occupied"] = pd.to_numeric(sd["occupied"], errors="coerce").fillna(0).astype(int)
        sd = sd[sd["occupied"] == 1].copy()

    if "payload" not in sd.columns:
        return 0, pd.DataFrame(columns=["parent_roll", "first_time"]), sd

    sd["parent_roll"] = sd["payload"].apply(extract_parent_roll)
    sd = sd.dropna(subset=["parent_roll"]).copy()

    if sd.empty:
        return 0, pd.DataFrame(columns=["parent_roll", "first_time"]), sd

    uniq_df = (
        sd.sort_values("time", kind="mergesort")
        .groupby("parent_roll", as_index=False)
        .first()[["parent_roll", "time"]]
        .rename(columns={"time": "first_time"})
        .sort_values("first_time", kind="mergesort")
        .reset_index(drop=True)
    )

    # -------- NEW COLUMNS --------
    uniq_df["next_first_time"] = uniq_df["first_time"].shift(-1)
    uniq_df["time_to_next_item"] = (
            uniq_df["next_first_time"] - uniq_df["first_time"]
    )

    n_items = int(uniq_df["parent_roll"].nunique())
    return n_items, uniq_df, sd


def _list_csvs(base: Path, pattern: str = "*.csv") -> list[Path]:
    if not base.exists():
        return []
    return sorted([p for p in base.glob(pattern) if p.is_file()])


# -----------------------
# Streamlit UI
# -----------------------
st.set_page_config(page_title="First Slot parent_roll Counter", layout="wide")

st.title("📦 First-slot parent_roll Counter")
st.caption(
    "用 slot_id=0（或你指定的第一个槽位）在时间窗口内出现过的 **distinct parent_roll** "
    "来近似统计“收到的 item 数量”。"
)

source = st.radio("CSV 来源", ["output/", "out_1/归档", "上传 CSV"], horizontal=True)

df_raw: Optional[pd.DataFrame] = None
picked_path: Optional[Path] = None

if source == "output/":
    files = _list_csvs(OUTPUT_DIR, "*.csv")
    if not files:
        st.info(f"{OUTPUT_DIR} 下没有 CSV 文件。")
        st.stop()
    picked_path = st.selectbox("选择 CSV", options=files, format_func=lambda p: p.name)
    df_raw = _load_csv(picked_path)

elif source == "out_1/归档":
    if not ARCHIVE_ROOT.exists():
        st.info(f"{ARCHIVE_ROOT} 不存在。")
        st.stop()

    scenario_dirs = sorted([d for d in ARCHIVE_ROOT.iterdir() if d.is_dir()])
    if not scenario_dirs:
        st.info(f"{ARCHIVE_ROOT} 下没有归档场景目录。")
        st.stop()

    scenario = st.selectbox("选择场景目录", options=scenario_dirs, format_func=lambda p: p.name)
    files = _list_csvs(scenario, "*.csv")
    if not files:
        st.info(f"{scenario} 下没有 CSV 文件。")
        st.stop()

    picked_path = st.selectbox("选择 CSV", options=files, format_func=lambda p: p.name)
    df_raw = _load_csv(picked_path)

else:
    up = st.file_uploader("上传 CSV", type=["csv"])
    if not up:
        st.stop()
    df_raw = pd.read_csv(up)
    if "time" not in df_raw.columns:
        for cand in ["sim_time", "simtime", "timestamp", "t"]:
            if cand in df_raw.columns:
                df_raw = df_raw.rename(columns={cand: "time"})
                break
    if "slot_id" not in df_raw.columns:
        for cand in ["slot", "slotId", "slot_index"]:
            if cand in df_raw.columns:
                df_raw = df_raw.rename(columns={cand: "slot_id"})
                break

if df_raw is None or df_raw.empty:
    st.warning("CSV 为空或读取失败。")
    st.stop()

with st.expander("CSV Columns / Preview", expanded=False):
    st.write(list(df_raw.columns))
    pagenav_df(df_raw, key="csv_preview", page_size_default=50)


df = df_raw.copy()
df["time"] = pd.to_numeric(df["time"], errors="coerce")
df = df.dropna(subset=["time"]).reset_index(drop=True)

t_min = float(df["time"].min()) if not df.empty else 0.0
t_max = float(df["time"].max()) if not df.empty else 0.0
if t_max <= t_min:
    st.error("time 列范围异常。")
    st.stop()

st.subheader("Filters")

left, right = st.columns([1, 1])

with left:
    slot_id = st.number_input("slot_id（第一个槽位通常是 0）", min_value=0, value=0, step=1)
    only_occupied = st.checkbox("只统计 occupied==1 的行", value=True)

with right:
    conveyor_id = None
    target_id = None

    if "conveyor" in df.columns:
        convs = sorted(df["conveyor"].dropna().astype(str).unique().tolist())
        conveyor_id = st.selectbox("conveyor（可选）", options=["(全部)"] + convs, index=0)
        if conveyor_id == "(全部)":
            conveyor_id = None

    if "target" in df.columns:
        tgts = sorted(df["target"].dropna().astype(str).unique().tolist())
        target_id = st.selectbox("target（可选）", options=["(全部)"] + tgts, index=0)
        if target_id == "(全部)":
            target_id = None

t_start, t_end = st.slider(
    "time window",
    min_value=t_min,
    max_value=t_max,
    value=(t_min, t_max),
)

try:
    n_items, uniq_df, raw_slot_df = count_received_items_from_first_slot(
        df,
        slot_id=int(slot_id),
        t_start=float(t_start),
        t_end=float(t_end),
        conveyor_id=conveyor_id,
        target_id=target_id,
        only_occupied=bool(only_occupied),
    )
except Exception as e:
    st.error(f"统计失败：{e}")
    st.stop()

import plotly.express as px

st.subheader("Inter-arrival: time to next item (Plotly)")

plot_df = uniq_df.copy()

# drop last NaN (no next item)
plot_df = plot_df.dropna(subset=["time_to_next_item"]).reset_index(drop=True)

# x = sorted index
plot_df["idx"] = plot_df.first_time.astype(int)

fig = px.line(
    plot_df,
    x="idx",
    y="time_to_next_item",
    hover_data=["parent_roll", "first_time", "next_first_time", "time_to_next_item"],
    title="Time to next item (by sorted index)",
)
fig.update_layout(xaxis_title="Sorted index", yaxis_title="Time to next item")
st.plotly_chart(fig, use_container_width=True)


st.subheader("Result")
st.subheader("Sampling Arrival Rate")

col1, col2 = st.columns(2)

with col1:
    sample_t1 = st.number_input("Sample start (t1)", value=float(t_start))

with col2:
    sample_t2 = st.number_input("Sample end (t2)", value=float(t_end))

rate_per_min, n_sample = compute_arrival_rate_per_min(
    uniq_df, sample_t1, sample_t2
)

st.metric("Items received in window", n_sample)
st.metric("Arrival rate (items / min)", round(rate_per_min, 2))

st.metric("Received items (distinct parent_roll on first slot)", n_items)


capacity = st.number_input(
    "Capacity (OuterRack slots)",
    min_value=1,
    value=74,
    step=1,
    help=(
        "把 arrival rate (items/min) 换算成 OuterRack 的 fill-ratio 上升斜率："
        "slope = arrival_rate / capacity (fill_ratio per min)。"
    ),
)

slope_fr_per_min = float(rate_per_min) / float(capacity) if capacity else 0.0
slope_pct_per_min = slope_fr_per_min * 100.0

st.metric("OuterRack fill-ratio slope (% / min)", round(slope_pct_per_min, 2))


c1, c2 = st.columns([1, 1])

with c1:
    st.write("Distinct parent_roll (first occurrence in window)")
    st.dataframe(uniq_df, use_container_width=True, height=420)

    st.download_button(
        "Download distinct parent_roll CSV",
        data=uniq_df.to_csv(index=False).encode("utf-8"),
        file_name="distinct_parent_roll_first_slot.csv",
        mime="text/csv",
    )

with c2:
    if not raw_slot_df.empty:
        st.write("Top 30 parent_roll by dwell rows (slot snapshots)")
        tmp = (
            raw_slot_df.groupby("parent_roll", as_index=False)
            .size()
            .rename(columns={"size": "n_rows_in_slot"})
            .sort_values("n_rows_in_slot", ascending=False)
            .head(30)
            .set_index("parent_roll")["n_rows_in_slot"]
        )
        st.bar_chart(tmp)
    else:
        st.info("窗口内没有解析到 parent_roll（检查 payload 是否为空或字段名是否变化）。")

with st.expander("Debug: filtered slot rows", expanded=False):
    st.caption("time window 内 slot_id 行（用于检查 payload 是否真的带 parent_roll）。")
    st.dataframe(raw_slot_df.sort_values("time"), use_container_width=True, height=420)

    st.download_button(
        "Download filtered slot rows CSV",
        data=raw_slot_df.to_csv(index=False).encode("utf-8"),
        file_name="filtered_first_slot_rows.csv",
        mime="text/csv",
    )
