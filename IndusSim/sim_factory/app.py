import streamlit as st
import sys
import os
import pandas as pd
import altair as alt
import plotly.express as px  # Add this line
try:
    from sim_settings import SimSetting
    from data_loader import time_loader, ConfigLoader
except ImportError as e:
    st.error(f"Failed to import simulation modules: {e}")
    st.stop()

def main():
    st.set_page_config(page_title="IndusSim Dashboard", layout="wide")

    st.title("IndusSim Data Visualization")
    st.markdown("---")

    # Display Workflow Diagram
    image_path = os.path.join(os.path.dirname(__file__), 'config', 'new_pulp_workflow.png')
    if os.path.exists(image_path):
        with st.expander("System Workflow Diagram", expanded=True):
            st.image(image_path, caption="Pulp Production Workflow", use_container_width=True)

    # Initialize Simulation Settings
    try:
        sim_start, sim_end = time_loader()

        setting = SimSetting(sim_start, sim_end)
        st.sidebar.success("Simulation Configuration Loaded")
    except Exception as e:
        st.error(f"Error loading configuration: {e}")
        st.stop()

    # Load Device Mapping (Chinese Names)
    try:
        # device_mapping_new.json format: "ChineseName": "ID"
        mapping_loader = ConfigLoader('config', 'device_mapping_new.json')
        raw_mapping = mapping_loader.load()
        # Create ID -> Name lookup
        id_to_name = {v: k for k, v in raw_mapping.items()}
    except Exception as e:
        st.warning(f"Could not load device mapping: {e}")
        id_to_name = {}
        raw_mapping = {}

    # Display General Info
    st.header("Simulation Overview")
    col1, col2, col3 = st.columns(3)
    with col1:
        st.metric("Start Time", str(setting.sim_start_time))
    with col2:
        st.metric("End Time", str(setting.sim_end_time))
    with col3:
        st.metric("Duration (sec)", f"{setting.sim_duration:.0f}")

    st.markdown("---")

    # --- NEW SECTION: Machine Operation Schedule ---
    st.header("Machine Operation Schedule")

    try:
        op_time_loader = ConfigLoader('config', 'machine_operation_time.json')
        op_data = op_time_loader.load()

        # Process events to find start/end pairs
        schedule_records = []
        active_sessions = {} # {deviceID: start_time}

        # Sort by time just in case, though file seems sorted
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
                    # Record start time.
                    active_sessions[dev_id] = current_time

                elif evt_type == 'end':
                    if dev_id in active_sessions:
                        start_t = active_sessions.pop(dev_id)

                        # Calculate Duration in Minutes (1 time unit = 10 seconds)
                        duration_mins = (current_time - start_t) * 10 / 60.0

                        schedule_records.append({
                            "Device ID": dev_id,
                            "Start Time": start_t,
                            "End Time": current_time,
                            "Duration (min)": duration_mins
                        })

        # Handle devices still running (no duration calculated or estimated)
        for dev_id, start_t in active_sessions.items():
             schedule_records.append({
                "Device ID": dev_id,
                "Start Time": start_t,
                "End Time": "Running",
                "Duration (min)": None
            })

        if schedule_records:
            df_schedule = pd.DataFrame(schedule_records)

            # Add Chinese Name column
            df_schedule["Name (CN)"] = df_schedule["Device ID"].map(lambda x: id_to_name.get(x, "N/A"))

            # Reorder columns
            df_schedule = df_schedule[["Device ID", "Name (CN)", "Start Time", "End Time", "Duration (min)"]]

            st.dataframe(df_schedule, use_container_width=True)

            st.subheader("Duration Distribution by Device")
            # Filter out running sessions for the chart
            df_chart = df_schedule.dropna(subset=["Duration (min)"])

            if not df_chart.empty:
                unique_devices = df_chart["Device ID"].unique()

                # Create tabs for each device to keep it clean, or just list them
                # Tabs might be too many if many devices, but let's try tabs if < 10, else list
                if len(unique_devices) <= 10:
                    tabs = st.tabs([f"{d} ({id_to_name.get(d, '')})" for d in unique_devices])
                    for i, dev_id in enumerate(unique_devices):
                        with tabs[i]:
                            device_data = df_chart[df_chart["Device ID"] == dev_id]
                            # Reset index to show sequential Run 1, Run 2...
                            chart_data = device_data["Duration (min)"].reset_index(drop=True)
                            st.bar_chart(chart_data)
                            st.caption("X-axis: Run Sequence, Y-axis: Duration (min)")
                else:
                    # Fallback to sequential expanders if many devices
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

    st.markdown("---")

    # Display Device Mapping Table
    with st.expander("View Device ID Mapping (Chinese Names)"):
        if id_to_name:
            df_mapping = pd.DataFrame(list(id_to_name.items()), columns=["Device ID", "Chinese Name"])
            st.dataframe(df_mapping, use_container_width=True)
        else:
            st.info("No mapping data available.")

    st.markdown("---")

    # Display Device Map Summary
    st.header("Device Map Summary")

    if not setting.entity_type_map:
        st.warning("No devices found in configuration.")
    else:
        # Create a summary dataframe for charts/tables
        summary_data = []
        for entity_type, devices in setting.entity_type_map.items():
            count = len(devices)
            summary_data.append({"Entity Type": entity_type.value, "Count": count})

            # Display individual sections for each type
            with st.expander(f"{entity_type.value} ({count} devices)"):
                if count > 0:
                    # Convert list of namedtuples to DataFrame for nice display
                    # attributes: id, type, params
                    device_list = []
                    for d in devices:
                        # Flatten params into the dict if desired
                        # Add Translated Name column
                        cn_name = id_to_name.get(d.id, "N/A")
                        row = {"ID": d.id, "Name (CN)": cn_name, **d.params}
                        device_list.append(row)

                    df_devices = pd.DataFrame(device_list)

                    # Rename columns with units
                    df_devices.rename(columns={
                        "Capacity": "Capacity (m³)",
                        "dryweight": "Dry Weight (ton)"
                    }, inplace=True)

                    # Move Name (CN) to the second column (after ID)
                    cols = ['ID', 'Name (CN)'] + [c for c in df_devices.columns if c not in ['ID', 'Name (CN)']]
                    df_devices = df_devices[cols]

                    st.dataframe(df_devices, use_container_width=True)
                else:
                    st.info("No devices of this type.")

        # Show a high-level chart
        st.subheader("Device Distribution")
        df_summary = pd.DataFrame(summary_data)
        if not df_summary.empty:
            st.bar_chart(df_summary.set_index("Entity Type"))

    st.markdown("---")
    st.header("Tank Recorder Data")
    tank_recorder_path = os.path.join(os.path.dirname(__file__), 'output', 'tank_recorder.csv')
    # 动态查找最新的 tank recorder 文件
    output_dir = os.path.join(os.path.dirname(__file__), 'output')
    latest_tank_file = None
    if os.path.isdir(output_dir):
        st.write(output_dir)
        # 新命名规则：tank_record_{setting.scenario_name}_...
        scenario_prefix = f"tank_recorder_{setting.scenario_name}_"

        candidate_files = []
        for fname in os.listdir(output_dir):
            if fname.startswith(scenario_prefix) and fname.endswith(".csv"):
                full_path = os.path.join(output_dir, fname)
                mtime = os.path.getmtime(full_path)
                candidate_files.append((mtime, full_path))

        if candidate_files:
            # 取最后修改时间最新的文件
            latest_tank_file = max(candidate_files, key=lambda x: x[0])[1]

    if os.path.exists(latest_tank_file):
        try:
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

            st.dataframe(df_tank_display, use_container_width=True)

            # Summary: Total put/get per tank and overall
            if 'action' in df_tank.columns and 'volume' in df_tank.columns and 'tank_id' in df_tank.columns:
                st.subheader("Tank Volume Summary")

                # Per-tank summary
                summary_per_tank = df_tank.groupby(['tank_id', 'action'])['volume'].sum().unstack(fill_value=0)
                summary_per_tank.columns.name = None
                summary_per_tank = summary_per_tank.reset_index()

                # Ensure 'put' and 'get' columns exist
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

                # Overall summary
                total_put = df_tank[df_tank['action'] == 'put']['volume'].sum()
                total_get = df_tank[df_tank['action'] == 'get']['volume'].sum()

                st.write("**Overall (All Tanks):**")
                col1, col2 = st.columns(2)
                with col1:
                    st.metric("Total Put (m³)", f"{total_put:.2f}")
                with col2:
                    st.metric("Total Get (m³)", f"{total_get:.2f}")

            # Visualization: Tank Level over Time
            if 'timestamp' in df_tank.columns and 'current_level' in df_tank.columns and 'tank_id' in df_tank.columns:
                df_tank['timestamp'] = pd.to_datetime(df_tank['timestamp'])

                st.subheader("Tank Level Variation")
                tank_ids = df_tank['tank_id'].unique()

                # Optional: Multiselect for tanks
                selected_tanks = st.multiselect("Select Tanks to View", tank_ids, default=tank_ids)

                if selected_tanks:
                    df_filtered = df_tank[df_tank['tank_id'].isin(selected_tanks)]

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
        st.info("No tank recorder data found (output/tank_recorder.csv). Run the simulation to generate data.")

if __name__ == "__main__":
    main()
