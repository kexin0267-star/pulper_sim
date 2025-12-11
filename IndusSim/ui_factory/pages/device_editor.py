# ui_factory/pages/3_🧱_Device_Info_Editor.py

import os
import json
import pandas as pd
import streamlit as st

from IndusSim.ui_factory import tank_ui_core as ui
from IndusSim.ui_factory.i18n import tr
from IndusSim.ui_factory.ui_header import language_selector_top


def _find_device_info_path():
    """
    Try to locate device_info.json in a few common locations:
    - <BASE>/input/device_info.json
    - <BASE>/config/device_info.json
    - <BASE>/device_info.json
    """
    base_dir, _ = ui.get_io_dirs()  # Actually returns (input_dir, output_dir)
    # ui.get_io_dirs() in your current code returns input_dir="input", output_dir="output"
    # rooted at BASE_DIR in tank_ui_core.:contentReference[oaicite:3]{index=3}
    input_dir, output_dir = ui.get_io_dirs()
    base = os.path.dirname(input_dir)  # ui_factory/.. 这一层

    candidates = [
        os.path.join(input_dir, "device_info.json"),
        os.path.join(base, "config", "device_info.json"),
        os.path.join(base, "device_info.json"),
    ]
    for p in candidates:
        if os.path.exists(p):
            return p
    return None


def _load_device_info(path: str) -> dict:
    with open(path, "r", encoding="utf-8") as f:
        return json.load(f)


def _save_device_info(path: str, data: dict):
    with open(path, "w", encoding="utf-8") as f:
        json.dump(data, f, indent=2, ensure_ascii=False)


def main():
    content_col = language_selector_top()

    with content_col:
        st.title(f"🧱 {tr('Device Info Editor')}")
        st.markdown(
            tr(
                """
用于查看和编辑设备基础信息（pulpers / tanks / links）。
注意：default_links 和 routing_presets 目前只做只读展示，不在此页直接修改。
"""
            )
        )

    device_info_path = _find_device_info_path()

    if not device_info_path:
        st.error(tr("device_info.json not found. Please check input/config directory."))
        return

    st.info(tr("Editing device info file: ") + f"`{device_info_path}`")

    # 读取原始 JSON
    try:
        device_info = _load_device_info(device_info_path)
    except Exception as e:
        st.error(tr("Failed to load device_info.json: ") + str(e))
        return

    # 安全取出三大块；如果不存在就用空列表
    pulpers = device_info.get("pulpers", [])
    tanks = device_info.get("tanks", [])
    links = device_info.get("links", [])

    # 展示 summary
    with st.expander(tr("Summary"), expanded=False):
        st.write(
            tr("Pulpers: {n}").format(n=len(pulpers)),
        )
        st.write(
            tr("Tanks: {n}").format(n=len(tanks)),
        )
        st.write(
            tr("Links: {n}").format(n=len(links)),
        )

    tab_pulpers, tab_tanks, tab_links, tab_advanced = st.tabs(
        [
            "🧯 " + tr("Pulpers"),
            "🏞 " + tr("Tanks"),
            "🔗 " + tr("Links"),
            "⚙️ " + tr("Advanced (read-only)"),
        ]
    )

    # ---- PULPERS TAB ----
    with tab_pulpers:
        st.subheader("🧯 " + tr("Pulpers"))
        st.caption(
            tr(
                "Each row is one pulper. You can edit capacity / power / process_time etc. "
                "Use the add-row button in the table to define new pulpers."
            )
        )

        df_pulpers = pd.DataFrame(pulpers)
        edited_pulpers = st.data_editor(
            df_pulpers,
            num_rows="dynamic",
            use_container_width=True,
            key="device_info_pulpers_editor",
        )

    # ---- TANKS TAB ----
    with tab_tanks:
        st.subheader("🏞 " + tr("Tanks"))
        st.caption(
            tr(
                "Each row is one tank. You can edit position / capacity / min_level / max_level, etc."
            )
        )

        df_tanks = pd.DataFrame(tanks)
        edited_tanks = st.data_editor(
            df_tanks,
            num_rows="dynamic",
            use_container_width=True,
            key="device_info_tanks_editor",
        )

    # ---- LINKS TAB ----
    with tab_links:
        st.subheader("🔗 " + tr("Links"))
        st.caption(
            tr(
                "Each row defines one connection (from → to) with flow_rate and flow_delay. "
                "Use this table to adjust the device graph."
            )
        )

        df_links = pd.DataFrame(links)
        # 尝试调整列顺序，更友好一些
        preferred_cols = ["id", "from", "to", "flow_rate", "flow_delay"]
        existing_pref = [c for c in preferred_cols if c in df_links.columns]
        other_cols = [c for c in df_links.columns if c not in existing_pref]
        df_links = df_links[existing_pref + other_cols] if not df_links.empty else df_links

        edited_links = st.data_editor(
            df_links,
            num_rows="dynamic",
            use_container_width=True,
            key="device_info_links_editor",
        )

    # ---- ADVANCED TAB: default_links + routing_presets 只读 ----
    with tab_advanced:
        st.subheader("⚙️ " + tr("Advanced (read-only)"))

        default_links = device_info.get("default_links", [])
        routing_presets = device_info.get("routing_presets", {})

        with st.expander(tr("default_links"), expanded=False):
            st.json(default_links)

        with st.expander(tr("routing_presets"), expanded=False):
            st.json(routing_presets)

    st.markdown("---")

    # 新增：另存为的文件路径输入框
    default_save_as = os.path.join(
        os.path.dirname(device_info_path),
        "device_info_copy.json",
    )
    save_as_path = st.text_input(
        tr("Save as new file (optional)"),
        value=default_save_as,
        key="device_info_save_as",
        help=tr("If set, you can save the current edits to a new JSON file."),
    )

    col_save, col_save_as, col_reload = st.columns([1, 1, 1])

    # 原来的“覆盖保存”
    with col_save:
        if st.button("💾 " + tr("Save device_info.json"), use_container_width=True):
            try:
                # 把编辑后的 DataFrame 转回 list[dict]
                new_pulpers = edited_pulpers.to_dict(orient="records")
                new_tanks = edited_tanks.to_dict(orient="records")
                new_links = edited_links.to_dict(orient="records")

                # 写回到原结构中，保留 default_links / routing_presets 等
                new_data = device_info.copy()
                new_data["pulpers"] = new_pulpers
                new_data["tanks"] = new_tanks
                new_data["links"] = new_links

                _save_device_info(device_info_path, new_data)

                st.success("✅ " + tr("device_info.json saved successfully."))
            except Exception as e:
                st.error("❌ " + tr("Failed to save device_info.json: ") + str(e))

    # 新增：“另存为”按钮
    with col_save_as:
        if st.button("💾 " + tr("Save as new file"), use_container_width=True):
            if not save_as_path.strip():
                st.warning(tr("Please provide a valid path for 'Save as'."))
            else:
                try:
                    new_pulpers = edited_pulpers.to_dict(orient="records")
                    new_tanks = edited_tanks.to_dict(orient="records")
                    new_links = edited_links.to_dict(orient="records")

                    new_data = device_info.copy()
                    new_data["pulpers"] = new_pulpers
                    new_data["tanks"] = new_tanks
                    new_data["links"] = new_links

                    _save_device_info(save_as_path, new_data)

                    st.success("✅ " + tr("Saved to new file: ") + f"`{save_as_path}`")
                except Exception as e:
                    st.error("❌ " + tr("Failed to save as new file: ") + str(e))

    # 原来的“重新加载”
    with col_reload:
        if st.button("🔄 " + tr("Reload from file"), use_container_width=True):
            st.rerun()


if __name__ == "__main__":
    main()
