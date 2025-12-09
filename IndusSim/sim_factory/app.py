import json
import streamlit as st
import os
import pandas as pd
import plotly.express as px
from sim_settings import SimSetting
from data_loader import time_loader, ConfigLoader


def show_overview(setting, id_to_name):
    st.header("Simulation Overview")
    col1, col2, col3 = st.columns(3)
    with col1:
        st.metric("Start Time", str(setting.sim_start_time))
    with col2:
        st.metric("End Time", str(setting.sim_end_time))
    with col3:
        st.metric("Duration (sec)", f"{setting.sim_duration:.0f}")

    st.markdown("---")

    # 简单显示 entity 类型分布（来自原来的 Device Distribution）
    if setting.entity_type_map:
        summary_data = []
        for entity_type, devices in setting.entity_type_map.items():
            count = len(devices)
            summary_data.append({"Entity Type": entity_type.value, "Count": count})
        df_summary = pd.DataFrame(summary_data)
        st.subheader("Device Distribution by Type")
        if not df_summary.empty:
            st.bar_chart(df_summary.set_index("Entity Type"))
    else:
        st.info("No devices found in configuration.")


def show_machine_operation(setting, id_to_name):
    st.header("Machine Operation Schedule")

    try:
        op_time_loader = ConfigLoader('../config', 'machine_operation_time.json')
        op_data = op_time_loader.load()

        schedule_records = []
        active_sessions = {}

        op_data_sorted = sorted(op_data, key=lambda x: x['time'])

        for time_step in op_data_sorted:
            current_time = time_step['time']
            events = time_step.get('events', [])

            for event in events:
                dev_id = event.get('deviceID')
                evt_type = event.get('event_type')

                if not dev_id:
                    continue

                if evt_type == 'start':
                    active_sessions[dev_id] = current_time
                elif evt_type == 'end':
                    if dev_id in active_sessions:
                        start_t = active_sessions.pop(dev_id)
                        duration_mins = (current_time - start_t) * 10 / 60.0

                        schedule_records.append({
                            "Device ID": dev_id,
                            "Start Time": start_t,
                            "End Time": current_time,
                            "Duration (min)": duration_mins
                        })

        for dev_id, start_t in active_sessions.items():
            schedule_records.append({
                "Device ID": dev_id,
                "Start Time": start_t,
                "End Time": "Running",
                "Duration (min)": None
            })

        if schedule_records:
            df_schedule = pd.DataFrame(schedule_records)
            df_schedule["Name (CN)"] = df_schedule["Device ID"].map(lambda x: id_to_name.get(x, "N/A"))
            df_schedule = df_schedule[["Device ID", "Name (CN)", "Start Time", "End Time", "Duration (min)"]]

            st.dataframe(df_schedule, use_container_width=True)

            st.subheader("Duration Distribution by Device")
            df_chart = df_schedule.dropna(subset=["Duration (min)"])

            if not df_chart.empty:
                unique_devices = df_chart["Device ID"].unique()

                if len(unique_devices) <= 10:
                    tabs = st.tabs([f"{d} ({id_to_name.get(d, '')})" for d in unique_devices])
                    for i, dev_id in enumerate(unique_devices):
                        with tabs[i]:
                            device_data = df_chart[df_chart["Device ID"] == dev_id]
                            chart_data = device_data["Duration (min)"].reset_index(drop=True)
                            st.bar_chart(chart_data)
                            st.caption("X-axis: Run Sequence, Y-axis: Duration (min)")
                else:
                    for dev_id in unique_devices:
                        cn_name = id_to_name.get(dev_id, "N/A")
                        with st.expander(f"Device: {dev_id} ({cn_name})"):
                            device_data = df_chart[df_chart["Device ID"] == dev_id]
                            chart_data = device_data["Duration (min)"].reset_index(drop=True)
                            st.bar_chart(chart_data)
                            st.caption("X-axis: Run Sequence, Y-axis: Duration (min)")
        else:
            st.info("No operation events found in configuration.")

    except Exception as e:
        st.warning(f"Could not load or process machine operation times: {e}")


def show_device_map(setting, id_to_name):
    st.header("Device Map Summary")

    # 映射表作为这个页面的一个子区域
    with st.expander("View Device ID Mapping (Chinese Names)"):
        if id_to_name:
            df_mapping = pd.DataFrame(list(id_to_name.items()), columns=["Device ID", "Chinese Name"])
            st.dataframe(df_mapping, use_container_width=True)
        else:
            st.info("No mapping data available.")

    st.markdown("---")

    if not setting.entity_type_map:
        st.warning("No devices found in configuration.")
        return

    summary_data = []
    for entity_type, devices in setting.entity_type_map.items():
        count = len(devices)
        summary_data.append({"Entity Type": entity_type.value, "Count": count})

        with st.expander(f"{entity_type.value} ({count} devices)"):
            if count > 0:
                device_list = []
                for d in devices:
                    cn_name = id_to_name.get(d.id, "N/A")
                    row = {"ID": d.id, "Name (CN)": cn_name, **d.params}
                    device_list.append(row)

                df_devices = pd.DataFrame(device_list)
                df_devices.rename(columns={
                    "Capacity": "Capacity (m³)",
                    "dryweight": "Dry Weight (ton)"
                }, inplace=True)

                cols = ['ID', 'Name (CN)'] + [c for c in df_devices.columns if c not in ['ID', 'Name (CN)']]
                df_devices = df_devices[cols]

                st.dataframe(df_devices, use_container_width=True)
            else:
                st.info("No devices of this type.")


def show_tank_recorder(setting):
    st.header("Tank Recorder Data")

    output_dir = os.path.join(os.path.dirname(__file__), 'output')
    latest_tank_file = None

    if os.path.isdir(output_dir):
        scenario_prefix = f"tank_recorder_{setting.scenario_value}_"
        candidate_files = []
        for fname in os.listdir(output_dir):
            if fname.startswith(scenario_prefix) and fname.endswith(".csv"):
                full_path = os.path.join(output_dir, fname)
                mtime = os.path.getmtime(full_path)
                candidate_files.append((mtime, full_path))

        if candidate_files:
            latest_tank_file = max(candidate_files, key=lambda x: x[0])[1]

    if latest_tank_file and os.path.exists(latest_tank_file):
        try:
            st.caption(f"Loaded file: `{os.path.basename(latest_tank_file)}`")
            df_tank = pd.read_csv(latest_tank_file)

            if {'current_level', 'min_volume', 'max_volume'}.issubset(df_tank.columns):
                df_tank['level_in_range'] = (
                    (df_tank['current_level'] >= df_tank['min_volume']) &
                    (df_tank['current_level'] <= df_tank['max_volume'])
                )

            # Filter by action
            if 'action' in df_tank.columns:
                action_options = ['All'] + df_tank['action'].unique().tolist()
                selected_action = st.selectbox("Filter by Action", action_options)

                if selected_action != 'All':
                    df_tank_display = df_tank[df_tank['action'] == selected_action]
                else:
                    df_tank_display = df_tank
            else:
                df_tank_display = df_tank

            # Filter by tank_id
            if 'tank_id' in df_tank_display.columns:
                tank_id_options = ['All'] + df_tank_display['tank_id'].unique().tolist()
                selected_tank_id = st.selectbox("Filter by Tank ID", tank_id_options)

                if selected_tank_id != 'All':
                    df_tank_display = df_tank_display[df_tank_display['tank_id'] == selected_tank_id]

            # Filter by source_id
            if 'source_id' in df_tank_display.columns:
                source_id_options = ['All'] + df_tank_display['source_id'].unique().tolist()
                selected_source_id = st.selectbox("Filter by Source ID", source_id_options)

                if selected_source_id != 'All':
                    df_tank_display = df_tank_display[df_tank_display['source_id'] == selected_source_id]

            st.dataframe(df_tank_display, use_container_width=True)

            # Summary
            if {'action', 'volume', 'tank_id'}.issubset(df_tank.columns):
                st.subheader("Tank Volume Summary")

                summary_per_tank = df_tank.groupby(['tank_id', 'action'])['volume'].sum().unstack(fill_value=0)
                summary_per_tank.columns.name = None
                summary_per_tank = summary_per_tank.reset_index()

                if 'put' not in summary_per_tank.columns:
                    summary_per_tank['put'] = 0.0
                if 'get' not in summary_per_tank.columns:
                    summary_per_tank['get'] = 0.0

                summary_per_tank = summary_per_tank.rename(columns={
                    'tank_id': 'Tank ID',
                    'put': 'Total Put (m³)',
                    'get': 'Total Get (m³)'
                })
                summary_per_tank = summary_per_tank[['Tank ID', 'Total Put (m³)', 'Total Get (m³)']]

                st.write("**Per Tank:**")
                st.dataframe(summary_per_tank, use_container_width=True)

                total_put = df_tank[df_tank['action'] == 'put']['volume'].sum()
                total_get = df_tank[df_tank['action'] == 'get']['volume'].sum()

                st.write("**Overall (All Tanks):**")
                col1, col2 = st.columns(2)
                with col1:
                    st.metric("Total Put (m³)", f"{total_put:.2f}")
                with col2:
                    st.metric("Total Get (m³)", f"{total_get:.2f}")

            # Level over time
            if {'timestamp', 'current_level', 'tank_id'}.issubset(df_tank.columns):
                df_tank['timestamp'] = pd.to_datetime(df_tank['timestamp'])
                df_monitor = df_tank[df_tank['action'] == 'monitor'].copy()
                df_monitor = df_tank_display
                st.subheader("Tank Level Variation")
                tank_ids = df_monitor['tank_id'].unique()
                selected_tanks = st.multiselect("Select Tanks to View", tank_ids, default=list(tank_ids))

                if selected_tanks:
                    df_filtered = df_monitor[df_monitor['tank_id'].isin(selected_tanks)]
                    fig = px.line(
                        df_filtered,
                        x='timestamp',
                        y='current_level',
                        color='tank_id',
                        title='Tank Level Over Time',
                        labels={
                            'timestamp': 'Timestamp',
                            'current_level': 'Tank Level (m³)',
                            'tank_id': 'Tank ID'
                        }
                    )
                    fig.update_layout(hovermode='x unified')
                    st.plotly_chart(fig, use_container_width=True)
        except Exception as e:
            st.error(f"Error loading tank recorder data: {e}")
    else:
        st.info("No tank recorder CSV found for this scenario. Run the simulation to generate data.")


def main():
    st.set_page_config(page_title="IndusSim Dashboard", layout="wide")

    st.title("IndusSim Data Visualization")
    st.markdown("---")

    # Workflow Diagram（放在 Overview 页上方也行，这里先保持统一）
    image_path = os.path.join(os.path.dirname(__file__), 'config', 'new_pulp_workflow.png')
    if os.path.exists(image_path):
        with st.expander("System Workflow Diagram", expanded=True):
            st.image(image_path, caption="Pulp Production Workflow", use_container_width=True)

    # Initialize Simulation Settings
    try:
        sim_start, sim_end = time_loader()
        scenario_json_path = os.path.join("output", "current_scenario.json")

        if os.path.exists(scenario_json_path):
            try:
                with open(scenario_json_path, "r", encoding="utf-8") as f:
                    data = json.load(f)
                    scenario_value = data.get("current_scenario", None)
            except Exception as e:
                scenario_value = None
                print(f"[WARN] Failed to read current_scenario.json: {e}")
        else:
            scenario_value = None
            print("[WARN] current_scenario.json does not exist, using default scenario_value=None")
        scenario_file = f'scenario_config_{scenario_value}.json'
        setting = SimSetting(sim_start, sim_end)
        setting.load_scenario_from_file(scenario_file)

        st.sidebar.success("Simulation Configuration Loaded")
    except Exception as e:
        st.error(f"Error loading configuration: {e}")
        st.stop()

    # Load Device Mapping (Chinese Names)
    try:
        mapping_loader = ConfigLoader('../config', 'device_mapping_new.json')
        raw_mapping = mapping_loader.load()
        id_to_name = {v: k for k, v in raw_mapping.items()}
    except Exception as e:
        st.warning(f"Could not load device mapping: {e}")
        id_to_name = {}

    # 页面选择
    st.sidebar.title("Navigation")
    page = st.sidebar.radio(
        "Go to",
        ("Overview", "Machine Operation", "Device Map", "Tank Recorder"),
    )

    if page == "Overview":
        show_overview(setting, id_to_name)
    elif page == "Machine Operation":
        show_machine_operation(setting, id_to_name)
    elif page == "Device Map":
        show_device_map(setting, id_to_name)
    elif page == "Tank Recorder":
        show_tank_recorder(setting)


if __name__ == "__main__":
    main()
