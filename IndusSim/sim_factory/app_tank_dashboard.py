import os
import json
import glob
import pandas as pd
import streamlit as st
import plotly.express as px
from sim_settings import SimSetting
from sim_manager import SimManager
from data_loader import time_loader
from commons import ScenarioConfig, Scenario, PulperParams, TankParams




def list_tank_files(output_dir: str):
    """
    列出 output 目录下所有 tank_recorder_*.csv 文件，
    返回 [(label, full_path), ...]，label 用于 UI 显示。
    """
    pattern = os.path.join(output_dir, "tank_recorder_*.csv")
    files = sorted(glob.glob(pattern))
    options = []
    for f in files:
        label = os.path.basename(f)
        options.append((label, f))
    return options


def list_scenario_files(input_dir: str):
    """
    列出 input 目录下所有 scenario_config_*.json 文件
    """
    pattern = os.path.join(input_dir, "scenario_config_*.json")
    files = sorted(glob.glob(pattern))
    options = []
    for f in files:
        label = os.path.basename(f)
        options.append((label, f))
    return options


def load_tank_data(csv_path: str) -> pd.DataFrame:
    df = pd.read_csv(csv_path)
    # 如果有 timestamp 列，转成 datetime 方便画图
    if "timestamp" in df.columns:
        try:
            df["timestamp"] = pd.to_datetime(df["timestamp"])
        except Exception:
            pass
    return df


def sidebar_simulation_file_selector(output_dir: str):
    """Sidebar section 1: Select simulation output file"""
    st.sidebar.header("📊 1. Simulation File")
    
    options = list_tank_files(output_dir)
    if not options:
        st.sidebar.warning("No tank_recorder_*.csv files found.")
        return None

    labels = [o[0] for o in options]
    paths = {o[0]: o[1] for o in options}

    selected_label = st.sidebar.selectbox("Select tank recorder file", labels)
    csv_path = paths[selected_label]

    st.sidebar.info(f"Loaded: `{selected_label}`")
    return csv_path

def sidebar_scenario_config(input_dir: str, output_dir: str):
    """Sidebar section 2: Select scenario config and run simulation"""
    st.sidebar.markdown("---")
    st.sidebar.header("⚙️ 2. Scenario Configuration")

    scenario_files = list_scenario_files(input_dir)
    if not scenario_files:
        st.sidebar.warning("No scenario_config_*.json files found.")
        return None, None, None

    labels = [o[0] for o in scenario_files]
    paths = {o[0]: o[1] for o in scenario_files}

    selected_scenario_label = st.sidebar.selectbox(
        "Select scenario config",
        labels,
        key="scenario_selector"
    )
    scenario_path = paths[selected_scenario_label]

    with open(scenario_path, 'r') as f:
        config_data = json.load(f)

    st.sidebar.info(f"📝 Selected: `{selected_scenario_label}`")
    
    # Run Simulation Button in Sidebar
    st.sidebar.markdown("---")
    st.sidebar.markdown("### ▶️ Run Simulation")

    if st.sidebar.button("Run Simulation", key="run_sim_sidebar", use_container_width=True, type="primary"):
        try:
            with st.spinner("🔄 Running simulation..."):
                sim_start, sim_end = time_loader()

                # ✅ 直接用 SimSetting 的 JSON 加载函数，避免这里再手工解析
                from os.path import basename
                scenario_filename = basename(scenario_path)

                setting = SimSetting(sim_start, sim_end)
                setting.load_scenario_from_file(scenario_filename)

                sim_manager = SimManager(setting)
                sim_manager.run()
                sim_manager.show_info()

                st.sidebar.success("✅ Simulation completed!")
                st.sidebar.info(f"📁 Output: `{output_dir}`")
                st.rerun()

        except Exception as e:
            st.sidebar.error(f"❌ Simulation failed: {str(e)}")
            with st.sidebar.expander("Show error details"):
                st.exception(e)

    # Return config data, path, and label for editing
    return config_data, scenario_path, selected_scenario_label
def page_simulation_dashboard(csv_path: str):
    """主区域：Tank 仿真可视化页面（静态线 / 动画 / 原始表）"""
    if not csv_path:
        st.info("No simulation output file selected.")
        return

    df = load_tank_data(csv_path)

    # 统一过滤（多 Tank + action），三个子 tab 共用
    with st.expander("Filters", expanded=True):
        df_filtered = tank_and_action_filters(df)

    tab1, tab2, tab3 = st.tabs(["📈 Static Line", "🎞 Bar Animation", "📋 Raw Data"])

    with tab1:
        page_static_line(df_filtered)

    with tab2:
        page_bar_animation(df_filtered)

    with tab3:
        page_raw_table(df_filtered)

def page_config_editor(config_data: dict, scenario_path: str, output_dir: str, input_dir: str, scenario_label: str):
    """Display scenario config editor on main page (compatible with pulpers[] / tanks[])."""

    st.subheader("⚙️ Scenario Configuration Editor")

    # Show raw JSON for reference
    with st.expander("📄 View JSON Configuration", expanded=False):
        st.json(config_data)
    st.info(f"Editing: `{os.path.basename(scenario_path)}`")

    # ---- Ensure nested structures exist ----
    # pulpers: 支持两种格式：
    # 1) 旧版: { ... }
    # 2) 新版: [ { ... }, ... ]
    pulpers_raw = config_data.get("pulpers", [])
    if isinstance(pulpers_raw, list):
        pulpers_list = pulpers_raw
    else:
        pulpers_list = [pulpers_raw] if pulpers_raw else []

    if not pulpers_list:
        pulpers_list = [{
            "count": 1,
            "device_id_prefix": "CQSJ",
            "process_time": 900,
            "capacity": 10.0,
            "power": 10.0,
        }]
    # 目前 UI 只编辑第一个 pulper 类型
    pulpers_cfg = pulpers_list[0]

    # tanks: 同理，支持 list / dict；目前 UI 只编辑第一个 tank 类型
    tanks_raw = config_data.get("tanks", [])
    if isinstance(tanks_raw, list):
        tanks_list = tanks_raw
    else:
        tanks_list = [tanks_raw] if tanks_raw else []

    if not tanks_list:
        tanks_list = [{
            "position": "mo_qian",
            "device_id_prefix": "CQMQ",
            "count": 1,
            "capacity": 3.0,
            "in_flow_rate": 1.0,
            "out_flow_rate": 1.0,
            "min_level": 0.0,
            "max_level": 1.0,
            "init_volume": 0.0,
        }]
    tanks_cfg = tanks_list[0]

    # ---- Layout ----
    col1, col2 = st.columns(2)

    # ===== LEFT: Basic + Pulper =====
    with col1:
        st.markdown("#### 🧾 Basic Configuration")

        # Scenario name (Enum-based)
        valid_scenarios = [scenario.value for scenario in Scenario]
        current_scenario = config_data.get("scenario_name", valid_scenarios[0])
        if current_scenario not in valid_scenarios:
            current_scenario = valid_scenarios[0]

        config_data["scenario_name"] = st.selectbox(
            "Scenario Name",
            options=valid_scenarios,
            index=valid_scenarios.index(current_scenario),
            key=f"{scenario_label}_scenario_name",
            help="Select a valid scenario configuration",
        )

        st.markdown("#### 🧯 Pulper Parameters")

        pulpers_cfg["count"] = st.number_input(
            "Number of Pulpers",
            min_value=1,
            max_value=10,
            value=int(pulpers_cfg.get("count", 1)),
            key=f"{scenario_label}_pulper_count",
            help="How many identical pulpers in this scenario",
        )

        pulpers_cfg["device_id_prefix"] = st.text_input(
            "Pulper ID Prefix",
            value=pulpers_cfg.get("device_id_prefix", "CQSJ"),
            key=f"{scenario_label}_pulper_prefix",
            help="Prefix for pulper device IDs (e.g. CQSJ → CQSJ_1, CQSJ_2...)",
        )

        pulpers_cfg["process_time"] = st.number_input(
            "Process Time per Batch (sec)",
            min_value=1,
            max_value=36000,
            value=int(pulpers_cfg.get("process_time", 900)),
            key=f"{scenario_label}_pulper_process_time",
            help="Time required for one pulping batch (seconds)",
        )

        pulpers_cfg["capacity"] = st.number_input(
            "Pulper Capacity (m³ per batch)",
            min_value=0.1,
            max_value=100.0,
            value=float(pulpers_cfg.get("capacity", 10.0)),
            key=f"{scenario_label}_pulper_capacity",
            format="%.2f",
            help="Volume of pulp produced per batch",
        )

        pulpers_cfg["power"] = st.number_input(
            "Pulper Power (kW)",
            min_value=0.1,
            max_value=1000.0,
            value=float(pulpers_cfg.get("power", 10.0)),
            key=f"{scenario_label}_pulper_power",
            format="%.2f",
            help="Rated power of the pulper in kW",
        )

    # ===== RIGHT: Tank =====
    with col2:
        st.markdown("#### 🏞 Tank Parameters")

        tanks_cfg["position"] = st.selectbox(
            "Tank Position",
            options=["mo_qian", "mo_hou"],
            index=["mo_qian", "mo_hou"].index(tanks_cfg.get("position", "mo_qian"))
            if tanks_cfg.get("position", "mo_qian") in ["mo_qian", "mo_hou"] else 0,
            key=f"{scenario_label}_tank_position",
            help="Logical tank position (e.g. mo_qian = 磨前池, mo_hou = 磨后池)",
        )

        tanks_cfg["device_id_prefix"] = st.text_input(
            "Tank ID Prefix",
            value=tanks_cfg.get("device_id_prefix", "CQMQ"),
            key=f"{scenario_label}_tank_prefix",
            help="Prefix for tank IDs (e.g. CQMQ → CQMQ_1, CQMQ_2...)",
        )

        tanks_cfg["count"] = st.number_input(
            "Number of Tanks at this Position",
            min_value=1,
            max_value=10,
            value=int(tanks_cfg.get("count", 1)),
            key=f"{scenario_label}_tank_count",
            help="How many identical tanks at this position",
        )

        tanks_cfg["capacity"] = st.number_input(
            "Tank Capacity (m³ per tank)",
            min_value=0.1,
            max_value=100.0,
            value=float(tanks_cfg.get("capacity", 3.0)),
            key=f"{scenario_label}_tank_capacity",
            format="%.2f",
            help="Total volume each tank can hold",
        )

        tanks_cfg["in_flow_rate"] = st.number_input(
            "Tank In Flow Rate (m³/s)",
            min_value=0.01,
            max_value=100.0,
            value=float(tanks_cfg.get("in_flow_rate", 1.5)),
            key=f"{scenario_label}_tank_in_flow",
            format="%.2f",
            help="Rate of pulp flowing into tank",
        )

        tanks_cfg["out_flow_rate"] = st.number_input(
            "Tank Out Flow Rate (m³/s)",
            min_value=0.01,
            max_value=100.0,
            value=float(tanks_cfg.get("out_flow_rate", 1.3)),
            key=f"{scenario_label}_tank_out_flow",
            format="%.2f",
            help="Rate of pulp flowing out of tank",
        )

        tanks_cfg["min_level"] = st.number_input(
            "Min Level (fraction 0–1)",
            min_value=0.0,
            max_value=1.0,
            value=float(tanks_cfg.get("min_level", 0.0)),
            key=f"{scenario_label}_tank_min_level",
            format="%.2f",
            help="Lower alarm / recommended minimum filling level",
        )

        tanks_cfg["max_level"] = st.number_input(
            "Max Level (fraction 0–1)",
            min_value=0.0,
            max_value=1.0,
            value=float(tanks_cfg.get("max_level", 1.0)),
            key=f"{scenario_label}_tank_max_level",
            format="%.2f",
            help="Upper alarm / recommended maximum filling level",
        )

        # Optional: init volume
        tanks_cfg["init_volume"] = float(
            st.number_input(
                "Initial Volume (m³)",
                min_value=0.0,
                max_value=float(tanks_cfg.get("capacity", 3.0)),
                value=float(tanks_cfg.get("init_volume", 0.0)),
                key=f"{scenario_label}_tank_init_volume",
                format="%.2f",
                help="Initial volume in each tank at simulation start",
            )
        )
    # ===== LINKS: Show config_data["links"] on UI =====
    st.markdown("#### 🔗 Links (From → To)")

    links_list = config_data.get("links", [])

    if links_list:
        # 转成 DataFrame 方便展示
        df_links = pd.DataFrame(links_list)

        # 尽量把列顺序排好看一点
        preferred_cols = ["from", "to", "flow_rate", "flow_delay"]
        existing_pref = [c for c in preferred_cols if c in df_links.columns]
        other_cols = [c for c in df_links.columns if c not in existing_pref]
        df_links = df_links[existing_pref + other_cols]

        st.dataframe(
            df_links,
            use_container_width=True,
            height=200
        )
        st.caption("当前场景中定义的设备连接关系（只读显示）。")
    else:
        st.info("This scenario has no 'links' defined.")

    # ---- Save Button ----
    st.markdown("---")
    col_save, col_dummy = st.columns([1, 3])
    with col_save:
        if st.button("💾 Save Configuration", use_container_width=True, key=f"{scenario_label}_save_cfg"):
            # 写回 list 的第一个元素，并保存到文件
            pulpers_list[0] = pulpers_cfg
            tanks_list[0] = tanks_cfg
            config_data["pulpers"] = pulpers_list
            config_data["tanks"] = tanks_list

            try:
                with open(scenario_path, "w", encoding="utf-8") as f:
                    json.dump(config_data, f, indent=4, ensure_ascii=False)
                st.success("✅ Configuration saved successfully.")
            except Exception as e:
                st.error(f"❌ Failed to save configuration: {e}")

def tank_and_action_filters(df: pd.DataFrame):
    # Tank 过滤
    tank_ids = sorted(df["tank_id"].unique().tolist()) if "tank_id" in df.columns else []
    if tank_ids:
        selected_tanks = st.multiselect(
            "Select Tank(s)", tank_ids, default=tank_ids
        )
        df = df[df["tank_id"].isin(selected_tanks)]
    else:
        st.warning("No tank_id column found in data.")

    # action 过滤
    if "action" in df.columns:
        action_options = ["All"] + sorted(df["action"].unique().tolist())
        selected_action = st.selectbox("Filter by Action", action_options)
        if selected_action != "All":
            df = df[df["action"] == selected_action]

    if "source_id" in df.columns:
        source_ids = sorted(df["source_id"].dropna().unique())
        selected_sources = st.multiselect(
            "Source ID",
            options=source_ids,
            default=source_ids
        )

        df = df[df["source_id"].isin(selected_sources)]

    return df


def page_static_line(df: pd.DataFrame):
    st.subheader("Tank Level Over Time (Static Line)")

    if not {"timestamp", "current_level", "tank_id"}.issubset(df.columns):
        st.info("Columns ['timestamp', 'current_level', 'tank_id'] not all present.")
        return

    fig = px.line(
        df,
        x="timestamp",
        y="current_level",
        color="tank_id",
        title="Tank Level Over Time",
        labels={
            "timestamp": "Timestamp",
            "current_level": "Tank Level (m³)",
            "tank_id": "Tank ID",
        },
    )
    fig.update_layout(hovermode="x unified")
    st.plotly_chart(fig, use_container_width=True)

def page_bar_animation(df: pd.DataFrame):
    st.subheader("Tank Level Animation (Vertical Containers, Monitored Only)")

    # Initialize session state for animation reset
    if "animation_reset_counter" not in st.session_state:
        st.session_state.animation_reset_counter = 0

    # 只用 monitor
    if "action" in df.columns:
        df = df[df["action"] == "monitor"].copy()

    needed = {"sim_time", "current_level", "tank_id"}
    if not needed.issubset(df.columns):
        st.info(f"Columns {needed} not all present.")
        return


    # ===== 🔹 新增：sim_time 下限过滤器 =====
    sim_min = float(df["sim_time"].min())
    sim_max = float(df["sim_time"].max())

    # 默认下限为 890，如果数据还没跑到 890，就退回到真实最小值
    default_min = 890.0 if sim_max >= 890.0 else sim_min

    st.markdown("#### ⏱ Sim Time Filter")
    min_sim_filter = st.slider(
        "Min sim_time to show",
        min_value=sim_min,
        max_value=sim_max,
        value=default_min,
        step=max( (sim_max - sim_min) / 100.0, 0.1),
        help="只显示 sim_time ≥ 这里设置值 的帧（默认 890）",
    )

    df = df[df["sim_time"] >= min_sim_filter].copy()

    if df.empty:
        st.info("No 'monitor' records found to animate (check filters).")
        return

    # 多 tank 支持 —— Filters 中已经过滤
    tank_ids = sorted(df["tank_id"].unique().tolist())
    if not tank_ids:
        st.warning("No tank_id values in filtered data.")
        return

    df = df.sort_values("sim_time").copy()

    # Show frame count before sampling
    total_frames = df["sim_time"].nunique()

    # Add animation controls
    col1, col2, col3, col4 = st.columns([2, 2, 2, 2])

    with col1:
        # Frame sampling - reduce frames for better performance
        max_frames = st.slider(
            "Max Frames",
            min_value=10,
            max_value=total_frames,
            value=min(100, total_frames),
            step=10,
            help="Reduce frames for smoother animation. Lower = faster response."
        )

    with col2:
        # Animation speed
        frame_duration = st.slider(
            "Frame Duration (ms)",
            min_value=1,
            max_value=1000,
            value=200,
            step=10,
            help="Time per frame. Lower = faster animation."
        )

    with col3:
        st.metric("Total Data Points", total_frames, help="Total simulation snapshots available")

    with col4:
        # Add reset button
        st.write("")  # Spacing
        if st.button("🔄 Stop & Reset", key="reset_animation", use_container_width=True, help="Reset animation to beginning"):
            st.session_state.animation_reset_counter += 1
            st.rerun()

    # Sample data if too many frames
    if total_frames > max_frames:
        unique_times = sorted(df["sim_time"].unique())
        step = len(unique_times) // max_frames
        sampled_times = unique_times[::max(1, step)][:max_frames]
        df = df[df["sim_time"].isin(sampled_times)].copy()
        st.info(f"ℹ️ Showing {len(sampled_times)} frames (sampled from {total_frames} total frames)")

    df["sim_time_str"] = df["sim_time"].round(1).astype(str)

    # 最大/最小液位（如果多 tank，用所有 tank 的 max/min）
    global_capacity = df["capacity"].max() if "capacity" in df.columns else df["current_level"].max() * 1.2

    # Build base bar figure with consistent category order
    fig = px.bar(
        df,
        x="tank_id",
        y="current_level",
        color="tank_id",
        animation_frame="sim_time_str",
        range_y=[0, global_capacity * 1.1],
        title="Tank Level Animation (Monitored Only, Multiple Tanks)",
        labels={
            "current_level": "Tank Level (m³)",
            "tank_id": "Tank ID",
            "sim_time_str": "Sim Time (s)",
        },
    )

    # Ensure consistent category ordering
    fig.update_layout(xaxis=dict(categoryorder='array', categoryarray=tank_ids))

    # Helper: compute paper-domain x-range for each tank category
    n = len(tank_ids)
    domain_map = {}
    for i, t in enumerate(tank_ids):
        # small padding so lines sit roughly inside bar width
        left = i / n + 0.02 / n
        right = (i + 1) / n - 0.02 / n
        domain_map[t] = (left, right)

    def build_shapes_for_frame(frame_name: str):
        """根据 frame（sim_time_str）构造每个 tank 的 min/max 横线 shapes（使用 paper xref）"""
        frame_df = df[df["sim_time_str"] == frame_name]
        shapes = []
        for t in tank_ids:
            row = frame_df[frame_df["tank_id"] == t]
            if row.empty:
                continue
            dom0, dom1 = domain_map[t]
            # 兼容列可能不存在
            if "min_volume" in row.columns:
                min_v = float(row["min_volume"].iloc[0])
                shapes.append({
                    "type": "line",
                    "xref": "paper",
                    "x0": dom0,
                    "x1": dom1,
                    "yref": "y",
                    "y0": min_v,
                    "y1": min_v,
                    "line": {"color": "green", "width": 2, "dash": "dash"},
                    "opacity": 0.8,
                })
            if "max_volume" in row.columns:
                max_v = float(row["max_volume"].iloc[0])
                shapes.append({
                    "type": "line",
                    "xref": "paper",
                    "x0": dom0,
                    "x1": dom1,
                    "yref": "y",
                    "y0": max_v,
                    "y1": max_v,
                    "line": {"color": "orange", "width": 2, "dash": "dash"},
                    "opacity": 0.8,
                })
        return shapes

    # Apply shapes to initial layout (first frame) and to each frame
    initial_frame = fig.frames[0].name if fig.frames else df["sim_time_str"].iloc[0]
    fig.layout.shapes = build_shapes_for_frame(initial_frame)

    for frame in fig.frames:
        frame_name = frame.name
        frame.layout = frame.layout if frame.layout is not None else {}
        frame.layout["shapes"] = build_shapes_for_frame(frame_name)

    # Update animation controls similar to before
    fig.update_layout(
        showlegend=False,
        updatemenus=[{
            "buttons": [
                {
                    "args": [None, {
                        "frame": {"duration": frame_duration, "redraw": True},
                        "fromcurrent": True,
                        "transition": {"duration": 0}
                    }],
                    "label": "▶ Play",
                    "method": "animate"
                },
                {
                    "args": [[None], {
                        "frame": {"duration": 0, "redraw": False},
                        "mode": "immediate",
                        "transition": {"duration": 0}
                    }],
                    "label": "⏸ Pause",
                    "method": "animate"
                }
            ],
            "direction": "left",
            "pad": {"r": 10, "t": 87},
            "showactive": False,
            "type": "buttons",
            "x": 0.1,
            "xanchor": "right",
            "y": 0,
            "yanchor": "top"
        }]
    )

    fig.update_xaxes(showticklabels=True)
    fig.update_traces(texttemplate="%{y:.2f}", textposition="outside")

    # Use unique key based on reset counter to force re-render
    st.plotly_chart(
        fig,
        use_container_width=True,
        key=f"animation_chart_{st.session_state.animation_reset_counter}"
    )

    st.caption(
        "🎬 每帧在各自柱子上显示该 Tank 的 Min/Max 液位参考线（绿色 = Min，橙色 = Max）。"
    )


def page_raw_table(df: pd.DataFrame):
    st.subheader("📋 Raw Tank Recorder Data")

    if df is None or df.empty:
        st.info("No data available.")
        return

    # 如果有 level 上下限列，算 level_in_range，供后面统计使用
    if {'current_level', 'min_volume', 'max_volume'}.issubset(df.columns):
        df = df.copy()
        df['level_in_range'] = (
                (df['current_level'] >= df['min_volume']) &
                (df['current_level'] <= df['max_volume'])
        )

    # ✅ 不再做第二套过滤：直接使用上层 tab 里已经过滤好的 df
    st.info(f"📊 Showing {len(df):,} records (after global filters)")

    # 显示表格
    st.markdown("### 📊 Data Table")
    st.dataframe(df, use_container_width=True, height=400)

    # ===== Tank Volume Summary（只看 action = put / get）=====
    if {'action', 'volume', 'tank_id'}.issubset(df.columns):
        st.markdown("---")
        st.subheader("📈 Tank Volume Summary (Put / Get Only)")

        # 只保留 put / get
        df_pg = df[df['action'].isin(['put', 'get'])].copy()
        if df_pg.empty:
            st.info("No 'put' or 'get' records found in current filters.")
            return

        # 每个 Tank 按 action 汇总体积
        summary_per_tank = (
            df_pg.groupby(['tank_id', 'action'])['volume']
            .sum()
            .unstack(fill_value=0)
        )
        summary_per_tank.columns.name = None
        summary_per_tank = summary_per_tank.reset_index()

        # 确保列存在
        if 'put' not in summary_per_tank.columns:
            summary_per_tank['put'] = 0.0
        if 'get' not in summary_per_tank.columns:
            summary_per_tank['get'] = 0.0

        # 计算净流量 put - get
        summary_per_tank['net'] = summary_per_tank['put'] - summary_per_tank['get']

        # 重命名列
        summary_per_tank = summary_per_tank.rename(columns={
            'tank_id': 'Tank ID',
            'put': 'Total Put (m³)',
            'get': 'Total Get (m³)',
            'net': 'Net Flow (m³)'
        })

        # 列顺序
        summary_per_tank = summary_per_tank[
            ['Tank ID', 'Total Put (m³)', 'Total Get (m³)', 'Net Flow (m³)']
        ]

        st.markdown("**Per Tank:**")
        st.dataframe(summary_per_tank, use_container_width=True)

        # Overall totals（同样只基于 put/get）
        st.markdown("**Overall Totals:**")
        col_total1, col_total2, col_total3 = st.columns(3)

        with col_total1:
            total_put = summary_per_tank['Total Put (m³)'].sum()
            st.metric("Total Put", f"{total_put:.2f} m³")

        with col_total2:
            total_get = summary_per_tank['Total Get (m³)'].sum()
            st.metric("Total Get", f"{total_get:.2f} m³")

        with col_total3:
            net_flow = summary_per_tank['Net Flow (m³)'].sum()
            st.metric("Net Flow", f"{net_flow:.2f} m³", delta=f"{net_flow:.2f}")

    # ===== Level Compliance（如果有 level_in_range）=====
    if 'level_in_range' in df.columns:
        st.markdown("---")
        st.markdown("**Level Compliance:**")

        compliance_stats = df.groupby('tank_id').agg({
            'level_in_range': ['sum', 'count']
        }).reset_index()
        compliance_stats.columns = ['Tank ID', 'In Range Count', 'Total Records']
        compliance_stats['Compliance %'] = (
                compliance_stats['In Range Count'] / compliance_stats['Total Records'] * 100
        ).round(2)

        st.dataframe(compliance_stats, use_container_width=True)

        overall_compliance = (df['level_in_range'].sum() / len(df) * 100)
        st.metric("Overall Level Compliance", f"{overall_compliance:.2f}%")



def main():
    st.set_page_config(
        page_title="IndusSim Tank Simulation Dashboard",
        layout="wide",
    )
    # Workflow Diagram（放在 Overview 页上方也行，这里先保持统一）
    image_path = os.path.join(os.path.dirname(__file__), 'config', 'new_pulp_workflow.png')
    if os.path.exists(image_path):
        with st.expander("System Workflow Diagram", expanded=True):
            st.image(image_path, caption="Pulp Production Workflow", use_container_width=True)
    # Title with refresh button
    col_title, col_refresh = st.columns([5, 1])

    with col_title:
        st.title("IndusSim Tank Simulation Dashboard")

    with col_refresh:
        st.write("")  # Spacing
        if st.button("🔄 Refresh", use_container_width=True, help="Reload simulation files and data"):
            st.rerun()
    st.markdown(
        "左侧选择仿真输出文件或场景配置；\n\n"
        "- 在 **📊 Tank Simulation** 页面查看液位曲线 / 动画 / 原始数据\n"
        "- 在 **⚙️ Scenario Config & Run** 页面编辑场景并重新运行仿真"
    )

    st.markdown("---")

    # 以当前文件所在目录为根，假设 output / input 在同级目录
    base_dir = os.path.dirname(__file__)
    output_dir = os.path.join(base_dir, "output")
    input_dir = os.path.join(base_dir, "input")

    # Sidebar Section 1: Output CSV
    csv_path = sidebar_simulation_file_selector(output_dir)

    # Sidebar Section 2: Scenario Config JSON
    # Sidebar Section 2: Scenario Config (now with Run button)
    config_data, scenario_path, scenario_label = sidebar_scenario_config(input_dir, output_dir)

    # 主区域两个大 tab：仿真可视化 / 配置编辑与运行
    tab_sim, tab_cfg = st.tabs(["📊 Tank Simulation", "⚙️ Scenario Config & Run"])

    with tab_sim:
        page_simulation_dashboard(csv_path)

    with tab_cfg:
        if config_data and scenario_path:
            page_config_editor(config_data, scenario_path, output_dir, input_dir, scenario_label)
        else:
            st.info("No scenario configuration file found in input directory.")


if __name__ == "__main__":
    main()