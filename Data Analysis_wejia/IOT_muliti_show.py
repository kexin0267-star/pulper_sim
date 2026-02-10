# import pandas as pd
# import plotly.graph_objs as go
# import os
# import logging
# import webbrowser
# from datetime import datetime
# from pathlib import Path
#
# # 配置日志记录
# logging.basicConfig(level=logging.INFO, format='%(asctime)s - %(levelname)s - %(message)s')
#
# # 获取当前脚本运行所在的文件夹路径（根目录）
# base_dir = os.path.dirname(os.path.abspath(__file__))
#
# # --- 配置路径 ---
# folder = os.path.join(base_dir, "用于sim_model的IOT")
# output_dir = os.path.join(base_dir, "result")
#
# filenames = [
#     "存纸率.csv",
#     "裁切机实际速度.csv",
#     "折叠机实际速度.csv",
#     "1#小包机实际速度.csv",
#     "2#小包机实际速度.csv",
#     "3#小包机主机实际速度.csv",
#     "4#小包机主机实际速度.csv",
#     # "1#有效切数.csv",
# ]
#
# # 定义时间范围
# start_time = datetime.strptime('2025/5/5 02:00:00', '%Y/%m/%d %H:%M:%S')
# end_time = datetime.strptime('2025/5/5 02:10:00', '%Y/%m/%d %H:%M:%S')
#
# data_dict = {}
# file_paths = []
#
# # --- 数据读取与预处理 ---
# for fname in filenames:
#     path = os.path.join(folder, fname)
#     file_paths.append(path)
#     try:
#         if not os.path.exists(path):
#             logging.warning(f"文件未找到: {fname}")
#             continue
#
#         df = pd.read_csv(path)
#         if len(df.columns) < 2:
#             continue
#
#         # 核心修正：errors='coerce' 处理脏数据，dropna() 删除非法行
#         df.iloc[:, 0] = pd.to_datetime(df.iloc[:, 0], errors='coerce')
#         df = df.dropna(subset=[df.columns[0]])
#
#         # 过滤时间范围
#         df = df[(df.iloc[:, 0] >= start_time) & (df.iloc[:, 0] <= end_time)]
#
#         if not df.empty:
#             # 排序确保时间线性
#             df = df.sort_values(by=df.columns[0])
#             data_dict[fname.replace('.csv', '')] = df
#             logging.info(f"成功加载: {fname} (共 {len(df)} 行)")
#         else:
#             logging.warning(f"文件 {fname} 在指定时间范围内无有效数据。")
#
#     except Exception as e:
#         logging.error(f"解析 {fname} 时出错: {str(e)}")
#
# # --- 图表生成 ---
# if not data_dict:
#     logging.error("❌ 未读取到任何有效数据，请检查文件路径或时间范围。")
# else:
#     fig = go.Figure()
#
#     # 定义需要计算偏移（归一化）的文件名
#     valid_cut_keywords = ["有效切数"]
#
#     for name, df in data_dict.items():
#         y_data = df.iloc[:, 1]
#
#         # 处理逻辑：如果包含特定关键词，则减去该时段的初始值
#         if any(kw in name for kw in valid_cut_keywords):
#             start_value = y_data.iloc[0]  # 取当前过滤后数据的第一行作为基准
#             y_data = (y_data - start_value).round(1)
#
#         fig.add_trace(
#             go.Scatter(
#                 x=df.iloc[:, 0],
#                 y=y_data,
#                 mode='lines',
#                 name=name,
#                 hovertemplate='时间: %{x}<br>数值: %{y:.2f}<extra></extra>'
#             )
#         )
#
#     fig.update_layout(
#         height=800,
#         title="各点位数据趋势分析 (2025-05-02)",
#         xaxis_title="时间",
#         yaxis_title="数值",
#         hovermode='x unified',
#         legend=dict(orientation="h", yanchor="bottom", y=1.02, xanchor="right", x=1),
#         plot_bgcolor='white',
#         xaxis=dict(showgrid=True, gridcolor='whitesmoke'),
#         yaxis=dict(showgrid=True, gridcolor='whitesmoke')
#     )
#
#     # --- 保存与打开 ---
#     # 确保输出目录存在
#     os.makedirs(output_dir, exist_ok=True)
#
#     # 方案 1：用你设定的 start_time 当作这次访问的时间节点来命名
#     ts_str = start_time.strftime('%Y-%m-%d-%H-%M-%S')
#     output_path = os.path.join(output_dir, f"{ts_str}.html")
#
#     # 如果你更想用“这一段数据里最早实际存在的时间”来命名，可以用下面这段替换上面两行：
#     # all_first_ts = [df.iloc[0, 0] for df in data_dict.values()]
#     # min_ts = min(all_first_ts)
#     # ts_str = min_ts.strftime('%Y-%m-%d-%H-%M-%S')
#     # output_path = os.path.join(output_dir, f"{ts_str}.html")
#
#     fig.write_html(output_path)
#
#     print(f"\n✅ 渲染完成！文件保存在: {output_path}")
#     webbrowser.open(Path(output_path).absolute().as_uri())
#
# print("\n处理的文件列表:")
# for p in file_paths:
#     print(p)


# -*- coding: utf-8 -*-
"""
可直接替换运行（最稳版）：
- 趋势段表：点击任意行 -> 缩放到趋势段时间
- ✅ 关联表：点击任意行 -> 缩放到“事件时间段”（event_start~event_end）
- 不依赖 div_id（自动查找 .plotly-graph-div）
- 时间用 epoch(ms) 传递（避免浏览器 Date 解析失败）
- 内嵌 plotly.js（离线也能用）
"""

import os
import logging
import webbrowser
from datetime import datetime
from pathlib import Path
from typing import Dict, List, Tuple, Optional

import numpy as np
import pandas as pd
import plotly.graph_objs as go


# =========================
# 0) 日志（日志）
# =========================
logging.basicConfig(level=logging.INFO, format="%(asctime)s - %(levelname)s - %(message)s")


# =========================
# 1) 配置区（配置）
# =========================
base_dir = os.path.dirname(os.path.abspath(__file__))

folder = os.path.join(base_dir, "用于sim_model的IOT")
output_dir = os.path.join(base_dir, "result")

filenames = [
    "存纸率.csv",
    "裁切机实际速度.csv",
    "折叠机实际速度.csv",
    "1#小包机实际速度.csv",
    "2#小包机实际速度.csv",
    "3#小包机主机实际速度.csv",
    "4#小包机主机实际速度.csv",
]

start_time = datetime.strptime("2025/5/4 02:00:00", "%Y/%m/%d %H:%M:%S")
end_time   = datetime.strptime("2025/5/5 02:10:00", "%Y/%m/%d %H:%M:%S")

RESAMPLE_RULE = "1s"  # 用小写 s

# ---- 小包机坏机规则（规则）----
SPEED_EPS = 0.0
FAIL_MIN_SECONDS = 90
ALLOW_NONFAIL_GAP_SECONDS = 5  # （单机防抖）坏机段允许短暂非坏跳动不切段（秒）

# ---- 组合事件防抖（事件合并/过滤）----
EVENT_MERGE_GAP_SECONDS = 5
EVENT_MIN_DURATION_SECONDS = 10

# ---- 存纸率趋势段检测（核心）----
TREND_WINDOW_SECONDS = 15          # （斜率窗口）中心窗口半宽：±15s
SLOPE_MIN_PER_MIN = 0.5            # （剔除平台）|斜率| < 0.5/分钟 当平台
TREND_MIN_DURATION_SECONDS = 20    # （最短趋势段）短于 20s 丢弃
TREND_GAP_SECONDS = 5              # （趋势防抖）允许短gap不切段

# ✅ 同方向趋势段抖动合并（up/up 或 down/down）
MERGE_SAME_TREND_GAP_SECONDS = 30

# ---- 趋势-事件关联窗口（附近时间段）----
ASSOC_BEFORE_SECONDS = 30
ASSOC_AFTER_SECONDS = 30

# ---- 点击缩放：前后缓冲（秒）----
ZOOM_PADDING_SECONDS = 20

NAME_MAP = {
    "存纸率": "paper_ratio",
    "裁切机实际速度": "cut_speed",
    "折叠机实际速度": "fold_speed",
    "1#小包机实际速度": "pack_1",
    "2#小包机实际速度": "pack_2",
    "3#小包机主机实际速度": "pack_3",
    "4#小包机主机实际速度": "pack_4",
}
PACK_COLS = ["pack_1", "pack_2", "pack_3", "pack_4"]


# =========================
# 2) 工具函数（函数）
# =========================
def _safe_to_numeric(s: pd.Series) -> pd.Series:
    return pd.to_numeric(s, errors="coerce")


def load_one_csv(path: str, start_dt: datetime, end_dt: datetime) -> Optional[pd.DataFrame]:
    try:
        if not os.path.exists(path):
            logging.warning(f"文件未找到: {path}")
            return None

        df = pd.read_csv(path)
        if df.shape[1] < 2:
            logging.warning(f"列数不足(需要>=2列): {path}")
            return None

        t = pd.to_datetime(df.iloc[:, 0], errors="coerce")
        y = _safe_to_numeric(df.iloc[:, 1])

        out = pd.DataFrame({"time": t, "value": y}).dropna(subset=["time"])
        out = out[(out["time"] >= start_dt) & (out["time"] <= end_dt)]
        if out.empty:
            logging.warning(f"文件在时间范围内无有效数据: {os.path.basename(path)}")
            return None

        return out.sort_values("time")
    except Exception as e:
        logging.error(f"解析出错: {path} | {e}")
        return None


def build_aligned_df(series_map: Dict[str, pd.DataFrame], start_dt: datetime, end_dt: datetime, resample_rule: str) -> pd.DataFrame:
    time_index = pd.date_range(start=start_dt, end=end_dt, freq=resample_rule)
    df_all = pd.DataFrame(index=time_index)

    for col_name, df in series_map.items():
        tmp = df.dropna(subset=["time"]).copy().set_index("time")
        tmp = tmp.groupby(tmp.index).mean(numeric_only=True)
        tmp = tmp.resample(resample_rule).mean()
        tmp = tmp.reindex(time_index)
        tmp["value"] = tmp["value"].interpolate(method="time", limit=10)
        df_all[col_name] = tmp["value"]

    df_all.index.name = "time"
    return df_all.reset_index()


def close_small_gaps(mask: pd.Series, allow_gap_seconds: int) -> pd.Series:
    if allow_gap_seconds <= 0 or mask.empty:
        return mask
    s = mask.astype("int8").to_numpy()
    n = len(s)
    i = 0
    while i < n:
        if s[i] == 0:
            j = i
            while j < n and s[j] == 0:
                j += 1
            gap_len = j - i
            if 0 < gap_len <= allow_gap_seconds:
                left_true = (i - 1 >= 0 and s[i - 1] == 1)
                right_true = (j < n and s[j] == 1)
                if left_true and right_true:
                    s[i:j] = 1
            i = j
        else:
            i += 1
    return pd.Series(s.astype(bool), index=mask.index)


def find_true_segments(mask: pd.Series, min_len: int) -> List[Tuple[pd.Timestamp, pd.Timestamp, int]]:
    if mask.empty:
        return []
    x = mask.astype("int8").to_numpy()
    idx = mask.index
    dx = np.diff(x, prepend=0, append=0)
    starts = np.where(dx == 1)[0]
    ends = np.where(dx == -1)[0] - 1
    segs = []
    for s_i, e_i in zip(starts, ends):
        length = int(e_i - s_i + 1)
        if length >= min_len:
            segs.append((idx[s_i], idx[e_i], length))
    return segs


def merge_segments(segs: List[Tuple[pd.Timestamp, pd.Timestamp, int]], merge_gap_seconds: int):
    if not segs:
        return []
    segs = sorted(segs, key=lambda x: x[0])
    merged = [list(segs[0])]
    for st, ed, dur in segs[1:]:
        last = merged[-1]
        gap = (st - last[1]).total_seconds()
        if gap <= merge_gap_seconds:
            last[1] = max(last[1], ed)
            last[2] = int((last[1] - last[0]).total_seconds()) + 1
        else:
            merged.append([st, ed, dur])
    return [(a, b, c) for a, b, c in merged]


def build_pack_fail_mask(df_all: pd.DataFrame, pack_col: str, eps: float, min_seconds: int, allow_gap_seconds: int) -> pd.Series:
    t = pd.to_datetime(df_all["time"])
    s = df_all[pack_col].copy()
    base_mask = (s.notna()) & (s <= eps)
    base_mask.index = t
    base_mask = close_small_gaps(base_mask, allow_gap_seconds)

    fail_mask = pd.Series(False, index=base_mask.index)
    segs = find_true_segments(base_mask, min_len=min_seconds)
    for st, ed, _len in segs:
        fail_mask.loc[st:ed] = True
    return fail_mask


def build_badcount_events(time_index: pd.DatetimeIndex, bad_masks: Dict[str, pd.Series], target_counts: List[int]) -> pd.DataFrame:
    mat = pd.DataFrame({k: v.reindex(time_index, fill_value=False).astype(int) for k, v in bad_masks.items()})
    bad_count = mat.sum(axis=1)

    events = []
    for k in target_counts:
        mask_k = (bad_count == k)
        segs = find_true_segments(mask_k, min_len=1)
        segs = merge_segments(segs, merge_gap_seconds=EVENT_MERGE_GAP_SECONDS)
        segs = [(st, ed, dur) for (st, ed, dur) in segs if dur >= EVENT_MIN_DURATION_SECONDS]
        for st, ed, dur in segs:
            row = mat.loc[st:ed].max(axis=0)
            bad_machines = [name for name, vv in row.items() if int(vv) == 1]
            events.append({
                "start_time": st,
                "end_time": ed,
                "duration_s": int(dur),
                "bad_count": int(k),
                "bad_machines": ",".join(bad_machines),
            })

    df_events = pd.DataFrame(events).sort_values(["start_time", "bad_count"]).reset_index(drop=True)
    if not df_events.empty:
        df_events.insert(0, "event_id", [f"E{idx+1:04d}" for idx in range(len(df_events))])
    return df_events


def rolling_slope_per_min(series: pd.Series, window_half_seconds: int) -> pd.Series:
    w = int(window_half_seconds)
    win = 2 * w + 1
    if win < 3:
        return pd.Series(np.nan, index=series.index)
    minp = max(3, win // 2)

    def _fit(y: np.ndarray) -> float:
        y = np.asarray(y, dtype=float)
        n = y.size
        if n < 3:
            return np.nan
        m = np.isfinite(y)
        if m.sum() < max(3, n // 2):
            return np.nan
        x = np.arange(n, dtype=float) - (n - 1) / 2.0
        slope_per_sec = np.polyfit(x[m], y[m], 1)[0]
        return float(slope_per_sec * 60.0)

    return series.rolling(window=win, center=True, min_periods=minp).apply(_fit, raw=True)


def merge_same_direction_trends(df_trends: pd.DataFrame, max_gap_s: int) -> pd.DataFrame:
    if df_trends is None or df_trends.empty:
        return df_trends
    d = df_trends.copy()
    d["start_time"] = pd.to_datetime(d["start_time"])
    d["end_time"] = pd.to_datetime(d["end_time"])
    d = d.sort_values(["start_time"]).reset_index(drop=True)

    merged: List[dict] = []
    cur = d.iloc[0].to_dict()
    for i in range(1, len(d)):
        row = d.iloc[i].to_dict()
        gap = (row["start_time"] - cur["end_time"]).total_seconds()
        if row["trend_type"] == cur["trend_type"] and gap <= max_gap_s:
            cur_end_old = cur["end_time"]
            cur["end_time"] = max(cur["end_time"], row["end_time"])
            cur["duration_s"] = int((cur["end_time"] - cur["start_time"]).total_seconds()) + 1

            a = float(cur.get("slope_mean_per_min", np.nan))
            b = float(row.get("slope_mean_per_min", np.nan))
            da = int((cur_end_old - cur["start_time"]).total_seconds()) + 1
            db = int((row["end_time"] - row["start_time"]).total_seconds()) + 1
            if np.isfinite(a) and np.isfinite(b) and (da + db) > 0:
                cur["slope_mean_per_min"] = (a * da + b * db) / (da + db)
            elif np.isfinite(b) and not np.isfinite(a):
                cur["slope_mean_per_min"] = b
        else:
            merged.append(cur)
            cur = row
    merged.append(cur)

    out = pd.DataFrame(merged).reset_index(drop=True)
    out.insert(0, "trend_id", [f"T{idx+1:04d}" for idx in range(len(out))])
    return out


def detect_paper_trends(df_all: pd.DataFrame) -> Tuple[pd.DataFrame, pd.Series]:
    df = df_all.copy()
    df["time"] = pd.to_datetime(df["time"])
    df = df.set_index("time")

    paper = df.get("paper_ratio", pd.Series(index=df.index, dtype=float))
    slope = rolling_slope_per_min(paper, window_half_seconds=TREND_WINDOW_SECONDS)

    up_mask = slope >= SLOPE_MIN_PER_MIN
    down_mask = slope <= -SLOPE_MIN_PER_MIN

    up_mask = close_small_gaps(up_mask.fillna(False), TREND_GAP_SECONDS)
    down_mask = close_small_gaps(down_mask.fillna(False), TREND_GAP_SECONDS)

    trends: List[dict] = []

    up_segs = merge_segments(find_true_segments(up_mask, TREND_MIN_DURATION_SECONDS), TREND_GAP_SECONDS)
    up_segs = [(st, ed, dur) for (st, ed, dur) in up_segs if dur >= TREND_MIN_DURATION_SECONDS]
    for st, ed, dur in up_segs:
        s_mean = float(slope.loc[st:ed].dropna().mean()) if slope.loc[st:ed].notna().any() else np.nan
        trends.append({"start_time": st, "end_time": ed, "duration_s": int(dur), "trend_type": "up", "slope_mean_per_min": s_mean})

    down_segs = merge_segments(find_true_segments(down_mask, TREND_MIN_DURATION_SECONDS), TREND_GAP_SECONDS)
    down_segs = [(st, ed, dur) for (st, ed, dur) in down_segs if dur >= TREND_MIN_DURATION_SECONDS]
    for st, ed, dur in down_segs:
        s_mean = float(slope.loc[st:ed].dropna().mean()) if slope.loc[st:ed].notna().any() else np.nan
        trends.append({"start_time": st, "end_time": ed, "duration_s": int(dur), "trend_type": "down", "slope_mean_per_min": s_mean})

    df_trends = pd.DataFrame(trends).sort_values(["start_time", "trend_type"]).reset_index(drop=True)
    df_trends = merge_same_direction_trends(df_trends, max_gap_s=MERGE_SAME_TREND_GAP_SECONDS)
    return df_trends, slope


def build_trend_event_assoc(df_trends: pd.DataFrame, df_events: pd.DataFrame) -> pd.DataFrame:
    cols = [
        "trend_id", "trend_type", "trend_start", "trend_end", "trend_duration_s",
        "event_id", "bad_count", "bad_machines", "event_start", "event_end", "event_duration_s",
        "relation",
        # ✅ 方便点击：事件epoch毫秒（前端用）
        "event_start_ms", "event_end_ms",
        # ✅ 也顺便带趋势epoch（可选）
        "trend_start_ms", "trend_end_ms",
    ]
    if df_trends.empty or df_events.empty:
        return pd.DataFrame(columns=cols)

    ev = df_events.copy()
    ev["start_time"] = pd.to_datetime(ev["start_time"])
    ev["end_time"] = pd.to_datetime(ev["end_time"])

    rows = []
    for _, tr in df_trends.iterrows():
        ts = pd.to_datetime(tr["start_time"])
        te = pd.to_datetime(tr["end_time"])
        tdur = int(tr.get("duration_s", int((te - ts).total_seconds()) + 1))

        ext_s = ts - pd.Timedelta(seconds=ASSOC_BEFORE_SECONDS)
        ext_e = te + pd.Timedelta(seconds=ASSOC_AFTER_SECONDS)

        near = ev[(ev["end_time"] >= ext_s) & (ev["start_time"] <= ext_e)].copy()
        if near.empty:
            continue

        for _, e in near.iterrows():
            es = e["start_time"]
            ee = e["end_time"]
            edur = int(e.get("duration_s", int((ee - es).total_seconds()) + 1))

            if (ee >= ts) and (es <= te):
                relation = "during"
            elif ee < ts:
                relation = "before"
            else:
                relation = "after"

            rows.append({
                "trend_id": tr["trend_id"],
                "trend_type": tr["trend_type"],
                "trend_start": ts,
                "trend_end": te,
                "trend_duration_s": tdur,

                "event_id": e["event_id"],
                "bad_count": int(e["bad_count"]),
                "bad_machines": e["bad_machines"],
                "event_start": es,
                "event_end": ee,
                "event_duration_s": edur,

                "relation": relation,

                "event_start_ms": int(es.value // 10**6),
                "event_end_ms": int(ee.value // 10**6),
                "trend_start_ms": int(ts.value // 10**6),
                "trend_end_ms": int(te.value // 10**6),
            })

    out = pd.DataFrame(rows)
    return out.sort_values(["trend_start", "event_start", "relation"]).reset_index(drop=True)


def make_trend_figure(df_raw_map: Dict[str, pd.DataFrame]) -> go.Figure:
    fig = go.Figure()
    for series_name, df in df_raw_map.items():
        fig.add_trace(
            go.Scatter(
                x=df["time"],
                y=df["value"],
                mode="lines",
                name=series_name,
                hovertemplate="时间: %{x}<br>数值: %{y:.4f}<extra></extra>",
            )
        )

    fig.update_layout(
        height=800,
        title="各点位数据趋势分析（点击表格行可缩放）",
        xaxis_title="时间",
        yaxis_title="数值",
        hovermode="x unified",
        legend=dict(orientation="h", yanchor="bottom", y=1.02, xanchor="right", x=1),
        plot_bgcolor="white",
        xaxis=dict(showgrid=True, gridcolor="whitesmoke"),
        yaxis=dict(showgrid=True, gridcolor="whitesmoke"),
    )
    return fig


def _df_to_html_table_fold(d: pd.DataFrame, title: str, max_rows: int = 200, open_default: bool = False) -> str:
    open_attr = " open" if open_default else ""
    if d is None or d.empty:
        return f"""
        <details{open_attr}>
          <summary><b>{title}</b></summary>
          <p>（无数据）</p>
        </details>
        """
    dd = d.head(max_rows).copy()
    table_html = dd.to_html(index=False, border=0, justify="left", classes="tbl")
    return f"""
    <details{open_attr}>
      <summary><b>{title}</b></summary>
      <div style="margin-top:8px">{table_html}</div>
    </details>
    """


def trends_table_clickable_epoch(df_trends: pd.DataFrame, title: str, open_default: bool = False) -> str:
    open_attr = " open" if open_default else ""
    if df_trends is None or df_trends.empty:
        return f"""
        <details{open_attr}>
          <summary><b>{title}</b></summary>
          <p>（无数据）</p>
        </details>
        """

    d = df_trends.copy()
    d["start_time"] = pd.to_datetime(d["start_time"])
    d["end_time"] = pd.to_datetime(d["end_time"])
    if "duration_s" not in d.columns:
        d["duration_s"] = (d["end_time"] - d["start_time"]).dt.total_seconds().astype(int) + 1

    rows = []
    for _, r in d.iterrows():
        st = pd.to_datetime(r["start_time"])
        ed = pd.to_datetime(r["end_time"])
        st_ms = int(st.value // 10**6)
        ed_ms = int(ed.value // 10**6)
        slope = r.get("slope_mean_per_min", np.nan)
        slope_str = "" if pd.isna(slope) else f"{float(slope):.3f}"

        rows.append(f"""
        <tr class="click-row" onclick="zoomToRangeMs({st_ms}, {ed_ms})">
          <td>{r.get('trend_id','')}</td>
          <td>{r.get('trend_type','')}</td>
          <td>{st.strftime('%Y-%m-%d %H:%M:%S')}</td>
          <td>{ed.strftime('%Y-%m-%d %H:%M:%S')}</td>
          <td style="text-align:right">{int(r.get('duration_s',0))}</td>
          <td style="text-align:right">{slope_str}</td>
        </tr>
        """)

    table_html = f"""
    <table class="tbl">
      <thead>
        <tr>
          <th>trend_id</th><th>trend_type</th><th>start_time</th><th>end_time</th><th>duration_s</th><th>slope_mean_per_min</th>
        </tr>
      </thead>
      <tbody>{''.join(rows)}</tbody>
    </table>
    """

    return f"""
    <details{open_attr}>
      <summary><b>{title}</b>（点击行缩放：趋势段）</summary>
      <div style="margin-top:8px">
        <div style="display:flex; gap:8px; align-items:center; margin-bottom:8px;">
          <button class="btn" onclick="resetZoom()">重置缩放</button>
          <span class="hint">点击趋势段行即可放大（前后缓冲 {ZOOM_PADDING_SECONDS}s）。</span>
        </div>
        {table_html}
      </div>
    </details>
    """


def assoc_table_clickable_event_epoch(df_assoc: pd.DataFrame, title: str, open_default: bool = False, max_rows: int = 400) -> str:
    """
    ✅ 关联表：点击任意行 -> 缩放到事件时间段（event_start~event_end）
    """
    open_attr = " open" if open_default else ""
    if df_assoc is None or df_assoc.empty:
        return f"""
        <details{open_attr}>
          <summary><b>{title}</b></summary>
          <p>（无数据）</p>
        </details>
        """

    d = df_assoc.head(max_rows).copy()

    rows = []
    for _, r in d.iterrows():
        # 直接用 epoch(ms)，前端缩放更稳（稳定）
        es_ms = int(r["event_start_ms"])
        ee_ms = int(r["event_end_ms"])

        rows.append(f"""
        <tr class="click-row" onclick="zoomToRangeMs({es_ms}, {ee_ms})">
          <td>{r.get('trend_id','')}</td>
          <td>{r.get('trend_type','')}</td>
          <td>{r.get('event_id','')}</td>
          <td style="text-align:right">{int(r.get('bad_count',0))}</td>
          <td>{r.get('bad_machines','')}</td>
          <td>{pd.to_datetime(r.get('event_start')).strftime('%Y-%m-%d %H:%M:%S')}</td>
          <td>{pd.to_datetime(r.get('event_end')).strftime('%Y-%m-%d %H:%M:%S')}</td>
          <td style="text-align:right">{int(r.get('event_duration_s',0))}</td>
          <td>{r.get('relation','')}</td>
        </tr>
        """)

    table_html = f"""
    <table class="tbl">
      <thead>
        <tr>
          <th>trend_id</th><th>trend_type</th><th>event_id</th><th>bad_count</th><th>bad_machines</th>
          <th>event_start</th><th>event_end</th><th>event_duration_s</th><th>relation</th>
        </tr>
      </thead>
      <tbody>{''.join(rows)}</tbody>
    </table>
    """

    return f"""
    <details{open_attr}>
      <summary><b>{title}</b>（点击行缩放：事件段）</summary>
      <div style="margin-top:8px">
        <div class="hint" style="margin-bottom:8px;">
          提示：点击任意行会把图缩放到该行的 <b>event_start ~ event_end</b>（并自动加缓冲 {ZOOM_PADDING_SECONDS}s）。
        </div>
        {table_html}
      </div>
    </details>
    """


# =========================
# 3) 主流程（主程序）
# =========================
def main():
    os.makedirs(output_dir, exist_ok=True)

    file_paths: List[str] = []
    raw_map_for_plot: Dict[str, pd.DataFrame] = {}
    aligned_map: Dict[str, pd.DataFrame] = {}

    for fname in filenames:
        path = os.path.join(folder, fname)
        file_paths.append(path)

        df = load_one_csv(path, start_time, end_time)
        if df is None or df.empty:
            continue

        key_raw = fname.replace(".csv", "")
        raw_map_for_plot[key_raw] = df
        logging.info(f"成功加载: {fname} (共 {len(df)} 行)")

        key_std = NAME_MAP.get(key_raw, key_raw)
        aligned_map[key_std] = df

    if not aligned_map:
        logging.error("❌ 未读取到任何有效数据，请检查文件路径或时间范围。")
        print("\n处理的文件列表:")
        for p in file_paths:
            print(p)
        return

    df_all = build_aligned_df(aligned_map, start_time, end_time, resample_rule=RESAMPLE_RULE)

    for p in PACK_COLS:
        if p not in df_all.columns:
            df_all[p] = np.nan

    # 小包机坏机（单机）
    t_index = pd.date_range(start=start_time, end=end_time, freq=RESAMPLE_RULE)
    bad_masks: Dict[str, pd.Series] = {}
    for p in PACK_COLS:
        bad_masks[p] = build_pack_fail_mask(
            df_all=df_all,
            pack_col=p,
            eps=SPEED_EPS,
            min_seconds=FAIL_MIN_SECONDS,
            allow_gap_seconds=ALLOW_NONFAIL_GAP_SECONDS,
        )

    # 组合事件
    df_events = build_badcount_events(time_index=t_index, bad_masks=bad_masks, target_counts=[1, 2, 3])

    # 存纸率趋势段
    df_trends, _ = detect_paper_trends(df_all=df_all)

    # 关联表（带 event_start_ms/event_end_ms）
    df_assoc = build_trend_event_assoc(df_trends=df_trends, df_events=df_events)

    # 输出文件
    ts_str = start_time.strftime("%Y-%m-%d-%H-%M-%S")
    out_html = os.path.join(output_dir, f"{ts_str}_trend.html")
    out_events_csv = os.path.join(output_dir, f"{ts_str}_events.csv")
    out_trends_csv = os.path.join(output_dir, f"{ts_str}_paper_trends.csv")
    out_assoc_csv = os.path.join(output_dir, f"{ts_str}_trend_event_assoc.csv")

    (df_events if not df_events.empty else pd.DataFrame(
        columns=["event_id", "start_time", "end_time", "duration_s", "bad_count", "bad_machines"]
    )).to_csv(out_events_csv, index=False, encoding="utf-8-sig")

    (df_trends if not df_trends.empty else pd.DataFrame(
        columns=["trend_id", "start_time", "end_time", "duration_s", "trend_type", "slope_mean_per_min"]
    )).to_csv(out_trends_csv, index=False, encoding="utf-8-sig")

    # 关联表里会多出 *_ms 列，保存也没问题（便于你后续分析）
    (df_assoc if not df_assoc.empty else pd.DataFrame(
        columns=[
            "trend_id", "trend_type", "trend_start", "trend_end", "trend_duration_s",
            "event_id", "bad_count", "bad_machines", "event_start", "event_end", "event_duration_s",
            "relation",
            "event_start_ms", "event_end_ms",
            "trend_start_ms", "trend_end_ms",
        ]
    )).to_csv(out_assoc_csv, index=False, encoding="utf-8-sig")

    # HTML（图 + 折叠表 + 点击缩放）
    fig = make_trend_figure(raw_map_for_plot)
    plot_div = fig.to_html(full_html=False, include_plotlyjs=True)  # ✅ 内嵌 plotlyjs

    html_events = _df_to_html_table_fold(
        df_events[["event_id", "start_time", "end_time", "duration_s", "bad_count", "bad_machines"]] if not df_events.empty else df_events,
        f"小包机坏机事件（bad_count=1/2/3；共 {len(df_events)} 条）",
        open_default=False
    )

    html_trends = trends_table_clickable_epoch(
        df_trends,
        f"存纸率有意义趋势段（已合并同向抖动；共 {len(df_trends)} 条）",
        open_default=False
    )

    # ✅ 关联表：点击行缩放到“事件段”
    html_assoc_click = assoc_table_clickable_event_epoch(
        df_assoc,
        f"趋势段 ↔ 小包机事件 关联表（共 {len(df_assoc)} 条）",
        open_default=False
    )

    style = f"""
    <style>
      body {{ font-family: -apple-system, BlinkMacSystemFont, "Segoe UI", Roboto, "Helvetica Neue", Arial; margin: 16px; }}
      .tbl {{ border-collapse: collapse; width: 100%; font-size: 12px; }}
      .tbl th, .tbl td {{ border: 1px solid #eee; padding: 6px 8px; }}
      .tbl th {{ background: #fafafa; position: sticky; top: 0; }}
      h2 {{ margin: 6px 0 14px; }}

      details {{ margin: 12px 0; }}
      details > summary {{
        cursor: pointer;
        font-size: 14px;
        padding: 6px 8px;
        background: #f6f6f6;
        border: 1px solid #e0e0e0;
        border-radius: 4px;
        user-select: none;
      }}
      details[open] > summary {{ background: #eaf3ff; border-color: #c7dcff; }}

      .click-row {{ cursor: pointer; }}
      .click-row:hover {{ background: #fff7e6; }}

      .btn {{
        padding: 6px 10px;
        border: 1px solid #ddd;
        background: #fafafa;
        border-radius: 6px;
        cursor: pointer;
      }}
      .btn:hover {{ background: #f0f0f0; }}

      .hint {{ color: #666; font-size: 12px; line-height: 1.45; }}
      code {{ background: #f6f6f6; padding: 2px 4px; border-radius: 4px; }}
    </style>
    """

    # ✅ 缩放 JS：统一用 zoomToRangeMs(startMs,endMs)
    script_js = f"""
    <script>
      function _getPlotDiv() {{
        return document.querySelector('.plotly-graph-div');
      }}

      function zoomToRangeMs(startMs, endMs) {{
        const div = _getPlotDiv();
        if (!div || typeof Plotly === 'undefined') {{
          alert('Plotly 未加载或找不到图表 div');
          return;
        }}
        const padSec = {int(ZOOM_PADDING_SECONDS)};
        const st2 = new Date(startMs - padSec * 1000);
        const ed2 = new Date(endMs + padSec * 1000);

        Plotly.relayout(div, {{
          'xaxis.autorange': false,
          'xaxis.range': [st2, ed2]
        }});

        div.scrollIntoView({{ behavior: 'smooth', block: 'start' }});
      }}

      function resetZoom() {{
        const div = _getPlotDiv();
        if (!div || typeof Plotly === 'undefined') return;
        Plotly.relayout(div, {{ 'xaxis.autorange': true }});
        div.scrollIntoView({{ behavior: 'smooth', block: 'start' }});
      }}
    </script>
    """

    full_html = f"""
    <html>
      <head>
        <meta charset="utf-8"/>
        <title>趋势图 + 点击表格缩放</title>
        {style}
        {script_js}
      </head>
      <body>
        <h2>趋势图 +（点击趋势段/关联表行缩放）</h2>
        <div class="hint">
          <b>用法</b>：<br/>
          - 在“趋势段表”点击行：缩放到趋势段；<br/>
          - 在“关联表”点击行：缩放到该行对应的<b>事件段</b>（event_start~event_end）；<br/>
          - 点击“重置缩放”恢复全局。<br/>
          <b>输出</b>：<code>{os.path.basename(out_events_csv)}</code> / <code>{os.path.basename(out_trends_csv)}</code> / <code>{os.path.basename(out_assoc_csv)}</code>
        </div>

        {plot_div}

        {html_events}
        {html_trends}
        {html_assoc_click}
      </body>
    </html>
    """

    with open(out_html, "w", encoding="utf-8") as f:
        f.write(full_html)

    print(f"\n✅ HTML 报告: {out_html}")
    print(f"✅ 事件表 CSV: {out_events_csv}")
    print(f"✅ 趋势段 CSV: {out_trends_csv}")
    print(f"✅ 关联表 CSV: {out_assoc_csv}")

    webbrowser.open(Path(out_html).absolute().as_uri())

    print("\n处理的文件列表:")
    for p in file_paths:
        print(p)


if __name__ == "__main__":
    main()
