# ui_factory/main.py
import streamlit as st
from IndusSim.ui_factory.ui_header import language_selector_top


def main():
    st.set_page_config(
        page_title="IndusSim UI",
        layout="wide",
    )

    content_col = language_selector_top()

    with content_col:
        st.title("IndusSim – Simulation UI")
        st.markdown(
            """
            这是主入口页面，你可以从左侧 **Pages** 菜单切换到：

            - **📊 Simulation Dashboard**：查看 Tank 仿真曲线 / 动画 / 原始数据  
            - **🔧 Scenario Config & Run**：编辑场景配置，运行仿真
            """
        )

        st.info("从左侧导航选择一个页面开始吧。")


if __name__ == "__main__":
    main()
