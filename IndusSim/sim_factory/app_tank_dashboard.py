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
                
                # Build ScenarioConfig from nested dict
                pulpers_cfg = config_data.get("pulpers", {})
                tanks_cfg = config_data.get("tanks", {})
                
                pulper_params = PulperParams(
                    count=pulpers_cfg.get("count", 1),
                    device_id_prefix=pulpers_cfg.get("device_id_prefix", "CQSJ"),
                    process_time=pulpers_cfg.get("process_time", 900),
                    capacity=pulpers_cfg.get("capacity", 10.0),
                    power=pulpers_cfg.get("power", 10.0),
                )

                tank_params = TankParams(
                    position=tanks_cfg.get("position", "mo_qian"),
                    device_id_prefix=tanks_cfg.get("device_id_prefix", "CQMQ"),
                    count=tanks_cfg.get("count", 1),
                    capacity=tanks_cfg.get("capacity", 3.0),
                    in_flow_rate=tanks_cfg.get("in_flow_rate", 1.0),
                    out_flow_rate=tanks_cfg.get("out_flow_rate", 1.0),
                    min_level=tanks_cfg.get("min_level", 0.0),
                    max_level=tanks_cfg.get("max_level", 1.0),
                    init_volume=tanks_cfg.get("init_volume", 0.0),
                )

                scenario_config = ScenarioConfig(
                    scenario_name=config_data["scenario_name"],
                    pulpers=pulper_params,
                    tanks=tank_params,
                )

                # Initialize simulation
                setting = SimSetting(sim_start, sim_end)
                setting.load_scenario(scenario_config)

                # Run simulation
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
    """Display scenario config editor on main page based on NEW nested format."""

    st.subheader("⚙️ Scenario Configuration Editor")

    # Show raw JSON for reference
    with st.expander("📄 View JSON Configuration", expanded=False):
        st.json(config_data)
    st.info(f"Editing: `{os.path.basename(scenario_path)}`")

    # ---- Ensure nested structures exist ----
    pulpers_cfg = config_data.get("pulpers", {})
    if not pulpers_cfg:
        pulpers_cfg = {
            "count": 1,
            "device_id_prefix": "CQSJ",
            "process_time": 900,
            "capacity": 10.0,
            "power": 10.0,
        }
    config_data["pulpers"] = pulpers_cfg

    tanks_cfg = config_data.get("tanks", {})
    if not tanks_cfg:
        tanks_cfg = {
            "position": "mo_qian",
            "count": 1,
            "capacity": 3.0,
            "in_flow_rate": 1.0,
            "out_flow_rate": 1.0,
            "min_level": 0.0,
            "max_level": 1.0,
        }
    config_data["tanks"] = tanks_cfg

    # Layout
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
            help="Prefix for pulper device IDs (e.g. CQSJ → CQSJ1, CQSJ2...)",
        )

        pulpers_cfg["process_time"] = st.number_input(
            "Pulper Process Time (seconds)",
            min_value=1,
            max_value=10000,
            value=int(pulpers_cfg.get("process_time", 900)),
            key=f"{scenario_label}_pulper_process_time",
            help="Time required for one pulper batch",
        )

        pulpers_cfg["capacity"] = st.number_input(
            "Pulper Capacity (m³ per batch)",
            min_value=0.1,
            max_value=100.0,
            value=float(pulpers_cfg.get("capacity", 10.0)),
            key=f"{scenario_label}_pulper_capacity",
            format="%.2f",
            help="Volume processed per batch",
        )

        pulpers_cfg["power"] = st.number_input(
            "Pulper Power (kW)",
            min_value=0.1,
            max_value=1000.0,
            value=float(pulpers_cfg.get("power", 10.0)),
            key=f"{scenario_label}_pulper_power",
            format="%.2f",
            help="Power consumption per pulper",
        )

    # ===== RIGHT: Tank =====
    with col2:
        st.markdown("#### 🛢 Tank Parameters")

        # For now positions are simple strings; you can later wire to TankPosition Enum
        position_options = ["mo_qian", "mo_hou"]
        current_position = tanks_cfg.get("position", "mo_qian")
        if current_position not in position_options:
            current_position = "mo_qian"

        tanks_cfg["position"] = st.selectbox(
            "Tank Position",
            options=position_options,
            index=position_options.index(current_position),
            key=f"{scenario_label}_tank_position",
            help="Logical tank position (e.g. mo_qian = 磨前池, mo_hou = 磨后池)",
        )

        tanks_cfg["device_id_prefix"] = st.text_input(
            "Tank ID Prefix",
            value=tanks_cfg.get("device_id_prefix", "CQMQ"),
            key=f"{scenario_label}_tank_prefix",
            help="Prefix for tank IDs (e.g. CQMQ → CQMQ1, CQMQ2...)",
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

    # Re-assign nested configs (in case they were created locally)
    config_data["pulpers"] = pulpers_cfg
    config_data["tanks"] = tanks_cfg

    st.markdown("---")

    st.markdown("---")

    # ===== Save Button Only =====
    col_btn1, col_btn2 = st.columns([1, 4])

    # Save config back to JSON file
    with col_btn1:
        if st.button("💾 Save Config", key=f"save_config_{scenario_label}", use_container_width=True):
            try:
                with open(scenario_path, 'w') as f:
                    json.dump(config_data, f, indent=4)
                st.success("✅ Configuration saved successfully!")
            except Exception as e:
                st.error(f"❌ Error saving config: {e}")
    
    with col_btn2:
        st.info("💡 Tip: Use the 'Run Simulation' button in the sidebar to run with current settings")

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
            max_value=min(500, total_frames),
            value=min(100, total_frames),
            step=10,
            help="Reduce frames for smoother animation. Lower = faster response."
        )
    
    with col2:
        # Animation speed
        frame_duration = st.slider(
            "Frame Duration (ms)",
            min_value=50,
            max_value=1000,
            value=200,
            step=50,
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
        # Get unique sim_times and sample them
        unique_times = sorted(df["sim_time"].unique())
        # Use numpy-like sampling (every nth frame)
        step = len(unique_times) // max_frames
        sampled_times = unique_times[::max(1, step)][:max_frames]
        df = df[df["sim_time"].isin(sampled_times)].copy()
        st.info(f"ℹ️ Showing {len(sampled_times)} frames (sampled from {total_frames} total frames)")
    
    df["sim_time_str"] = df["sim_time"].round(1).astype(str)

    # 最大/最小液位（如果多 tank，用所有 tank 的 max/min）
    global_max_level = df["max_volume"].max()

    global_min_level = df["min_volume"].min()
    global_capacity = df["capacity"].max()
    # 多柱子（每帧所有 tank）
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

    # 固定最小/最大液位水平线
    fig.add_hline(
        y=global_max_level,
        line_dash="dash",
        line_width=2,
        opacity=0.7,
        annotation_text=f"Max {global_max_level:.2f}",
        annotation_position="bottom right",
    )

    fig.add_hline(
        y=global_min_level,
        line_dash="dash",
        line_width=2,
        opacity=0.7,
        annotation_text=f"Min {global_min_level:.2f}",
        annotation_position="top right",
    )
    fig.add_hline(
    y=global_capacity,
    line_dash="dot",
    line_width=3,
    line_color="red",
    opacity=0.8,
    annotation_text=f"Capacity {global_capacity:.2f}",
    annotation_position="top left",
    )

    # Update animation settings for better responsiveness
    fig.update_layout(
        showlegend=False,
        updatemenus=[{
            "buttons": [
                {
                    "args": [None, {
                        "frame": {"duration": frame_duration, "redraw": True},
                        "fromcurrent": True,
                        "transition": {"duration": 0}  # Instant transitions for better stop response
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
        "🎬 Showing only 'monitor' snapshots. Min/Max capacity are shown as horizontal reference lines. "
        "Click 'Stop & Reset' to restart animation from the beginning."
    )
def page_raw_table(df: pd.DataFrame):
    st.subheader("📋 Raw Tank Recorder Data")
    
    # Add level_in_range column if possible
    if {'current_level', 'min_volume', 'max_volume'}.issubset(df.columns):
        df['level_in_range'] = (
            (df['current_level'] >= df['min_volume']) &
            (df['current_level'] <= df['max_volume'])
        )
    
    # Create a copy for filtering (to preserve original df for other tabs)
    df_display = df.copy()
    
    # Filter controls in columns
    st.markdown("### 🔍 Data Filters")
    col1, col2, col3 = st.columns(3)
    
    with col1:
        # Filter by action
        if 'action' in df_display.columns:
            action_options = ['All'] + sorted(df_display['action'].unique().tolist())
            selected_action = st.selectbox("Filter by Action", action_options, key="raw_action_filter")
            
            if selected_action != 'All':
                df_display = df_display[df_display['action'] == selected_action]
    
    with col2:
        # Filter by tank_id
        if 'tank_id' in df_display.columns:
            tank_id_options = ['All'] + sorted(df_display['tank_id'].unique().tolist())
            selected_tank_id = st.selectbox("Filter by Tank ID", tank_id_options, key="raw_tank_filter")
            
            if selected_tank_id != 'All':
                df_display = df_display[df_display['tank_id'] == selected_tank_id]
    
    with col3:
        # Filter by source_id
        if 'source_id' in df_display.columns:
            source_id_options = ['All'] + sorted(df_display['source_id'].unique().tolist())
            selected_source_id = st.selectbox("Filter by Source ID", source_id_options, key="raw_source_filter")
            
            if selected_source_id != 'All':
                df_display = df_display[df_display['source_id'] == selected_source_id]
    
    st.markdown("---")
    
    # Show record count
    st.info(f"📊 Showing {len(df_display):,} records (filtered from {len(df):,} total)")
    
    # Display the filtered dataframe
    st.markdown("### 📊 Filtered Data Table")
    st.dataframe(df_display, use_container_width=True, height=400)
    
    # Summary section
    if {'action', 'volume', 'tank_id'}.issubset(df.columns):
        st.markdown("---")
        st.subheader("📈 Tank Volume Summary")
        
        # Per Tank Summary
        summary_per_tank = df.groupby(['tank_id', 'action'])['volume'].sum().unstack(fill_value=0)
        summary_per_tank.columns.name = None
        summary_per_tank = summary_per_tank.reset_index()
        
        # Ensure 'put' and 'get' columns exist
        if 'put' not in summary_per_tank.columns:
            summary_per_tank['put'] = 0.0
        if 'get' not in summary_per_tank.columns:
            summary_per_tank['get'] = 0.0
        
        # Calculate net flow (put - get)
        summary_per_tank['net'] = summary_per_tank['put'] - summary_per_tank['get']
        
        # Rename columns for better display
        summary_per_tank = summary_per_tank.rename(columns={
            'tank_id': 'Tank ID',
            'put': 'Total Put (m³)',
            'get': 'Total Get (m³)',
            'net': 'Net Flow (m³)'
        })
        
        # Reorder columns
        columns_order = ['Tank ID', 'Total Put (m³)', 'Total Get (m³)', 'Net Flow (m³)']
        # Include monitor column if it exists
        if 'monitor' in summary_per_tank.columns:
            summary_per_tank = summary_per_tank.rename(columns={'monitor': 'Monitor Count'})
            columns_order.append('Monitor Count')
        
        summary_per_tank = summary_per_tank[[col for col in columns_order if col in summary_per_tank.columns]]
        
        st.markdown("**Per Tank:**")
        st.dataframe(summary_per_tank, use_container_width=True)
        
        # Overall totals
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
        
        # Additional statistics if level_in_range exists
        if 'level_in_range' in df.columns:
            st.markdown("---")
            st.markdown("**Level Compliance:**")
            
            # Calculate compliance per tank
            compliance_stats = df.groupby('tank_id').agg({
                'level_in_range': ['sum', 'count']
            }).reset_index()
            compliance_stats.columns = ['Tank ID', 'In Range Count', 'Total Records']
            compliance_stats['Compliance %'] = (
                compliance_stats['In Range Count'] / compliance_stats['Total Records'] * 100
            ).round(2)
            
            st.dataframe(compliance_stats, use_container_width=True)
            
            # Overall compliance
            overall_compliance = (df['level_in_range'].sum() / len(df) * 100)
            st.metric("Overall Level Compliance", f"{overall_compliance:.2f}%")
def main():
    st.set_page_config(
        page_title="IndusSim Tank Simulation Dashboard",
        layout="wide",
    )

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