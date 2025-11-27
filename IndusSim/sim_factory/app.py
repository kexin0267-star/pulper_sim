import streamlit as st
import sys
import os
import pandas as pd

try:
    from sim_settings import SimSetting
    from data_loader import time_loader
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

    # Display General Info
    st.header("Simulation Overview")
    col1, col2, col3 = st.columns(3)
    with col1:
        st.metric("Start Time", str(setting.sim_start_time))
    with col2:
        st.metric("End Time", str(setting.sim_end_time))
    with col3:
        st.metric("Duration (min)", f"{setting.sim_duration:.2f}")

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
                        # Flatten params into the dict if desired, or keep as column
                        row = {"ID": d.id, **d.params}
                        device_list.append(row)
                    
                    df_devices = pd.DataFrame(device_list)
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
