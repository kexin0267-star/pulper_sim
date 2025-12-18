# weijia_sim/ui_factory/weijia_app.py
import streamlit as st


def tr(string: str) -> str:
    # Placeholder for translation function
    return string

st.set_page_config(
    page_title="Weijia UI",
    page_icon="📦",
    layout="wide",
)


monitor_page = st.Page(
    "pages/monitor_view.py",
    title=tr("Monitor"),
    icon="📈",
)

navigation = st.navigation(
    {
        "📦 Weijia": [
            monitor_page,
        ]
    }
)

def main():
    navigation.run()

if __name__ == "__main__":
    main()
