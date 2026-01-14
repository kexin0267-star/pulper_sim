from __future__ import annotations
from typing import List
import pandas as pd
import streamlit as st
import time
from pathlib import Path
import shutil

from weijia_sim.common.data_config import SimManagerConfig
from weijia_sim.common.paths import WEIJIA_BASE_DIR
from weijia_sim.ui_factory.pages.app_generate_scenario import save_path


# ==========================================
# 全局路径配置
# ==========================================
# 仿真引擎当前使用的输出目录（保持和引擎现有逻辑一致）
OUTPUT_DIR = Path(WEIJIA_BASE_DIR) / "output"
OUTPUT_DIR.mkdir(exist_ok=True)

# 中转站目录：每个场景跑完后，把 OUTPUT_DIR 的内容拷贝到这里
# 目录结构：out_1/<scenario_name>/...
ARCHIVE_ROOT = Path(WEIJIA_BASE_DIR) / "out_1"
ARCHIVE_ROOT.mkdir(exist_ok=True)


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


def _clear_dir(dir_path: Path) -> None:
    """
    清空目录下的所有内容（文件 + 子文件夹），但保留这个目录本身。
    每次跑一个新场景之前，把 OUTPUT_DIR 清空，避免不同场景的输出混在一起。
    """
    if not dir_path.exists():
        return

    for child in dir_path.iterdir():
        try:
            if child.is_file():
                child.unlink()
            else:
                shutil.rmtree(child)
        except Exception as e:
            # 这里只做简单提示，不要直接让程序崩掉
            st.warning(f"清空目录时出错: {child} -> {e}")


def _archive_output_for_scenario(base_output_dir: Path, archive_root: Path, scenario_name: str) -> None:
    """
    将 base_output_dir 下当前所有文件复制到 archive_root/scenario_name/ 目录，
    相当于给这个场景做一次“快照”。

    目录结构按相对路径保持不变：
        output/a/b.csv  ->  out_1/<scenario_name>/a/b.csv

    如果 archive_root/<scenario_name>/ 已存在，会先删除再重建。
    """
    if not base_output_dir.exists():
        st.warning(f"输出目录不存在，无法归档: {base_output_dir}")
        return

    scenario_dir = archive_root / scenario_name

    # 如果希望每次覆盖同名场景的旧结果，这里先删掉旧目录
    if scenario_dir.exists():
        shutil.rmtree(scenario_dir)

    for path in base_output_dir.rglob("*"):
        if path.is_file():
            rel = path.relative_to(base_output_dir)  # 相对于 output 的相对路径
            dst_path = scenario_dir / rel
            dst_path.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(path, dst_path)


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


# ========= UI =========
tab_sim, tab_Fill = st.tabs(["▶️ 仿真运行 (Simulator)", "🏭 满仓监控（Fill Ratio Monitor）"])


# ==========================================
# 满仓监控 Tab
# ==========================================
with tab_Fill:
    # st.title("Fill Ratio Monitor")

    # 这里仍然直接从当前 OUTPUT_DIR 读取，
    # 如果后续想按“场景名称 + 文件”来读，再改成从 ARCHIVE_ROOT 下面选即可
    output_dir = OUTPUT_DIR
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


# ==========================================
# 仿真运行 Tab（支持批量 & 归档）
# ==========================================
with tab_sim:
    st.header("▶️ 仿真控制器")

    # 1. 扫描 JSON 配置文件目录（Generator 输出目录）
    scan_path = Path(save_path)

    if not scan_path.exists():
        st.error(f"扫描路径不存在: {scan_path}。请确认 Generator 已生成 JSON，或路径配置正确。")
    else:
        json_files = sorted(scan_path.glob("*.json"))

        if not json_files:
            st.info(f"在 {scan_path} 未找到 .json 文件。请先在 Generator 中完成 YAML→JSON。")
        else:
            # 2. 多选场景（一次可以选多个一起跑）
            col_sel1, col_sel2 = st.columns([3, 1])
            with col_sel1:
                selected_json_files = st.multiselect(
                    "选择一个或多个仿真配置文件 (.json) 进行批量仿真",
                    options=json_files,
                    default=[json_files[0]],
                    format_func=lambda p: p.name,
                )

            with col_sel2:
                st.caption("当前可用场景数量")
                st.metric(label="JSON 文件数", value=len(json_files))

            # 3. 运行配置（对所有选中场景统一生效）
            st.subheader("运行配置（对所有选中场景统一生效）")
            col_run1, col_run2 = st.columns([1, 1])
            with col_run1:
                override_until = st.number_input(
                    "覆盖运行时间 (Until)",
                    value=0.0,
                    help=(
                        "0 表示使用 JSON / 场景配置中的 until 时间；\n"
                        "输入正数时，所有选中场景都按该时间运行。"
                    ),
                )

            # 4. 批量启动按钮
            if st.button(
                "🔥 开始批量仿真 (Start Batch Simulation)",
                type="primary",
                use_container_width=True,
            ):
                if not selected_json_files:
                    st.warning("请至少选择一个 JSON 场景再开始仿真。")
                else:
                    # 4.1 加载仿真引擎
                    SimManager, load_scenario, get_logger = _load_sim_manager()

                    if SimManager is None:
                        st.error("❌ 无法加载 weijia_sim 仿真引擎。请确认代码目录结构正确。")
                    else:
                        total_start = time.time()
                        results = []  # 记录每个场景的耗时信息

                        # 确保目录存在
                        OUTPUT_DIR.mkdir(exist_ok=True)
                        ARCHIVE_ROOT.mkdir(exist_ok=True)

                        n = len(selected_json_files)

                        for idx, json_path in enumerate(selected_json_files, start=1):
                            scenario_name = json_path.stem  # 去掉 .json 后缀

                            try:
                                # 4.2 每个场景开始前，清空 output 目录，
                                #     防止不同场景输出混在一起
                                _clear_dir(OUTPUT_DIR)

                                with st.spinner(
                                    f"[{idx}/{n}] 正在加载并运行场景: {scenario_name} ..."):
                                    # 加载场景配置与日志
                                    scfg = load_scenario(scenario_name)
                                    get_logger(filename=scenario_name)  # 初始化日志

                                    # 针对本场景的 SimManagerConfig
                                    # 你说命名方式和 run_id 无关，所以这里保持原来的写法即可
                                    manager_cfg_override = SimManagerConfig(
                                        until=50.0,
                                        run_id="r001",
                                    )

                                    manager = SimManager(
                                        scenario_cfg=scfg,
                                        manager_cfg_override=manager_cfg_override,
                                    )

                                    st.text(f"场景 {scenario_name} 初始化完成，开始运行...")

                                    t0 = time.time()

                                    # 运行：如果 override_until > 0，则统一覆盖
                                    if override_until > 0:
                                        manager.run(until=float(override_until))
                                    else:
                                        manager.run()

                                    t1 = time.time()

                                    # 保存仿真信息（按你原来的逻辑来）
                                    _ = manager.save_info()

                                    # 4.3 本场景仿真结束后，
                                    #     把 output 目录完整拷贝到 out_1/场景名/
                                    _archive_output_for_scenario(
                                        base_output_dir=OUTPUT_DIR,
                                        archive_root=ARCHIVE_ROOT,
                                        scenario_name=scenario_name,
                                    )

                                    elapsed = t1 - t0
                                    results.append(
                                        {
                                            "scenario": scenario_name,
                                            "elapsed_s": elapsed,
                                            "archive_dir": str(ARCHIVE_ROOT / scenario_name),
                                        }
                                    )

                                    st.success(
                                        f"✅ 场景 {scenario_name} 运行完成！"
                                        f" 耗时: {elapsed:.2f} 秒，"
                                        f"输出已归档到: out_1/{scenario_name}/"
                                    )

                            except Exception as e:
                                st.error(f"场景 {scenario_name} 仿真运行出错: {e}")
                                import traceback
                                st.code(traceback.format_exc())

                        total_end = time.time()
                        st.success(
                            f"🎉 所有选中场景仿真结束！"
                            f" 共 {len(results)}/{n} 个场景成功运行，"
                            f"总耗时: {total_end - total_start:.2f} 秒"
                        )

                        if results:
                            st.subheader("本次批量仿真结果概览")
                            st.dataframe(
                                pd.DataFrame(results),
                                use_container_width=True,
                            )
