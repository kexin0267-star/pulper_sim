# ui_factory/main.py
import streamlit as st

# 只在 main 里调用一次
st.set_page_config(
    page_title="WeijiaSim UI",
    page_icon="🧩",
    layout="wide",
)

app_generate_scenario_page = st.Page(
    "pages/app_generate_scenario.py",
    title="Generate scenario ",
    icon="🗺️",
)

fill_ratio_page = st.Page(
    "pages/rack_page.py",
    title="Fill Ratio",
    icon="📈",
)

scenarios_compared_fill_page = st.Page(
    "pages/scenarios_compared_fill.py",
    title="Fill ratio compared with scenarios ",
    icon="🧰",
)

conv_page = st.Page(
    "pages/page_conveyor_dropped_counter.py",
    title = "Conveyor Dropped Counter",
    icon = "📊",
)

run_id_compard= st.Page(
    "pages/run_id_compard.py",
    title="run_id_compard",
    icon="✅",
)
# 你后面还可以继续加别的页面
navigation = st.navigation(
    {
        "🧱 WeijiaSim": [
            app_generate_scenario_page,
            fill_ratio_page,
            scenarios_compared_fill_page,
            conv_page,
            run_id_compard
        ],
    }
)


def main():
    navigation.run()


if __name__ == "__main__":
    main()
