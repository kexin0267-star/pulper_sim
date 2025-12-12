# ui_factory/main.py
import streamlit as st
from IndusSim.ui_factory.ui_header import language_selector_top
from IndusSim.ui_factory.i18n import tr
# 全局页面配置，只在这里调用一次
st.set_page_config(
    page_title="IndusSim UI",
    page_icon="🧪",
    layout="wide",
)

#set_language(st.session_state["language_code"])


# 定义导航页面（仍然用脚本路径）
dashboard_page = st.Page(
    "pages/Simulation_Dashboard.py",
    title=("Simulation Dashboard"),
    icon="📊",
)

scenario_page = st.Page(
    "pages/Scenario_Config_Editor.py",
    title="Scenario Config & Run",
    icon="🔧",
)

device_page = st.Page(
    "pages/Device_Editor.py",
    title="Device Info Editor",
    icon="🧱",
)

navigation = st.navigation(
    {
        "🏭 IndusSim": [
            dashboard_page,
            scenario_page,
            device_page,
        ]
    }
)


def main():

    navigation.run()


if __name__ == "__main__":
    main()