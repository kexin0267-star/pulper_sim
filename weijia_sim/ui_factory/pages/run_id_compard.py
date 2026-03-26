
# -*- coding: utf-8 -*-
from __future__ import annotations
import time
import json as _json
from pathlib import Path
from typing import Dict, List, Optional, Tuple

import numpy as np
import pandas as pd
import streamlit as st
import plotly.express as px
import plotly.graph_objects as go
import streamlit.components.v1 as components

from weijia_sim.common.paths import WEIJIA_BASE_DIR
from weijia_sim.ui_factory.pages.app_generate_scenario import save_path

# ==========================================================
# 路径（与你现在并行 MonteCarlo 输出逻辑一致）
#   <WEIJIA_BASE_DIR>/montecarlo/<scenario>/<run_id>/
# ==========================================================
MONTECARLO_ROOT = Path(WEIJIA_BASE_DIR) / "montecarlo"
MONTECARLO_ROOT.mkdir(parents=True, exist_ok=True)

# JSON 输入目录（Generator 输出目录）（Generator目录）
INPUT_DIR = Path(save_path)

# IOT 数据目录（真实数据HTML）（IOT目录）
IOT_HTML_DIR = Path(WEIJIA_BASE_DIR) / "iot_data"


def _install_page_focus_rerun():
    """
    当用户切回这个页面/标签页时，自动触发一次 rerun。
    防抖，避免死循环刷新。
    """
    components.html(
        """
        <script>
        (function () {
            const KEY = "__run_compare_last_focus_reload_ts__";
            const MIN_GAP_MS = 1200;

            function triggerReload() {
                try {
                    const now = Date.now();
                    const last = Number(sessionStorage.getItem(KEY) || "0");
                    if (now - last < MIN_GAP_MS) return;
                    sessionStorage.setItem(KEY, String(now));

                    const url = new URL(window.parent.location.href);
                    url.searchParams.set("_page_focus_reload", String(now));
                    window.parent.location.href = url.toString();
                } catch (e) {
                    console.log("focus reload failed", e);
                }
            }

            document.addEventListener("visibilitychange", function () {
                if (document.visibilityState === "visible") {
                    triggerReload();
                }
            });

            window.addEventListener("focus", triggerReload);
            window.addEventListener("pageshow", triggerReload);
        })();
        </script>
        """,
        height=0,
    )

# ==========================
# 导入仿真入口（并行）
# ==========================
def _load_sim_apis():
    """
    需要你现在这个 sim_manager.py 里暴露：
      - load_scenario
      - run_montecarlo_parallel_for_scenario
      - _collect_run_ids_from_event_manager
    """
    try:
        from weijia_sim.common.config_loader import load_scenario
        from weijia_sim.sim_factory.sim_manager import (
            run_montecarlo_parallel_for_scenario,
            _collect_run_ids_from_event_manager,
        )
        return load_scenario, run_montecarlo_parallel_for_scenario, _collect_run_ids_from_event_manager
    except Exception as e:
        st.error(f"❌ 无法导入仿真模块: {e}")
        return None, None, None


# ==========================
# 文件稳定性/mtime helpers（防止写入中读到旧/半截）
# ==========================
def _stable_mtime(path: Path, wait_s: float = 0.15) -> float:
    """
    取一个“更稳定”的 mtime：短暂等待后再取一次。（避免文件正在写入）
    """
    try:
        m1 = path.stat().st_mtime
    except Exception:
        return 0.0
    time.sleep(wait_s)
    try:
        m2 = path.stat().st_mtime
    except Exception:
        return m1
    return m2


# ==========================
# CSV helpers（注意：缓存 key 增加 mtime）
# ==========================
@st.cache_data(show_spinner=False)
def _load_csv(path: Path, mtime: float) -> pd.DataFrame:
    """
    读 CSV（缓存随 mtime 变化）（缓存随文件变）
    """
    df = pd.read_csv(path)

    # time 列兼容（时间列兼容）
    if "time" not in df.columns:
        for cand in ["simtime", "timestamp", "t"]:
            if cand in df.columns:
                df = df.rename(columns={cand: "time"})
                break

    # fill_ratio 列兼容（充满率列兼容）
    if "fill_ratio" not in df.columns:
        for cand in ["ratio", "full_ratio", "fill", "fillRate", "fillrate"]:
            if cand in df.columns:
                df = df.rename(columns={cand: "fill_ratio"})
                break

    return df


def _dedup_monitor_rows(df: pd.DataFrame) -> pd.DataFrame:
    """
    去重策略（业务语义）（业务去重）
    """
    preferred_keys = ["time", "action", "upper_level", "upper_cap", "fill_ratio", "status"]
    keys = [c for c in preferred_keys if c in df.columns]
    if not keys:
        return df
    return df.drop_duplicates(subset=keys, keep="first")


def _paginate_df(df: pd.DataFrame, page: int, page_size: int) -> pd.DataFrame:
    if df.empty:
        return df
    page = max(1, int(page))
    page_size = max(1, int(page_size))
    start = (page - 1) * page_size
    end = start + page_size
    return df.iloc[start:end]


def _value_at_time_numeric(df: pd.DataFrame, t: float) -> Tuple[Optional[float], Optional[float]]:
    """
    数值 time：返回最接近 t 的 (actual_time, fill_ratio)（取最近时间点）
    """
    if df.empty or "time" not in df.columns or "fill_ratio" not in df.columns:
        return None, None
    idx = (df["time"] - t).abs().idxmin()
    row = df.loc[idx]
    return float(row["time"]), float(row["fill_ratio"])


# ==========================
# 磁盘扫描 helpers
# ==========================
def _scan_montecarlo() -> Dict[str, Dict[str, Path]]:
    """
    return:
      { scenario: { run_id: run_dir_path } }
    """
    result: Dict[str, Dict[str, Path]] = {}
    if not MONTECARLO_ROOT.exists():
        return result

    for scen_dir in sorted(MONTECARLO_ROOT.iterdir()):
        if not scen_dir.is_dir():
            continue
        run_map: Dict[str, Path] = {}
        for run_dir in sorted(scen_dir.iterdir()):
            if run_dir.is_dir():
                run_map[run_dir.name] = run_dir
        if run_map:
            result[scen_dir.name] = run_map
    return result


def _list_fill_csvs(run_dir: Path) -> List[Path]:
    return sorted(run_dir.glob("monitor__*_fill_ratio.csv"))


# ==========================
# 事件表（event_source）读取 helpers（缓存随 mtime 变化）
# ==========================
def _find_event_csv_from_json(scenario_id: str) -> Optional[Path]:
    """
    从场景 json 中读取 event_source.file，返回对应 CSV 的完整路径。（从配置找事件表）
    """
    json_path = INPUT_DIR / f"{scenario_id}.json"
    if not json_path.exists():
        return None

    try:
        cfg = _json.loads(json_path.read_text(encoding="utf-8"))
    except Exception:
        return None

    event_file = (cfg.get("event_source", {}) or {}).get("file", "")
    if not event_file:
        return None

    # 1) 相对 json 所在目录（优先）（相对路径）
    cand1 = json_path.parent / event_file
    if cand1.exists():
        return cand1

    # 2) 相对 WEIJIA_BASE_DIR（项目根）（根目录）
    cand2 = Path(WEIJIA_BASE_DIR) / event_file
    if cand2.exists():
        return cand2

    # 3) 相对 INPUT_DIR（生成目录）（生成目录）
    cand3 = INPUT_DIR / event_file
    if cand3.exists():
        return cand3

    return None


def _load_event_table(event_csv: Path, mtime: float) -> pd.DataFrame:
    """
    读取 event_source CSV，并解析 params（JSON字符串）里的 interval。（解析事件表）
    """
    df = pd.read_csv(event_csv)
    df.columns = [str(c).strip() for c in df.columns]

    # 解析 params（可能是 JSON 字符串）（解析params）
    if "params" in df.columns:

        def _parse_params(x):
            if pd.isna(x):
                return {}
            s = str(x).strip()
            if not s:
                return {}
            try:
                return _json.loads(s)
            except Exception:
                return {}

        params_obj = df["params"].apply(_parse_params)
        df["interval"] = params_obj.apply(lambda d: d.get("interval", None))

    # 数值列转一下（数值化）
    for col in ["start", "end"]:
        if col in df.columns:
            df[col] = pd.to_numeric(df[col], errors="coerce")

    return df


def _events_for_run_ids(df_events: pd.DataFrame, run_ids: List[str]) -> pd.DataFrame:
    """
    过滤出指定 run_id 的事件记录（过滤run）
    """
    if df_events is None or df_events.empty or "run_id" not in df_events.columns:
        return df_events

    f = df_events[df_events["run_id"].astype(str).isin(set(map(str, run_ids)))].copy()
    sort_cols = [c for c in ["run_id", "device_id", "start"] if c in f.columns]
    if sort_cols:
        f = f.sort_values(sort_cols)
    return f


def _filter_events_by_window(df_ev: pd.DataFrame, t_start: float, t_end: float) -> pd.DataFrame:
    """
    仅保留与 [a,b] 有交集的事件：start <= b and end >= a（窗口过滤）
    """
    if df_ev is None or df_ev.empty:
        return df_ev
    if not {"start", "end"}.issubset(df_ev.columns):
        return df_ev

    a = float(min(t_start, t_end))
    b = float(max(t_start, t_end))
    return df_ev[(df_ev["start"] <= b) & (df_ev["end"] >= a)].copy()


def _summarize_run_params(df_ev: pd.DataFrame):
    out = {}
    if df_ev is None or df_ev.empty or "run_id" not in df_ev.columns:
        return out

    for rid in sorted(df_ev["run_id"].astype(str).unique().tolist()):
        sub = df_ev[df_ev["run_id"].astype(str) == rid].copy()
        interval_val = None
        device_val = None

        if "interval" in sub.columns:
            pick = sub
            if "event_type" in sub.columns:
                pick = pick[pick["event_type"].astype(str) == "rate_change"]
                if "device_id" in pick.columns and not pick.empty:
                    pick2 = pick[pick["device_id"].astype(str) == "all"]
                    if not pick2.empty:
                        pick = pick2

            if not pick.empty:
                pick = pick[pick["interval"].notna()]
                if not pick.empty:
                    interval_val = float(pick.iloc[0]["interval"])
                    if "device_id" in pick.columns and pd.notna(pick.iloc[0]["device_id"]):
                        device_val = str(pick.iloc[0]["device_id"])

            if interval_val is None:
                sub2 = sub[sub["interval"].notna()]
                if not sub2.empty:
                    interval_val = float(sub2.iloc[0]["interval"])
                    if "device_id" in sub2.columns and pd.notna(sub2.iloc[0]["device_id"]):
                        device_val = str(sub2.iloc[0]["device_id"])

        out[str(rid)] = {"interval": interval_val, "device_id": device_val}

    return out


# ==========================
# IOT HTML helpers（Plotly HTML提取）（缓存随 mtime 变化）
# ==========================
def _scan_iot_html_files() -> List[Path]:
    """扫描 iot_data 下所有 html（扫描HTML）"""
    if not IOT_HTML_DIR.exists():
        return []
    return sorted(IOT_HTML_DIR.glob("*.html"))


def _render_html_file(html_path: Path, height: int = 650):
    """把 html 文件嵌入到 Streamlit（嵌入HTML）"""
    try:
        html_str = html_path.read_text(encoding="utf-8", errors="ignore")
    except Exception:
        html_str = html_path.read_text(errors="ignore")
    components.html(html_str, height=height, scrolling=True)


def _extract_balanced(s: str, start: int, open_ch: str, close_ch: str) -> Tuple[Optional[str], Optional[int]]:
    """
    从 s[start] 开始（要求 s[start]==open_ch），提取成对括号的完整片段。
    返回 (片段, 结束位置的下一个 index)
    """
    if start < 0 or start >= len(s) or s[start] != open_ch:
        return None, None
    depth = 0
    i = start
    in_str = False
    esc = False
    while i < len(s):
        ch = s[i]
        if in_str:
            if esc:
                esc = False
            elif ch == "\\":
                esc = True
            elif ch == '"':
                in_str = False
        else:
            if ch == '"':
                in_str = True
            elif ch == open_ch:
                depth += 1
            elif ch == close_ch:
                depth -= 1
                if depth == 0:
                    return s[start:i + 1], i + 1
        i += 1
    return None, None


def _extract_time_fill_from_plotly_html(html_path: Path, mtime: float) -> Tuple[pd.DataFrame, List[str]]:
    """
    从 Plotly 导出的 HTML 中解析出 time(x) 和 fill_ratio(y)。
    返回：
      df: columns = [time(datetime), fill_ratio(float), trace(str)]
      trace_names: trace 名列表
    """
    txt = html_path.read_text(encoding="utf-8", errors="ignore")

    # 找 Plotly.newPlot(
    k = txt.find("Plotly.newPlot")
    if k < 0:
        return pd.DataFrame(), []

    # 找 data 参数：一般是 newPlot("div", [ ... ], { ... })
    b = txt.find("[", k)
    if b < 0:
        return pd.DataFrame(), []

    data_str, _ = _extract_balanced(txt, b, "[", "]")
    if not data_str:
        return pd.DataFrame(), []

    # 兜底替换 JS 里的 NaN/Infinity（否则 json.loads 会炸）
    safe = data_str.replace("NaN", "null").replace("Infinity", "null").replace("-Infinity", "null")

    try:
        data_obj = _json.loads(safe)
    except Exception:
        return pd.DataFrame(), []

    rows = []
    trace_names = []
    for tr in data_obj:
        if not isinstance(tr, dict):
            continue
        x = tr.get("x", None)
        y = tr.get("y", None)
        name = str(tr.get("name", "trace"))
        if x is None or y is None:
            continue
        trace_names.append(name)

        try:
            tt = pd.to_datetime(pd.Series(x), errors="coerce")
            yy = pd.to_numeric(pd.Series(y), errors="coerce")
        except Exception:
            continue

        df_one = pd.DataFrame({"time": tt, "fill_ratio": yy})
        df_one["trace"] = name
        df_one = df_one.dropna(subset=["time", "fill_ratio"])
        rows.append(df_one)

    if not rows:
        return pd.DataFrame(), []

    df = pd.concat(rows, ignore_index=True).sort_values("time")
    trace_names = sorted(list(set(trace_names)))
    return df, trace_names


def _calc_rate_pct_per_min(f1: float, f2: float, dt_seconds: float) -> Optional[float]:
    """
    变化率：((f2-f1)/Δt_min)*100 （%/min）
    """
    if dt_seconds <= 0:
        return None
    dt_min = dt_seconds / 60.0
    return ((f2 - f1) / dt_min) * 100.0


def _fit_linear_rate_pct_per_min(
    s: pd.Series,
    t_start: float,
    t_end: float,
    min_points: int = 5,
) -> Tuple[Optional[float], Optional[float], Optional[float], Optional[int], Optional[float]]:
    """
    对选中时间段内的 (time, fill_ratio) 做直线拟合：
      fill_ratio = slope*time + intercept
    返回：
      fit_rate_pct_per_min, slope_per_sec, r2, n_points, intercept
    """
    if s is None or s.empty:
        return None, None, None, None, None

    a = float(min(t_start, t_end))
    b = float(max(t_start, t_end))

    try:
        dfw = s.loc[(s.index >= a) & (s.index <= b)]
    except Exception:
        dfw = s.copy()

    dfw = dfw.dropna()
    n = int(len(dfw))
    if n < int(min_points):
        return None, None, None, n, None

    x = dfw.index.to_numpy(dtype=float)
    y = dfw.to_numpy(dtype=float)

    slope, intercept = np.polyfit(x, y, 1)

    y_hat = slope * x + intercept
    ss_res = float(np.sum((y - y_hat) ** 2))
    ss_tot = float(np.sum((y - float(np.mean(y))) ** 2))
    r2 = None if ss_tot <= 1e-12 else (1.0 - ss_res / ss_tot)

    fit_rate_pct_per_min = float(slope) * 60.0 * 100.0
    return fit_rate_pct_per_min, float(slope), (None if r2 is None else float(r2)), n, float(intercept)


# ==========================================================
# UI
# ==========================================================
st.set_page_config(page_title="MonteCarlo Fill Ratio Monitor", layout="wide")
_install_page_focus_rerun()


tab_sim, tab_fill = st.tabs(["▶️ 仿真运行（并行 MonteCarlo）", "🏭 满仓监控（磁盘读取）"])


# ==========================================================
# Tab 1: 仿真运行（并行）——只改这里：支持多场景批量运行
# ==========================================================
with tab_sim:
    st.header("▶️ 仿真运行（并行 MonteCarlo：支持多场景批量运行）")

    if not INPUT_DIR.exists():
        st.error(f"JSON 目录不存在：{INPUT_DIR}")
        st.stop()

    json_files = sorted(INPUT_DIR.glob("*.json"))
    if not json_files:
        st.info(f"在 {INPUT_DIR} 没找到 .json。请先在 Generator 生成 JSON。")
        st.stop()

    c1, c2 = st.columns([3, 1])
    with c1:
        picked_jsons = st.multiselect(
            "选择 JSON（可多选场景配置文件）",
            options=json_files,
            default=json_files[:1],
            format_func=lambda p: p.name,
        )
    with c2:
        st.metric("JSON 数量", len(json_files))

    if not picked_jsons:
        st.info("请至少选择一个 JSON 场景文件。")
        st.stop()

    scenario_ids = [p.stem for p in picked_jsons]
    st.caption("输出目录（输出位置）:")
    for sid in scenario_ids:
        st.write(f"- {MONTECARLO_ROOT}/{sid}/<run_id>/")

    st.subheader("运行参数（运行设置）")
    p1, p2, p3, p4, p5 = st.columns([1, 1, 1, 1, 1])

    with p1:
        max_workers = st.number_input("并行进程数 max_workers（并行数）", 1, 64, 10, 1)
    with p2:
        override_until = st.number_input(
            "覆盖 until（覆盖仿真时长）",
            value=0.0,
            help="0 表示不用覆盖；>0 表示强制把 meta.sim_time.until 改成这个值。",
        )
    with p3:
        enable_console_log = st.toggle("子进程打印日志（会很乱）（日志）", value=False)
    with p4:
        dry_run = st.toggle("只解析 run_id（不运行）（仅解析）", value=False)
    with p5:
        output_others = st.toggle(
            "输出其他监控文件（output_others）",
            value=False,
            help="True 时会保存所有监控对象，不仅是 fill_ratio"
        )

    run_btn = st.button("🔥 开始并行仿真（多场景批量运行）（开始）", type="primary", use_container_width=True)

    if run_btn:
        load_scenario, run_montecarlo_parallel_for_scenario, collect_run_ids = _load_sim_apis()
        if load_scenario is None:
            st.stop()

        st.subheader("场景摘要（run_id 预览）")
        scenario_run_map: Dict[str, List[str]] = {}

        for scenario_id in scenario_ids:
            try:
                scfg = load_scenario(scenario_id)
                try:
                    run_ids = collect_run_ids(scfg)
                except Exception:
                    run_ids = ["r001"]
                scenario_run_map[scenario_id] = list(map(str, run_ids))
            except Exception as e:
                scenario_run_map[scenario_id] = []
                st.warning(f"场景 {scenario_id} 加载失败：{e}")

        for scenario_id in scenario_ids:
            run_ids = scenario_run_map.get(scenario_id, [])
            if run_ids:
                st.write(f"- {scenario_id}: {', '.join(run_ids)}")
            else:
                st.write(f"- {scenario_id}: 无法解析 run_id")

        st.subheader("📄 event_source 参数摘要（按场景）")
        for scenario_id in scenario_ids:
            ev_csv = _find_event_csv_from_json(scenario_id)
            if ev_csv is None:
                st.warning(f"{scenario_id}: 未找到 event_source CSV")
                continue

            try:
                ev_all = _load_event_table(ev_csv, _stable_mtime(ev_csv))
                run_ids = scenario_run_map.get(scenario_id, [])
                ev_cur = _events_for_run_ids(ev_all, run_ids)
                run_params = _summarize_run_params(ev_cur)

                with st.expander(f"{scenario_id} | run_id 参数摘要", expanded=False):
                    if run_ids:
                        for rid in run_ids:
                            info = run_params.get(str(rid), {})
                            st.write(f"- {rid}: device={info.get('device_id')}, interval={info.get('interval', None)}")
                    else:
                        st.write("无可显示 run_id")
            except Exception as e:
                st.warning(f"{scenario_id}: 读取 event_source 失败：{e}")

        if dry_run:
            st.success("✅ dry-run：已解析所选场景的 run_id（仅解析，不执行）")
            st.stop()

        st.subheader("运行状态（运行进度）")
        status_box = st.empty()
        status_box.info("正在启动多场景并行任务...（场景之间串行，场景内部 run 并行）")

        all_results = []
        summary_records = []
        t_all = time.time()

        # 场景之间串行；每个场景内部 run 仍由 sim_manager 并行
        for idx, scenario_id in enumerate(scenario_ids, start=1):
            status_box.info(f"正在运行第 {idx}/{len(scenario_ids)} 个场景：{scenario_id}")

            t_one = time.time()
            try:
                results = run_montecarlo_parallel_for_scenario(
                    scenario_id,
                    until=(float(override_until) if override_until > 0 else None),
                    out_base_dir=str(MONTECARLO_ROOT),
                    max_workers=int(max_workers),
                    enable_console_log=bool(enable_console_log),
                    output_others=bool(output_others),
                )
                elapsed_one = time.time() - t_one

                ok_n = sum(1 for r in results if r.get("ok"))
                fail_n = len(results) - ok_n

                for r in results:
                    rr = dict(r)
                    rr["scenario"] = scenario_id
                    all_results.append(rr)

                summary_records.append(
                    {
                        "scenario": scenario_id,
                        "run_count": len(results),
                        "ok_count": ok_n,
                        "fail_count": fail_n,
                        "elapsed": elapsed_one,
                    }
                )

            except Exception as e:
                elapsed_one = time.time() - t_one
                summary_records.append(
                    {
                        "scenario": scenario_id,
                        "run_count": 0,
                        "ok_count": 0,
                        "fail_count": 1,
                        "elapsed": elapsed_one,
                    }
                )
                all_results.append(
                    {
                        "scenario": scenario_id,
                        "run_id": None,
                        "ok": False,
                        "out_dir": None,
                        "sim_elapsed": None,
                        "elapsed": elapsed_one,
                        "error": str(e),
                    }
                )

        elapsed_all = time.time() - t_all
        status_box.empty()

        total_ok = sum(1 for r in all_results if r.get("ok"))
        total_fail = len(all_results) - total_ok

        if total_fail == 0:
            st.success(f"🎉 全部完成：成功 {total_ok}/{len(all_results)}（总耗时 {elapsed_all:.2f}s）")
        else:
            st.warning(f"⚠️ 批量运行完成：成功 {total_ok}，失败 {total_fail}（总耗时 {elapsed_all:.2f}s）")

        st.subheader("场景汇总（按场景统计）")
        df_summary = pd.DataFrame(summary_records)
        if not df_summary.empty:
            st.dataframe(df_summary, use_container_width=True, hide_index=True)

        st.subheader("详细结果（所有场景所有 run）")
        df_res = pd.DataFrame(all_results)
        show_cols = [c for c in ["scenario", "run_id", "ok", "out_dir", "sim_elapsed", "elapsed", "error"] if c in df_res.columns]
        st.dataframe(df_res[show_cols], use_container_width=True, height=420)

        fails = [r for r in all_results if not r.get("ok")]
        if fails:
            st.subheader("失败详情（错误日志）")
            for r in fails:
                scen = r.get("scenario", "unknown")
                rid = r.get("run_id", "unknown")
                with st.expander(f"❌ {scen}/{rid} 失败原因（展开查看）（错误）", expanded=False):
                    st.code(r.get("error", ""), language="text")

        st.caption("完成后请切换到『满仓监控』页，从磁盘读取结果（读取输出目录）。")


# ==========================================================
# Tab 2: 满仓监控（从磁盘读取）——保持你原来的逻辑，不做跨场景改动
# ==========================================================
with tab_fill:
    st.header("🏭 满仓监控（从磁盘读取 MonteCarlo 输出）")

    monte_map = _scan_montecarlo()
    if not monte_map:
        st.info("未发现 montecarlo 输出目录。请先在『仿真运行』跑一次。")
        st.stop()

    mode = st.radio("查看模式（选择模式）", ["单 run 查看", "同场景多 run 对比"], horizontal=True)

    # -----------------------
    # 单 run 查看
    # -----------------------
    if mode == "单 run 查看":
        a, b = st.columns([2, 2])
        with a:
            scen = st.selectbox("选择场景（scenario）", options=list(monte_map.keys()))
        with b:
            rid = st.selectbox("选择 run_id（例如 r001）（选择run）", options=list(monte_map[scen].keys()))

        run_dir = monte_map[scen][rid]
        csv_files = _list_fill_csvs(run_dir)
        if not csv_files:
            st.warning(f"该目录无 fill_ratio CSV：{run_dir}")
            st.stop()

        # 默认选择 outer_1
        default_idx = 0
        for i, p in enumerate(csv_files):
            if p.name == "monitor__outer_1_fill_ratio.csv":
                default_idx = i
                break

        picked = st.selectbox(
            "选择设备 CSV（选择监控文件）",
            options=csv_files,
            index=default_idx,
            format_func=lambda p: p.name,
        )

        df_raw = _load_csv(picked, _stable_mtime(picked))
        if not {"time", "action", "fill_ratio"}.issubset(df_raw.columns):
            st.error(f"CSV 缺关键列，需要 time/action/fill_ratio，实际列：{list(df_raw.columns)}")
            st.stop()

        st.caption(f"来源（来源路径）: {scen}/{rid} | {picked.name} | {run_dir}")

        c1, c2 = st.columns([1, 1])
        with c1:
            remove_dup = st.toggle("业务去重（去重）", value=True)
        with c2:
            group_by_action = st.toggle("按 action 分线（分线显示）", value=False)

        df = _dedup_monitor_rows(df_raw) if remove_dup else df_raw

        st.subheader("Plot（曲线）")
        if group_by_action:
            fig = px.line(df.assign(action=lambda x: x["action"].astype(str)), x="time", y="fill_ratio", color="action")
        else:
            tmp = df.groupby("time", as_index=False)["fill_ratio"].mean()
            fig = px.line(tmp, x="time", y="fill_ratio")

        fig.update_layout(
            title={"text": f"{scen}/{rid} | {picked.name}", "x": 0.5, "xanchor": "center"},
            xaxis_title="仿真时间",
            yaxis_title="充满率",
            margin=dict(t=80),
        )
        st.plotly_chart(fig, use_container_width=True)

        st.subheader("📌 Snapshot（定点指标）")
        t1, t2 = 300, 500
        time_1, fr_1 = _value_at_time_numeric(df, t1)
        time_2, fr_2 = _value_at_time_numeric(df, t2)
        if fr_1 is not None and fr_2 is not None:
            rate = _calc_rate_pct_per_min(fr_1, fr_2, dt_seconds=float(time_2 - time_1))
            m1, m2, m3 = st.columns(3)
            m1.metric(f"Fill@{t1}", f"{fr_1:.4f}", f"t={time_1:.1f}")
            m2.metric(f"Fill@{t2}", f"{fr_2:.4f}", f"t={time_2:.1f}")
            m3.metric("Rate", (f"{rate:+.3f} %/min" if rate is not None else "时间无效"))
        else:
            st.info("数据不足，无法计算定点指标。")

        st.subheader("Table（表格）")
        p1, p2, p3 = st.columns([0.25, 0.25, 0.5])
        with p1:
            page_size = st.number_input("page size（每页行数）", 10, 5000, 200, 10)
        with p2:
            max_page = max(1, (len(df) + int(page_size) - 1) // int(page_size))
            page = st.number_input("page（页码）", 1, max_page, 1, 1)
        with p3:
            st.download_button(
                "下载 CSV（下载）",
                df.to_csv(index=False).encode("utf-8"),
                file_name=f"{scen}__{rid}__{picked.name}",
                mime="text/csv",
                use_container_width=True,
            )
        st.dataframe(_paginate_df(df, int(page), int(page_size)), use_container_width=True, height=520)

    # -----------------------
    # 同场景多 run 对比（保持原样）
    # -----------------------
    elif mode == "同场景多 run 对比":
        scen = st.selectbox("选择场景（scenario）（选择场景）", options=list(monte_map.keys()))
        run_ids = list(monte_map[scen].keys())

        picked_runs = st.multiselect(
            "选择 run_id（至少两个）（选择对比的 run）",
            options=run_ids,
            default=run_ids[:2] if len(run_ids) >= 2 else run_ids,
        )
        if len(picked_runs) < 2:
            st.info("请至少选两个 run_id。")
            st.stop()

        # 找共同设备文件（同名 CSV）（找共同文件）
        file_sets = []
        for rid in picked_runs:
            files = {p.name for p in _list_fill_csvs(monte_map[scen][rid])}
            file_sets.append(files)
        common_files = sorted(set.intersection(*file_sets)) if file_sets else []

        if not common_files:
            st.warning("这些 run 没有共同 fill_ratio CSV（无法对比）。")
            st.stop()

        DEFAULT_DEVICE_CSV = "monitor__outer_1_fill_ratio.csv"
        default_idx = common_files.index(DEFAULT_DEVICE_CSV) if DEFAULT_DEVICE_CSV in common_files else 0

        device_file = st.selectbox(
            "选择设备 CSV（同名文件）（选择对比设备）",
            options=common_files,
            index=default_idx,
        )

        legend_show_rate = st.toggle("图例显示变化率（legend显示rate）（显示）", value=True)

        # 读所有 run，收集时间范围（读取并确定时间范围）
        series_map: Dict[str, pd.Series] = {}
        min_t, max_t = None, None

        for rid in picked_runs:
            p = monte_map[scen][rid] / device_file
            df0 = _load_csv(p, _stable_mtime(p))

            s = df0.groupby("time", as_index=True)["fill_ratio"].mean().sort_index()
            if s.empty:
                continue

            series_map[str(rid)] = s
            t0 = float(s.index.min())
            t1 = float(s.index.max())
            min_t = t0 if (min_t is None) else min(min_t, t0)
            max_t = t1 if (max_t is None) else max(max_t, t1)

        if not series_map:
            st.warning("读取后全部为空（可能筛选/去重导致无数据）。")
            st.stop()

        # ========= 时间窗口选择（前后） =========
        st.subheader("选择仿真时间窗口（时间选择）")
        c_t1, c_t2, c_t3 = st.columns([1, 1, 1])
        with c_t1:
            t_start = st.number_input("t_start（前时间点）", float(min_t), float(max_t), float(200), 1.0)
        with c_t2:
            t_end = st.number_input("t_end（后时间点）", float(min_t), float(max_t), float(240), 1.0)
        with c_t3:
            if st.button("交换前后（swap）（交换）", use_container_width=True):
                st.session_state["__swap__"] = True

        if st.session_state.get("__swap__", False):
            st.session_state["__swap__"] = False
            t_start, t_end = float(t_end), float(t_start)
            st.rerun()

        # ========= 事件信息（来自 event_source CSV） =========
        ev_csv = _find_event_csv_from_json(scen)
        run_param_map: Dict[str, Dict[str, Optional[float]]] = {}
        df_ev = None

        st.subheader("📄 run_id 事件信息（来自 event_source CSV）（事件信息）")
        if ev_csv is None:
            st.warning("未在场景 JSON 中找到 event_source.file，或找不到对应 CSV 文件。")
        else:
            st.caption(f"事件表路径（事件 CSV）: {ev_csv}")
            try:
                df_ev_all = _load_event_table(ev_csv, _stable_mtime(ev_csv))
                df_ev = _events_for_run_ids(df_ev_all, list(series_map.keys()))
                if df_ev is None or df_ev.empty:
                    st.info("事件表中没有找到本次选择的 run_id 记录。")
                else:
                    run_param_map = _summarize_run_params(df_ev)

                    only_in_window = st.toggle(
                        "仅显示与时间窗口有交集的事件（联动 t_start/t_end）（过滤）",
                        value=True
                    )
                    view_ev = _filter_events_by_window(df_ev, float(t_start), float(t_end)) if only_in_window else df_ev

                    show_cols = [c for c in
                                 ["run_id", "device_id", "start", "end", "event_type", "interval", "note", "params"]
                                 if c in view_ev.columns]

                    with st.expander("展开查看：所有 run_id 的事件", expanded=False):
                        all_rids = sorted(view_ev["run_id"].astype(str).unique().tolist())
                        picked_rids = st.multiselect(
                            "筛选 run_id（不选=全部）（筛选）",
                            options=all_rids,
                            default=all_rids
                        )
                        show_df = view_ev[view_ev["run_id"].astype(str).isin(set(picked_rids))].copy()

                        sort_cols = [c for c in ["run_id", "device_id", "start"] if c in show_df.columns]
                        if sort_cols:
                            show_df = show_df.sort_values(sort_cols)

                        st.dataframe(show_df[show_cols], use_container_width=True, hide_index=True)

            except Exception as e:
                st.error(f"读取事件表失败: {type(e).__name__}: {e}")

        # ========= 计算每个 run 的变化率（%/min） =========
        use_linear_fit = st.toggle("用直线拟合计算变化率（更稳）（拟合）", value=True)
        min_fit_points = st.number_input("拟合最少点数（太少不拟合）（点数）", 3, 200, 8, 1)

        records = []
        for rid, s in series_map.items():
            rid = str(rid)

            # A) 直线拟合（推荐）
            fit_rate, fit_slope, fit_r2, fit_n, fit_intercept = _fit_linear_rate_pct_per_min(
                s, float(t_start), float(t_end), min_points=int(min_fit_points)
            )

            # B) 两点差分（兜底/对照）
            df_tmp = s.reset_index()
            df_tmp.columns = ["time", "fill_ratio"]
            t1_real, f1 = _value_at_time_numeric(df_tmp, float(t_start))
            t2_real, f2 = _value_at_time_numeric(df_tmp, float(t_end))

            diff_rate = None
            if f1 is not None and f2 is not None and t1_real is not None and t2_real is not None:
                dt_sec = float(t2_real - t1_real)
                diff_rate = _calc_rate_pct_per_min(float(f1), float(f2), dt_seconds=dt_sec)

            # interval
            interval_val = None
            if run_param_map:
                info = run_param_map.get(rid, {})
                interval_val = info.get("interval", None)

            # 最终采用哪一个 rate
            final_rate = fit_rate if (use_linear_fit and fit_rate is not None) else diff_rate

            records.append(
                {
                    "run_id": rid,
                    "interval": interval_val,

                    # 最终用于展示的变化率
                    "rate_pct_per_min": final_rate,

                    # 拟合信息（用于检查）
                    "fit_rate_pct_per_min": fit_rate,
                    "fit_slope_per_sec": fit_slope,
                    "fit_intercept": fit_intercept,
                    "fit_r2": fit_r2,
                    "fit_n": fit_n,

                    # 两点信息（保留）
                    "f1": (None if f1 is None else float(f1)),
                    "f2": (None if f2 is None else float(f2)),
                    "t1": (None if t1_real is None else float(t1_real)),
                    "t2": (None if t2_real is None else float(t2_real)),
                    "diff_rate_pct_per_min": diff_rate,
                }
            )

        stat_df = pd.DataFrame(records)

        # ========= 曲线对比（legend显示rate） =========
        st.subheader("存纸率对比（run_id多曲线）")

        cmp_df = pd.DataFrame(series_map).reset_index().rename(columns={"index": "time"})
        long_df = cmp_df.melt(id_vars="time", var_name="run_id", value_name="fill_ratio")
        long_df["run_id"] = long_df["run_id"].astype(str)

        label_map = {}
        for _, r in stat_df.iterrows():
            rid = str(r["run_id"])
            interval_val = r.get("interval", None)
            rate = r.get("rate_pct_per_min", None)
            parts = [rid]
            if legend_show_rate:
                if rate is None:
                    parts.append("rate=NA")
                else:
                    parts.append(f"rate={rate:+.3f} %/min")
            if interval_val is not None:
                parts.append(f"interval={interval_val}")
            label_map[rid] = " | ".join(parts)

        long_df["legend_label"] = long_df["run_id"].map(label_map).fillna(long_df["run_id"])

        run_str = ", ".join(sorted(series_map.keys()))
        title = f"{scen} | {device_file} | runs: {run_str}"

        # ✅ 开关：显示/隐藏拟合直线
        show_fit_line_on_curve = st.toggle("在曲线上叠加拟合直线（显示/隐藏）（拟合线）", value=False)

        fig = px.line(long_df, x="time", y="fill_ratio", color="legend_label", title=title)
        fig.add_vline(x=float(t_start), line_dash="dash")
        fig.add_vline(x=float(t_end), line_dash="dash")

        # ✅ 叠加拟合线段：只画 [t_start, t_end] 这一段
        if show_fit_line_on_curve:
            a = float(min(t_start, t_end))
            b = float(max(t_start, t_end))

            for _, row in stat_df.iterrows():
                rid = str(row["run_id"])
                slope = row.get("fit_slope_per_sec", None)
                intercept = row.get("fit_intercept", None)
                nfit = row.get("fit_n", None)

                if slope is None or intercept is None:
                    continue
                if nfit is None or int(nfit) < int(min_fit_points):
                    continue

                y_a = float(slope) * a + float(intercept)
                y_b = float(slope) * b + float(intercept)

                fig.add_trace(
                    go.Scatter(
                        x=[a, b],
                        y=[y_a, y_b],
                        mode="lines",
                        name=None,
                        line=dict(color="black", dash="dash", width=2),
                        showlegend=False,
                        hoverinfo="skip",
                    )
                )

        fig.update_layout(title={"x": 0.5, "xanchor": "center"}, margin=dict(t=80))
        st.plotly_chart(fig, use_container_width=True)

        # ========= 指标卡（%/min） =========
        st.subheader("每分钟存纸率变化率（%/min）（斜率）")
        st.caption("说明：real_time 为实际取值点（取离你输入时间最近的采样点）（说明）")

        cols = st.columns(min(4, len(stat_df))) if len(stat_df) > 0 else []
        for i, row in stat_df.iterrows():
            rid = str(row["run_id"])
            rate = row["rate_pct_per_min"]
            f1 = row["f1"]
            f2 = row["f2"]
            t1r = row["t1"]
            t2r = row["t2"]
            interval_val = row.get("interval", None)
            suffix = "" if interval_val is None else f" | interval={interval_val}"

            with cols[i % len(cols)]:
                if rate is None or f1 is None or f2 is None or t1r is None or t2r is None:
                    st.metric(label=f"run_id = {rid}{suffix}", value="无数据", delta="")
                else:
                    st.metric(
                        label=f"run_id = {rid}{suffix}",
                        value=f"{rate:+.2f} ",
                        delta=f"{f1 * 100:.2f}% → {f2 * 100:.2f}%",
                    )
                    st.caption(f"time: {t1r:.1f}s → {t2r:.1f}s（Δt={(t2r - t1r)/60.0:.2f} min）")

        # ========= run_id（场景）之间：变化率增量（以上一个 run 为基准）（增量） =========
        st.subheader("变化率增量")
        st.caption("规则：按 run_id 排序后，Δrate(i)=rate(i)-rate(i-1)。（说明）")

        df_ok = stat_df.dropna(subset=["rate_pct_per_min"]).copy()
        if df_ok.empty:
            st.info("没有可用的 rate iot_data，无法计算 Δrate。")
        else:
            df_ok["run_id_str"] = df_ok["run_id"].astype(str)
            df_ok = df_ok.sort_values("run_id_str").reset_index(drop=True)

            df_ok["prev_run_id"] = df_ok["run_id_str"].shift(1)
            df_ok["prev_rate"] = df_ok["rate_pct_per_min"].shift(1)
            df_ok["delta_rate"] = df_ok["rate_pct_per_min"] - df_ok["prev_rate"]

            first_as_zero = st.toggle("第一个 run 的 Δrate 设为 0（否则显示空）（首个）", value=True)
            if first_as_zero:
                df_ok.loc[df_ok.index == 0, "delta_rate"] = 0.0

            show_cols = ["run_id_str", "rate_pct_per_min", "delta_rate"]
            st.dataframe(df_ok[show_cols], use_container_width=True, hide_index=True)

        # ========= 首次满仓时间 =========
        st.subheader("首次满仓时间统计（fill_ratio ≥ 1.0）（满仓时间）")
        show_decimal = st.toggle("显示小数点（显示小数）", value=True)

        full_records = []
        for rid, s in series_map.items():
            mask = s >= 1.0
            if mask.any():
                first_t = float(s.index[mask][0])
                if show_decimal:
                    first_val = f"{first_t:.3f}"
                else:
                    first_val = str(int(round(first_t)))
            else:
                first_val = "无"
            full_records.append({"run_id": str(rid), "首次满仓时间": first_val})

        df_full = pd.DataFrame(full_records)
        st.dataframe(df_full, width="stretch", hide_index=True)

        # ==========================================================
        # IOT 真实数据（HTML）——嵌入显示
        # ==========================================================
        st.subheader("📡 IOT 真实数据（HTML）（真实数据）")

        html_files = _scan_iot_html_files()
        if not html_files:
            st.warning(f"未找到 IOT HTML：{IOT_HTML_DIR}（请确认目录/文件）（提示）")
        else:
            c_i1, c_i2, c_i3, c_i4 = st.columns([2.2, 0.9, 0.9, 1.0])
            with c_i1:
                picked_html = st.selectbox(
                    "选择 IOT HTML 文件（选择真实数据文件）",
                    options=html_files,
                    format_func=lambda p: p.name,
                )
            with c_i2:
                height = st.number_input("展示高度（高度）", 300, 1600, 850, 50)
            with c_i3:
                show_in_expander = st.toggle("折叠显示（折叠）", value=True)

            if picked_html:
                if show_in_expander:
                    with st.expander("展开查看 IOT HTML（展开）", expanded=False):
                        _render_html_file(picked_html, height=int(height))
                else:
                    _render_html_file(picked_html, height=int(height))