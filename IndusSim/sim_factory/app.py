import streamlit as st
import sys
import os
import pandas as pd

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

if __name__ == "__main__":
    main()
