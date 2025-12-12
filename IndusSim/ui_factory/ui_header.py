import streamlit as st
from IndusSim.ui_factory.i18n import set_language

# Map UI labels to language codes used by the i18n helper.
_LANGUAGE_OPTIONS = {"English": None, "中文": "zh_CN"}
_LANGUAGE_LABELS = list(_LANGUAGE_OPTIONS.keys())


def _label_from_code(code: str) -> str:
    """Return the radio label for a given language code, defaulting to English."""
    for label, lang_code in _LANGUAGE_OPTIONS.items():
        if lang_code == code:
            return label
    return _LANGUAGE_LABELS[0]


def language_selector_top():
    """Render a top-right language selector and apply the choice. Returns the left column for page content."""
    # Persist the user's language choice across pages in this Streamlit session.
    default_code = st.session_state.get("language_code", None)
    default_label = _label_from_code(default_code)
    default_index = _LANGUAGE_LABELS.index(default_label)

    left_col, right_col = st.columns([4, 1])
    with right_col:
        choice = st.radio(
            "Language 语言",
            _LANGUAGE_LABELS,
            index=default_index,
            key="language_selector_top",
        )

    selected_code = _LANGUAGE_OPTIONS[choice]
    st.session_state["language_code"] = selected_code
    set_language(selected_code)

    return left_col
