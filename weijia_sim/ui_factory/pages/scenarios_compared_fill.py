# import plotly.express as px
# from typing import List
# import pandas as pd
# import streamlit as st
# import time
# from pathlib import Path
# import shutil
#
# from weijia_sim.common.data_config import SimManagerConfig
# from weijia_sim.common.paths import WEIJIA_BASE_DIR
# from weijia_sim.ui_factory.pages.app_generate_scenario import save_path
#
#
# # ==========================================
# # 全局路径配置
# # ==========================================
# # 仿真引擎当前使用的输出目录（保持和引擎现有逻辑一致）
# OUTPUT_DIR = Path(WEIJIA_BASE_DIR) / "output"
# OUTPUT_DIR.mkdir(exist_ok=True)
#
# # 中转站目录：每个场景跑完后，把 OUTPUT_DIR 的内容拷贝到这里
# # 目录结构：out_1/<scenario_name>/...
# ARCHIVE_ROOT = Path(WEIJIA_BASE_DIR) / "out_1"
# ARCHIVE_ROOT.mkdir(exist_ok=True)
#
#
# # ========= helpers =========
# def _load_csv(path: Path) -> pd.DataFrame:
#     df = pd.read_csv(path)
#
#     # 兼容列名
#     if "time" not in df.columns:
#         for cand in ["simtime", "timestamp", "t"]:
#             if cand in df.columns:
#                 df = df.rename(columns={cand: "time"})
#                 break
#
#     if "fill_ratio" not in df.columns:
#         for cand in ["ratio", "full_ratio", "fill", "fillRate"]:
#             if cand in df.columns:
#                 df = df.rename(columns={cand: "fill_ratio"})
#                 break
#
#     return df
#
#
# def _paginate_df(df: pd.DataFrame, page: int, page_size: int) -> pd.DataFrame:
#     if df.empty:
#         return df
#     page = max(1, int(page))
#     page_size = max(1, int(page_size))
#     start = (page - 1) * page_size
#     end = start + page_size
#     return df.iloc[start:end]
#
#
# def _dedup_monitor_rows(df: pd.DataFrame) -> pd.DataFrame:
#     """
#     去重策略（业务语义）：
#     认为以下字段完全相同 => 重复事件
#     """
#     preferred_keys = [
#         "time",
#         "action",
#         "upper_level",
#         "upper_cap",
#         "fill_ratio",
#         "status",
#     ]
#     keys = [c for c in preferred_keys if c in df.columns]
#     if not keys:
#         return df
#     return df.drop_duplicates(subset=keys, keep="first")
#
#
# def _clear_dir(dir_path: Path) -> None:
#     """
#     清空目录下的所有内容（文件 + 子文件夹），但保留这个目录本身。
#     每次跑一个新场景之前，把 OUTPUT_DIR 清空，避免不同场景的输出混在一起。
#     """
#     if not dir_path.exists():
#         return
#
#     for child in dir_path.iterdir():
#         try:
#             if child.is_file():
#                 child.unlink()
#             else:
#                 shutil.rmtree(child)
#         except Exception as e:
#             # 这里只做简单提示，不要直接让程序崩掉
#             st.warning(f"清空目录时出错: {child} -> {e}")
#
#
# def _archive_output_for_scenario(base_output_dir: Path, archive_root: Path, scenario_name: str) -> None:
#     """
#     将 base_output_dir 下当前所有文件复制到 archive_root/scenario_name/ 目录，
#     相当于给这个场景做一次“快照”。
#
#     目录结构按相对路径保持不变：
#         output/a/b.csv  ->  out_1/<scenario_name>/a/b.csv
#
#     如果 archive_root/<scenario_name>/ 已存在，会先删除再重建。
#     """
#     if not base_output_dir.exists():
#         st.warning(f"输出目录不存在，无法归档: {base_output_dir}")
#         return
#
#     scenario_dir = archive_root / scenario_name
#
#     # 如果希望每次覆盖同名场景的旧结果，这里先删掉旧目录
#     if scenario_dir.exists():
#         shutil.rmtree(scenario_dir)
#
#     for path in base_output_dir.rglob("*"):
#         if path.is_file():
#             rel = path.relative_to(base_output_dir)  # 相对于 output 的相对路径
#             dst_path = scenario_dir / rel
#             dst_path.parent.mkdir(parents=True, exist_ok=True)
#             shutil.copy2(path, dst_path)
#
#
# def _load_sim_manager():
#     """
#     加载 SimManager。由于环境已配置好 WEIJIA_BASE_DIR，直接标准导入即可。
#     """
#     try:
#         from weijia_sim.common.config_loader import load_scenario
#         from weijia_sim.sim_factory.logger import get_logger
#         from weijia_sim.sim_factory.sim_manager import SimManager
#         return SimManager, load_scenario, get_logger
#     except ImportError as e:
#         st.error(f"❌ 无法导入仿真模块: {e}")
#         return None, None, None
#
#
# # ========= UI =========
# tab_sim, tab_Fill = st.tabs(["▶️ 仿真运行 (Simulator)", "🏭 满仓监控（Fill Ratio Monitor）"])
#
#
# # ==========================================
# # 满仓监控 Tab：支持「选场景 → 选设备」和「两场景对比」
# # ==========================================
# with tab_Fill:
#     st.header("🏭 满仓监控（单场景 & 多场景对比）")
#
#     # 收集场景目录：来自 out_1 下的所有子目录
#     scenario_map: dict[str, Path] = {}
#
#     if ARCHIVE_ROOT.exists():
#         for d in sorted(ARCHIVE_ROOT.iterdir()):
#             if d.is_dir():
#                 scenario_map[d.name] = d
#
#     # 额外加一个“当前 output”选项（没有归档但刚跑完的结果）
#     current_output_has_files = any(OUTPUT_DIR.glob("monitor__*_fill_ratio.csv"))
#     if current_output_has_files:
#         scenario_map["[当前 output]"] = OUTPUT_DIR
#
#     if not scenario_map:
#         st.info(
#             "未在 out_1/ 或 output/ 下发现可用的监控文件。\n\n"
#             "请先在『仿真运行』中完成至少一次仿真。"
#         )
#         st.stop()
#
#     # 模式选择：单场景 / 两场景对比
#     mode = st.radio(
#         "选择查看模式",
#         options=["单场景查看", "多场景对比"],
#         horizontal=True,
#     )
#
#     # ----------------- 单场景查看 -----------------
#     if mode == "单场景查看":
#         scenario_label = st.selectbox(
#             "选择场景",
#             options=list(scenario_map.keys()),
#             format_func=lambda s: s,
#         )
#         base_dir = scenario_map[scenario_label]
#
#         csv_files = sorted(base_dir.glob("monitor__*_fill_ratio.csv"))
#         if not csv_files:
#             st.info(f"在场景目录 {base_dir} 下未找到 monitor__*_fill_ratio.csv")
#             st.stop()
#
#         # 默认优先 outer_1
#         default_idx = 0
#         for i, p in enumerate(csv_files):
#             if p.name == "monitor__outer_1_fill_ratio.csv":
#                 default_idx = i
#                 break
#
#         picked = st.selectbox(
#             f"选择监控 CSV（来自场景：{scenario_label}）",
#             options=csv_files,
#             index=default_idx,
#             format_func=lambda p: p.name,
#         )
#
#         # ---- load ----
#         try:
#             df_raw = _load_csv(picked)
#         except Exception as e:
#             st.error(f"读取失败：{picked.name}\n\n{e}")
#             st.stop()
#
#         need_cols = {"time", "action", "fill_ratio"}
#         missing = [c for c in need_cols if c not in df_raw.columns]
#         if missing:
#             st.error(f"CSV 缺少关键列：{missing}\n现有列：{list(df_raw.columns)}")
#             st.stop()
#
#         # ---- base normalize ----
#         df = df_raw.reset_index(drop=True)  # index = 事件序列
#
#         # ========= options =========
#         st.subheader("Options")
#
#         col_opt1, col_opt2 = st.columns([0.6, 0.4])
#
#         with col_opt1:
#             remove_dup = st.toggle(
#                 "Remove duplicate rows (business-level)",
#                 value=True,
#                 help=(
#                     "基于 time/action/upper_level/upper_cap/fill_ratio/status 去重。\n"
#                     "关闭后将显示完全原始的 append-only 日志。"
#                 ),
#             )
#
#         with col_opt2:
#             st.caption("排序（按 index / 事件序列）")
#             sort_asc = st.toggle("index asc", value=True)
#
#         # ---- optional dedup ----
#         before = len(df)
#         if remove_dup:
#             df = _dedup_monitor_rows(df)
#         after = len(df)
#
#         # ========= filters =========
#         st.subheader("Filters")
#
#         col1, col2 = st.columns([0.6, 0.4], gap="large")
#
#         with col1:
#             actions: List[str] = sorted(df["action"].dropna().astype(str).unique().tolist())
#             picked_actions = st.multiselect(
#                 "action (unique)",
#                 options=actions,
#                 default=actions,
#             )
#
#         with col2:
#             if "status" in df.columns:
#                 statuses = sorted(df["status"].dropna().astype(str).unique().tolist())
#                 picked_status = st.multiselect(
#                     "status",
#                     options=statuses,
#                     default=statuses,
#                 )
#             else:
#                 picked_status = None
#
#         # ---- apply filters ----
#         fdf = df.copy()
#         if picked_actions:
#             fdf = fdf[fdf["action"].astype(str).isin(set(picked_actions))]
#         if picked_status is not None:
#             fdf = fdf[fdf["status"].astype(str).isin(set(picked_status))]
#
#         # ---- sort by index (event order) ----
#         fdf = fdf.sort_index(ascending=sort_asc)
#
#         st.caption(
#             f"场景: {scenario_label} | 文件: {picked.name} | "
#             f"Rows shown: {len(fdf)} | raw: {len(df_raw)} | "
#             f"after_dedup: {after} | removed: {before - after if remove_dup else 0}"
#         )
#
#         # ========= plot =========
#         st.subheader("Plot: fill_ratio over time")
#
#         group_by_action = st.toggle(
#             "Show separate lines by action",
#             value=False,
#         )
#
#         if fdf.empty:
#             st.info("过滤后没有数据。")
#         else:
#             if group_by_action:
#                 pvt = (
#                     fdf[["time", "action", "fill_ratio"]]
#                     .assign(action=lambda x: x["action"].astype(str))
#                     .groupby(["time", "action"], as_index=False)["fill_ratio"]
#                     .mean()
#                     .pivot(index="time", columns="action", values="fill_ratio")
#                     .sort_index()
#                 )
#                 st.line_chart(pvt)
#             else:
#                 series = (
#                     fdf[["time", "fill_ratio"]]
#                     .groupby("time", as_index=True)["fill_ratio"]
#                     .mean()
#                     .sort_index()
#                 )
#                 st.line_chart(series)
#
#         # ========= table =========
#         st.subheader("Table")
#
#         c1, c2, c3 = st.columns([0.25, 0.25, 0.5], gap="large")
#
#         with c1:
#             page_size = st.number_input(
#                 "page size",
#                 min_value=10,
#                 max_value=5000,
#                 value=200,
#                 step=10,
#             )
#
#         with c2:
#             max_page = max(1, (len(fdf) + int(page_size) - 1) // int(page_size))
#             page = st.number_input(
#                 "page",
#                 min_value=1,
#                 max_value=max_page,
#                 value=1,
#                 step=1,
#             )
#
#         with c3:
#             st.caption("Download (filtered)")
#             st.download_button(
#                 label="Download CSV",
#                 data=fdf.to_csv(index=False).encode("utf-8"),
#                 file_name=f"filtered__{scenario_label}__{picked.name}",
#                 mime="text/csv",
#             )
#
#         show_df = _paginate_df(fdf, int(page), int(page_size))
#
#         front = [
#             c
#             for c in ["time", "action", "fill_ratio", "upper_level", "upper_cap", "status"]
#             if c in show_df.columns
#         ]
#         rest = [c for c in show_df.columns if c not in front]
#         show_df = show_df[front + rest]
#
#         st.dataframe(show_df, use_container_width=True, height=520)
#
#     # ----------------- 多场景对比 -----------------
#     else:
#         st.subheader("多场景对比：同一设备在多个场景下的 fill_ratio 曲线")
#
#         # 1. 选择要对比的场景（目录来自 scenario_map）
#         labels = list(scenario_map.keys())
#         picked_scenarios = st.multiselect(
#             "选择要对比的场景（至少两个）",
#             options=labels,
#             default=labels[:2] if len(labels) >= 2 else labels,
#         )
#
#         if picked_scenarios:
#             st.caption("当前已选文件的完整名称：")
#             for scenario in picked_scenarios:
#                 # 使用 code 显示完整名称，不被截断
#                 st.code(scenario, language=None)
#
#         if len(picked_scenarios) < 2:
#             st.info("请至少选择两个场景进行对比。")
#             st.stop()
#
#         # 2. 图例名称（场景显示名）可编辑
#         st.subheader("场景图例名称（可编辑）")
#         display_name_map: dict[str, str] = {}
#
#         with st.expander("展开编辑场景图例名称（可选）", expanded=False):
#             for name in picked_scenarios:
#                 display_name = st.text_input(
#                     f"场景「{name}」的图例名称",
#                     value=name,
#                     key=f"legend_name_{name}",
#                     help="这里填写的名字会显示在图表图例和统计表里。",
#                 )
#                 display_name_map[name] = display_name
#
#         # 确保没有编辑时也有默认值
#         for name in picked_scenarios:
#             display_name_map.setdefault(name, name)
#
#         # 3. 场景目录映射
#         scenario_dirs = {name: scenario_map[name] for name in picked_scenarios}
#
#         # 4. 找到所有场景共同拥有的监控 CSV（同一个设备）
#         file_sets: list[set[str]] = []
#         for name, d in scenario_dirs.items():
#             files = {p.name for p in d.glob("monitor__*_fill_ratio.csv")}
#             file_sets.append(files)
#
#         common_files = sorted(set.intersection(*file_sets)) if file_sets else []
#
#         if not common_files:
#             st.warning("所选场景之间不存在共同的监控文件，无法对比。")
#             st.stop()
#
#         device_file_name = st.selectbox(
#             "选择需要对比的设备监控（同名 CSV）",
#             options=common_files,
#         )
#
#         # 5. 全局 action / status 过滤配置
#         st.subheader("全局 Filters（对所有场景统一生效）")
#
#         all_actions: set[str] = set()
#         all_status: set[str] = set()
#         raw_map: dict[str, pd.DataFrame] = {}
#
#         for name, d in scenario_dirs.items():
#             df_raw = _load_csv(d / device_file_name)
#             raw_map[name] = df_raw
#
#             if "action" in df_raw.columns:
#                 all_actions.update(
#                     df_raw["action"].dropna().astype(str).unique().tolist()
#                 )
#             if "status" in df_raw.columns:
#                 all_status.update(
#                     df_raw["status"].dropna().astype(str).unique().tolist()
#                 )
#
#         all_actions = sorted(all_actions)
#         all_status = sorted(all_status)
#
#         col_f1, col_f2, col_f3 = st.columns([0.4, 0.4, 0.2])
#
#         with col_f1:
#             picked_actions_cmp = st.multiselect(
#                 "action（全局）",
#                 options=all_actions,
#                 default=all_actions,
#             )
#
#         with col_f2:
#             picked_status_cmp = st.multiselect(
#                 "status（全局）",
#                 options=all_status,
#                 default=all_status,
#             )
#
#         with col_f3:
#             remove_dup_cmp = st.toggle(
#                 "业务去重",
#                 value=True,
#             )
#
#         # 6. 按过滤规则生成每个场景的时间序列：series_map[name] = Series(time -> fill_ratio)
#         series_map: dict[str, pd.Series] = {}
#
#         for name, df_raw in raw_map.items():
#             df = df_raw.copy()
#
#             if remove_dup_cmp:
#                 df = _dedup_monitor_rows(df)
#
#             if picked_actions_cmp:
#                 df = df[df["action"].astype(str).isin(set(picked_actions_cmp))]
#             if picked_status_cmp and "status" in df.columns:
#                 df = df[df["status"].astype(str).isin(set(picked_status_cmp))]
#
#             if df.empty:
#                 continue
#
#             s = (
#                 df[["time", "fill_ratio"]]
#                 .groupby("time", as_index=True)["fill_ratio"]
#                 .mean()
#                 .sort_index()
#             )
#             if not s.empty:
#                 # key 用“内部场景名”（真实目录名），避免显示名重复导致丢线
#                 series_map[name] = s
#
#         if not series_map:
#             st.warning("筛选后全部为空，无可对比数据。")
#             st.stop()
#
#         # 7. 合并为宽表：index=time，列=内部场景名
#         cmp_df = pd.DataFrame(series_map)
#
#         # 8. 标题（可编辑）
#         default_title = f"设备 {device_file_name} — 多场景曲线对比"
#         title_str = st.text_input("图标题（可编辑）", value=default_title)
#         st.subheader(title_str)
#
#         # 9. 用 Plotly 画折线图：横轴=仿真时间，纵轴=充满率
#         #    先转成长表：time, scenario_internal, fill_ratio，再映射显示名
#         plot_df = cmp_df.reset_index().rename(columns={"index": "time"})
#
#         long_df = plot_df.melt(
#             id_vars="time",
#             var_name="scenario_internal",
#             value_name="fill_ratio",
#         )
#
#         long_df["scenario"] = long_df["scenario_internal"].map(
#             lambda n: display_name_map.get(n, n)
#         )
#
#         fig = px.line(
#             long_df,
#             x="time",
#             y="fill_ratio",
#             color="scenario",  # 按显示名区分多条线
#             labels={
#                 "time": "仿真时间",
#                 "fill_ratio": "占有率",
#                 "scenario": "场景",
#             },
#         )
#
#         # 坐标轴和交互行为设置：
#         # - dragmode="pan"：拖动是平移
#         # - fixedrange=True：禁止缩放，但允许平移
#         fig.update_layout(
#             xaxis_title="仿真时间",
#             yaxis_title="占有率",
#             legend_title_text="场景",
#             dragmode="pan",
#         )
#         fig.update_xaxes(fixedrange=True)
#         fig.update_yaxes(fixedrange=True)
#
#         # 交互配置：
#         # - scrollZoom=False：滚轮不缩放
#         # - 去掉缩放相关按钮，只保留基本工具
#         st.plotly_chart(
#             fig,
#             use_container_width=True,
#             config={
#                 "scrollZoom": False,
#                 "modeBarButtonsToRemove": [
#                     "zoom", "zoomIn", "zoomOut",
#                     "autoScale", "resetScale2d",
#                     "zoom2d", "zoomIn2d", "zoomOut2d",
#                     "select2d", "lasso2d",
#                 ],
#             },
#         )
#
#         # ========= 首次满仓时间统计（fill_ratio ≥ 1） =========
#         st.subheader("首次满仓时间统计")
#
#         records = []
#         for name, s in series_map.items():
#             mask_full = s >= 1.0
#             if mask_full.any():
#                 first_t = s.index[mask_full][0]
#                 first_val = first_t
#             else:
#                 first_val = "无"
#
#             records.append(
#                 {
#                     "场景名": display_name_map.get(name, name),  # 显示名
#                     "首次满仓时间": first_val,  # 中文列名
#                 }
#             )
#
#         stat_df = pd.DataFrame(records)
#
#
#         # 排序："无" 放最后
#         def sort_key(v):
#             return float("inf") if v == "无" else v
#
#
#         stat_df = stat_df.sort_values(
#             by="首次满仓时间",
#             key=lambda col: col.map(sort_key)
#         )
#
#         st.dataframe(
#             stat_df,
#             use_container_width=True,
#             height=min(300, 60 + 30 * len(stat_df)),
#         )
#
#         # 11. 对比数据明细表（列名用显示名，便于阅读）
#         st.subheader("对比数据")
#         cmp_df_display = cmp_df.rename(
#             columns={name: display_name_map.get(name, name) for name in cmp_df.columns}
#         )
#         st.dataframe(
#             cmp_df_display.reset_index().rename(columns={"index": "time"}).head(300),
#             use_container_width=True,
#         )
#
# # ==========================================
# # 仿真运行 Tab（支持批量 & 归档）
# # ==========================================
# with tab_sim:
#     st.header("▶️ 仿真控制器（支持批量运行 & 输出归档）")
#
#     # 1. 扫描 JSON 配置文件目录（Generator 输出目录）
#     scan_path = Path(save_path)
#
#     if not scan_path.exists():
#         st.error(f"扫描路径不存在: {scan_path}。请确认 Generator 已生成 JSON，或路径配置正确。")
#     else:
#         json_files = sorted(scan_path.glob("*.json"))
#
#         if not json_files:
#             st.info(f"在 {scan_path} 未找到 .json 文件。请先在 Generator 中完成 YAML→JSON。")
#         else:
#             # 2. 多选场景（一次可以选多个一起跑）
#             col_sel1, col_sel2 = st.columns([3, 1])
#             with col_sel1:
#                 selected_json_files = st.multiselect(
#                     "选择一个或多个仿真配置文件 (.json) 进行批量仿真",
#                     options=json_files,
#                     default=[json_files[0]],
#                     format_func=lambda p: p.name,
#                 )
#
#             with col_sel2:
#                 st.caption("当前可用场景数量")
#                 st.metric(label="JSON 文件数", value=len(json_files))
#
#             # 3. 运行配置（对所有选中场景统一生效）
#             st.subheader("运行配置（对所有选中场景统一生效）")
#             col_run1, col_run2 = st.columns([1, 1])
#             with col_run1:
#                 override_until = st.number_input(
#                     "覆盖运行时间 (Until)",
#                     value=0.0,
#                     help=(
#                         "0 表示使用 JSON / 场景配置中的 until 时间；\n"
#                         "输入正数时，所有选中场景都按该时间运行。"
#                     ),
#                 )
#
#             # 4. 批量启动按钮
#             if st.button(
#                 "🔥 开始批量仿真 (Start Batch Simulation)",
#                 type="primary",
#                 use_container_width=True,
#             ):
#                 if not selected_json_files:
#                     st.warning("请至少选择一个 JSON 场景再开始仿真。")
#                 else:
#                     # 4.1 加载仿真引擎
#                     SimManager, load_scenario, get_logger = _load_sim_manager()
#
#                     if SimManager is None:
#                         st.error("❌ 无法加载 weijia_sim 仿真引擎。请确认代码目录结构正确。")
#                     else:
#                         total_start = time.time()
#                         results = []  # 记录每个场景的耗时信息
#
#                         # 确保目录存在
#                         OUTPUT_DIR.mkdir(exist_ok=True)
#                         ARCHIVE_ROOT.mkdir(exist_ok=True)
#
#                         n = len(selected_json_files)
#
#                         for idx, json_path in enumerate(selected_json_files, start=1):
#                             scenario_name = json_path.stem  # 去掉 .json 后缀
#
#                             try:
#                                 # 4.2 每个场景开始前，清空 output 目录，
#                                 #     防止不同场景输出混在一起
#                                 _clear_dir(OUTPUT_DIR)
#
#                                 with st.spinner(f"[{idx}/{n}] 正在加载并运行场景: {scenario_name} ..."):
#                                     # 加载场景配置与日志
#                                     scfg = load_scenario(scenario_name)
#                                     get_logger(filename=scenario_name)  # 初始化日志
#
#                                     # 针对本场景的 SimManagerConfig
#                                     # 你说命名方式和 run_id 无关，所以这里保持原来的写法即可
#
#                                     manager = SimManager(scenario_cfg=scfg,)
#                                     st.text(f"场景 {scenario_name} 初始化完成，开始运行...")
#
#
#                                     t0 = time.time()
#
#                                     # 运行：如果 override_until > 0，则统一覆盖
#                                     if override_until > 0:
#                                         manager.run(until=float(override_until))
#                                     else:
#                                         manager.run()
#
#                                     t1 = time.time()
#                                     st.text(f'final sim time: {manager.env.now}')
#                                     # 保存仿真信息（按你原来的逻辑来）
#                                     _ = manager.save_info()
#
#                                     # 4.3 本场景仿真结束后，
#                                     #     把 output 目录完整拷贝到 out_1/场景名/
#                                     _archive_output_for_scenario(
#                                         base_output_dir=OUTPUT_DIR,
#                                         archive_root=ARCHIVE_ROOT,
#                                         scenario_name=scenario_name,
#                                     )
#
#                                     elapsed = t1 - t0
#                                     results.append(
#                                         {
#                                             "scenario": scenario_name,
#                                             "elapsed_s": elapsed,
#                                             "archive_dir": str(ARCHIVE_ROOT / scenario_name),
#                                         }
#                                     )
#
#                                     st.success(
#                                         f"✅ 场景 {scenario_name} 运行完成！"
#                                         f" 耗时: {elapsed:.2f} 秒，"
#                                         f"输出已归档到: out_1/{scenario_name}/"
#                                     )
#
#                             except Exception as e:
#                                 st.error(f"场景 {scenario_name} 仿真运行出错: {e}")
#                                 import traceback
#                                 st.code(traceback.format_exc())
#
#                         total_end = time.time()
#                         st.success(
#                             f"🎉 所有选中场景仿真结束！"
#                             f" 共 {len(results)}/{n} 个场景成功运行，"
#                             f"总耗时: {total_end - total_start:.2f} 秒"
#                         )
#
#                         if results:
#                             st.subheader("本次批量仿真结果概览")
#                             st.dataframe(
#                                 pd.DataFrame(results),
#                                 use_container_width=True,
#                             )


import plotly.express as px
import plotly.graph_objects as go
from typing import List
import pandas as pd
import streamlit as st
import time
from pathlib import Path
import shutil
import json  # ✅ 新增：用于读取 JSON 获取 meta.id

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

# Generator 生成 JSON 的目录（与仿真运行 Tab 中的 scan_path 一致）
INPUT_DIR = Path(save_path)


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
# 满仓监控 Tab：支持「选场景 → 选设备」和「两场景对比」
# ==========================================
with tab_Fill:
    st.header("🏭 满仓监控（单场景 & 多场景对比）")

    # 收集场景目录：来自 out_1 下的所有子目录
    scenario_map: dict[str, Path] = {}

    if ARCHIVE_ROOT.exists():
        for d in sorted(ARCHIVE_ROOT.iterdir()):
            if d.is_dir():
                scenario_map[d.name] = d

    # 额外加一个“当前 output”选项（没有归档但刚跑完的结果）
    current_output_has_files = any(OUTPUT_DIR.glob("monitor__*_fill_ratio.csv"))
    if current_output_has_files:
        scenario_map["[当前 output]"] = OUTPUT_DIR

    if not scenario_map:
        st.info(
            "未在 out_1/ 或 output/ 下发现可用的监控文件。\n\n"
            "请先在『仿真运行』中完成至少一次仿真。"
        )
        st.stop()

    # 模式选择：单场景 / 两场景对比
    mode = st.radio(
        "选择查看模式",
        options=["单场景查看", "多场景对比"],
        horizontal=True,
    )

    # ----------------- 单场景查看 -----------------
    if mode == "单场景查看":
        scenario_label = st.selectbox(
            "选择场景",
            options=list(scenario_map.keys()),
            format_func=lambda s: s,
        )
        base_dir = scenario_map[scenario_label]

        csv_files = sorted(base_dir.glob("monitor__*_fill_ratio.csv"))
        if not csv_files:
            st.info(f"在场景目录 {base_dir} 下未找到 monitor__*_fill_ratio.csv")
            st.stop()

        # 默认优先 outer_1
        default_idx = 0
        for i, p in enumerate(csv_files):
            if p.name == "monitor__outer_1_fill_ratio.csv":
                default_idx = i
                break

        picked = st.selectbox(
            f"选择监控 CSV（来自场景：{scenario_label}）",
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
            f"场景: {scenario_label} | 文件: {picked.name} | "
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
                file_name=f"filtered__{scenario_label}__{picked.name}",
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

    # ----------------- 多场景对比 -----------------
    else:
        st.subheader("多场景对比：同一设备在多个场景下的 fill_ratio 曲线")

        # 1. 选择要对比的场景（目录来自 scenario_map）
        labels = list(scenario_map.keys())
        picked_scenarios = st.multiselect(
            "选择要对比的场景（至少两个）",
            options=labels,
            default=labels[:2] if len(labels) >= 2 else labels,
        )

        # 2. 用 JSON meta.id 作为“场景名”
        #    scenario_id_map: folder_name -> meta.id（找不到就退回 folder_name）
        scenario_id_map: dict[str, str] = {}

        if picked_scenarios:
            for folder_name in picked_scenarios:
                # 默认先用文件夹名兜底
                meta_id = folder_name
                json_path = None

                # 特殊情况：[当前 output] 通常没有对应 JSON，直接用名字即可
                if folder_name != "[当前 output]" and INPUT_DIR.exists():
                    # 精确匹配：<folder>.json
                    exact = list(INPUT_DIR.glob(f"{folder_name}.json"))
                    if exact:
                        json_path = exact[0]
                    else:
                        # 模糊匹配：文件名里包含 folder_name
                        fuzzy = [p for p in INPUT_DIR.glob("*.json") if folder_name in p.stem]
                        if fuzzy:
                            json_path = fuzzy[0]

                    if json_path is not None and json_path.exists():
                        try:
                            with open(json_path, "r", encoding="utf-8") as f:
                                cfg = json.load(f)
                            meta_id = cfg.get("meta", {}).get("id", folder_name)
                        except Exception:
                            # 解析失败就用 folder_name
                            meta_id = folder_name

                scenario_id_map[folder_name] = meta_id

        # 展示选中的场景名（用 meta.id）
        if picked_scenarios:
            st.caption("选中场景（JSON meta.id）：")
            for folder in picked_scenarios:
                scene_name = scenario_id_map.get(folder, folder)
                st.code(scene_name, language=None)

        if len(picked_scenarios) < 2:
            st.info("请至少选择两个场景进行对比。")
            st.stop()

        # 3. 图例名称（场景显示名）可编辑，默认 = meta.id
        st.subheader("场景图例名称（可编辑）")
        display_name_map: dict[str, str] = {}

        with st.expander("展开编辑场景图例名称（可选）", expanded=False):
            for folder in picked_scenarios:
                default_name = scenario_id_map.get(folder, folder)
                display_name = st.text_input(
                    f"场景 {folder} 的图例名称",
                    value=default_name,
                    key=f"legend_name_{folder}",
                    help="这里填写的名字会显示在图表图例、统计表和对比数据列名中。",
                )
                display_name_map[folder] = display_name

        # 确保没有编辑时也有默认值（仍用 meta.id）
        for folder in picked_scenarios:
            display_name_map.setdefault(folder, scenario_id_map.get(folder, folder))

        # 4. 场景目录映射（内部仍然用“文件夹名”作为 key）
        scenario_dirs = {name: scenario_map[name] for name in picked_scenarios}

        # 5. 找到所有场景共同拥有的监控 CSV（同一个设备）
        file_sets: list[set[str]] = []
        for name, d in scenario_dirs.items():
            files = {p.name for p in d.glob("monitor__*_fill_ratio.csv")}
            file_sets.append(files)

        common_files = sorted(set.intersection(*file_sets)) if file_sets else []

        if not common_files:
            st.warning("所选场景之间不存在共同的监控文件，无法对比。")
            st.stop()

        device_file_name = st.selectbox(
            "选择需要对比的设备监控（同名 CSV）",
            options=common_files,
        )

        # 6. 全局 action / status 过滤配置
        st.subheader("全局 Filters（对所有场景统一生效）")

        all_actions: set[str] = set()
        all_status: set[str] = set()
        raw_map: dict[str, pd.DataFrame] = {}

        for name, d in scenario_dirs.items():
            df_raw = _load_csv(d / device_file_name)
            raw_map[name] = df_raw

            if "action" in df_raw.columns:
                all_actions.update(
                    df_raw["action"].dropna().astype(str).unique().tolist()
                )
            if "status" in df_raw.columns:
                all_status.update(
                    df_raw["status"].dropna().astype(str).unique().tolist()
                )

        all_actions = sorted(all_actions)
        all_status = sorted(all_status)

        col_f1, col_f2, col_f3 = st.columns([0.4, 0.4, 0.2])

        with col_f1:
            picked_actions_cmp = st.multiselect(
                "action（全局）",
                options=all_actions,
                default=all_actions,
            )

        with col_f2:
            picked_status_cmp = st.multiselect(
                "status（全局）",
                options=all_status,
                default=all_status,
            )

        with col_f3:
            remove_dup_cmp = st.toggle(
                "业务去重",
                value=True,
            )

        # 7. 按过滤规则生成每个场景的时间序列：series_map[folder] = Series(time -> fill_ratio)
        series_map: dict[str, pd.Series] = {}

        for name, df_raw in raw_map.items():
            df = df_raw.copy()

            if remove_dup_cmp:
                df = _dedup_monitor_rows(df)

            if picked_actions_cmp:
                df = df[df["action"].astype(str).isin(set(picked_actions_cmp))]
            if picked_status_cmp and "status" in df.columns:
                df = df[df["status"].astype(str).isin(set(picked_status_cmp))]

            if df.empty:
                continue

            s = (
                df[["time", "fill_ratio"]]
                .groupby("time", as_index=True)["fill_ratio"]
                .mean()
                .sort_index()
            )
            if not s.empty:
                # key 仍然用“内部场景名”（文件夹名），避免显示名重复导致丢线
                series_map[name] = s

        if not series_map:
            st.warning("筛选后全部为空，无可对比数据。")
            st.stop()

        # 8. 合并为宽表：index=time，列=内部场景名（文件夹名）
        cmp_df = pd.DataFrame(series_map)

        # 9. 标题（可编辑）
        default_title = f"设备 {device_file_name} — 多场景曲线对比"
        title_str = st.text_input("图标题（可编辑）", value=default_title)
        st.subheader(title_str)

        # 10. 用 Plotly 画折线图：横轴=仿真时间，纵轴=充满率
        #     先转成长表：time, scenario_internal, fill_ratio，再映射显示名
        plot_df = cmp_df.reset_index().rename(columns={"index": "time"})

        long_df = plot_df.melt(
            id_vars="time",
            var_name="scenario_internal",
            value_name="fill_ratio",
        )

        # 使用 display_name_map 作为最终图例名称
        long_df["scenario"] = long_df["scenario_internal"].map(
            lambda n: display_name_map.get(n, scenario_id_map.get(n, n))
        )

        fig = px.line(
            long_df,
            x="time",
            y="fill_ratio",
            color="scenario",  # 按“图例名称”区分多条线
            labels={
                "time": "仿真时间",
                "fill_ratio": "充满率",
                "scenario": "场景",
            },
        )

        # 坐标轴和交互行为设置：
        # - dragmode="pan"：拖动是平移
        # - fixedrange=True：禁止缩放（但仍可平移）
        fig.update_layout(
            xaxis_title="仿真时间",
            yaxis_title="充满率",
            legend_title_text="场景",
            dragmode="pan",
        )
        fig.update_xaxes(fixedrange=True)
        fig.update_yaxes(fixedrange=True)

        # 交互配置：
        # - scrollZoom=False：滚轮不缩放
        # - 去掉缩放相关按钮，只保留基本工具
        st.plotly_chart(
            fig,
            use_container_width=True,
            config={
                "scrollZoom": False,
                "modeBarButtonsToRemove": [
                    "zoom", "zoomIn", "zoomOut",
                    "autoScale", "resetScale2d",
                    "zoom2d", "zoomIn2d", "zoomOut2d",
                    "select2d", "lasso2d",
                ],
            },
        )

        # 11. 首次满仓时间统计（fill_ratio ≥ 1）
        st.subheader("首次满仓时间统计")

        # ➕ 新增：是否显示小数点
        show_decimal = st.toggle("显示小数点", value=True)

        records = []
        for name, s in series_map.items():
            mask_full = s >= 1.0
            if mask_full.any():
                first_t = s.index[mask_full][0]
                first_val = first_t
            else:
                first_val = "无"

            # ➕ 控制显示格式
            if first_val != "无":
                first_val = float(first_val)
                if not show_decimal:
                    # 不显示小数 → 取整
                    first_val = int(round(first_val))

            records.append(
                {
                    "场景名": display_name_map.get(name, scenario_id_map.get(name, name)),
                    "首次满仓时间": first_val,
                }
            )

        stat_df = pd.DataFrame(records)


        # 排序："无" 放最后
        def sort_key(v):
            return float("inf") if v == "无" else v


        stat_df = stat_df.sort_values(
            by="首次满仓时间",
            key=lambda col: col.map(sort_key),
        )

        st.dataframe(
            stat_df,
            use_container_width=True,
            height=min(300, 60 + 30 * len(stat_df)),
            hide_index=True  # 👈 加上这一行即可隐藏索引
        )

        # 12. 对比数据明细表（列名用“图例名称”，便于阅读）
        st.subheader("对比数据")
        cmp_df_display = cmp_df.rename(
            columns={
                name: display_name_map.get(name, scenario_id_map.get(name, name))
                for name in cmp_df.columns
            }
        )
        st.dataframe(
            cmp_df_display.reset_index().rename(columns={"index": "time"}).head(300),
            use_container_width=True,
        )

# ==========================================
# 仿真运行 Tab（支持批量 & 归档）
# ==========================================
with tab_sim:
    st.header("▶️ 仿真控制器（支持批量运行 & 输出归档）")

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

                                with st.spinner(f"[{idx}/{n}] 正在加载并运行场景: {scenario_name} ..."):
                                    # 加载场景配置与日志
                                    scfg = load_scenario(scenario_name)
                                    get_logger(filename=scenario_name)  # 初始化日志

                                    # 针对本场景的 SimManagerConfig
                                    manager = SimManager(scenario_cfg=scfg,)
                                    st.text(f"场景 {scenario_name} 初始化完成，开始运行...")

                                    t0 = time.time()

                                    # 运行：如果 override_until > 0，则统一覆盖
                                    if override_until > 0:
                                        manager.run(until=float(override_until))
                                    else:
                                        manager.run()

                                    t1 = time.time()
                                    st.text(f'final sim time: {manager.env.now}')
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
