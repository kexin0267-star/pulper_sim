# ui_factory/pages/2_🔧_Scenario_Config_and_Run.py
import streamlit as st
from IndusSim.ui_factory import tank_ui_core as ui
from IndusSim.ui_factory.i18n import tr
from IndusSim.ui_factory.ui_header import language_selector_top

st.set_page_config(
    page_title="IndusSim – Scenario Config",
    layout="wide",
)


def main():
    content_col = language_selector_top()

    with content_col:
        st.title(f"🔧 {tr('Scenario Config & Run')}")
        st.markdown(
            """
            在这里选择场景配置、编辑参数，并触发仿真运行。
            """
        )

    input_dir, output_dir = ui.get_io_dirs()

    st.sidebar.header(f"🔧 2. {tr('Scenario Configuration')}")
    config_data, scenario_path, scenario_label = ui.sidebar_scenario_config(
        input_dir=input_dir,
        output_dir=output_dir,
    )

    st.markdown("---")

    if config_data and scenario_path:
        ui.page_config_editor(
            config_data=config_data,
            scenario_path=scenario_path,
            output_dir=output_dir,
            input_dir=input_dir,
            scenario_label=scenario_label,
        )
    else:
        st.info(tr("No scenario configuration file found in input directory."))


if __name__ == "__main__":
    main()
