
"""
产线排程仿真工具(Production Scheduling Simulation System) V25.0

【系统简介】
    这是一个基于 Streamlit 的交互式 Web 应用程序，用于模拟工厂生产线的设备路由连接与生产任务排程。
    系统集成了数据解析、静态拓扑可视化、动态甘特图调度、冲突检测以及本地数据导出等核心功能。

【核心功能模块】
    1. 数据源管理 (Sidebar):
       - 支持加载本地默认 `device_info.json` 或用户上传配置文件。
       - 侧边栏提供静态路由的组合拼装与列表管理（支持多选/删除）。

    2. 路由组合视图 (Tab 1):
       - 根据侧边栏选中的线路组合，动态生成 Mermaid.js 流程图。
       - 使用 iframe 封装渲染，确保图表居中且自适应缩放。

    3. 生产排程甘特图 (Tab 2):
       - 全局排班设置：自定义排班日期与起止时间，锁定时间轴范围。
       - 任务调度控制台：支持设备/线路选择、时间设定。
       - **智能冲突检测**：下发任务时自动检测同一设备的时间占用冲突，防止重叠。
       - 交互式甘特图：基于 Plotly 绘制，支持点击任务条查看详情。
       - UI 深度美化：采用柔和配色、去文字化条形图、自适应高度布局。

    4. 数据导出与管理:
       - 支持单任务删除与全局清空。
       - **本地保存**：集成 Tkinter 调用系统原生“另存为”对话框，将排程数据导出为标准 JSON 格式。

【依赖库】
    - streamlit: Web 应用框架
    - pandas: 数据处理
    - plotly.express: 交互式甘特图绘制
    - streamlit.components.v1: 嵌入 HTML/JS (Mermaid)
    - tkinter: 本地文件保存对话框

【版本信息】
    Version: 25.0 (Final Complete Edition)
    Last Updated: 2025,12/12
    Author: yao
"""
import sys
import os
from pathlib import Path

# ================== 0. 路径修复 ==================
current_path = Path(__file__).resolve()
project_root = current_path
while project_root.name != 'IndusSim':
    if project_root == project_root.parent: break
    project_root = project_root.parent

if project_root.name == 'IndusSim':
    root_dir = str(project_root.parent)
    if root_dir not in sys.path:
        sys.path.insert(0, root_dir)
        print(f"✅ Path fixed: {root_dir}")
else:
    print("⚠️ Path warning: 'IndusSim' folder not found.")

# ================== 1. 正常导入 ==================
import streamlit as st
import json
import streamlit.components.v1 as components
import pandas as pd
import plotly.express as px
from datetime import datetime, timedelta, time
import uuid
import tkinter as tk
from tkinter import filedialog

try:
    from IndusSim.ui_factory.ui_header import language_selector_top
    from IndusSim.ui_factory.i18n import tr
except ImportError as e:
    st.error(f"❌ Module Import Error: {e}")
    st.stop()

# ================== 2. 基础配置 ==================
st.set_page_config(
    page_title="Production Scheduling System V28.0",
    page_icon="🏭",
    layout="wide",
    initial_sidebar_state="expanded"
)

DEFAULT_JSON_PATH = Path(r"C:\Users\msr\Desktop\working_Codex\pulper_sim_new\IndusSim\input\device_info.json")


# ================== 3. 数据处理 ==================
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
        st.error(f"Read Error: {e}"); return None


# ================== 4. 可视化生成 ==================
def generate_mermaid_code(items_to_render, data_source):
    if not items_to_render: return None
    graph_def = ["graph LR;"]
    graph_def.append("classDef nodeStart fill:#22c55e,color:#fff,stroke:none;")
    graph_def.append("classDef nodeEnd fill:#3b82f6,color:#fff,stroke:none;")
    graph_def.append("classDef nodeNorm fill:#475569,color:#fff,stroke:none;")
    graph_def.append("linkStyle default stroke:#cbd5e1,stroke-width:2px;")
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
            edge_set.add(f'{s_id}["{clean_label(src)}"] --> {d_id}["{clean_label(dst)}"];')
            all_nodes.add(src);
            all_nodes.add(dst)
        root_set.update(info["roots"]);
        leaf_set.update(info["leaves"])
    graph_def.extend(list(edge_set))
    for raw in all_nodes:
        nid = get_safe_id(raw)
        if raw in root_set:
            graph_def.append(f"class {nid} nodeStart;")
        elif raw in leaf_set:
            graph_def.append(f"class {nid} nodeEnd;")
        else:
            graph_def.append(f"class {nid} nodeNorm;")
    return "\n".join(graph_def)


def render_mermaid_html(mermaid_code, height=500):
    if not mermaid_code: return
    html = f"""<!DOCTYPE html><html><head><script src="https://cdn.jsdelivr.net/npm/mermaid/dist/mermaid.min.js"></script><script>mermaid.initialize({{ startOnLoad: true, theme: 'base', flowchart: {{ curve: 'basis' }} }});</script><style>body {{ margin:0; padding:0; display:flex; justify-content:center; align-items:center; min-height:100vh; background-color:#fff; font-family:sans-serif; overflow:hidden; }} #graphDiv {{ width:100%; display:flex; justify-content:center; }} svg {{ max-width:90% !important; height:auto !important; max-height:90vh !important; }}</style></head><body><div class="mermaid" id="graphDiv">{mermaid_code}</div></body></html>"""
    components.html(html, height=height, scrolling=False)


# ================== 5. 文件保存 ==================
def save_file_dialog(json_data):
    try:
        root = tk.Tk();
        root.attributes('-topmost', True);
        root.withdraw()
        default_name = f"schedule_{datetime.now().strftime('%Y%m%d_%H%M')}.json"
        path = filedialog.asksaveasfilename(title="Save As", initialfile=default_name, defaultextension=".json",
                                            filetypes=[("JSON", "*.json")])
        root.destroy()
        if path:
            with open(path, 'w', encoding='utf-8') as f: f.write(json_data)
            return path
    except Exception as e:
        return f"Error: {e}"
    return None


# ================== 6. 主程序 ==================
def main():
    language_selector_top()
    if "routes" not in st.session_state: st.session_state.routes = []
    if "counter" not in st.session_state: st.session_state.counter = 0
    if "schedule_tasks" not in st.session_state: st.session_state.schedule_tasks = []

    with st.sidebar:
        st.markdown(f'<div class="sidebar-header">{tr("Config Center")}</div>', unsafe_allow_html=True)
        with st.expander(f"📂 {tr('Data Source')}", expanded=False):
            uploaded_file = st.file_uploader(tr("Upload Config"), type="json")

        data = None
        if uploaded_file:
            try:
                data = process_raw_data(json.load(uploaded_file)); st.success("✅ " + tr("File Loaded"))
            except:
                st.error("❌ " + tr("JSON Parse Error"))
        if data is None and DEFAULT_JSON_PATH.exists(): data = load_data_from_path(DEFAULT_JSON_PATH)
        if not data: st.error("❌ " + tr("Data Not Loaded")); st.stop()

        st.success(f"{tr('Devices Loaded')}: {len(data)}")
        st.markdown("---")
        st.caption(tr("Routing View Config"))

        dev_list = sorted(list(data.keys()))
        s_dev = st.selectbox(tr("Select Device"), dev_list, key="sb_dev")
        plan_list = sorted(list(data[s_dev].keys())) if s_dev else []
        s_plan = st.selectbox(tr("Select Route"), plan_list, key="sb_plan")

        c1, c2 = st.columns(2)
        if c1.button(""+ tr("Add"), use_container_width=True):
            if not any(r["dev"] == s_dev and r["plan"] == s_plan for r in st.session_state.routes):
                st.session_state.routes.append(
                    {"id": st.session_state.counter, "dev": s_dev, "plan": s_plan, "active": True})
                st.session_state.counter += 1
        if c2.button("" + tr("Clear"), use_container_width=True): st.session_state.routes = []; st.rerun()

        if st.session_state.routes:
            st.markdown(f"##### {tr('Selected List')}")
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

    st.title("🏭 " + tr("Smart Production Scheduling"))
    tab1, tab2 = st.tabs(["🧩 " + tr("Routing View"), "📅 " + tr("Gantt Schedule")])

    # === Tab 1 ===
    with tab1:
        st.subheader(tr("Static Route Preview"))
        active = [r for r in st.session_state.routes if r["active"]]
        if not st.session_state.routes:
            st.info(tr("Hint Add"))
        elif not active:
            st.warning(tr("Hint Check"))
        else:
            code = generate_mermaid_code(active, data)
            with st.container(border=True):
                if code: render_mermaid_html(code, height=600)

    # === Tab 2 ===
    with tab2:
        with st.expander(f"⚙️ {tr('Global Schedule Settings')}", expanded=True):
            cols = st.columns(4)
            schedule_date = cols[0].date_input(tr("Schedule Date"), datetime.now())
            start_time = cols[1].time_input(tr("Shift Start"), time(8, 0))
            end_time = cols[2].time_input(tr("Shift End"), time(20, 0))
            global_start = datetime.combine(schedule_date, start_time)
            global_end = datetime.combine(schedule_date, end_time)
            if global_end < global_start: global_end += timedelta(days=1)
            cols[3].metric(tr("Total Duration"), f"{(global_end - global_start).total_seconds() / 3600:.1f} H")

        st.subheader("✍️" + tr("Task Dispatch Console"))
        with st.container(border=True):
            r1c1, r1c2 = st.columns(2)
            sch_dev = r1c1.selectbox(f"{tr('Select Device')}", sorted(list(data.keys())), key="sch_dev")
            sch_plan = r1c2.selectbox(f"{tr('Select Route')}", sorted(list(data[sch_dev].keys())) if sch_dev else [],
                                      key="sch_plan")

            r2c1, r2c2 = st.columns(2)
            task_start_time = r2c1.time_input(f"{tr('Start Time')}", start_time)
            task_duration = r2c2.number_input(f"{tr('Duration (mins)')}", 30, 480, 60, step=10)

            st.markdown("---")
            if st.button("🚀 " + tr("Dispatch Task"), use_container_width=True, type="primary"):
                t_start = datetime.combine(schedule_date, task_start_time)
                if t_start < global_start: t_start += timedelta(days=1)
                t_end = t_start + timedelta(minutes=task_duration)

                is_conflict = False
                conflict_msg = ""
                for task in st.session_state.schedule_tasks:
                    if task['Resource'] == sch_dev:
                        if t_start < task['Finish'] and task['Start'] < t_end:
                            is_conflict = True
                            conflict_msg = tr("Conflict Error", device=sch_dev, start=task['Start'].strftime('%H:%M'),
                                              end=task['Finish'].strftime('%H:%M'))
                            break

                if is_conflict:
                    st.error("❌ " + conflict_msg)
                else:
                    st.session_state.schedule_tasks.append(
                        {"id": str(uuid.uuid4()), "Task": f"{sch_plan}", "Start": t_start, "Finish": t_end,
                         "Resource": sch_dev, "PlanKey": sch_plan, "DeviceKey": sch_dev})
                    st.success("✅ " + tr("Task Dispatched"));
                    st.rerun()

        col_header, col_tools = st.columns([0.6, 0.4])
        with col_header:
            st.subheader("📊 " + tr("Schedule Visualization"))
        with col_tools:
            b1, b2 = st.columns([1, 1])
            with b1:
                if st.button("" + tr("Clear All"), type="secondary", use_container_width=True):
                    st.session_state.schedule_tasks = [];
                    st.rerun()
            with b2:
                if st.session_state.schedule_tasks:
                    if st.button("💾 " + tr("Save as JSON"), type="primary", use_container_width=True):
                        export = {"pulper_runs": [
                            {"pulper_id": t['DeviceKey'], "start": t['Start'].strftime("%H:%M:%S"),
                             "routing_plan": t['PlanKey'],
                             "process_time": int((t['Finish'] - t['Start']).total_seconds())} for t in
                            st.session_state.schedule_tasks]}
                        path = save_file_dialog(json.dumps(export, indent=2))
                        if path and not str(path).startswith("Error"): st.toast(tr("Save Success", path=path), icon="💾")
                else:
                    st.button("💾 " + tr("Save as JSON"), disabled=True, use_container_width=True)

        if st.session_state.schedule_tasks:
            df = pd.DataFrame(st.session_state.schedule_tasks)
        else:
            df = pd.DataFrame(columns=["id", "Task", "Start", "Finish", "Resource", "PlanKey", "DeviceKey"])

        if not df.empty:
            fig = px.timeline(
                df, x_start="Start", x_end="Finish", y="Resource", color="Resource",
                hover_data={"Task": True, "Start": True, "Finish": True, "Resource": False, "id": False,
                            "DeviceKey": False, "PlanKey": False},
                category_orders={"Resource": sorted(list(data.keys()))}, custom_data=["id", "DeviceKey", "PlanKey"],
                color_discrete_sequence=px.colors.qualitative.Pastel
            )
        else:
            fig = px.timeline(pd.DataFrame(
                [{"Resource": d, "Start": global_start, "Finish": global_start} for d in sorted(list(data.keys()))]),
                              x_start="Start", x_end="Finish", y="Resource")
            fig.update_traces(opacity=0)

        dynamic_height = max(300, 120 + (len(list(data.keys())) * 60))
        fig.update_layout(
            xaxis_range=[global_start, global_end], yaxis_range=[-0.5, len(data) - 0.5],
            bargap=0.5, plot_bgcolor='white', font=dict(family="Arial", size=14, color="#334155"),
            xaxis=dict(title=None, showgrid=True, gridcolor='#f1f5f9', side="top"),
            yaxis=dict(title=None, showgrid=True, gridcolor='#f1f5f9'), showlegend=False,
            height=dynamic_height, margin=dict(l=20, r=20, t=60, b=20)
        )
        fig.update_traces(marker_line_color='white', marker_line_width=2, opacity=0.9)
        event = st.plotly_chart(fig, use_container_width=True, on_select="rerun", selection_mode="points")

        st.subheader("🔍 " + tr("Task Details"))
        sel = None
        if event and event.selection and event.selection["points"]:
            try:
                cid = event.selection["points"][0]["customdata"][0]
                for t in st.session_state.schedule_tasks:
                    if t["id"] == cid: sel = t; break
            except:
                pass

        if sel:
            c_inf, c_del = st.columns([3, 1])
            with c_inf:
                st.info(
                    f"**{tr('Device')}**: {sel['DeviceKey']} | **{tr('Time')}**: {sel['Start'].strftime('%H:%M')}~{sel['Finish'].strftime('%H:%M')} | **{tr('Route')}**: {sel['PlanKey']}",
                    icon="📍")
            with c_del:
                st.write("")
                if st.button("🗑️ " + tr("Delete Task"), type="secondary", use_container_width=True, key="del_one"):
                    st.session_state.schedule_tasks = [t for t in st.session_state.schedule_tasks if
                                                       t['id'] != sel['id']]
                    st.rerun()
            code = generate_mermaid_code([{"dev": sel['DeviceKey'], "plan": sel['PlanKey']}], data)
            with st.container(border=True):
                if code: render_mermaid_html(code, height=500)
        else:
            st.info("👆 " + tr("Click Hint"))


if __name__ == "__main__":
    main()