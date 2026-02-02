


import time
from pathlib import Path
from typing import Dict, List, Optional

import pandas as pd
import streamlit as st
import plotly.express as px

from weijia_sim.common.paths import WEIJIA_BASE_DIR
from weijia_sim.ui_factory.pages.app_generate_scenario import save_path

# ==========================================================
# 路径（与你现在并行 MonteCarlo 输出逻辑一致）
#   <WEIJIA_BASE_DIR>/montecarlo/<scenario>/<run_id>/
# ==========================================================
MONTECARLO_ROOT = Path(WEIJIA_BASE_DIR) / "montecarlo"
MONTECARLO_ROOT.mkdir(parents=True, exist_ok=True)

# JSON 输入目录（Generator 输出目录）
INPUT_DIR = Path(save_path)


# ==========================
# 导入仿真入口（并行）
# ==========================
def _load_sim_apis():
    """
    需要你现在这个 sim_manager.py 里暴露：
      - load_scenario
      - run_montecarlo_parallel_for_scenario
      - _collect_run_ids_from_event_manager (可选，仅用于展示 run_id 列表)
    """
    try:
        from weijia_sim.common.config_loader import load_scenario
        # 你现在贴的代码里定义的函数
        from weijia_sim.sim_factory.sim_manager import (
            run_montecarlo_parallel_for_scenario,
            _collect_run_ids_from_event_manager,
        )
        return load_scenario, run_montecarlo_parallel_for_scenario, _collect_run_ids_from_event_manager
    except Exception as e:
        st.error(f"❌ 无法导入仿真模块: {e}")
        return None, None, None


# ==========================
# CSV helpers
# ==========================
def _load_csv(path: Path) -> pd.DataFrame:
    df = pd.read_csv(path)

    # time 列兼容
    if "time" not in df.columns:
        for cand in ["simtime", "timestamp", "t"]:
            if cand in df.columns:
                df = df.rename(columns={cand: "time"})
                break

    # fill_ratio 列兼容
    if "fill_ratio" not in df.columns:
        for cand in ["ratio", "full_ratio", "fill", "fillRate"]:
            if cand in df.columns:
                df = df.rename(columns={cand: "fill_ratio"})
                break

    return df


def _dedup_monitor_rows(df: pd.DataFrame) -> pd.DataFrame:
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


def _value_at_time(df: pd.DataFrame, t: float):
    if df.empty:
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
      {
        scenario: { run_id: run_dir_path }
      }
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


# ==========================================================
# UI
# ==========================================================
st.set_page_config(page_title="MonteCarlo Fill Ratio Monitor", layout="wide")

tab_sim, tab_fill = st.tabs(["▶️ 仿真运行（并行 MonteCarlo）", "🏭 满仓监控（磁盘读取）"])


# ==========================================================
# Tab 1: 仿真运行（并行）
# ==========================================================
with tab_sim:
    st.header("▶️ 仿真运行（并行 MonteCarlo：r001/r002… 并行跑）")

    if not INPUT_DIR.exists():
        st.error(f"JSON 目录不存在：{INPUT_DIR}")
        st.stop()

    json_files = sorted(INPUT_DIR.glob("*.json"))
    if not json_files:
        st.info(f"在 {INPUT_DIR} 没找到 .json。请先在 Generator 生成 JSON。")
        st.stop()

    c1, c2 = st.columns([3, 1])
    with c1:
        picked_json = st.selectbox("选择 JSON（选择场景配置文件）", options=json_files, format_func=lambda p: p.name)
    with c2:
        st.metric("JSON 数量", len(json_files))

    scenario_id = picked_json.stem
    st.caption(f"输出目录（输出位置）: {MONTECARLO_ROOT}/{scenario_id}/<run_id>/")

    # 参数
    st.subheader("运行参数（运行设置）")

    p1, p2, p3, p4 = st.columns([1, 1, 1, 1])
    with p1:
        max_workers = st.number_input(
            "并行进程数 max_workers（并行数）",
            min_value=1,
            max_value=64,
            value=4,
            step=1,
        )
    with p2:
        override_until = st.number_input(
            "覆盖 until（覆盖仿真时长）",
            value=0.0,
            help="0 表示不用覆盖；>0 表示强制把 meta.sim_time.until 改成这个值。",
        )
    with p3:
        enable_console_log = st.toggle("子进程打印日志（会很乱）", value=False)
    with p4:
        st.write("")  # 占位
        dry_run = st.toggle("只解析 run_id（不运行）", value=False)

    run_btn = st.button("🔥 开始并行仿真（Start Parallel MC）", type="primary", use_container_width=True)

    if run_btn:
        load_scenario, run_montecarlo_parallel_for_scenario, collect_run_ids = _load_sim_apis()
        if load_scenario is None:
            st.stop()

        # 先解析 run_id 列表（用于展示）
        scfg = load_scenario(scenario_id)
        try:
            run_ids = collect_run_ids(scfg)
        except Exception:
            run_ids = ["r001"]

        st.info(f"本次将运行 run_id（本次 run 列表）: {', '.join(run_ids)}")

        if dry_run:
            st.success("✅ dry-run：已解析 run_id（仅解析，不执行）")
            st.stop()

        # 执行并行 MonteCarlo
        st.subheader("运行状态（运行进度）")
        progress = st.progress(0.0)
        status_box = st.empty()

        # 这里真正执行的是你 sim_manager 里的并行函数，它会返回 results list
        # 每个 result dict: {"run_id","out_dir","elapsed","ok","error",...}
        t_all = time.time()
        status_box.info("正在启动并行任务...（正在开始）")

        results = run_montecarlo_parallel_for_scenario(
            scenario_id,
            until=(float(override_until) if override_until > 0 else None),
            out_base_dir=str(MONTECARLO_ROOT),
            max_workers=int(max_workers),
            enable_console_log=bool(enable_console_log),
        )

        elapsed_all = time.time() - t_all

        # 汇总显示
        ok_n = sum(1 for r in results if r.get("ok"))
        fail_n = len(results) - ok_n

        status_box.empty()
        if fail_n == 0:
            st.success(f"🎉 全部完成：{ok_n}/{len(results)}（总耗时 {elapsed_all:.2f}s）")
        else:
            st.warning(f"⚠️ 部分失败：成功 {ok_n}，失败 {fail_n}（总耗时 {elapsed_all:.2f}s）")

        # 结果表
        df_res = pd.DataFrame(results)
        show_cols = [c for c in ["run_id", "ok", "out_dir", "sim_elapsed", "elapsed", "error"] if c in df_res.columns]
        st.dataframe(df_res[show_cols], use_container_width=True, height=360)

        # 失败详情
        fails = [r for r in results if not r.get("ok")]
        if fails:
            st.subheader("失败详情（错误日志）")
            for r in fails:
                with st.expander(f"❌ {r.get('run_id')} 失败原因（展开查看）", expanded=False):
                    st.code(r.get("error", ""), language="text")

        st.caption("完成后请切换到『满仓监控』页，从磁盘读取结果（读取输出目录）。")


# ==========================================================
# Tab 2: 满仓监控（从磁盘读取）
# ==========================================================
with tab_fill:
    st.header("🏭 满仓监控（从磁盘读取 MonteCarlo 输出）")

    monte_map = _scan_montecarlo()
    if not monte_map:
        st.info("未发现 montecarlo 输出目录。请先在『仿真运行』跑一次。")
        st.stop()

    mode = st.radio(
        "查看模式（选择模式）",
        ["单 run 查看", "同场景多 run 对比"],
        horizontal=True,
    )

    # -----------------------
    # 单 run 查看
    # -----------------------
    if mode == "单 run 查看":
        a, b = st.columns([2, 2])
        with a:
            scen = st.selectbox("选择场景（scenario）", options=list(monte_map.keys()))
        with b:
            rid = st.selectbox("选择 run_id（例如 r001）", options=list(monte_map[scen].keys()))

        run_dir = monte_map[scen][rid]
        csv_files = _list_fill_csvs(run_dir)
        if not csv_files:
            st.warning(f"该目录无 fill_ratio CSV：{run_dir}")
            st.stop()

        default_idx = 0
        for i, p in enumerate(csv_files):
            if p.name == "monitor__outer_1_fill_ratio.csv":
                default_idx = i
                break

        picked = st.selectbox("选择设备 CSV（选择监控文件）", options=csv_files, index=default_idx, format_func=lambda p: p.name)

        df_raw = _load_csv(picked)
        if not {"time", "action", "fill_ratio"}.issubset(df_raw.columns):
            st.error(f"CSV 缺关键列，需要 time/action/fill_ratio，实际列：{list(df_raw.columns)}")
            st.stop()

        st.caption(f"来源（来源路径）: {scen}/{rid} | {picked.name} | {run_dir}")

        # options
        c1, c2 = st.columns([1, 1])
        with c1:
            remove_dup = st.toggle("业务去重（去重）", value=True)
        with c2:
            group_by_action = st.toggle("按 action 分线（分线显示）", value=False)

        df = _dedup_monitor_rows(df_raw) if remove_dup else df_raw

        # plot
        st.subheader("Plot（曲线）")
        if group_by_action:
            fig = px.line(df.assign(action=lambda x: x["action"].astype(str)),
                          x="time", y="fill_ratio", color="action")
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

        # snapshot
        st.subheader("📌 Snapshot（定点指标）")
        t1, t2 = 100, 580
        time_1, fr_1 = _value_at_time(df, t1)
        time_2, fr_2 = _value_at_time(df, t2)
        if fr_1 is not None and fr_2 is not None:
            drop_rate = (fr_2 - fr_1) * 100 / ((t2 - t1) / 60.0)
            m1, m2, m3 = st.columns(3)
            m1.metric(f"Fill@{t1}", f"{fr_1:.4f}", f"t={time_1:.1f}")
            m2.metric(f"Fill@{t2}", f"{fr_2:.4f}", f"t={time_2:.1f}")
            m3.metric("Drop rate", f"{drop_rate:.2f}%", "per hour-ish")
        else:
            st.info("数据不足，无法计算定点指标。")

        # table
        st.subheader("Table（表格）")
        p1, p2, p3 = st.columns([0.25, 0.25, 0.5])
        with p1:
            page_size = st.number_input("page size（每页行数）", 10, 5000, 200, 10)
        with p2:
            max_page = max(1, (len(df) + int(page_size) - 1) // int(page_size))
            page = st.number_input("page（页码）", 1, max_page, 1, 1)
        with p3:
            st.download_button("下载 CSV（下载）", df.to_csv(index=False).encode("utf-8"),
                               file_name=f"{scen}__{rid}__{picked.name}", mime="text/csv", use_container_width=True)

        st.dataframe(_paginate_df(df, int(page), int(page_size)), use_container_width=True, height=520)

    # -----------------------
    # 同场景多 run 对比
    # -----------------------
    elif mode == "同场景多 run 对比":
        scen = st.selectbox("选择场景（scenario）", options=list(monte_map.keys()))
        run_ids = list(monte_map[scen].keys())

        picked_runs = st.multiselect(
            "选择 run_id（至少两个）（选择对比的 run）",
            options=run_ids,
            default=run_ids[:2] if len(run_ids) >= 2 else run_ids,
        )
        if len(picked_runs) < 2:
            st.info("请至少选两个 run_id。")
            st.stop()

        # 找共同设备文件
        file_sets = []
        for rid in picked_runs:
            files = {p.name for p in _list_fill_csvs(monte_map[scen][rid])}
            file_sets.append(files)
        common_files = sorted(set.intersection(*file_sets)) if file_sets else []
        if not common_files:
            st.warning("这些 run 没有共同 fill_ratio CSV。")
            st.stop()

        device_file = st.selectbox("选择设备 CSV（同名文件）（选择对比设备）", options=common_files)

        remove_dup = st.toggle("业务去重（去重）", value=True)

        # 生成 series
        series_map = {}
        for rid in picked_runs:
            df = _load_csv(monte_map[scen][rid] / device_file)
            if remove_dup:
                df = _dedup_monitor_rows(df)
            s = df.groupby("time", as_index=True)["fill_ratio"].mean().sort_index()
            series_map[rid] = s

        cmp_df = pd.DataFrame(series_map).reset_index().rename(columns={"index": "time"})
        long_df = cmp_df.melt(id_vars="time", var_name="run_id", value_name="fill_ratio")

        fig = px.line(long_df, x="time", y="fill_ratio", color="run_id",
                      title=f"{scen} | {device_file} | run_id 对比")
        fig.update_layout(title={"x": 0.5, "xanchor": "center"}, margin=dict(t=80))
        st.plotly_chart(fig, use_container_width=True)

        st.subheader("首次满仓时间统计（fill_ratio ≥ 1.0）（满仓时间）")
        records = []
        for rid, s in series_map.items():
            mask = s >= 1.0
            first_t = float(s.index[mask][0]) if mask.any() else None
            records.append({"run_id": rid, "首次满仓时间": ("无" if first_t is None else first_t)})
        st.dataframe(pd.DataFrame(records), use_container_width=True, hide_index=True)

        st.subheader("对比数据（前 300 行）（对比表）")
        st.dataframe(cmp_df.head(300), use_container_width=True)

