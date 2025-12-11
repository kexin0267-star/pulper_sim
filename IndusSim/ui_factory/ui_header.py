import streamlit as st
from IndusSim.ui_factory.i18n import set_language


def language_selector_top():
    """Render a top-right language selector and apply the choice. Returns the left column for page content."""
    left_col, right_col = st.columns([4, 1])
    with right_col:
        choice = st.radio(
            "Language 语言",
            ["English", "中文"],
            index=0,
            key="language_selector_top",
        )

    if choice == "中文":
        set_language("zh_CN")
    else:
        set_language(None)

    return left_col
