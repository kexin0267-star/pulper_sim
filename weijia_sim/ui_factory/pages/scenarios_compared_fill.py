from __future__ import annotations
from typing import List
import pandas as pd
import streamlit as st
import time
from pathlib import Path
from weijia_sim.common.data_config import SimManagerConfig
from weijia_sim.common.paths import WEIJIA_BASE_DIR
from weijia_sim.ui_factory.pages.app_generate_scenario import save_path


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
tab_sim,tab_Fill  = st.tabs(["▶️ 仿真运行 (Simulator)","🏭 满仓监控（Fill Ratio Monitor）"])
with tab_Fill:
        # st.title("Fill Ratio Monitor")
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



def _load_sim_manager():
    """
    加载 SimManager。由于环境已配置好 WEIJIA_BASE_DIR，直接标准导入即可。
    """
    try:
        from weijia_sim.common.config_loader import load_scenario
        from weijia_sim.sim_factory.logger import get_logger
        from weijia_sim.sim_factory.sim_manager import SimManager
        return SimManager, load_scenario, get_logger
    except ImportError as e:
        st.error(f"❌ 无法导入仿真模块: {e}")
        return None, None, None

with tab_sim:
    st.header("▶️ 仿真控制器")

    # 1. 扫描文件
    scan_path = Path(save_path)

    if not scan_path.exists():
        st.error(f"扫描路径不存在: {scan_path}。请确认文件已生成或路径配置正确。")
    else:
        json_files = sorted(scan_path.glob("*.json"))

        if not json_files:
            st.info(f"在 {scan_path} 未找到 .json 文件。请先在 Generator 中完成 YAML→JSON。")
        else:
            # 2. 文件选择
            col_sel1, col_sel2 = st.columns([3, 1])
            with col_sel1:
                selected_json_file = st.selectbox(
                    "选择仿真配置文件 (.json)",
                    options=json_files,
                    format_func=lambda p: p.name
                )

            # 3. 运行参数
            st.subheader("运行配置")
            col_run1, col_run2 = st.columns([1, 1])
            with col_run1:
                override_until = st.number_input(
                    "覆盖运行时间 (Until)",
                    value=0.0,
                    help="0 表示使用 JSON 文件中定义的 until 时间，输入正数则覆盖它。"
                )

            # 4. 启动按钮
            if st.button("🔥 开始仿真 (Start Simulation)", type="primary", use_container_width=True):
                # 4.1 加载引擎
                SimManager, load_scenario, get_logger = _load_sim_manager()

                if SimManager is None:
                    st.error("❌ 无法加载 weijia_sim 仿真引擎。请确认代码目录结构正确。")
                else:
                    scenario_name = selected_json_file.stem  # 去掉 .json 后缀

                    try:
                        # 4.2 显示进度
                        with st.spinner(f"正在加载场景: {scenario_name} ..."):

                            scfg = load_scenario(scenario_name)
                            get_logger(filename=scenario_name)  # 初始化日志

                            manager_cfg_override = SimManagerConfig(
                                until=50.0,
                                run_id='r001',
                            )
                            manager = SimManager(
                                scenario_cfg=scfg,
                                manager_cfg_override=manager_cfg_override
                            )

                            st.text("仿真初始化完成，开始运行...")
                            t0 = time.time()

                            if override_until > 0:
                                manager.run(until=float(override_until))
                            else:
                                manager.run()

                            t1 = time.time()

                            _ = manager.save_info()

                        st.success(f"✅ 仿真完成！耗时: {t1 - t0:.2f} 秒")

                    except Exception as e:
                        st.error(f"仿真运行出错: {e}")
                        import traceback
                        st.code(traceback.format_exc())