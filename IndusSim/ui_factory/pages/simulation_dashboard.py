# ui_factory/pages/1_📊_Simulation_Dashboard.py
import os

import streamlit
import streamlit as st
from IndusSim.ui_factory import tank_ui_core as ui
from IndusSim.ui_factory.ui_header import language_selector_top

# Each page uses wide layout
st.set_page_config(
    page_title="IndusSim – Tank Dashboard",
    layout="wide",
)


def main():
    content_col = language_selector_top()

    with content_col:
        st.title("📊 Tank Simulation Dashboard")
        st.markdown(
            """
            在左侧选择仿真输出文件，然后在这里查看：
            - 静态液位曲线（Static Line）
            - 柱状动画（Bar Animation）
            - 原始 Tank Recorder 数据（Raw Data）
            """
        )

    image_path = os.path.join(ui.BASE_DIR, "config", "new_pulp_workflow.png")
    if os.path.exists(image_path):
        with st.expander("System Workflow Diagram", expanded=False):
            st.image(
                image_path,
                caption="Pulp Production Workflow",
                use_container_width=True,
            )

    input_dir, output_dir = ui.get_io_dirs()
    streamlit.write(f"**Input Directory:** `{input_dir}`  \n**Output Directory:** `{output_dir}`")

    st.sidebar.header("📊 1. Simulation File")
    csv_path = ui.sidebar_simulation_file_selector(output_dir)
    animation_mode = ui.sidebar_animation_mode_selector()

    ui.page_simulation_dashboard(csv_path, animation_mode)


if __name__ == "__main__":
    main()
