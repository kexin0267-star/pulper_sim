# -*- coding: utf-8 -*-
"""
小包机事件对存纸率影响
=================================================
规则：
A) 在每条事件内找分析段，长度 >= 120s
B) 坏机pack（bad_machines）在分析段内：速度<=0 且稳定(滚动max-min<=10)
C) 其它设备在分析段内：
   - 折叠机：稳定(max-min<=10) 且 速度>0
   - 裁切机：稳定(max-min<=10) 且 速度>0
   - 其余小包机：稳定(max-min<=10)
   多段候选 -> 选“速度最大稳定段”：score=max(mean_fold, mean_cut) 最大
D) paper_ratio 在分析段内不能为 0 或 100（用“占比阈值”防毛刺）
E) 存纸率趋势必须单向：只能“上升”或只能“下降”（不能同时出现）
   - 用 rolling slope 判定上升段/下降段，要求 XOR（只存在一种）
   - 同时要求端点斜率 abs(slope) >= SLOPE_MIN_PER_MIN

输出：
- HTML：Plotly曲线 + 有效样本表（点击行缩放到事件段，并画分析段黑虚线）
- CSV：有效样本表（列精简，仅保留有用信息）
"""

import os
import logging
import webbrowser
from datetime import datetime
from pathlib import Path
from typing import Dict, List, Tuple, Optional, Set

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

folder = os.path.join(base_dir,"iot_data")
output_dir = os.path.join(base_dir, "result")

filenames = [
    "存纸率.csv",
    "裁切机实际速度.csv",
    "折叠机实际速度.csv",
    "1#小包机实际速度.csv",
    "2#小包机实际速度.csv",
    "3#小包机实际速度.csv",
    "4#小包机实际速度.csv",
]

start_time = datetime.strptime("2025/5/6 12:00:00", "%Y/%m/%d %H:%M:%S")
end_time   = datetime.strptime("2025/5/13 15:30:00", "%Y/%m/%d %H:%M:%S")

RESAMPLE_RULE = "1s"

# ---- 小包机坏机事件识别（事件级）----
SPEED_EPS = 0.0
FAIL_MIN_SECONDS = 90
ALLOW_NONFAIL_GAP_SECONDS = 5
EVENT_MERGE_GAP_SECONDS = 5
EVENT_MIN_DURATION_SECONDS = 10

# ---- 点击缩放前后缓冲（秒）----
ZOOM_PADDING_SECONDS = 20

# ---- 稳定性判据：滚动窗口 max-min <= 10 ----
STABLE_WINDOW_SECONDS = 10
STABLE_MAX_RANGE = 10.0

# ---- 分析段长度（>=2分钟）----
ANALYSIS_MIN_SECONDS = 120

# ---- 存纸率有效：不能为 0 或 100（用占比阈值防毛刺）----
PAPER_VALID_RATIO_MIN = 0.80  # 段内 (0,100) 的占比 >= 80%
PAPER_EPS = 1e-9              # 防浮点

# ---- 趋势判据（单向，不能同时出现）----
TREND_WINDOW_SECONDS = 15        # rolling 半窗，实际窗口=2w+1
SLOPE_MIN_PER_MIN = 0.5          # %/min
TREND_MIN_DURATION_SECONDS = 20  # 需要连续满足至少20s
TREND_GAP_SECONDS = 5            # 允许短断裂

# ---- 选段评分：速度最大稳定段 ----
MEAN_TIE_EPS = 1e-9

# 列名映射
NAME_MAP = {
    "存纸率": "paper_ratio",
    "裁切机实际速度": "cut_speed",
    "折叠机实际速度": "fold_speed",
    "1#小包机实际速度": "pack_1",
    "2#小包机实际速度": "pack_2",
    "3#小包机实际速度": "pack_3",
    "4#小包机实际速度": "pack_4",
}
PACK_COLS = ["pack_1", "pack_2", "pack_3", "pack_4"]
FOLD_COL = "fold_speed"
CUT_COL = "cut_speed"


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
    for st, ed, _ in segs:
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


def rolling_range(series: pd.Series, window_seconds: int) -> pd.Series:
    win = max(3, int(window_seconds))
    s = series.astype(float)
    rmax = s.rolling(window=win, center=True, min_periods=max(2, win // 2)).max()
    rmin = s.rolling(window=win, center=True, min_periods=max(2, win // 2)).min()
    return rmax - rmin


def stable_mask_maxmin(series: pd.Series, window_seconds: int, max_range: float) -> pd.Series:
    rr = rolling_range(series, window_seconds)
    return ((rr <= max_range) & series.notna()).fillna(False)


def parse_bad_set(bad_machines_str: str) -> Set[str]:
    s = str(bad_machines_str or "")
    return set([x.strip() for x in s.split(",") if x.strip()])


def paper_valid_ratio(paper: pd.Series, st: pd.Timestamp, ed: pd.Timestamp) -> float:
    seg = paper.loc[st:ed]
    if seg.empty:
        return 0.0
    v = seg[np.isfinite(seg)]
    if v.empty:
        return 0.0
    return float(((v > 0 + PAPER_EPS) & (v < 100 - PAPER_EPS)).mean())


def direction_flag_single(paper: pd.Series, st: pd.Timestamp, ed: pd.Timestamp) -> Tuple[bool, bool]:
    """
    在分析段内判定“单向趋势”：
    - up_mask：rolling slope >= +阈值 且 连续>=TREND_MIN_DURATION_SECONDS
    - dn_mask：rolling slope <= -阈值 且 连续>=TREND_MIN_DURATION_SECONDS
    要求：只能出现一种（XOR）
    返回 (has_up, has_dn)
    """
    seg = paper.loc[st:ed]
    if seg.empty:
        return False, False

    slope = rolling_slope_per_min(seg, window_half_seconds=TREND_WINDOW_SECONDS)
    up_mask = close_small_gaps((slope >= SLOPE_MIN_PER_MIN).fillna(False), TREND_GAP_SECONDS)
    dn_mask = close_small_gaps((slope <= -SLOPE_MIN_PER_MIN).fillna(False), TREND_GAP_SECONDS)

    up_ok = len(find_true_segments(up_mask, min_len=TREND_MIN_DURATION_SECONDS)) > 0
    dn_ok = len(find_true_segments(dn_mask, min_len=TREND_MIN_DURATION_SECONDS)) > 0
    return up_ok, dn_ok


def pick_best_segment_speed_max(
    mask: pd.Series,
    fold: pd.Series,
    cut: pd.Series,
    es: pd.Timestamp,
    ee: pd.Timestamp,
    min_len_seconds: int,
) -> Tuple[Optional[pd.Timestamp], Optional[pd.Timestamp], int, float, float, float]:
    """
    在事件段 [es,ee] 内，从 mask=True 的连续段中选“速度最大稳定段”：
    score = max(mean_fold, mean_cut) 最大者优先
    返回：st, ed, dur_s, mean_fold, mean_cut, score
    """
    seg_mask = mask.loc[es:ee]
    if seg_mask.empty:
        return None, None, 0, np.nan, np.nan, np.nan

    segs = find_true_segments(seg_mask, min_len=1)
    if not segs:
        return None, None, 0, np.nan, np.nan, np.nan

    best = None  # (score, dur, st, ed, mf, mc)
    for st, ed, dur in segs:
        if dur < min_len_seconds:
            continue
        f = fold.loc[st:ed]
        c = cut.loc[st:ed]
        mf = float(f.mean(skipna=True)) if f.notna().any() else np.nan
        mc = float(c.mean(skipna=True)) if c.notna().any() else np.nan
        score = max((mf if np.isfinite(mf) else -1e18), (mc if np.isfinite(mc) else -1e18))

        if best is None:
            best = (score, dur, st, ed, mf, mc)
            continue

        b_score, b_dur, *_ = best
        if score > b_score + MEAN_TIE_EPS:
            best = (score, dur, st, ed, mf, mc)
        elif abs(score - b_score) <= MEAN_TIE_EPS and dur > b_dur:
            best = (score, dur, st, ed, mf, mc)

    if best is None:
        return None, None, 0, np.nan, np.nan, np.nan

    score, dur, st, ed, mf, mc = best
    return st, ed, int(dur), mf, mc, float(score)


def build_combined_mask_for_event(df: pd.DataFrame, bad_set: Set[str]) -> pd.Series:
    """
    组合 mask（分析段候选条件）：
    - 坏机pack：坏机(<=0) 且 稳定(max-min<=10)  （多台则 AND）
    - 折叠：稳定 且 >0
    - 裁切：稳定 且 >0
    - 其余小包机：稳定
    """
    idx = df.index

    # ---- 坏机pack：坏机且稳定（AND）----
    if not bad_set:
        bad_and_stable = pd.Series(False, index=idx)
    else:
        bad_and_stable = pd.Series(True, index=idx)
        for p in bad_set:
            if p not in df.columns:
                bad_and_stable = bad_and_stable & pd.Series(False, index=idx)
                continue
            s = df[p].astype(float)
            bad = (s.notna()) & (s <= SPEED_EPS)
            stable = stable_mask_maxmin(s, STABLE_WINDOW_SECONDS, STABLE_MAX_RANGE)
            bad_and_stable = bad_and_stable & (bad & stable)
        bad_and_stable = bad_and_stable.fillna(False)

    # ---- 折叠：稳定且>0 ----
    if FOLD_COL in df.columns:
        fold_s = df[FOLD_COL].astype(float)
        fold_ok = stable_mask_maxmin(fold_s, STABLE_WINDOW_SECONDS, STABLE_MAX_RANGE) & (fold_s > 0)
    else:
        fold_ok = pd.Series(False, index=idx)

    # ---- 裁切：稳定且>0 ----
    if CUT_COL in df.columns:
        cut_s = df[CUT_COL].astype(float)
        cut_ok = stable_mask_maxmin(cut_s, STABLE_WINDOW_SECONDS, STABLE_MAX_RANGE) & (cut_s > 0)
    else:
        cut_ok = pd.Series(False, index=idx)

    # ---- 其余小包机：稳定（不要求>0，按你原话）----
    pack_ok = pd.Series(True, index=idx)
    for p in PACK_COLS:
        if p in bad_set:
            continue
        if p not in df.columns:
            continue
        pack_ok = pack_ok & stable_mask_maxmin(df[p].astype(float), STABLE_WINDOW_SECONDS, STABLE_MAX_RANGE)

    return (bad_and_stable & fold_ok & cut_ok & pack_ok).fillna(False)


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
        title="趋势图（点击表格：缩放事件段 + 画分析段黑虚线）",
        xaxis_title="时间",
        yaxis_title="数值",
        hovermode="x unified",
        legend=dict(orientation="h", yanchor="bottom", y=1.02, xanchor="right", x=1),
        plot_bgcolor="white",
        xaxis=dict(showgrid=True, gridcolor="whitesmoke"),
        yaxis=dict(showgrid=True, gridcolor="whitesmoke"),
    )
    return fig


def build_table_html(df_valid: pd.DataFrame, title: str, open_default: bool = True, max_rows: int = 800) -> str:
    open_attr = " open" if open_default else ""
    if df_valid is None or df_valid.empty:
        return f"<details{open_attr}><summary><b>{title}</b></summary><p>（无数据）</p></details>"

    d = df_valid.head(max_rows).copy()
    for c in ["event_start", "event_end", "analysis_start", "analysis_end"]:
        d[c] = pd.to_datetime(d[c])

    def fnum(x, nd=3):
        if x is None or (isinstance(x, float) and np.isnan(x)):
            return ""
        return f"{float(x):.{nd}f}"

    rows = []
    for _, r in d.iterrows():
        es = r["event_start"]; ee = r["event_end"]
        st = r["analysis_start"]; ed = r["analysis_end"]
        es_iso = es.strftime("%Y-%m-%dT%H:%M:%S")
        ee_iso = ee.strftime("%Y-%m-%dT%H:%M:%S")
        st_iso = st.strftime("%Y-%m-%dT%H:%M:%S")
        ed_iso = ed.strftime("%Y-%m-%dT%H:%M:%S")

        y0 = r.get("paper_start_pct", np.nan)
        y1 = r.get("paper_end_pct", np.nan)

        rows.append(f"""
        <tr class="click-row"
            onclick="zoomAndDraw('{es_iso}','{ee_iso}','{st_iso}','{ed_iso}', {y0 if np.isfinite(y0) else 'null'}, {y1 if np.isfinite(y1) else 'null'}, this)">
          <td>{r.get('event_id','')}</td>
          <td style="text-align:right">{int(r.get('bad_count',0))}</td>
          <td>{r.get('bad_machines','')}</td>

          <td>{es.strftime('%Y-%m-%d %H:%M:%S')}</td>
          <td>{ee.strftime('%Y-%m-%d %H:%M:%S')}</td>

          <td>{st.strftime('%Y-%m-%d %H:%M:%S')}</td>
          <td>{ed.strftime('%Y-%m-%d %H:%M:%S')}</td>
          <td style="text-align:right">{int(r.get('analysis_duration_s',0))}</td>

          <td>{r.get('trend','')}</td>
          <td style="text-align:right">{fnum(r.get('slope_pct_per_min',np.nan),3)}</td>
          <td style="text-align:right">{fnum(r.get('paper_start_pct',np.nan),3)}</td>
          <td style="text-align:right">{fnum(r.get('paper_end_pct',np.nan),3)}</td>
          <td style="text-align:right">{fnum(r.get('paper_delta',np.nan),3)}</td>

          <td style="text-align:right">{fnum(r.get('mean_fold',np.nan),2)}</td>
          <td style="text-align:right">{fnum(r.get('mean_cut',np.nan),2)}</td>
          <td style="text-align:right">{fnum(r.get('speed_score',np.nan),2)}</td>
        </tr>
        """)

    return f"""
    <details{open_attr}>
      <summary><b>{title}</b>（点击行：缩放事件段 + 画分析段黑虚线）</summary>
      <div style="margin-top:8px">
        <div style="display:flex; gap:8px; align-items:center; margin-bottom:8px;">
          <button class="btn" onclick="resetZoom()">重置缩放</button>
          <span class="hint">
            规则摘要：分析段≥{ANALYSIS_MIN_SECONDS}s；坏机pack【坏机且稳定】；折叠/裁切【稳定且>0】；其它pack稳定；
            paper∈(0,100)占比≥{int(PAPER_VALID_RATIO_MIN*100)}%；
            趋势必须单向（只上升或只下降）。
          </span>
        </div>

        <table class="tbl">
          <thead>
            <tr>
              <th>event_id</th><th>bad_count</th><th>bad_machines</th>
              <th>event_start</th><th>event_end</th>
              <th>analysis_start</th><th>analysis_end</th><th>dur(s)</th>
              <th>trend</th><th>slope(%/min)</th><th>paper_start</th><th>paper_end</th><th>paper_delta</th>
              <th>mean_fold</th><th>mean_cut</th><th>speed_score</th>
            </tr>
          </thead>
          <tbody>{''.join(rows)}</tbody>
        </table>
      </div>
    </details>
    """


# =========================
# 3) 主流程（主程序）
# =========================
def main():
    os.makedirs(output_dir, exist_ok=True)

    raw_map_for_plot: Dict[str, pd.DataFrame] = {}
    aligned_map: Dict[str, pd.DataFrame] = {}

    # ---- 读取（读取）----
    for fname in filenames:
        path = os.path.join(folder, fname)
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
        return

    # ---- 秒级对齐（对齐）----
    df_all = build_aligned_df(aligned_map, start_time, end_time, resample_rule=RESAMPLE_RULE)
    for p in PACK_COLS:
        if p not in df_all.columns:
            df_all[p] = np.nan

    # ---- index化（方便切片）----
    df_idx = df_all.copy()
    df_idx["time"] = pd.to_datetime(df_idx["time"])
    df_idx = df_idx.set_index("time")

    paper = df_idx.get("paper_ratio", pd.Series(index=df_idx.index, dtype=float)).astype(float)
    fold = df_idx.get(FOLD_COL, pd.Series(index=df_idx.index, dtype=float)).astype(float)
    cut = df_idx.get(CUT_COL, pd.Series(index=df_idx.index, dtype=float)).astype(float)

    # ---- 事件识别（小包机坏机事件）----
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
    df_events = build_badcount_events(time_index=t_index, bad_masks=bad_masks, target_counts=[1, 2, 3])

    # ---- 逐事件找有效分析段 ----
    valid_rows: List[dict] = []

    for _, ev in df_events.iterrows():
        es = pd.to_datetime(ev["start_time"])
        ee = pd.to_datetime(ev["end_time"])
        bad_set = parse_bad_set(ev.get("bad_machines", ""))

        # 组合候选 mask
        combined = build_combined_mask_for_event(df_idx, bad_set)

        # 选“速度最大稳定段”（>=120s）
        st, ed, dur_s, mean_fold, mean_cut, speed_score = pick_best_segment_speed_max(
            mask=combined, fold=fold, cut=cut, es=es, ee=ee, min_len_seconds=ANALYSIS_MIN_SECONDS
        )
        if st is None or ed is None or dur_s <= 0:
            continue

        # D) paper 不能为0或100（用占比阈值）
        p_valid_ratio = paper_valid_ratio(paper, st, ed)
        if p_valid_ratio < PAPER_VALID_RATIO_MIN:
            continue

        # 端点斜率（%/min）
        y0 = float(paper.loc[st]) if (st in paper.index and np.isfinite(paper.loc[st])) else np.nan
        y1 = float(paper.loc[ed]) if (ed in paper.index and np.isfinite(paper.loc[ed])) else np.nan
        dt_min = (ed - st).total_seconds() / 60.0
        if (not np.isfinite(y0)) or (not np.isfinite(y1)) or dt_min <= 0:
            continue

        slope = (y1 - y0) / dt_min
        if not (np.isfinite(slope) and abs(slope) >= SLOPE_MIN_PER_MIN):
            continue

        # E) 单向趋势：只能 up 或 只能 down（XOR）
        has_up, has_dn = direction_flag_single(paper, st, ed)
        if (has_up and has_dn) or ((not has_up) and (not has_dn)):
            continue

        # 趋势方向与端点斜率一致（更稳）
        trend = "up" if has_up else "down"
        if trend == "up" and slope <= 0:
            continue
        if trend == "down" and slope >= 0:
            continue

        valid_rows.append({
            "event_id": ev["event_id"],
            "bad_count": int(ev["bad_count"]),
            "bad_machines": ev["bad_machines"],
            "event_start": es,
            "event_end": ee,

            "analysis_start": st,
            "analysis_end": ed,
            "analysis_duration_s": int(dur_s),

            "trend": trend,
            "slope_pct_per_min": float(slope),
            "paper_start_pct": float(y0),
            "paper_end_pct": float(y1),
            "paper_delta": float(y1 - y0),

            "mean_fold": float(mean_fold) if np.isfinite(mean_fold) else np.nan,
            "mean_cut": float(mean_cut) if np.isfinite(mean_cut) else np.nan,
            "speed_score": float(speed_score) if np.isfinite(speed_score) else np.nan,
        })

    df_valid = pd.DataFrame(valid_rows)
    if not df_valid.empty:
        df_valid = df_valid.sort_values(["event_start", "event_id"]).reset_index(drop=True)
        # 去重（同一事件同一分析段）
        df_valid = df_valid.drop_duplicates(
            subset=["event_id", "analysis_start", "analysis_end", "trend"],
            keep="first"
        ).reset_index(drop=True)

    # ---- 输出 ----
    ts_str = start_time.strftime("%Y-%m-%d-%H-%M-%S")
    out_html = os.path.join(output_dir, f"{ts_str}_valid_segments_AE.html")
    out_csv = os.path.join(output_dir, f"{ts_str}_valid_segments_AE.csv")
    (df_valid if not df_valid.empty else pd.DataFrame()).to_csv(out_csv, index=False, encoding="utf-8-sig")

    # ---- Plotly 图 + 表 ----
    fig = make_trend_figure(raw_map_for_plot)
    plot_div = fig.to_html(full_html=False, include_plotlyjs=True)
    table_html = build_table_html(df_valid, f"有效样本表（共 {len(df_valid)} 条）", open_default=True)

    style = """
    <style>
      body { font-family: -apple-system,BlinkMacSystemFont,"Segoe UI",Roboto,"Helvetica Neue",Arial; margin:16px; }
      .tbl { border-collapse: collapse; width: 100%; font-size: 12px; }
      .tbl th, .tbl td { border: 1px solid #eee; padding: 6px 8px; }
      .tbl th { background: #fafafa; position: sticky; top: 0; }
      details { margin: 12px 0; }
      details > summary {
        cursor: pointer; font-size: 14px; padding: 6px 8px;
        background: #f6f6f6; border: 1px solid #e0e0e0; border-radius: 4px; user-select:none;
      }
      details[open] > summary { background: #eaf3ff; border-color:#c7dcff; }
      .click-row { cursor: pointer; }
      .click-row:hover { background: #fff7e6; }
      .click-row.selected { background:#eaf3ff !important; outline:2px solid #c7dcff; outline-offset:-2px; }
      .btn { padding:6px 10px; border:1px solid #ddd; background:#fafafa; border-radius:6px; cursor:pointer; }
      .btn:hover { background:#f0f0f0; }
      .hint { color:#666; font-size:12px; line-height:1.45; }
      code { background:#f6f6f6; padding:2px 4px; border-radius:4px; }
    </style>
    """

    script_js = f"""
    <script>
      function _getPlotDiv() {{
        return document.querySelector('.plotly-graph-div');
      }}

      function _padIso(isoStr, deltaSeconds) {{
        const d = new Date(isoStr);
        const d2 = new Date(d.getTime() + deltaSeconds * 1000);
        const yyyy = d2.getFullYear();
        const MM = String(d2.getMonth()+1).padStart(2,'0');
        const dd = String(d2.getDate()).padStart(2,'0');
        const HH = String(d2.getHours()).padStart(2,'0');
        const mm = String(d2.getMinutes()).padStart(2,'0');
        const ss = String(d2.getSeconds()).padStart(2,'0');
        return `${{yyyy}}-${{MM}}-${{dd}}T${{HH}}:${{mm}}:${{ss}}`;
      }}

      function _clearSelectedRows() {{
        document.querySelectorAll('tr.click-row.selected').forEach(tr => tr.classList.remove('selected'));
      }}

      function _drawLine(div, x0, x1, y0, y1) {{
        if (!x0 || !x1 || y0 === null || y1 === null || !isFinite(y0) || !isFinite(y1)) {{
          Plotly.relayout(div, {{ 'shapes': [] }});
          return;
        }}
        const shape = {{
          type: 'line',
          xref: 'x', yref: 'y',
          x0: x0, y0: y0,
          x1: x1, y1: y1,
          line: {{ width: 2, dash: 'dash', color: 'black' }}
        }};
        Plotly.relayout(div, {{ 'shapes': [shape] }});
      }}

      function zoomAndDraw(eventStartIso, eventEndIso, segStartIso, segEndIso, y0, y1, rowEl) {{
        _clearSelectedRows();
        if (rowEl) rowEl.classList.add('selected');

        const div = _getPlotDiv();
        if (!div || typeof Plotly === 'undefined') {{
          alert('Plotly 未加载或找不到图表 div');
          return;
        }}

        const pad = {int(ZOOM_PADDING_SECONDS)};
        const st2 = _padIso(eventStartIso, -pad);
        const ed2 = _padIso(eventEndIso, +pad);

        Plotly.relayout(div, {{
          'xaxis.autorange': false,
          'xaxis.range': [st2, ed2]
        }}).then(function() {{
          _drawLine(div, segStartIso, segEndIso, y0, y1);
          div.scrollIntoView({{ behavior: 'smooth', block: 'start' }});
        }});
      }}

      function resetZoom() {{
        const div = _getPlotDiv();
        if (!div || typeof Plotly === 'undefined') return;
        Plotly.relayout(div, {{ 'xaxis.autorange': true, 'shapes': [] }});
        _clearSelectedRows();
        div.scrollIntoView({{ behavior: 'smooth', block: 'start' }});
      }}
    </script>
    """

    full_html = f"""
    <html>
      <head>
        <meta charset="utf-8"/>
        <title>小包机事件对存纸率影响（A–E有效样本）</title>
        {style}
        {script_js}
      </head>
      <body>
        <h2>小包机事件对存纸率影响（A–E有效样本）</h2>
        <div class="hint">
          CSV：<code>{os.path.basename(out_csv)}</code><br/>
          点击表格行：缩放到事件段，并用黑色虚线画出该条分析段（paper_start→paper_end）。
        </div>

        {plot_div}
        {table_html}
      </body>
    </html>
    """

    with open(out_html, "w", encoding="utf-8") as f:
        f.write(full_html)

    print(f"\n✅ HTML 报告: {out_html}")
    print(f"✅ 有效样本 CSV: {out_csv}")
    webbrowser.open(Path(out_html).absolute().as_uri())


if __name__ == "__main__":
    main()