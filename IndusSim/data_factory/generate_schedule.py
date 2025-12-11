# import streamlit as st
# import json
# from pathlib import Path
# import streamlit.components.v1 as components
#
# # ================== 配置区域 ==================
# st.set_page_config(
#     page_title="产线路由可视化 (侧边栏版)",
#     page_icon="🚀",
#     layout="wide",
#     initial_sidebar_state="expanded"
# )
#
# # 默认数据路径
# DEFAULT_JSON_PATH = Path(r"C:\Users\msr\Desktop\working_Codex\pulper_sim_new\IndusSim\input\device_info.json")
#
#
# # ================== 数据处理核心逻辑 ==================
#
# def process_raw_data(raw_json_dict):
#     """核心解析函数"""
#     if not raw_json_dict:
#         return {}
#
#     raw_presets = raw_json_dict.get("routing_presets", {})
#     processed_data = {}
#
#     for device_id, plans in raw_presets.items():
#         if isinstance(plans, list) or not isinstance(plans, dict):
#             continue
#
#         device_plans = {}
#         for plan_name, edge_list in plans.items():
#             if not isinstance(edge_list, list):
#                 continue
#
#             clean_edges = []
#             srcs = set()
#             dsts = set()
#             nodes = set()
#
#             for edge in edge_list:
#                 edge_str = str(edge)
#                 if "_to_" in edge_str:
#                     s, d = edge_str.split("_to_", 1)
#                     s, d = s.strip(), d.strip()
#                     clean_edges.append((s, d))
#                     srcs.add(s);
#                     dsts.add(d)
#                     nodes.add(s);
#                     nodes.add(d)
#
#             roots = list(srcs - dsts)
#             leaves = list(dsts - srcs)
#
#             if not roots and str(device_id) in nodes:
#                 roots = [str(device_id)]
#
#             device_plans[plan_name] = {
#                 "edges": clean_edges,
#                 "roots": roots,
#                 "leaves": leaves
#             }
#
#         if device_plans:
#             processed_data[str(device_id)] = device_plans
#
#     return processed_data
#
#
# @st.cache_data
# def load_data_from_path(json_path):
#     """从本地路径加载"""
#     path_obj = Path(json_path)
#     if not path_obj.exists():
#         return None
#     try:
#         with path_obj.open("r", encoding="utf-8") as f:
#             data = json.load(f)
#         return process_raw_data(data)
#     except Exception as e:
#         st.error(f"读取本地文件出错: {e}")
#         return None
#
#
# # ================== 可视化生成 ==================
#
# def generate_mermaid_code(items_to_render, data_source):
#     if not items_to_render:
#         return None
#
#     graph_def = ["graph LR"]
#     graph_def.append("classDef nodeStart fill:#22c55e,color:#fff,stroke:none;")
#     graph_def.append("classDef nodeEnd fill:#3b82f6,color:#fff,stroke:none;")
#     graph_def.append("classDef nodeNorm fill:#475569,color:#fff,stroke:none;")
#     graph_def.append("linkStyle default stroke:#cbd5e1,stroke-width:2px;")
#
#     node_map = {}
#     node_counter = 0
#
#     def get_safe_id(raw_name):
#         nonlocal node_counter
#         if raw_name not in node_map:
#             node_map[raw_name] = f"n{node_counter}"
#             node_counter += 1
#         return node_map[raw_name]
#
#     def clean_label(raw_name):
#         return raw_name.replace('"', "'")
#
#     edge_set = set()
#     root_set = set()
#     leaf_set = set()
#     all_nodes = set()
#
#     for item in items_to_render:
#         dev, plan = item["dev"], item["plan"]
#         if dev not in data_source or plan not in data_source[dev]:
#             continue
#
#         info = data_source[dev][plan]
#
#         for src, dst in info["edges"]:
#             s_id = get_safe_id(src)
#             d_id = get_safe_id(dst)
#             edge_set.add(f'{s_id}["{clean_label(src)}"] --> {d_id}["{clean_label(dst)}"]')
#             all_nodes.add(src)
#             all_nodes.add(dst)
#
#         root_set.update(info["roots"])
#         leaf_set.update(info["leaves"])
#
#     graph_def.extend(list(edge_set))
#
#     for raw in all_nodes:
#         nid = get_safe_id(raw)
#         if raw in root_set:
#             graph_def.append(f"class {nid} nodeStart")
#         elif raw in leaf_set:
#             graph_def.append(f"class {nid} nodeEnd")
#         else:
#             graph_def.append(f"class {nid} nodeNorm")
#
#     return "\n".join(graph_def)
#
#
# def render_mermaid_html(mermaid_code, height=700):
#     html_content = f"""
#     <!DOCTYPE html>
#     <html>
#     <head>
#         <script src="https://cdn.jsdelivr.net/npm/mermaid/dist/mermaid.min.js"></script>
#         <script>
#             mermaid.initialize({{ startOnLoad: true, theme: 'base', flowchart: {{ curve: 'basis' }} }});
#         </script>
#         <style>
#             body {{ font-family: sans-serif; display: flex; justify-content: center; margin: 0; }}
#             #graphDiv {{ width: 100%; }}
#         </style>
#     </head>
#     <body>
#         <div class="mermaid" id="graphDiv">
#             {mermaid_code}
#         </div>
#     </body>
#     </html>
#     """
#     components.html(html_content, height=height, scrolling=True)
#
#
# # ================== 主程序 ==================
#
# def main():
#     # Session State 初始化
#     if "routes" not in st.session_state:
#         st.session_state.routes = []
#     if "counter" not in st.session_state:
#         st.session_state.counter = 0
#
#     # ---------------------------------------------------------
#     # ★★★ 左侧侧边栏 (Sidebar) ★★★
#     # ---------------------------------------------------------
#     with st.sidebar:
#         st.title("🔧 配置面板")
#
#         # 1. 文件加载
#         uploaded_file = st.file_uploader("上传 device_info.json (可选)", type="json")
#         data = None
#
#         if uploaded_file is not None:
#             try:
#                 raw_content = json.load(uploaded_file)
#                 data = process_raw_data(raw_content)
#                 st.success("✅ 已使用上传文件")
#             except Exception as e:
#                 st.error(f"JSON 解析失败: {e}")
#
#         if data is None:
#             if DEFAULT_JSON_PATH.exists():
#                 data = load_data_from_path(DEFAULT_JSON_PATH)
#             else:
#                 st.warning(f"⚠️ 未找到默认文件，请上传。")
#                 st.stop()
#
#         if not data:
#             st.error("数据加载失败")
#             st.stop()
#
#         st.divider()
#
#         # 2. 添加组合控件
#         st.subheader("添加线路")
#         dev_list = sorted(list(data.keys()))
#         selected_dev = st.selectbox("设备 (Device)", dev_list)
#
#         plan_list = []
#         if selected_dev:
#             plan_list = sorted(list(data[selected_dev].keys()))
#         selected_plan = st.selectbox("线路 (Plan)", plan_list)
#
#         col_add, col_clear = st.columns(2)
#         add_btn = col_add.button("➕ 添加", use_container_width=True, type="primary")
#         clear_btn = col_clear.button("🗑️ 清空", use_container_width=True)
#
#         # 处理添加/清空逻辑
#         if add_btn and selected_dev and selected_plan:
#             exists = any(r["dev"] == selected_dev and r["plan"] == selected_plan for r in st.session_state.routes)
#             if not exists:
#                 st.session_state.routes.append({
#                     "id": st.session_state.counter,
#                     "dev": selected_dev,
#                     "plan": selected_plan,
#                     "active": True
#                 })
#                 st.session_state.counter += 1
#             else:
#                 st.toast(f"已存在", icon="⚠️")
#
#         if clear_btn:
#             st.session_state.routes = []
#             st.rerun()
#
#         st.divider()
#
#         # 3. ★★★ 已选列表 (移到这里) ★★★
#         st.subheader(f"已选列表 ({len(st.session_state.routes)})")
#
#         if st.session_state.routes:
#             # 全选/反选
#             col_all, col_none = st.columns(2)
#             if col_all.button("全选", key="btn_all"):
#                 for r in st.session_state.routes: r["active"] = True
#                 st.rerun()
#             if col_none.button("全不选", key="btn_none"):
#                 for r in st.session_state.routes: r["active"] = False
#                 st.rerun()
#
#             # 列表容器 (可滚动)
#             with st.container(height=400, border=True):
#                 indices_to_remove = []
#                 for i, route in enumerate(st.session_state.routes):
#                     # 侧边栏较窄，调整列比例: [勾选] [文字] [删除]
#                     c_chk, c_txt, c_del = st.columns([0.15, 0.7, 0.15])
#
#                     # 勾选框
#                     is_active = c_chk.checkbox(
#                         "Sel",
#                         value=route["active"],
#                         key=f"chk_{route['id']}",
#                         label_visibility="collapsed"
#                     )
#                     st.session_state.routes[i]["active"] = is_active
#
#                     # 文字信息 (设备名加粗，线路名换行变小)
#                     c_txt.markdown(
#                         f"**{route['dev']}**<br><span style='color:grey;font-size:12px'>{route['plan']}</span>",
#                         unsafe_allow_html=True
#                     )
#
#                     # 删除按钮
#                     if c_del.button("✖", key=f"del_{route['id']}", help="删除"):
#                         indices_to_remove.append(i)
#
#                 # 执行删除
#                 if indices_to_remove:
#                     for i in sorted(indices_to_remove, reverse=True):
#                         del st.session_state.routes[i]
#                     st.rerun()
#         else:
#             st.caption("暂无数据，请在上方添加")
#
#     # ---------------------------------------------------------
#     # ★★★ 右侧主区域 (Main Area) ★★★
#     # ---------------------------------------------------------
#
#     st.title("🚀 产线路由可视化")
#
#     # 筛选激活项
#     active_items = [r for r in st.session_state.routes if r["active"]]
#
#     if not st.session_state.routes:
#         st.info("👈 请在左侧侧边栏添加线路组合")
#     elif not active_items:
#         st.warning("👈 请在左侧侧边栏勾选至少一条线路")
#     else:
#         # 生成图表
#         mermaid_code = generate_mermaid_code(active_items, data)
#
#         # 显示图表 (高度调高一点，因为现在横向空间很大)
#         if mermaid_code:
#             with st.container(border=True):
#                 render_mermaid_html(mermaid_code, height=700)
#         else:
#             st.error("图表生成失败")
#
#     # 底部统计
#     st.caption(f"当前展示: {len(active_items)} 条线路")
#
#
# if __name__ == "__main__":
#     main()
#
#


# import streamlit as st
# import json
# from pathlib import Path
# import time
# import streamlit.components.v1 as components
# import pandas as pd
# import plotly.express as px
# from datetime import datetime, timedelta
#
# # ================== 配置区域 ==================
# st.set_page_config(
#     page_title="产线调度仿真系统",
#     page_icon="🏭",
#     layout="wide",
#     initial_sidebar_state="expanded"
# )
#
# # 默认数据路径
# DEFAULT_JSON_PATH = Path(r"C:\Users\msr\Desktop\working_Codex\pulper_sim_new\IndusSim\input\device_info.json")
#
#
# # ================== 数据处理函数 ==================
#
# @st.cache_data
# def load_data(json_path):
#     """加载并解析 JSON 数据"""
#     path_obj = Path(json_path)
#     if not path_obj.exists():
#         return None
#
#     with path_obj.open("r", encoding="utf-8") as f:
#         data = json.load(f)
#
#     raw_presets = data.get("routing_presets", {})
#     processed_data = {}
#
#     for device_id, plans in raw_presets.items():
#         if isinstance(plans, list) or not isinstance(plans, dict):
#             continue
#
#         device_plans = {}
#         for plan_name, edge_list in plans.items():
#             if not isinstance(edge_list, list):
#                 continue
#
#             clean_edges = []
#             srcs = set()
#             dsts = set()
#             nodes = set()
#
#             for edge in edge_list:
#                 edge_str = str(edge)
#                 if "_to_" in edge_str:
#                     s, d = edge_str.split("_to_", 1)
#                     s, d = s.strip(), d.strip()
#                     clean_edges.append((s, d))
#                     srcs.add(s);
#                     dsts.add(d)
#                     nodes.add(s);
#                     nodes.add(d)
#
#             roots = list(srcs - dsts)
#             leaves = list(dsts - srcs)
#
#             if not roots and str(device_id) in nodes:
#                 roots = [str(device_id)]
#
#             device_plans[plan_name] = {
#                 "edges": clean_edges,
#                 "roots": roots,
#                 "leaves": leaves
#             }
#
#         if device_plans:
#             processed_data[str(device_id)] = device_plans
#
#     return processed_data
#
#
# def generate_mermaid_code(items_to_render, data_source):
#     """生成 Mermaid 图表代码"""
#     if not items_to_render:
#         return None
#
#     graph_def = ["graph LR"]
#     graph_def.append("classDef nodeStart fill:#22c55e,color:#fff,stroke:none;")
#     graph_def.append("classDef nodeEnd fill:#3b82f6,color:#fff,stroke:none;")
#     graph_def.append("classDef nodeNorm fill:#475569,color:#fff,stroke:none;")
#     graph_def.append("linkStyle default stroke:#cbd5e1,stroke-width:2px;")
#
#     node_map = {}
#     node_counter = 0
#
#     def get_safe_id(raw_name):
#         nonlocal node_counter
#         if raw_name not in node_map:
#             node_map[raw_name] = f"n{node_counter}"
#             node_counter += 1
#         return node_map[raw_name]
#
#     def clean_label(raw_name):
#         return raw_name.replace('"', "'")
#
#     edge_set = set()
#     root_set = set()
#     leaf_set = set()
#     all_nodes = set()
#
#     for item in items_to_render:
#         dev, plan = item["dev"], item["plan"]
#         if dev not in data_source or plan not in data_source[dev]:
#             continue
#
#         info = data_source[dev][plan]
#
#         for src, dst in info["edges"]:
#             s_id = get_safe_id(src)
#             d_id = get_safe_id(dst)
#             edge_set.add(f'{s_id}["{clean_label(src)}"] --> {d_id}["{clean_label(dst)}"]')
#             all_nodes.add(src)
#             all_nodes.add(dst)
#
#         root_set.update(info["roots"])
#         leaf_set.update(info["leaves"])
#
#     graph_def.extend(list(edge_set))
#
#     for raw in all_nodes:
#         nid = get_safe_id(raw)
#         if raw in root_set:
#             graph_def.append(f"class {nid} nodeStart")
#         elif raw in leaf_set:
#             graph_def.append(f"class {nid} nodeEnd")
#         else:
#             graph_def.append(f"class {nid} nodeNorm")
#
#     return "\n".join(graph_def)
#
#
# def render_mermaid_html(mermaid_code, height=600):
#     html_content = f"""
#     <!DOCTYPE html>
#     <html>
#     <head>
#         <script src="https://cdn.jsdelivr.net/npm/mermaid/dist/mermaid.min.js"></script>
#         <script>
#             mermaid.initialize({{ startOnLoad: true, theme: 'base', flowchart: {{ curve: 'basis' }} }});
#         </script>
#         <style>
#             body {{ font-family: sans-serif; display: flex; justify-content: center; margin: 0; background-color: #fff; }}
#             #graphDiv {{ width: 100%; }}
#         </style>
#     </head>
#     <body>
#         <div class="mermaid" id="graphDiv">
#             {mermaid_code}
#         </div>
#     </body>
#     </html>
#     """
#     components.html(html_content, height=height, scrolling=True)
#
#
# # ================== 主程序 ==================
#
# def main():
#     # 1. 数据加载与侧边栏配置
#     # 注意：为了让Tab2也能用数据，数据加载放在最外面
#
#     # 初始化 Session State
#     if "routes" not in st.session_state:
#         st.session_state.routes = []
#     if "counter" not in st.session_state:
#         st.session_state.counter = 0
#     # ★ 新增：调度任务列表
#     if "schedule_tasks" not in st.session_state:
#         st.session_state.schedule_tasks = []
#
#     # --- 侧边栏 ---
#     with st.sidebar:
#         st.header("🔧 全局配置")
#
#         uploaded_file = st.file_uploader("上传 device_info.json", type="json")
#         data = None
#
#         if uploaded_file is not None:
#             try:
#                 content = json.load(uploaded_file)
#                 # 简单模拟 load_data 逻辑
#                 raw_presets = content.get("routing_presets", {})
#                 # ... (此处省略重复的解析逻辑，实际建议将 load_data 拆分为 process_data 以复用)
#                 # 为演示方便，这里还是依赖 load_data 重新加载本地路径或报错
#                 # 建议：如果做产品化，需重构 load_data 支持直接传入字典
#                 st.warning("暂不支持直接解析上传文件流，请确保本地路径正确或修改代码支持流解析。")
#             except Exception as e:
#                 st.error(f"JSON 解析失败: {e}")
#
#         if data is None:
#             data = load_data(DEFAULT_JSON_PATH)
#
#         if not data:
#             st.error(f"未找到数据文件: {DEFAULT_JSON_PATH}")
#             st.stop()
#
#         st.success(f"已加载 {len(data)} 个设备配置")
#         st.divider()
#
#         # === 侧边栏内容仅针对 Tab 1 (路由组合) ===
#         st.subheader("🧩 [路由组合] 配置")
#
#         dev_list = sorted(list(data.keys()))
#         selected_dev = st.selectbox("选择设备", dev_list, key="sb_dev")
#
#         plan_list = []
#         if selected_dev:
#             plan_list = sorted(list(data[selected_dev].keys()))
#         selected_plan = st.selectbox("选择线路", plan_list, key="sb_plan")
#
#         col_sb1, col_sb2 = st.columns(2)
#         with col_sb1:
#             add_btn = st.button("➕ 添加", use_container_width=True, type="primary")
#         with col_sb2:
#             clear_btn = st.button("🗑️ 清空", use_container_width=True)
#
#         if add_btn and selected_dev and selected_plan:
#             exists = any(r["dev"] == selected_dev and r["plan"] == selected_plan for r in st.session_state.routes)
#             if not exists:
#                 st.session_state.routes.append({
#                     "id": st.session_state.counter,
#                     "dev": selected_dev,
#                     "plan": selected_plan,
#                     "active": True
#                 })
#                 st.session_state.counter += 1
#             else:
#                 st.toast(f"已存在", icon="⚠️")
#
#         if clear_btn:
#             st.session_state.routes = []
#             st.rerun()
#
#         st.markdown("---")
#
#         # === 侧边栏：已选列表 (仅针对 Tab 1) ===
#         st.subheader(f"已选列表 ({len(st.session_state.routes)})")
#         if st.session_state.routes:
#             col_all, col_none = st.columns(2)
#             if col_all.button("全选"):
#                 for r in st.session_state.routes: r["active"] = True
#                 st.rerun()
#             if col_none.button("全不选"):
#                 for r in st.session_state.routes: r["active"] = False
#                 st.rerun()
#
#             with st.container(height=350, border=True):
#                 indices_to_remove = []
#                 for i, route in enumerate(st.session_state.routes):
#                     c_chk, c_txt, c_del = st.columns([0.15, 0.7, 0.15])
#
#                     is_active = c_chk.checkbox("Sel", value=route["active"], key=f"chk_{route['id']}",
#                                                label_visibility="collapsed")
#                     st.session_state.routes[i]["active"] = is_active
#
#                     c_txt.markdown(
#                         f"**{route['dev']}**<br><span style='color:gray;font-size:12px'>{route['plan']}</span>",
#                         unsafe_allow_html=True)
#
#                     if c_del.button("✖", key=f"del_{route['id']}"):
#                         indices_to_remove.append(i)
#
#                 if indices_to_remove:
#                     for i in sorted(indices_to_remove, reverse=True):
#                         del st.session_state.routes[i]
#                     st.rerun()
#         else:
#             st.caption("暂无数据")
#
#     # ================== 主界面内容 ==================
#     st.title("🏭 产线仿真系统")
#
#     # 使用 Tab 分隔不同功能
#     tab1, tab2 = st.tabs(["🧩 路由组合视图", "📅 生产调度仿真"])
#
#     # ================== Tab 1: 原有的路由组合 ==================
#     with tab1:
#         st.subheader("路由流程图预览")
#         active_items = [r for r in st.session_state.routes if r["active"]]
#
#         if not st.session_state.routes:
#             st.info("👈 请在左侧侧边栏添加线路组合")
#         elif not active_items:
#             st.warning("👈 请在左侧侧边栏勾选至少一条线路")
#         else:
#             mermaid_code = generate_mermaid_code(active_items, data)
#             with st.container(border=True):
#                 if mermaid_code:
#                     render_mermaid_html(mermaid_code, height=600)
#                 else:
#                     st.error("图表生成失败")
#         st.caption(f"当前展示: {len(active_items)} 条线路")
#
#     # ================== Tab 2: 生产调度仿真 (新功能) ==================
#     with tab2:
#         st.subheader("生产任务调度")
#
#         # 1. 任务输入区
#         with st.container(border=True):
#             st.markdown("**添加新任务**")
#             c1, c2, c3, c4, c5 = st.columns([2, 2, 2, 2, 1])
#
#             # 使用已加载的数据填充下拉框
#             sch_dev_list = sorted(list(data.keys()))
#             sch_dev = c1.selectbox("设备", sch_dev_list, key="sch_dev")
#
#             sch_plan_list = sorted(list(data[sch_dev].keys())) if sch_dev else []
#             sch_plan = c2.selectbox("线路", sch_plan_list, key="sch_plan")
#
#             # 时间选择
#             sch_date = c3.date_input("开始日期", datetime.now())
#             sch_time = c3.time_input("开始时间", datetime.now())
#
#             # 时长
#             sch_duration = c4.number_input("加工时长(分钟)", min_value=10, value=60, step=10)
#
#             # 添加按钮
#             if c5.button("下发任务", use_container_width=True, type="primary"):
#                 start_dt = datetime.combine(sch_date, sch_time)
#                 end_dt = start_dt + timedelta(minutes=sch_duration)
#
#                 new_task = {
#                     "Task": sch_plan,  # 显示在条上的文字
#                     "Start": start_dt,
#                     "Finish": end_dt,
#                     "Resource": sch_dev,  # 纵坐标：设备
#                     "PlanKey": sch_plan,  # 用于查找路由的key
#                     "DeviceKey": sch_dev  # 用于查找路由的key
#                 }
#                 st.session_state.schedule_tasks.append(new_task)
#                 st.rerun()
#
#         # 2. 甘特图展示区
#         if st.session_state.schedule_tasks:
#             # 转换为 DataFrame
#             df = pd.DataFrame(st.session_state.schedule_tasks)
#
#             # 绘制甘特图
#             # y=Resource (设备), x_start=Start, x_end=Finish, color=Resource (区分颜色)
#             fig = px.timeline(
#                 df,
#                 x_start="Start",
#                 x_end="Finish",
#                 y="Resource",
#                 color="Resource",
#                 hover_data=["Task"],
#                 text="Task",
#                 title="生产排程甘特图 (点击色块查看路由)"
#             )
#
#             # 优化图表布局
#             fig.update_yaxes(categoryorder="category ascending", title="碎浆机设备")
#             fig.update_xaxes(title="时间轴")
#             fig.update_layout(
#                 height=400,
#                 showlegend=False,
#                 margin=dict(l=10, r=10, t=40, b=10)
#             )
#
#             # ★★★ 交互核心：监听点击事件 ★★★
#             # selection_mode="points" 表示点击某个点（条）
#             event = st.plotly_chart(fig, use_container_width=True, on_select="rerun", selection_mode="points")
#
#             # 3. 解析点击事件并显示路由
#             st.subheader("当前任务路由详情")
#
#             selected_task = None
#
#             # 检查是否有选中事件
#             if event and event.selection and event.selection["points"]:
#                 # 获取选中点的索引
#                 point_index = event.selection["points"][0]["point_index"]
#                 # 从原始数据中获取对应的任务信息
#                 if point_index < len(st.session_state.schedule_tasks):
#                     selected_task = st.session_state.schedule_tasks[point_index]
#
#             if selected_task:
#                 st.info(f"当前选中任务: **{selected_task['DeviceKey']}** - {selected_task['PlanKey']} "
#                         f"({selected_task['Start'].strftime('%H:%M')} ~ {selected_task['Finish'].strftime('%H:%M')})")
#
#                 # 构造 Mermaid 数据
#                 item_to_render = [{"dev": selected_task['DeviceKey'], "plan": selected_task['PlanKey']}]
#                 mermaid_code = generate_mermaid_code(item_to_render, data)
#
#                 with st.container(border=True):
#                     if mermaid_code:
#                         render_mermaid_html(mermaid_code, height=500)
#                     else:
#                         st.error("无法生成该任务的路由图")
#             else:
#                 st.caption("👆 请点击上方甘特图中的某个任务条，在此处查看其对应的管路流向。")
#
#             # 清空任务按钮
#             if st.button("清空所有调度任务"):
#                 st.session_state.schedule_tasks = []
#                 st.rerun()
#
#         else:
#             st.info("暂无调度任务，请在上方添加。")
#
#
# if __name__ == "__main__":
#     main()


# import streamlit as st
# import json
# from pathlib import Path
# import streamlit.components.v1 as components
# import pandas as pd
# import plotly.express as px
# from datetime import datetime, timedelta, time
# import uuid
#
# # ================== 配置区域 ==================
# st.set_page_config(
#     page_title="产线排程仿真系统 V19.0 (极简版)",
#     page_icon="🏭",
#     layout="wide",
#     initial_sidebar_state="expanded"
# )
#
# DEFAULT_JSON_PATH = Path(r"C:\Users\msr\Desktop\working_Codex\pulper_sim_new\IndusSim\input\device_info.json")
#
#
# # ================== CSS 样式注入 ==================
# def inject_custom_css():
#     st.markdown("""
#         <style>
#             [data-testid="stSidebar"] { background-color: #f8fafc; border-right: 1px solid #e2e8f0; }
#             .sidebar-header { font-size: 1.2rem; font-weight: 700; color: #0f172a; margin-bottom: 20px; border-bottom: 2px solid #3b82f6; padding-bottom: 10px; }
#             .route-card-container {
#                 background-color: white; border: 1px solid #e2e8f0; border-radius: 8px; padding: 10px; margin-bottom: 8px;
#                 box-shadow: 0 1px 2px rgba(0,0,0,0.05); transition: all 0.2s ease;
#             }
#             .route-card-container:hover { border-color: #60a5fa; box-shadow: 0 4px 6px -1px rgba(59, 130, 246, 0.1); }
#             .device-badge { display: inline-block; background-color: #eff6ff; color: #1d4ed8; font-size: 12px; font-weight: 700; padding: 2px 8px; border-radius: 12px; border: 1px solid #dbeafe; }
#             .plan-text { font-size: 12px; color: #64748b; font-family: monospace; display: flex; align-items: center; gap: 4px; }
#             .block-container { padding-top: 2rem; }
#         </style>
#     """, unsafe_allow_html=True)
#
#
# # ================== 数据处理核心 ==================
#
# def process_raw_data(raw_json_dict):
#     if not raw_json_dict: return {}
#     raw_presets = raw_json_dict.get("routing_presets", {})
#     processed_data = {}
#     for device_id, plans in raw_presets.items():
#         if isinstance(plans, list) or not isinstance(plans, dict): continue
#         device_plans = {}
#         for plan_name, edge_list in plans.items():
#             if not isinstance(edge_list, list): continue
#             clean_edges = []
#             srcs, dsts, nodes = set(), set(), set()
#             for edge in edge_list:
#                 edge_str = str(edge)
#                 if "_to_" in edge_str:
#                     s, d = edge_str.split("_to_", 1)
#                     s, d = s.strip(), d.strip()
#                     clean_edges.append((s, d))
#                     srcs.add(s);
#                     dsts.add(d);
#                     nodes.add(s);
#                     nodes.add(d)
#             roots = list(srcs - dsts);
#             leaves = list(dsts - srcs)
#             if not roots and str(device_id) in nodes: roots = [str(device_id)]
#             device_plans[plan_name] = {"edges": clean_edges, "roots": roots, "leaves": leaves}
#         if device_plans: processed_data[str(device_id)] = device_plans
#     return processed_data
#
#
# @st.cache_data
# def load_data_from_path(json_path):
#     path_obj = Path(json_path)
#     if not path_obj.exists(): return None
#     try:
#         with path_obj.open("r", encoding="utf-8") as f:
#             return process_raw_data(json.load(f))
#     except Exception as e:
#         st.error(f"读取错误: {e}"); return None
#
#
# # ================== 可视化生成 ==================
#
# def generate_mermaid_code(items_to_render, data_source):
#     if not items_to_render: return None
#     graph_def = ["graph LR", "classDef nodeStart fill:#22c55e,color:#fff,stroke:none;",
#                  "classDef nodeEnd fill:#3b82f6,color:#fff,stroke:none;",
#                  "classDef nodeNorm fill:#475569,color:#fff,stroke:none;",
#                  "linkStyle default stroke:#cbd5e1,stroke-width:2px;"]
#
#     node_map = {};
#     node_counter = 0
#
#     def get_safe_id(raw):
#         nonlocal node_counter
#         if raw not in node_map: node_map[raw] = f"n{node_counter}"; node_counter += 1
#         return node_map[raw]
#
#     def clean_label(raw):
#         return raw.replace('"', "'")
#
#     edge_set, root_set, leaf_set, all_nodes = set(), set(), set(), set()
#     for item in items_to_render:
#         dev, plan = item["dev"], item["plan"]
#         if dev not in data_source or plan not in data_source[dev]: continue
#         info = data_source[dev][plan]
#         for src, dst in info["edges"]:
#             s_id, d_id = get_safe_id(src), get_safe_id(dst)
#             edge_set.add(f'{s_id}["{clean_label(src)}"] --> {d_id}["{clean_label(dst)}"]')
#             all_nodes.add(src);
#             all_nodes.add(dst)
#         root_set.update(info["roots"]);
#         leaf_set.update(info["leaves"])
#
#     graph_def.extend(list(edge_set))
#     for raw in all_nodes:
#         nid = get_safe_id(raw)
#         if raw in root_set:
#             graph_def.append(f"class {nid} nodeStart")
#         elif raw in leaf_set:
#             graph_def.append(f"class {nid} nodeEnd")
#         else:
#             graph_def.append(f"class {nid} nodeNorm")
#     return "\n".join(graph_def)
#
#
# def render_mermaid_html(mermaid_code, height=600):
#     html = f"""<!DOCTYPE html><html><head><script src="https://cdn.jsdelivr.net/npm/mermaid/dist/mermaid.min.js"></script>
#     <script>mermaid.initialize({{ startOnLoad: true, theme: 'base', flowchart: {{ curve: 'basis' }} }});</script>
#     <style>body {{ font-family: sans-serif; display: flex; justify-content: center; margin: 0; background: #fff; }} #graphDiv {{ width: 100%; }}</style>
#     </head><body><div class="mermaid" id="graphDiv">{mermaid_code}</div></body></html>"""
#     components.html(html, height=height, scrolling=True)
#
#
# # ================== 主程序 ==================
#
# def main():
#     inject_custom_css()
#     if "routes" not in st.session_state: st.session_state.routes = []
#     if "counter" not in st.session_state: st.session_state.counter = 0
#     if "schedule_tasks" not in st.session_state: st.session_state.schedule_tasks = []
#
#     with st.sidebar:
#         st.markdown('<div class="sidebar-header">🏭 仿真配置中心</div>', unsafe_allow_html=True)
#         with st.expander("📂 数据源配置", expanded=False):
#             uploaded_file = st.file_uploader("上传 device_info.json", type="json")
#
#         data = None
#         if uploaded_file:
#             try:
#                 data = process_raw_data(json.load(uploaded_file)); st.success("✅ 已使用上传文件")
#             except:
#                 st.error("JSON 解析失败")
#         if data is None and DEFAULT_JSON_PATH.exists(): data = load_data_from_path(DEFAULT_JSON_PATH)
#         if not data: st.error("❌ 数据未加载"); st.stop()
#
#         st.success(f"已加载 {len(data)} 台设备配置")
#         st.markdown("---")
#         st.caption("以下配置仅用于 [路由组合视图]")
#
#         dev_list = sorted(list(data.keys()))
#         s_dev = st.selectbox("设备", dev_list, key="sb_dev")
#         plan_list = sorted(list(data[s_dev].keys())) if s_dev else []
#         s_plan = st.selectbox("线路", plan_list, key="sb_plan")
#
#         c1, c2 = st.columns(2)
#         if c1.button("➕ 添加", use_container_width=True):
#             if not any(r["dev"] == s_dev and r["plan"] == s_plan for r in st.session_state.routes):
#                 st.session_state.routes.append(
#                     {"id": st.session_state.counter, "dev": s_dev, "plan": s_plan, "active": True})
#                 st.session_state.counter += 1
#         if c2.button("🗑️ 清空", use_container_width=True): st.session_state.routes = []; st.rerun()
#
#         if st.session_state.routes:
#             st.markdown("##### 已选列表")
#             with st.container(height=300, border=True):
#                 rm_indices = []
#                 for i, r in enumerate(st.session_state.routes):
#                     cols = st.columns([0.15, 0.7, 0.15])
#                     r["active"] = cols[0].checkbox("S", value=r["active"], key=f"c_{r['id']}",
#                                                    label_visibility="collapsed")
#                     cols[1].markdown(
#                         f"""<div class="route-card-container"><span class="device-badge">{r['dev']}</span><br><span class="plan-text">{r['plan']}</span></div>""",
#                         unsafe_allow_html=True)
#                     if cols[2].button("✖", key=f"d_{r['id']}"): rm_indices.append(i)
#                 if rm_indices:
#                     for i in sorted(rm_indices, reverse=True): del st.session_state.routes[i]; st.rerun()
#
#     st.title("🏭 智能产线排程系统")
#     tab1, tab2 = st.tabs(["🧩 路由组合视图", "📅 生产排程甘特图"])
#
#     # Tab 1: 静态路由
#     with tab1:
#         st.subheader("静态路由预览")
#         active = [r for r in st.session_state.routes if r["active"]]
#         if not st.session_state.routes:
#             st.info("请在左侧添加线路")
#         elif not active:
#             st.warning("请在左侧勾选线路")
#         else:
#             code = generate_mermaid_code(active, data)
#             with st.container(border=True):
#                 if code: render_mermaid_html(code, height=600)
#
#     # Tab 2: 生产排程
#     with tab2:
#         with st.expander("⚙️ 排班全局设置", expanded=True):
#             cols = st.columns(4)
#             schedule_date = cols[0].date_input("排班日期", datetime.now())
#             start_time = cols[1].time_input("班次开始", time(8, 0))
#             end_time = cols[2].time_input("班次结束", time(20, 0))
#             global_start = datetime.combine(schedule_date, start_time)
#             global_end = datetime.combine(schedule_date, end_time)
#             if global_end < global_start: global_end += timedelta(days=1)
#             cols[3].metric("排班时长", f"{(global_end - global_start).total_seconds() / 3600:.1f} H")
#
#         st.subheader("✍️ 任务调度")
#         with st.container(border=True):
#             c1, c2, c3, c4, c5 = st.columns([2, 2, 2, 2, 1])
#             all_devices = sorted(list(data.keys()))
#             sch_dev = c1.selectbox("调度设备", all_devices, key="sch_dev")
#             sch_plan = c2.selectbox("运行线路", sorted(list(data[sch_dev].keys())) if sch_dev else [], key="sch_plan")
#             task_start_time = c3.time_input("任务开始", start_time)
#             task_duration = c4.number_input("运行时长(分)", 30, 480, 60, step=10)
#
#             if c5.button("🚀 下发", use_container_width=True, type="primary"):
#                 t_start = datetime.combine(schedule_date, task_start_time)
#                 if t_start < global_start: t_start += timedelta(days=1)
#                 t_end = t_start + timedelta(minutes=task_duration)
#                 st.session_state.schedule_tasks.append({
#                     "id": str(uuid.uuid4()),
#                     "Task": sch_plan,  # 依然存储名称用于悬停提示
#                     "Start": t_start,
#                     "Finish": t_end,
#                     "Resource": sch_dev,
#                     "PlanKey": sch_plan,
#                     "DeviceKey": sch_dev
#                 })
#                 st.rerun()
#
#         st.subheader("📊 排程可视化")
#
#         if st.session_state.schedule_tasks:
#             df = pd.DataFrame(st.session_state.schedule_tasks)
#         else:
#             df = pd.DataFrame(columns=["id", "Task", "Start", "Finish", "Resource", "PlanKey", "DeviceKey"])
#
#         if not df.empty:
#             fig = px.timeline(
#                 df, x_start="Start", x_end="Finish", y="Resource",
#                 color="Resource",
#                 # ★★★ 移除 text 参数，不显示文字 ★★★
#                 # text="Task",
#                 hover_data={"Task": True, "Start": True, "Finish": True, "Resource": False, "id": False,
#                             "DeviceKey": False, "PlanKey": False},
#                 category_orders={"Resource": all_devices},
#                 custom_data=["id", "DeviceKey", "PlanKey"],
#                 color_discrete_sequence=px.colors.qualitative.Pastel
#             )
#         else:
#             fig = px.timeline(
#                 pd.DataFrame([{"Resource": d, "Start": global_start, "Finish": global_start} for d in all_devices]),
#                 x_start="Start", x_end="Finish", y="Resource")
#             fig.update_traces(opacity=0)
#
#         dynamic_height = max(300, 120 + (len(all_devices) * 60))
#
#         fig.update_layout(
#             xaxis_range=[global_start, global_end],
#             yaxis_range=[-0.5, len(all_devices) - 0.5],
#             bargap=0.5,  # 细条风格
#             plot_bgcolor='white',
#             font=dict(family="Arial, sans-serif", size=14, color="#334155"),
#             xaxis=dict(title=None, showgrid=True, gridcolor='#f1f5f9', gridwidth=1, tickformat="%H:%M",
#                        tickfont=dict(size=14, weight="bold"), side="top"),
#             yaxis=dict(title=None, showgrid=True, gridcolor='#f1f5f9',
#                        tickfont=dict(size=15, weight="bold", color="#1e293b")),
#             showlegend=False,
#             height=dynamic_height,
#             margin=dict(l=20, r=20, t=60, b=20),
#             hoverlabel=dict(bgcolor="white", font_size=13, font_family="Arial")
#         )
#
#         fig.update_traces(
#             marker_line_color='white', marker_line_width=2, opacity=0.9,
#             # ★★★ 移除文字定位属性 ★★★
#             # textposition="inside"
#         )
#
#         event = st.plotly_chart(fig, use_container_width=True, on_select="rerun", selection_mode="points")
#
#         st.subheader("🔍 任务路由详情")
#         selected_task = None
#         if event and event.selection and event.selection["points"]:
#             try:
#                 selected_point = event.selection["points"][0]
#                 clicked_id = selected_point["customdata"][0]
#                 for task in st.session_state.schedule_tasks:
#                     if task["id"] == clicked_id: selected_task = task; break
#             except:
#                 pass
#
#         if selected_task:
#             st.success(
#                 f"选中任务：**{selected_task['DeviceKey']}** ({selected_task['Start'].strftime('%H:%M')} - {selected_task['Finish'].strftime('%H:%M')})")
#             mermaid_data = [{"dev": selected_task['DeviceKey'], "plan": selected_task['PlanKey']}]
#             code = generate_mermaid_code(mermaid_data, data)
#             with st.container(border=True):
#                 if code:
#                     render_mermaid_html(code, height=500)
#                 else:
#                     st.error("无法生成路由")
#         else:
#             st.info("👆 点击图表色块查看路由")
#
#         if st.button("🗑️ 清空排程", type="secondary"):
#             st.session_state.schedule_tasks = []
#             st.rerun()
#
#
# if __name__ == "__main__":
#     main()


import streamlit as st
import json
from pathlib import Path
import streamlit.components.v1 as components
import pandas as pd
import plotly.express as px
from datetime import datetime, timedelta, time
import uuid

# ================== 配置区域 ==================
st.set_page_config(
    page_title="产线排程仿真系统 V20.0 (智能防冲突)",
    page_icon="🛡️",
    layout="wide",
    initial_sidebar_state="expanded"
)

DEFAULT_JSON_PATH = Path(r"C:\Users\msr\Desktop\working_Codex\pulper_sim_new\IndusSim\input\device_info.json")


# ================== CSS 样式注入 ==================
def inject_custom_css():
    st.markdown("""
        <style>
            [data-testid="stSidebar"] { background-color: #f8fafc; border-right: 1px solid #e2e8f0; }
            .sidebar-header { font-size: 1.2rem; font-weight: 700; color: #0f172a; margin-bottom: 20px; border-bottom: 2px solid #3b82f6; padding-bottom: 10px; }
            .route-card-container {
                background-color: white; border: 1px solid #e2e8f0; border-radius: 8px; padding: 10px; margin-bottom: 8px;
                box-shadow: 0 1px 2px rgba(0,0,0,0.05); transition: all 0.2s ease;
            }
            .route-card-container:hover { border-color: #60a5fa; box-shadow: 0 4px 6px -1px rgba(59, 130, 246, 0.1); }
            .device-badge { display: inline-block; background-color: #eff6ff; color: #1d4ed8; font-size: 12px; font-weight: 700; padding: 2px 8px; border-radius: 12px; border: 1px solid #dbeafe; }
            .plan-text { font-size: 12px; color: #64748b; font-family: monospace; display: flex; align-items: center; gap: 4px; }
            .block-container { padding-top: 2rem; }
        </style>
    """, unsafe_allow_html=True)


# ================== 数据处理核心逻辑 ==================

def process_raw_data(raw_json_dict):
    if not raw_json_dict: return {}
    raw_presets = raw_json_dict.get("routing_presets", {})
    processed_data = {}
    for device_id, plans in raw_presets.items():
        if isinstance(plans, list) or not isinstance(plans, dict): continue
        device_plans = {}
        for plan_name, edge_list in plans.items():
            if not isinstance(edge_list, list): continue
            clean_edges = []
            srcs, dsts, nodes = set(), set(), set()
            for edge in edge_list:
                edge_str = str(edge)
                if "_to_" in edge_str:
                    s, d = edge_str.split("_to_", 1)
                    s, d = s.strip(), d.strip()
                    clean_edges.append((s, d))
                    srcs.add(s);
                    dsts.add(d);
                    nodes.add(s);
                    nodes.add(d)
            roots = list(srcs - dsts);
            leaves = list(dsts - srcs)
            if not roots and str(device_id) in nodes: roots = [str(device_id)]
            device_plans[plan_name] = {"edges": clean_edges, "roots": roots, "leaves": leaves}
        if device_plans: processed_data[str(device_id)] = device_plans
    return processed_data


@st.cache_data
def load_data_from_path(json_path):
    path_obj = Path(json_path)
    if not path_obj.exists(): return None
    try:
        with path_obj.open("r", encoding="utf-8") as f:
            return process_raw_data(json.load(f))
    except Exception as e:
        st.error(f"读取错误: {e}"); return None


# ================== 可视化生成 ==================

def generate_mermaid_code(items_to_render, data_source):
    if not items_to_render: return None
    graph_def = ["graph LR", "classDef nodeStart fill:#22c55e,color:#fff,stroke:none;",
                 "classDef nodeEnd fill:#3b82f6,color:#fff,stroke:none;",
                 "classDef nodeNorm fill:#475569,color:#fff,stroke:none;",
                 "linkStyle default stroke:#cbd5e1,stroke-width:2px;"]

    node_map = {};
    node_counter = 0

    def get_safe_id(raw):
        nonlocal node_counter
        if raw not in node_map: node_map[raw] = f"n{node_counter}"; node_counter += 1
        return node_map[raw]

    def clean_label(raw):
        return raw.replace('"', "'")

    edge_set, root_set, leaf_set, all_nodes = set(), set(), set(), set()
    for item in items_to_render:
        dev, plan = item["dev"], item["plan"]
        if dev not in data_source or plan not in data_source[dev]: continue
        info = data_source[dev][plan]
        for src, dst in info["edges"]:
            s_id, d_id = get_safe_id(src), get_safe_id(dst)
            edge_set.add(f'{s_id}["{clean_label(src)}"] --> {d_id}["{clean_label(dst)}"]')
            all_nodes.add(src);
            all_nodes.add(dst)
        root_set.update(info["roots"]);
        leaf_set.update(info["leaves"])

    graph_def.extend(list(edge_set))
    for raw in all_nodes:
        nid = get_safe_id(raw)
        if raw in root_set:
            graph_def.append(f"class {nid} nodeStart")
        elif raw in leaf_set:
            graph_def.append(f"class {nid} nodeEnd")
        else:
            graph_def.append(f"class {nid} nodeNorm")
    return "\n".join(graph_def)


def render_mermaid_html(mermaid_code, height=500):
    html = f"""<!DOCTYPE html><html><head><script src="https://cdn.jsdelivr.net/npm/mermaid/dist/mermaid.min.js"></script>
    <script>mermaid.initialize({{ startOnLoad: true, theme: 'base', flowchart: {{ curve: 'basis' }} }});</script>
    <style>
        body {{ margin:0; padding:0; display:flex; justify-content:center; align-items:center; min-height:100vh; background-color:#fff; font-family:sans-serif; overflow:hidden; }}
        #graphDiv {{ width:100%; display:flex; justify-content:center; align-items:center; }}
        svg {{ max-width:95% !important; height:auto !important; max-height:95vh !important; }}
    </style></head><body><div class="mermaid" id="graphDiv">{mermaid_code}</div></body></html>"""
    components.html(html, height=height, scrolling=False)


# ================== 主程序 ==================

def main():
    inject_custom_css()
    if "routes" not in st.session_state: st.session_state.routes = []
    if "counter" not in st.session_state: st.session_state.counter = 0
    if "schedule_tasks" not in st.session_state: st.session_state.schedule_tasks = []

    with st.sidebar:
        st.markdown('<div class="sidebar-header">🏭 仿真配置中心</div>', unsafe_allow_html=True)
        with st.expander("📂 数据源配置", expanded=False):
            uploaded_file = st.file_uploader("上传 device_info.json", type="json")

        data = None
        if uploaded_file:
            try:
                data = process_raw_data(json.load(uploaded_file)); st.success("✅ 已使用上传文件")
            except:
                st.error("JSON 解析失败")
        if data is None and DEFAULT_JSON_PATH.exists(): data = load_data_from_path(DEFAULT_JSON_PATH)
        if not data: st.error("❌ 数据未加载"); st.stop()

        st.success(f"已加载 {len(data)} 台设备配置")
        st.markdown("---")
        st.caption("以下配置仅用于 [路由组合视图]")

        dev_list = sorted(list(data.keys()))
        s_dev = st.selectbox("设备", dev_list, key="sb_dev")
        plan_list = sorted(list(data[s_dev].keys())) if s_dev else []
        s_plan = st.selectbox("线路", plan_list, key="sb_plan")

        c1, c2 = st.columns(2)
        if c1.button("➕ 添加", use_container_width=True):
            if not any(r["dev"] == s_dev and r["plan"] == s_plan for r in st.session_state.routes):
                st.session_state.routes.append(
                    {"id": st.session_state.counter, "dev": s_dev, "plan": s_plan, "active": True})
                st.session_state.counter += 1
        if c2.button("🗑️ 清空", use_container_width=True): st.session_state.routes = []; st.rerun()

        if st.session_state.routes:
            st.markdown("##### 已选列表")
            with st.container(height=300, border=True):
                rm_indices = []
                for i, r in enumerate(st.session_state.routes):
                    cols = st.columns([0.15, 0.7, 0.15])
                    r["active"] = cols[0].checkbox("S", value=r["active"], key=f"c_{r['id']}",
                                                   label_visibility="collapsed")
                    cols[1].markdown(
                        f"""<div class="route-card-container"><span class="device-badge">{r['dev']}</span><br><span class="plan-text">{r['plan']}</span></div>""",
                        unsafe_allow_html=True)
                    if cols[2].button("✖", key=f"d_{r['id']}"): rm_indices.append(i)
                if rm_indices:
                    for i in sorted(rm_indices, reverse=True): del st.session_state.routes[i]; st.rerun()

    st.title("🏭 智能产线排程系统")
    tab1, tab2 = st.tabs(["🧩 路由组合视图", "📅 生产排程甘特图"])

    # Tab 1: 静态路由
    with tab1:
        st.subheader("静态路由预览")
        active = [r for r in st.session_state.routes if r["active"]]
        if not st.session_state.routes:
            st.info("请在左侧添加线路")
        elif not active:
            st.warning("请在左侧勾选线路")
        else:
            code = generate_mermaid_code(active, data)
            with st.container(border=True):
                if code: render_mermaid_html(code, height=600)

    # Tab 2: 生产排程
    with tab2:
        with st.expander("⚙️ 排班全局设置", expanded=True):
            cols = st.columns(4)
            schedule_date = cols[0].date_input("排班日期", datetime.now())
            start_time = cols[1].time_input("班次开始", time(8, 0))
            end_time = cols[2].time_input("班次结束", time(20, 0))
            global_start = datetime.combine(schedule_date, start_time)
            global_end = datetime.combine(schedule_date, end_time)
            if global_end < global_start: global_end += timedelta(days=1)
            cols[3].metric("排班时长", f"{(global_end - global_start).total_seconds() / 3600:.1f} H")

        st.subheader("✍️ 任务调度")
        with st.container(border=True):
            c1, c2, c3, c4, c5 = st.columns([2, 2, 2, 2, 1])
            all_devices = sorted(list(data.keys()))
            sch_dev = c1.selectbox("调度设备", all_devices, key="sch_dev")
            sch_plan = c2.selectbox("运行线路", sorted(list(data[sch_dev].keys())) if sch_dev else [], key="sch_plan")
            task_start_time = c3.time_input("任务开始", start_time)
            task_duration = c4.number_input("运行时长(分)", 30, 480, 60, step=10)

            if c5.button("🚀 下发", use_container_width=True, type="primary"):
                # 1. 计算时间
                t_start = datetime.combine(schedule_date, task_start_time)
                if t_start < global_start: t_start += timedelta(days=1)
                t_end = t_start + timedelta(minutes=task_duration)

                # ★★★ 核心新增：冲突检测逻辑 ★★★
                is_conflict = False
                conflict_msg = ""

                for task in st.session_state.schedule_tasks:
                    # 只有同一设备才需要检测
                    if task['Resource'] == sch_dev:
                        # 冲突条件：(StartA < EndB) and (StartB < EndA)
                        if t_start < task['Finish'] and task['Start'] < t_end:
                            is_conflict = True
                            conflict_start = task['Start'].strftime('%H:%M')
                            conflict_end = task['Finish'].strftime('%H:%M')
                            conflict_msg = f"设备【{sch_dev}】在 {conflict_start}~{conflict_end} 已被占用！"
                            break

                if is_conflict:
                    st.error(f"❌ 调度失败：{conflict_msg}")
                else:
                    # 无冲突，正常添加
                    st.session_state.schedule_tasks.append({
                        "id": str(uuid.uuid4()),
                        "Task": sch_plan,
                        "Start": t_start,
                        "Finish": t_end,
                        "Resource": sch_dev,
                        "PlanKey": sch_plan,
                        "DeviceKey": sch_dev
                    })
                    st.success("✅ 任务已下发")
                    st.rerun()

        st.subheader("📊 排程可视化")

        if st.session_state.schedule_tasks:
            df = pd.DataFrame(st.session_state.schedule_tasks)
        else:
            df = pd.DataFrame(columns=["id", "Task", "Start", "Finish", "Resource", "PlanKey", "DeviceKey"])

        if not df.empty:
            fig = px.timeline(
                df, x_start="Start", x_end="Finish", y="Resource",
                color="Resource",
                hover_data={"Task": True, "Start": True, "Finish": True, "Resource": False, "id": False,
                            "DeviceKey": False, "PlanKey": False},
                category_orders={"Resource": all_devices},
                custom_data=["id", "DeviceKey", "PlanKey"],
                color_discrete_sequence=px.colors.qualitative.Pastel
            )
        else:
            fig = px.timeline(
                pd.DataFrame([{"Resource": d, "Start": global_start, "Finish": global_start} for d in all_devices]),
                x_start="Start", x_end="Finish", y="Resource")
            fig.update_traces(opacity=0)

        dynamic_height = max(300, 120 + (len(all_devices) * 60))

        fig.update_layout(
            xaxis_range=[global_start, global_end],
            yaxis_range=[-0.5, len(all_devices) - 0.5],
            bargap=0.5,
            plot_bgcolor='white',
            font=dict(family="Arial, sans-serif", size=14, color="#334155"),
            xaxis=dict(title=None, showgrid=True, gridcolor='#f1f5f9', gridwidth=1, tickformat="%H:%M",
                       tickfont=dict(size=14, weight="bold"), side="top"),
            yaxis=dict(title=None, showgrid=True, gridcolor='#f1f5f9',
                       tickfont=dict(size=15, weight="bold", color="#1e293b")),
            showlegend=False,
            height=dynamic_height,
            margin=dict(l=20, r=20, t=60, b=20),
            hoverlabel=dict(bgcolor="white", font_size=13, font_family="Arial")
        )

        fig.update_traces(marker_line_color='white', marker_line_width=2, opacity=0.9)

        event = st.plotly_chart(fig, use_container_width=True, on_select="rerun", selection_mode="points")

        st.subheader("🔍 任务路由详情")
        selected_task = None
        if event and event.selection and event.selection["points"]:
            try:
                selected_point = event.selection["points"][0]
                clicked_id = selected_point["customdata"][0]
                for task in st.session_state.schedule_tasks:
                    if task["id"] == clicked_id: selected_task = task; break
            except:
                pass

        if selected_task:
            st.success(
                f"选中任务：**{selected_task['DeviceKey']}** ({selected_task['Start'].strftime('%H:%M')} - {selected_task['Finish'].strftime('%H:%M')})")
            mermaid_data = [{"dev": selected_task['DeviceKey'], "plan": selected_task['PlanKey']}]
            code = generate_mermaid_code(mermaid_data, data)
            with st.container(border=True):
                if code:
                    render_mermaid_html(code, height=500)
                else:
                    st.error("无法生成路由")
        else:
            st.info("👆 点击图表色块查看路由")

        if st.button("🗑️ 清空排程", type="secondary"):
            st.session_state.schedule_tasks = []
            st.rerun()


if __name__ == "__main__":
    main()