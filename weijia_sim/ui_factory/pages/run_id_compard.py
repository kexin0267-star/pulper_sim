import time
import json
import shutil
from pathlib import Path
from typing import List, Dict, Optional

import pandas as pd
import streamlit as st
import plotly.express as px

from weijia_sim.common.paths import WEIJIA_BASE_DIR
from weijia_sim.ui_factory.pages.app_generate_scenario import save_path


# ==========================================================
# 路径约定（与你新的 MonteCarlo 输出逻辑一致）
#   默认输出：WEIJIA_BASE_DIR/montecarlo/<scenario>/<run_id>/
# ==========================================================
MONTECARLO_ROOT = Path(WEIJIA_BASE_DIR) / "montecarlo"
MONTECARLO_ROOT.mkdir(parents=True, exist_ok=True)

# JSON 输入目录（Generator 生成的 JSON 所在目录）
INPUT_DIR = Path(save_path)


# ==========================
# helpers
# ==========================
def _load_sim_manager_api():
    """
    统一加载仿真入口函数/类
    - load_scenario
    - SimManager
    - run_montecarlo_for_scenario（你贴的那份代码里定义的函数）
    """
    try:
        from weijia_sim.common.config_loader import load_scenario
        from weijia_sim.sim_factory.sim_manager import SimManager, run_montecarlo_for_scenario
        from weijia_sim.common.data_config import SimManagerConfig
        from weijia_sim.sim_factory.logger import get_logger
        return load_scenario, SimManager, run_montecarlo_for_scenario, SimManagerConfig, get_logger
    except Exception as e:
        st.error(f"❌ 无法导入仿真模块: {e}")
        return None, None, None, None, None


def _load_csv(path: Path) -> pd.DataFrame:
    df = pd.read_csv(path)

    # 兼容列名：time
    if "time" not in df.columns:
        for cand in ["simtime", "timestamp", "t"]:
            if cand in df.columns:
                df = df.rename(columns={cand: "time"})
                break

    # 兼容列名：fill_ratio
    if "fill_ratio" not in df.columns:
        for cand in ["ratio", "full_ratio", "fill", "fillRate"]:
            if cand in df.columns:
                df = df.rename(columns={cand: "fill_ratio"})
                break

    return df


def _dedup_monitor_rows(df: pd.DataFrame) -> pd.DataFrame:
    """
    业务去重：认为以下字段完全相同 => 重复事件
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


def _paginate_df(df: pd.DataFrame, page: int, page_size: int) -> pd.DataFrame:
    if df.empty:
        return df
    page = max(1, int(page))
    page_size = max(1, int(page_size))
    start = (page - 1) * page_size
    end = start + page_size
    return df.iloc[start:end]


def _value_at_time(df: pd.DataFrame, t: float):
    """
    返回最接近 t 的 (actual_time, fill_ratio)
    """
    if df.empty:
        return None, None
    idx = (df["time"] - t).abs().idxmin()
    row = df.loc[idx]
    return float(row["time"]), float(row["fill_ratio"])


def _scan_montecarlo() -> Dict[str, Dict[str, Path]]:
    """
    扫描 MONTECARLO_ROOT：
      {
        scenario_name: {
           run_id: Path(.../<scenario>/<run_id>)
        }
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
st.set_page_config(page_title="Fill Ratio Monitor (MonteCarlo)", layout="wide")

tab_sim, tab_fill = st.tabs(["▶️ 仿真运行（MonteCarlo）", "🏭 满仓监控（磁盘读取）"])


# ==========================================================
# Tab 1: 仿真运行（MonteCarlo）
# ==========================================================
with tab_sim:
    st.header("▶️ 仿真运行（MonteCarlo：按 r001/r002…落盘）")

    if not INPUT_DIR.exists():
        st.error(f"JSON 扫描路径不存在：{INPUT_DIR}。请确认 Generator 已生成 JSON 或路径配置正确。")
        st.stop()

    json_files = sorted(INPUT_DIR.glob("*.json"))
    if not json_files:
        st.info(f"在 {INPUT_DIR} 未找到 .json 文件。请先在 Generator 中生成 JSON。")
        st.stop()

    colA, colB = st.columns([3, 1])
    with colA:
        picked_json = st.selectbox(
            "选择一个场景 JSON（.json）（选择要跑的场景）",
            options=json_files,
            format_func=lambda p: p.name,
        )
    with colB:
        st.metric("可用 JSON 数量", value=len(json_files))

    scenario_id = picked_json.stem

    st.caption(
        "输出目录规则："
        f" {MONTECARLO_ROOT.as_posix()}/{scenario_id}/<run_id>/"
    )

    # 运行参数
    st.subheader("运行参数（可选）")

    c1, c2, c3 = st.columns([1, 1, 1])
    with c1:
        override_until = st.number_input(
            "覆盖 until（覆盖仿真运行时长）",
            value=0.0,
            help="0 表示使用场景 JSON/meta 中的 until；输入正数表示强制覆盖。",
        )
    with c2:
        custom_out_base = st.text_input(
            "输出根目录（可选）",
            value=str(MONTECARLO_ROOT),
            help="默认就是 WEIJIA_BASE_DIR/montecarlo；一般不用改。",
        )
    with c3:
        dry_run = st.toggle(
            "只解析不运行（调试用）",
            value=False,
            help="打开后只 load_scenario 并列出 run_id，不真正跑仿真。",
        )

    # 按钮
    run_btn = st.button("🔥 开始仿真（按 run_id 批量运行）", type="primary", use_container_width=True)

    if run_btn:
        load_scenario, SimManager, run_montecarlo_for_scenario, SimManagerConfig, get_logger = _load_sim_manager_api()
        if load_scenario is None:
            st.stop()

        # 先加载场景，拿 run_id 列表
        with st.spinner(f"正在加载场景：{scenario_id} ..."):
            scfg = load_scenario(scenario_id)

        # 从 event_manager 收集 run_ids（你那份代码内部也有，但这里为了显示信息）
        run_ids = []
        em = getattr(scfg, "event_manager", None)
        if em is not None:
            keys = set()
            for m in [getattr(em, "break_events", None),
                      getattr(em, "rate_change_events", None),
                      getattr(em, "occupancy_set_events", None)]:
                if isinstance(m, dict):
                    keys.update(m.keys())
            run_ids = sorted(keys) if keys else ["r001"]
        else:
            run_ids = ["r001"]

        st.info(f"本次将运行 run_id：{', '.join(run_ids)}")

        if dry_run:
            st.success("✅ dry-run 完成：已解析场景与 run_id，但未执行仿真。")
            st.stop()

        out_base_dir = Path(custom_out_base)
        out_base_dir.mkdir(parents=True, exist_ok=True)

        # 进度 UI
        prog = st.progress(0)
        status = st.empty()
        log_box = st.empty()

        total_start = time.time()

        # 如果你需要 override_until（强制 until），run_montecarlo_for_scenario 目前没传 until，
        # 我这里做一个“逐 run_id 手动跑”的版本，这样可以把 until 覆盖进去，并且能实时展示 run_id。
        ok = 0
        for i, rid in enumerate(run_ids, start=1):
            status.info(f"正在运行：scenario={scenario_id} | run_id={rid} （第 {i}/{len(run_ids)} 个）")

            # per-run output folder
            run_out_dir = out_base_dir / scenario_id / rid
            run_out_dir.mkdir(parents=True, exist_ok=True)

            try:
                # logger
                try:
                    get_logger(filename=f"{scenario_id}__{rid}")
                except Exception:
                    pass

                manager_cfg_override = SimManagerConfig(run_id=rid)
                mgr = SimManager(
                    scenario_cfg=scfg,
                    manager_cfg_override=manager_cfg_override,
                    log_fn=print,
                )

                t0 = time.time()
                if override_until and override_until > 0:
                    mgr.run(until=float(override_until))
                else:
                    mgr.run()

                # 保存到 run_out_dir（关键：新逻辑按 run_id 落盘）
                mgr.save_info(out_dir=str(run_out_dir))

                t1 = time.time()
                ok += 1

                log_box.success(
                    f"✅ 完成：run_id={rid} | sim_time={mgr.env.now:.2f} | "
                    f"耗时={t1-t0:.2f}s | 输出={run_out_dir}"
                )

            except Exception as e:
                log_box.error(f"❌ run_id={rid} 运行失败：{e}")
                import traceback
                st.code(traceback.format_exc())

            prog.progress(i / max(1, len(run_ids)))

        total_end = time.time()
        status.empty()

        if ok == len(run_ids):
            st.success(f"🎉 全部完成：{ok}/{len(run_ids)} 个 run 成功，总耗时 {total_end-total_start:.2f}s")
        else:
            st.warning(f"⚠️ 部分完成：{ok}/{len(run_ids)} 个 run 成功，总耗时 {total_end-total_start:.2f}s")

        st.caption("你现在可以切到『满仓监控』页，直接从磁盘读取各 run_id 的 fill_ratio 结果。")


# ==========================================================
# Tab 2: 满仓监控（磁盘读取）
# ==========================================================
with tab_fill:
    st.header("🏭 满仓监控（从磁盘读取 MonteCarlo 输出）")

    monte_map = _scan_montecarlo()
    if not monte_map:
        st.info(
            "未在 montecarlo/ 下发现任何结果目录。\n\n"
            "请先在『仿真运行』页跑一次仿真。"
        )
        st.stop()

    # 模式：单 run / 同场景多 run 对比 / 多场景对比
    mode = st.radio(
        "选择查看模式（选择你要看的对比方式）",
        options=["单 run 查看", "同一场景多 run 对比"],
        horizontal=True,
    )

    # -------------------------------
    # 1) 单 run 查看
    # -------------------------------
    if mode == "单 run 查看":
        col1, col2 = st.columns([2, 2])

        with col1:
            scen = st.selectbox("选择场景（scenario）", options=list(monte_map.keys()))
        with col2:
            run_ids = list(monte_map[scen].keys())
            rid = st.selectbox("选择 run_id（例如 r001）", options=run_ids)

        run_dir = monte_map[scen][rid]
        csv_files = _list_fill_csvs(run_dir)
        if not csv_files:
            st.warning(f"该目录下未发现 monitor__*_fill_ratio.csv：{run_dir}")
            st.stop()

        # 默认 outer_1
        default_idx = 0
        for i, p in enumerate(csv_files):
            if p.name == "monitor__outer_1_fill_ratio.csv":
                default_idx = i
                break

        picked = st.selectbox(
            "选择监控 CSV（选择要看的设备 fill_ratio 文件）",
            options=csv_files,
            index=default_idx,
            format_func=lambda p: p.name,
        )

        try:
            df_raw = _load_csv(picked)
        except Exception as e:
            st.error(f"读取失败：{picked}\n\n{e}")
            st.stop()

        need_cols = {"time", "action", "fill_ratio"}
        missing = [c for c in need_cols if c not in df_raw.columns]
        if missing:
            st.error(f"CSV 缺少关键列：{missing}\n现有列：{list(df_raw.columns)}")
            st.stop()

        df = df_raw.reset_index(drop=True)

        st.caption(f"来源：scenario={scen} | run_id={rid} | file={picked.name} | dir={run_dir}")

        # options
        st.subheader("Options（显示选项）")
        cA, cB = st.columns([1, 1])
        with cA:
            remove_dup = st.toggle("业务去重（Remove duplicate rows）", value=True)
        with cB:
            sort_asc = st.toggle("按事件序 asc（index asc）", value=True)

        if remove_dup:
            df = _dedup_monitor_rows(df)

        # filters
        st.subheader("Filters（过滤条件）")
        f1, f2 = st.columns([1, 1])
        with f1:
            actions = sorted(df["action"].dropna().astype(str).unique().tolist())
            picked_actions = st.multiselect("action", options=actions, default=actions)
        with f2:
            if "status" in df.columns:
                statuses = sorted(df["status"].dropna().astype(str).unique().tolist())
                picked_status = st.multiselect("status", options=statuses, default=statuses)
            else:
                picked_status = None

        fdf = df.copy()
        if picked_actions:
            fdf = fdf[fdf["action"].astype(str).isin(set(picked_actions))]
        if picked_status is not None:
            fdf = fdf[fdf["status"].astype(str).isin(set(picked_status))]

        fdf = fdf.sort_index(ascending=sort_asc)

        # plot
        st.subheader("Plot（曲线）: fill_ratio over time")
        long_df = (
            fdf[["time", "fill_ratio", "action"]]
            .assign(action=lambda x: x["action"].astype(str))
        )

        group_by_action = st.toggle("按 action 分线（separate lines by action）", value=False)

        if long_df.empty:
            st.info("过滤后无数据。")
        else:
            if group_by_action:
                fig = px.line(long_df, x="time", y="fill_ratio", color="action")
            else:
                tmp = long_df.groupby("time", as_index=False)["fill_ratio"].mean()
                fig = px.line(tmp, x="time", y="fill_ratio")
            fig.update_layout(
                xaxis_title="仿真时间",
                yaxis_title="充满率",
                title={"text": f"{picked.name} | {scen}/{rid}", "x": 0.5, "xanchor": "center"},
                margin=dict(t=80),
            )
            st.plotly_chart(fig, use_container_width=True)

        # snapshot
        st.subheader("📌 Snapshot（定点查看）")
        t1, t2 = 100, 580
        time_1, fr_1 = _value_at_time(fdf, t1)
        time_2, fr_2 = _value_at_time(fdf, t2)

        if fr_1 is None or fr_2 is None:
            st.info("数据不足，无法计算定点指标。")
        else:
            drop_rate = (fr_2 - fr_1) * 100 / ((t2 - t1) / 60.0)
            k1, k2, k3 = st.columns(3)
            k1.metric(f"Fill @ {t1}", f"{fr_1:.4f}", f"t={time_1:.1f}")
            k2.metric(f"Fill @ {t2}", f"{fr_2:.4f}", f"t={time_2:.1f}")
            k3.metric("Drop rate", f"{drop_rate:.2f}%", "per hour-ish")

        # table
        st.subheader("Table（表格）")
        c1, c2, c3 = st.columns([0.25, 0.25, 0.5])
        with c1:
            page_size = st.number_input("page size", min_value=10, max_value=5000, value=200, step=10)
        with c2:
            max_page = max(1, (len(fdf) + int(page_size) - 1) // int(page_size))
            page = st.number_input("page", min_value=1, max_value=max_page, value=1, step=1)
        with c3:
            st.download_button(
                "下载（Download CSV）",
                data=fdf.to_csv(index=False).encode("utf-8"),
                file_name=f"{scen}__{rid}__{picked.name}",
                mime="text/csv",
                use_container_width=True
            )

        show_df = _paginate_df(fdf, int(page), int(page_size))
        front = [c for c in ["time", "action", "fill_ratio", "upper_level", "upper_cap", "status"] if c in show_df.columns]
        rest = [c for c in show_df.columns if c not in front]
        st.dataframe(show_df[front + rest], use_container_width=True, height=520)

    # -------------------------------
    # 2) 同一场景多 run 对比
    # -------------------------------
    elif mode == "同一场景多 run 对比":
        st.subheader("同一场景下：多 run_id 对比（r001 vs r002…）")

        scen = st.selectbox("选择场景（scenario）", options=list(monte_map.keys()))
        run_ids = list(monte_map[scen].keys())

        picked_runs = st.multiselect(
            "选择要对比的 run_id（至少两个）",
            options=run_ids,
            default=run_ids[:2] if len(run_ids) >= 2 else run_ids,
        )
        if len(picked_runs) < 2:
            st.info("请至少选择两个 run_id 才能对比。")
            st.stop()

        # 找共同拥有的 fill_ratio 文件（同一设备）
        file_sets = []
        for rid in picked_runs:
            files = {p.name for p in _list_fill_csvs(monte_map[scen][rid])}
            file_sets.append(files)
        common_files = sorted(set.intersection(*file_sets)) if file_sets else []

        if not common_files:
            st.warning("所选 run_id 之间没有共同的 monitor__*_fill_ratio.csv，无法对比。")
            st.stop()

        device_file = st.selectbox("选择需要对比的设备 CSV（同名文件）", options=common_files)

        # 全局过滤
        st.subheader("Filters（对所有 run 统一生效）")
        remove_dup = st.toggle("业务去重", value=True)

        # 聚合 actions/status
        all_actions, all_status = set(), set()
        raw_map = {}
        for rid in picked_runs:
            df_raw = _load_csv(monte_map[scen][rid] / device_file)
            raw_map[rid] = df_raw
            if "action" in df_raw.columns:
                all_actions |= set(df_raw["action"].dropna().astype(str).unique().tolist())
            if "status" in df_raw.columns:
                all_status |= set(df_raw["status"].dropna().astype(str).unique().tolist())

        all_actions = sorted(all_actions)
        all_status = sorted(all_status)

        c1, c2 = st.columns([1, 1])
        with c1:
            picked_actions = st.multiselect("action（全局）", options=all_actions, default=all_actions)
        with c2:
            picked_status = st.multiselect("status（全局）", options=all_status, default=all_status)

        # 生成 series
        series_map = {}
        for rid, df_raw in raw_map.items():
            df = df_raw.copy()
            if remove_dup:
                df = _dedup_monitor_rows(df)
            if picked_actions:
                df = df[df["action"].astype(str).isin(set(picked_actions))]
            if picked_status and "status" in df.columns:
                df = df[df["status"].astype(str).isin(set(picked_status))]

            if df.empty:
                continue

            s = (
                df[["time", "fill_ratio"]]
                .groupby("time", as_index=True)["fill_ratio"]
                .mean()
                .sort_index()
            )
            if not s.empty:
                series_map[rid] = s

        if not series_map:
            st.warning("过滤后全部为空，无可对比数据。")
            st.stop()

        cmp_df = pd.DataFrame(series_map)
        plot_df = cmp_df.reset_index().rename(columns={"index": "time"})
        long_df = plot_df.melt(id_vars="time", var_name="run_id", value_name="fill_ratio")

        fig = px.line(
            long_df,
            x="time",
            y="fill_ratio",
            color="run_id",
            labels={"time": "仿真时间", "fill_ratio": "充满率", "run_id": "run_id"},
            title=f"{scen} | {device_file} | 多 run 对比",
        )
        fig.update_layout(title={"x": 0.5, "xanchor": "center"}, margin=dict(t=80))
        st.plotly_chart(fig, use_container_width=True)

        st.subheader("首次满仓时间统计（fill_ratio ≥ 1.0）")
        show_decimal = st.toggle("显示小数点", value=True)

        records = []
        for rid, s in series_map.items():
            mask_full = s >= 1.0
            if mask_full.any():
                first_t = float(s.index[mask_full][0])
                if not show_decimal:
                    first_t = int(round(first_t))
            else:
                first_t = "无"
            records.append({"run_id": rid, "首次满仓时间": first_t})
        stat_df = pd.DataFrame(records)

        def _sort_key(v):
            return float("inf") if v == "无" else v

        stat_df = stat_df.sort_values(by="首次满仓时间", key=lambda col: col.map(_sort_key))
        st.dataframe(stat_df, use_container_width=True, hide_index=True)

        st.subheader("对比数据（前 300 行）")
        st.dataframe(cmp_df.reset_index().head(300), use_container_width=True)


