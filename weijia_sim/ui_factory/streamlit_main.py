# ui_factory/main.py
import streamlit as st

# 只在 main 里调用一次
st.set_page_config(
    page_title="WeijiaSim UI",
    page_icon="🧩",
    layout="wide",
)

fill_ratio_page = st.Page(
    "pages/rack_page.py",
    title="Fill Ratio",
    icon="📈",
)


yaml_graph_page = st.Page(
    "pages/app_generate_scenario.py",
    title="Generate scenario ",
    icon="🗺️",
)

# inner_parallel_page = st.Page(
#     "pages/Inner_Parallel_Generator.py",
#     title="Workflow generator",
#     icon="🧰",
# )


# 你后面还可以继续加别的页面
navigation = st.navigation(
    {
        "🧱 WeijiaSim": [
            yaml_graph_page,
            fill_ratio_page,
            # inner_parallel_page
        ],
    }
)


def main():
    navigation.run()


if __name__ == "__main__":
    main()
