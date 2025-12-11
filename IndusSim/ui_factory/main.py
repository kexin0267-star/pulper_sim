# ui_factory/main.py
import streamlit as st
from IndusSim.ui_factory.i18n import tr, set_language, available_languages


def main():
    st.set_page_config(
        page_title="IndusSim UI",
        layout="wide",
    )

    # --- Language Selector ---
    lang_choice = st.sidebar.radio(
        "Language 语言",
        ["English", "中文"],
        index=0   # 默认 English
    )

    if lang_choice == "中文":
        set_language("zh_CN")   # 使用翻译 JSON
    else:
        set_language(None)      # 设置为 None 表示不翻译，保持英文原文

    st.title("IndusSim – Simulation UI")
    st.markdown(
        """
        这是主入口页面，你可以从左侧 **Pages** 菜单切换到：

        - **📊 Simulation Dashboard**：查看 Tank 仿真曲线 / 动画 / 原始数据  
        - **⚙️ Scenario Config & Run**：编辑场景配置，运行仿真
        """
    )

    st.info("从左侧导航选择一个页面开始吧。")


if __name__ == "__main__":
    main()
