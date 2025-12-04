import os
import json
import glob
import pandas as pd
import streamlit as st
import plotly.express as px
from sim_settings import SimSetting
from sim_manager import SimManager
from data_loader import time_loader
from commons import ScenarioConfig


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
    """Sidebar section 2: Configure and run scenario"""
    st.sidebar.markdown("---")
    st.sidebar.header("⚙️ 2. Scenario Configuration")
    
    # Select scenario config file
    scenario_files = list_scenario_files(input_dir)
    if not scenario_files:
        st.sidebar.warning("No scenario_config_*.json files found.")
        return None
    
    labels = [o[0] for o in scenario_files]
    paths = {o[0]: o[1] for o in scenario_files}
    
    selected_scenario_label = st.sidebar.selectbox(
        "Select scenario config", 
        labels,
        key="scenario_selector"
    )
    scenario_path = paths[selected_scenario_label]
    
    # Load the scenario config
    with open(scenario_path, 'r') as f:
        config_data = json.load(f)
    
    # Display current config in an expander
    with st.sidebar.expander("View/Edit Config", expanded=False):
        st.caption("Current Configuration:")
        
        # Editable fields
        config_data["scenario_name"] = st.text_input(
            "Scenario Name", 
            config_data.get("scenario_name", ""),
            key="scenario_name"
        )
        
        config_data["nb_moqian_tanks"] = st.number_input(
            "Number of Moqian Tanks",
            min_value=1,
            value=config_data.get("nb_moqian_tanks", 1),
            key="nb_moqian_tanks"
        )
        
        config_data["nb_changxian_pulper"] = st.number_input(
            "Number of Changxian Pulpers",
            min_value=1,
            value=config_data.get("nb_changxian_pulper", 1),
            key="nb_changxian_pulper"
        )
        
        config_data["pulper_process_time"] = st.number_input(
            "Pulper Process Time (s)",
            min_value=1,
            value=config_data.get("pulper_process_time", 900),
            key="pulper_process_time"
        )
        
        config_data["pulper_capacity"] = st.number_input(
            "Pulper Capacity (m³)",
            min_value=0.1,
            value=float(config_data.get("pulper_capacity", 10.0)),
            key="pulper_capacity",
            format="%.2f"
        )
        
        config_data["pulper_power"] = st.number_input(
            "Pulper Power (kW)",
            min_value=0.1,
            value=float(config_data.get("pulper_power", 10.0)),
            key="pulper_power",
            format="%.2f"
        )
        
        config_data["tank_in_flow_rate"] = st.number_input(
            "Tank In Flow Rate (m³/s)",
            min_value=0.01,
            value=float(config_data.get("tank_in_flow_rate", 1.5)),
            key="tank_in_flow_rate",
            format="%.2f"
        )
        
        config_data["tank_out_flow_rate"] = st.number_input(
            "Tank Out Flow Rate (m³/s)",
            min_value=0.01,
            value=float(config_data.get("tank_out_flow_rate", 1.3)),
            key="tank_out_flow_rate",
            format="%.2f"
        )
        
        # Save button
        if st.button("💾 Save Config", key="save_config"):
            try:
                with open(scenario_path, 'w') as f:
                    json.dump(config_data, f, indent=4)
                st.success(f"✅ Saved to {selected_scenario_label}")
            except Exception as e:
                st.error(f"Error saving config: {e}")
    
    # Run simulation section
    st.sidebar.markdown("**Run Simulation**")
    if st.sidebar.button("▶️ Run Simulation", key="run_sim"):
        try:
            with st.spinner("Running simulation..."):
                # Load simulation settings
                sim_start, sim_end = time_loader()
                
                # Create scenario config from current values
                scenario_config = ScenarioConfig(**config_data)
                
                # Initialize simulation
                setting = SimSetting(sim_start, sim_end)
                setting.load_scenario(scenario_config)
                
                # Run simulation
                sim_manager = SimManager(setting)
                sim_manager.run()
                
                st.sidebar.success(f"✅ Simulation completed!")
                st.sidebar.info(f"Output saved to: {output_dir}")
                
                # Suggest reloading the page to see new results
                st.sidebar.warning("⚠️ Refresh the page to see new results")
                
        except Exception as e:
            st.sidebar.error(f"❌ Simulation failed: {e}")
            st.sidebar.exception(e)
    
    return config_data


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
    df["sim_time_str"] = df["sim_time"].round(1).astype(str)

    # 最大/最小液位（如果多 tank，用所有 tank 的 max/min）
    if "max_volume" in df.columns:
        global_max_v = df["max_volume"].max()
    else:
        global_max_v = df["current_level"].max()

    if "min_volume" in df.columns:
        global_min_v = df["min_volume"].min()
    else:
        global_min_v = 0.0

    # 多柱子（每帧所有 tank）
    fig = px.bar(
        df,
        x="tank_id",
        y="current_level",
        color="tank_id",
        animation_frame="sim_time_str",
        range_y=[0, global_max_v * 1.1],
        title="Tank Level Animation (Monitored Only, Multiple Tanks)",
        labels={
            "current_level": "Tank Level (m³)",
            "tank_id": "Tank ID",
            "sim_time_str": "Sim Time (s)",
        },
    )

    # 固定最小/最大液位水平线
    fig.add_hline(
        y=global_max_v,
        line_dash="dash",
        line_width=2,
        opacity=0.7,
        annotation_text=f"Max {global_max_v:.2f}",
        annotation_position="bottom right",
    )

    fig.add_hline(
        y=global_min_v,
        line_dash="dash",
        line_width=2,
        opacity=0.7,
        annotation_text=f"Min {global_min_v:.2f}",
        annotation_position="top right",
    )

    fig.update_layout(showlegend=False)
    fig.update_xaxes(showticklabels=True)

    fig.update_traces(texttemplate="%{y:.2f}", textposition="outside")

    st.plotly_chart(fig, use_container_width=True)
    st.caption(
        "Showing only 'monitor' snapshots. Min/Max capacity are shown as horizontal reference lines."
    )


def page_raw_table(df: pd.DataFrame):
    st.subheader("Raw Tank Recorder Data")

    st.write("Filtered data preview:")
    st.dataframe(df, use_container_width=True)

    if {"tank_id", "action", "volume"}.issubset(df.columns):
        st.markdown("**Summary (Per Tank & Action)**")
        summary = (
            df.groupby(["tank_id", "action"])["volume"]
            .sum()
            .unstack(fill_value=0)
            .reset_index()
        )
        st.dataframe(summary, use_container_width=True)


def main():
    st.set_page_config(
        page_title="IndusSim Tank Simulation Dashboard",
        layout="wide",
    )

    st.title("IndusSim Tank Simulation Dashboard")
    st.markdown(
        "专门用来查看 `tank_recorder_*.csv` 的液位变化与动画效果。\n"
        "左侧先选择一个输出文件或配置并运行新的仿真，然后在下方不同 tab 中查看折线 / 柱状动画 / 原始数据。"
    )
    st.markdown("---")

    # 以当前文件所在目录为根，假设 output 就在同级目录下
    base_dir = os.path.dirname(__file__)
    output_dir = os.path.join(base_dir, "output")
    input_dir = os.path.join(base_dir, "input")

    # Sidebar Section 1: File Selector
    csv_path = sidebar_simulation_file_selector(output_dir)
    
    # Sidebar Section 2: Scenario Config
    sidebar_scenario_config(input_dir, output_dir)
    
    if not csv_path:
        st.warning("Please select a simulation file from the sidebar.")
        st.stop()

    df = load_tank_data(csv_path)

    # 统一的过滤（Tank + Action），所有页面共享
    with st.expander("Filters", expanded=True):
        df_filtered = tank_and_action_filters(df)

    tab1, tab2, tab3 = st.tabs(["📈 Static Line", "🎞 Bar Animation", "📋 Raw Data"])

    with tab1:
        page_static_line(df_filtered)

    with tab2:
        page_bar_animation(df_filtered)

    with tab3:
        page_raw_table(df_filtered)


if __name__ == "__main__":
    main()