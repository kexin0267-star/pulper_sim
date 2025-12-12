import os
import json
import glob
import pandas as pd
import streamlit as st
import plotly.express as px
from IndusSim.sim_factory.sim_settings import SimSetting
from IndusSim.sim_factory.sim_manager import SimManager
from IndusSim.sim_factory.commons import load_current_sim_config
from IndusSim.ui_factory.i18n import tr   # 👈 新增这一行
import IndusSim.sim_factory.commons as sim_commons
from IndusSim.common.paths import PULP_BASE_DIR


def get_io_dirs():
    """
    Return (input_dir, output_dir) rooted at ui_factory.
    """
    input_dir = os.path.join(PULP_BASE_DIR, "input")
    output_dir = os.path.join(PULP_BASE_DIR, "output")
    return input_dir, output_dir


def list_tank_files(output_dir: str):
    """
    列出 output 目录下所有 tank_recorder_*.csv 文件，
    返回 [(label, full_path), ...]，label 用于 UI 显示。
    """
    pattern = os.path.join(output_dir, "tank_recorder_*.csv")
    files = sorted(glob.glob(pattern))
    options = []
    for f in files:
        label = os.path.basename(f)
        options.append((label, f))
    return options


def list_scenario_files(input_dir: str):
    """
    列出 input 目录下所有 scenario_config_*.json 文件
    """
    pattern = os.path.join(input_dir, "scenario_config_*.json")
    files = sorted(glob.glob(pattern))
    options = []
    for f in files:
        label = os.path.basename(f)
        options.append((label, f))
    return options


def load_tank_data(csv_path: str) -> pd.DataFrame:
    df = pd.read_csv(csv_path)
    # 如果有 timestamp 列，转成 datetime 方便画图
    if "timestamp" in df.columns:
        try:
            df["timestamp"] = pd.to_datetime(df["timestamp"])
        except Exception:
            pass
    return df

def sidebar_simulation_file_selector(output_dir: str):
    """Sidebar section 1: Select simulation output file"""
    st.sidebar.header("📊 1."+ tr('Simulation File'))
    options = list_tank_files(output_dir)
    if not options:
        st.sidebar.warning(tr("No tank_recorder_*.csv files found."))
        return None

    labels = [o[0] for o in options]
    paths = {o[0]: o[1] for o in options}

    selected_label = st.sidebar.selectbox(tr("Select tank recorder file"), labels)
    csv_path = paths[selected_label]

    st.sidebar.info(tr("Loaded: ") + f"`{selected_label}`")
    return csv_path

def sidebar_animation_mode_selector():
    """Sidebar: choose how the bar chart animation behaves."""

    st.sidebar.markdown("---")
    st.sidebar.markdown("### 🎬 " + tr("Bar Animation Mode"))

    # 固定英文作为内部选项
    options = ["autoplay", "step"]

    # 中文（或其他语言）仅用于显示
    labels = {
        "autoplay": tr("Autoplay (animated)"),
        "step": tr("Step mode (manual)"),
    }

    selected = st.sidebar.radio(
        tr("Select animation playback"),
        options=options,
        format_func=lambda opt: labels.get(opt, opt),  # UI 显示中文
        index=0
        if "bar_animation_mode" not in st.session_state
        else options.index(st.session_state.get("bar_animation_mode", "autoplay")),
        key="bar_animation_mode",
    )

    return selected   # 始终返回英文


def sidebar_scenario_config(input_dir: str, output_dir: str):
    """
    Sidebar area:
       - Show current_sim.json info
       - scenario config selector
       - "Run simulation" button
    Returns:
       (config_data, scenario_path, selected_scenario_label) or (None, None, None)
    """

    st.sidebar.markdown("---")

    # ===== 0. 显示 current_sim.json 信息 =====
    st.sidebar.markdown("### 🧩 " + tr("Current Simulation (current_sim.json)"))

    current_cfg = None
    try:
        current_cfg = load_current_sim_config()   # 从 sim_factory 的 BASE_DIR/input 读取
        # 基本字段
        st.sidebar.markdown(
            f"- **{tr('Scenario Name')}**: `{current_cfg.scenario_name}`"
        )
        st.sidebar.markdown(
            f"- **{tr('Scenario File')}**: `{current_cfg.scenario_file}`"
        )
        st.sidebar.markdown(
            f"- **{tr('Device Info File')}**: `{current_cfg.device_info_file}`"
        )

        # 尝试检查文件是否存在（同时看 sim_factory 和 ui_factory 两边）
        sim_scenario_exists = os.path.exists(current_cfg.scenario_path)
        ui_scenario_path = os.path.join(input_dir, current_cfg.scenario_file)
        ui_scenario_exists = os.path.exists(ui_scenario_path)

        status_lines = []
        status_lines.append(
            ("✅ " if sim_scenario_exists else "⚠️ ")
            + tr("Sim factory scenario file")
            + f": `{current_cfg.scenario_file}`"
        )
        status_lines.append(
            ("✅ " if ui_scenario_exists else "⚠️ ")
            + tr("UI input scenario file")
            + f": `{os.path.basename(ui_scenario_path)}`"
        )

        st.sidebar.caption("<br>".join(status_lines), unsafe_allow_html=True)

    except FileNotFoundError:
        st.sidebar.warning(
            tr("No current_sim.json found. Please create it before running simulation.")
        )
    except Exception as e:
        st.sidebar.error(tr("Failed to load current_sim.json"))
        with st.sidebar.expander(tr("Show error details")):
            st.exception(e)

    # ===== 1. 列出 scenario_config_*.json，供编辑/选择 =====
    st.sidebar.markdown("---")
    st.sidebar.markdown("### ⚙️ " + tr("Scenario Config Files"))

    scenario_files = list_scenario_files(input_dir)
    if not scenario_files:
        st.sidebar.warning("No scenario_config_*.json files found.")
        return None, None, None

    labels = [o[0] for o in scenario_files]
    paths = {o[0]: o[1] for o in scenario_files}

    selected_scenario_label = st.sidebar.selectbox(
        tr("Select scenario config"),
        labels,
        key="scenario_selector"
    )
    scenario_path = paths[selected_scenario_label]

    with open(scenario_path, "r", encoding="utf-8") as f:
        config_data = json.load(f)

    # 基本信息（来自 scenario_config_*.json）
    scenario_file_name = os.path.basename(scenario_path)
    scenario_name_in_file = config_data.get("scenario_name", "N/A")
    pulper_runs_count = len(config_data.get("pulper_runs", []))
    links_count = len(config_data.get("links", []))

    # ===== 2. 关联展示：当前选中的场景 vs current_sim.json =====
    st.sidebar.markdown("### ℹ️ " + tr("Selected Scenario Info"))

    st.sidebar.info(
        f"📝 {tr('Selected file')}: `{selected_scenario_label}`"
    )

    st.sidebar.markdown(
        f"- **{tr('Scenario Name in file')}**: `{scenario_name_in_file}`"
    )
    st.sidebar.markdown(
        f"- **pulper_runs**: `{pulper_runs_count}`"
    )
    st.sidebar.markdown(
        f"- **links**: `{links_count}`"
    )

    # 比较：当前选中的 scenario_file 和 current_sim.json 里的是否一致
    if current_cfg is not None:
        if scenario_file_name == current_cfg.scenario_file:
            st.sidebar.success(
                "✅ " + tr("This scenario file matches current_sim.json")
            )
        else:
            st.sidebar.warning(
                "⚠️ "
                + tr("This scenario is different from current_sim.json")
                + f"<br/>"
                + tr("CurrentSim uses")
                + f": `{current_cfg.scenario_file}`",
                unsafe_allow_html=True,
            )

    # ===== 3. Run Simulation Button =====
    st.sidebar.markdown("---")
    st.sidebar.markdown("### ▶️ " + tr("Run Simulation"))

    if st.sidebar.button(tr("Run Simulation"), key="run_sim_sidebar", type="primary"):
        try:
            with st.spinner("🔄 " + tr("Running simulation...")):

                # 这里直接用 SimSetting()，内部会 load_current_sim()
                setting = SimSetting()
                sim_manager = SimManager(setting)
                sim_manager.run()
                sim_manager.show_info()

                st.sidebar.success("✅ " + tr("Simulation completed!"))
                st.sidebar.info(f"📁 {tr('Output:')} `{output_dir}`")
                st.rerun()

        except Exception as e:
            st.sidebar.error(f"❌ {tr('Simulation failed:')} {str(e)}")
            with st.sidebar.expander("Show error details"):
                st.exception(e)

    # 返回给主页面做 editor 用
    return config_data, scenario_path, selected_scenario_label


def page_simulation_dashboard(csv_path: str, animation_mode: str = "autoplay"):
    """主区域：Tank 仿真可视化页面（静态线 / 动画 / 原始表）"""
    if not csv_path:
        st.info(tr("No simulation output file selected."))
        return

    df = load_tank_data(csv_path)

    # 统一过滤（多 Tank + action），三个子 tab 共用
    with st.expander("Filters", expanded=True):
        df_filtered = tank_and_action_filters(df)

    animation_tab_label = "🎞 " + tr("Bar Animation") if animation_mode != "step" else "⏭ " + tr("Step Animation")


    tab1, tab2, tab3 = st.tabs([f"📈 {tr('Static Line')}", animation_tab_label, f"📋 {tr('Raw Data')}"])

    with tab1:
        page_static_line(df_filtered)

    with tab2:
        if animation_mode == "step":
            page_bar_step_mode(df_filtered)
        else:
            page_bar_animation(df_filtered)

    with tab3:
        page_raw_table(df_filtered)


def page_config_editor(config_data: dict, scenario_path: str, output_dir: str, input_dir: str, scenario_label: str):
    """
    Config page with two tabs:
      - Tab 1: Edit current_sim.json (CurrentSimConfig)
      - Tab 2: Manage scenario_config_*.json (select, edit raw JSON, save / save as new)
    Old per-field pulper/tank editing is removed; user edits raw JSON instead.
    """
    st.subheader("⚙️ " + tr("Configuration Center"))

    tab_current, tab_scenario = st.tabs(
        ["🧩 " + tr("Current Simulation"), "📝 " + tr("Scenario Files")]
    )

    # =====================================================================
    # TAB 1: current_sim.json editor
    # =====================================================================
    with tab_current:
        st.markdown("### 🧩 " + tr("Current Simulation (current_sim.json)"))

        # Determine sim_factory input dir where current_sim.json lives
        sim_input_dir = os.path.join(sim_commons.PULP_BASE_DIR, "input")
        current_sim_path = os.path.join(sim_input_dir, "current_sim.json")

        # Initialize state once
        if "current_sim_inited" not in st.session_state:
            try:
                cur_cfg = load_current_sim_config()
                st.session_state["current_sim_scenario_name"] = cur_cfg.scenario_name
                st.session_state["current_sim_scenario_file"] = cur_cfg.scenario_file
                st.session_state["current_sim_device_file"] = cur_cfg.device_info_file
            except Exception:
                # Fallback defaults
                st.session_state["current_sim_scenario_name"] = ""
                st.session_state["current_sim_scenario_file"] = "scenario_config_OnePulperOneTank.json"
                st.session_state["current_sim_device_file"] = "device_info.json"
            st.session_state["current_sim_inited"] = True

        # Editable fields
        st.text_input(
            tr("Scenario Name"),
            key="current_sim_scenario_name",
            help="Name used for display/logging; should match scenario_config if possible.",
        )
        st.text_input(
            tr("Scenario File (JSON)"),
            key="current_sim_scenario_file",
            help="File relative to sim_factory input/, e.g. scenario_config_OnePulperOneTank.json",
        )
        st.text_input(
            tr("Device Info File (JSON)"),
            key="current_sim_device_file",
            help="File relative to sim_factory input/, e.g. device_info.json",
        )

        st.caption(
            tr("Sim factory input directory")
            + f": `{sim_input_dir}`<br/>current_sim.json → `{current_sim_path}`",
            unsafe_allow_html=True,
        )

        # Quick status of paths
        scenario_abs = os.path.join(sim_input_dir, st.session_state["current_sim_scenario_file"])
        device_abs = os.path.join(sim_input_dir, st.session_state["current_sim_device_file"])

        lines = []
        lines.append(
            ("✅ " if os.path.exists(scenario_abs) else "⚠️ ")
            + tr("Scenario JSON path")
            + f": `{scenario_abs}`"
        )
        lines.append(
            ("✅ " if os.path.exists(device_abs) else "⚠️ ")
            + tr("Device info JSON path")
            + f": `{device_abs}`"
        )
        for line in lines:
            st.caption(line)

        st.markdown("---")
        col_save_cur, col_reload_cur = st.columns(2)

        with col_save_cur:
            if st.button("💾 " + tr("Save current_sim.json"), key="btn_save_current_sim", use_container_width=True):
                payload = {
                    "scenario_name": st.session_state["current_sim_scenario_name"],
                    "scenario_file": st.session_state["current_sim_scenario_file"],
                    "device_info_file": st.session_state["current_sim_device_file"],
                }
                try:
                    os.makedirs(sim_input_dir, exist_ok=True)
                    with open(current_sim_path, "w", encoding="utf-8") as f:
                        json.dump(payload, f, indent=4, ensure_ascii=False)
                    st.success("✅ " + tr("current_sim.json saved."))
                except Exception as e:
                    st.error("❌ " + tr("Failed to save current_sim.json") + f": {e}")

        with col_reload_cur:
            if st.button("🔄 " + tr("Reload from disk"), key="btn_reload_current_sim", use_container_width=True):
                try:
                    cur_cfg = load_current_sim_config()
                    st.session_state["current_sim_scenario_name"] = cur_cfg.scenario_name
                    st.session_state["current_sim_scenario_file"] = cur_cfg.scenario_file
                    st.session_state["current_sim_device_file"] = cur_cfg.device_info_file
                    st.success("✅ " + tr("Reloaded from current_sim.json"))
                except Exception as e:
                    st.error("❌ " + tr("Failed to reload current_sim.json") + f": {e}")

    # =====================================================================
    # TAB 2: scenario_config_*.json editor (raw JSON)
    # =====================================================================
    with tab_scenario:
        st.markdown("### 📝 " + tr("Scenario File Editor"))

        scenario_files = list_scenario_files(input_dir)
        if not scenario_files:
            st.warning(tr("No scenario_config_*.json files found in input/"))
            return

        labels = [o[0] for o in scenario_files]
        paths = {o[0]: o[1] for o in scenario_files}

        # Use existing scenario_path as default selection if possible
        default_index = 0
        if scenario_path:
            base_name = os.path.basename(scenario_path)
            if base_name in labels:
                default_index = labels.index(base_name)

        selected_label = st.selectbox(
            tr("Select scenario file to edit"),
            labels,
            index=default_index,
            key="scenario_editor_select",
        )
        selected_path = paths[selected_label]

        # Track selection change to reload text safely
        prev_label = st.session_state.get("scenario_editor_selected_label")
        if prev_label != selected_label:
            try:
                with open(selected_path, "r", encoding="utf-8") as f:
                    data = json.load(f)
                st.session_state["scenario_editor_text"] = json.dumps(
                    data, indent=4, ensure_ascii=False
                )
            except Exception as e:
                st.session_state["scenario_editor_text"] = f"// ERROR loading JSON: {e}"
            st.session_state["scenario_editor_selected_label"] = selected_label

        st.caption(tr("Editing file") + f": `{selected_label}`")
        st.caption(tr("UI input directory") + f": `{input_dir}`")

        # Raw JSON editor
        st.markdown("#### " + tr("Raw JSON"))
        scenario_json_str = st.text_area(
            "",
            key="scenario_editor_text",
            height=420,
        )

        # Save & Save As New
        st.markdown("---")
        col_save, col_save_as = st.columns(2)

        sim_input_dir = os.path.join(sim_commons.PULP_BASE_DIR, "input")

        with col_save:
            if st.button("💾 " + tr("Save"), key="btn_save_scenario", use_container_width=True):
                try:
                    parsed = json.loads(scenario_json_str)
                except json.JSONDecodeError as e:
                    st.error("❌ " + tr("Invalid JSON") + f": {e}")
                else:
                    try:
                        # Save to UI input/
                        with open(selected_path, "w", encoding="utf-8") as f:
                            json.dump(parsed, f, indent=4, ensure_ascii=False)

                        # Optional: keep sim_factory copy in sync if path differs
                        sim_target = os.path.join(sim_input_dir, os.path.basename(selected_path))
                        try:
                            os.makedirs(sim_input_dir, exist_ok=True)
                            with open(sim_target, "w", encoding="utf-8") as f2:
                                json.dump(parsed, f2, indent=4, ensure_ascii=False)
                        except Exception as e2:
                            st.warning(
                                tr("Saved to UI input/, but failed to sync to sim_factory input/: ")
                                + str(e2)
                            )

                        st.success("✅ " + tr("Scenario file saved."))
                    except Exception as e:
                        st.error("❌ " + tr("Failed to save scenario file") + f": {e}")

        with col_save_as:
            new_name_default = f"{os.path.splitext(selected_label)[0]}_copy.json"
            new_name = st.text_input(
                tr("New file name (Save As)"),
                value=new_name_default,
                key="scenario_save_as_name",
                help="Must be a .json file, typically starting with 'scenario_config_'.",
            )

            if st.button("📁 " + tr("Save As New"), key="btn_save_as_new_scenario", use_container_width=True):
                new_name_clean = new_name.strip()
                if not new_name_clean.endswith(".json"):
                    st.error(tr("File name must end with .json"))
                else:
                    new_ui_path = os.path.join(input_dir, new_name_clean)
                    new_sim_path = os.path.join(sim_input_dir, new_name_clean)
                    try:
                        parsed = json.loads(scenario_json_str)
                    except json.JSONDecodeError as e:
                        st.error("❌ " + tr("Invalid JSON") + f": {e}")
                    else:
                        try:
                            # Save new file to UI input/
                            with open(new_ui_path, "w", encoding="utf-8") as f:
                                json.dump(parsed, f, indent=4, ensure_ascii=False)

                            # Optional sync to sim_factory
                            try:
                                os.makedirs(sim_input_dir, exist_ok=True)
                                with open(new_sim_path, "w", encoding="utf-8") as f2:
                                    json.dump(parsed, f2, indent=4, ensure_ascii=False)
                            except Exception as e2:
                                st.warning(
                                    tr("Saved new file to UI input/, but failed to sync to sim_factory input/: ")
                                    + str(e2)
                                )

                            st.success("✅ " + tr("Saved as new scenario file") + f": `{new_name_clean}`")
                            st.experimental_rerun()
                        except Exception as e:
                            st.error("❌ " + tr("Failed to save new scenario file") + f": {e}")

def tank_and_action_filters(df: pd.DataFrame):
    # Tank 过滤
    tank_ids = sorted(df["tank_id"].unique().tolist()) if "tank_id" in df.columns else []
    if tank_ids:
        selected_tanks = st.multiselect(
            tr("Select Tank(s)"), tank_ids, default=tank_ids
        )
        df = df[df["tank_id"].isin(selected_tanks)]
    else:
        st.warning(tr("No tank_id column found in data."))

    # action 过滤
    if "action" in df.columns:
        action_options = ["All"] + sorted(df["action"].unique().tolist())
        selected_action = st.selectbox(tr("Filter by Action"), action_options)
        if selected_action != "All":
            df = df[df["action"] == selected_action]

    # sim_time 过滤
    if "sim_time" in df.columns and not df.empty:
        sim_min = float(df["sim_time"].min())
        sim_max = float(df["sim_time"].max())

        if sim_min == sim_max:
            selected_range = (sim_min, sim_max)
        else:
            step = max((sim_max - sim_min) / 100.0, 0.1)
            selected_range = st.slider(
                tr("Sim Time Range"),
                min_value=sim_min,
                max_value=sim_max,
                value=(sim_min, sim_max),
                step=step,
                help="Restrict records to a specific sim_time window.",
            )

        df = df[(df["sim_time"] >= selected_range[0]) & (df["sim_time"] <= selected_range[1])]

    if "source_id" in df.columns:
        source_ids = sorted(df["source_id"].dropna().unique())
        selected_sources = st.multiselect(
            tr("Source ID"),
            options=source_ids,
            default=source_ids
        )

        df = df[df["source_id"].isin(selected_sources)]

    return df


def page_static_line(df: pd.DataFrame):
    st.subheader(tr("Tank Level Over Time (Static Line)"))

    if not {"timestamp", "current_level", "tank_id"}.issubset(df.columns):
        st.info(tr("Columns ['timestamp', 'current_level', 'tank_id'] not all present."))
        return

    fig = px.line(
        df,
        x="timestamp",
        y="current_level",
        color="tank_id",
        title=tr("Tank Level Over Time"),
        labels={
            "timestamp": "Timestamp",
            "current_level": "Tank Level (m³)",
            "tank_id": "Tank ID",
        },
    )
    fig.update_layout(hovermode="x unified")
    st.plotly_chart(fig, width='stretch')


def page_bar_animation(df: pd.DataFrame):
    from IndusSim.ui_factory.i18n import tr as tr  # 👈 新增这一行

    st.subheader(tr("Tank Level Animation (Vertical Containers, Monitored Only)"))

    # Initialize session state for animation reset
    if "animation_reset_counter" not in st.session_state:
        st.session_state.animation_reset_counter = 0

    # 只用 monitor
    if "action" in df.columns:
        df = df[df["action"] == "monitor"].copy()

    needed = {"sim_time", "current_level", "tank_id"}
    if not needed.issubset(df.columns):
        st.info(f"Columns {needed} not all present.")
        return

    # ===== 🔹 新增：sim_time 下限过滤器 =====
    sim_min = float(df["sim_time"].min())
    sim_max = float(df["sim_time"].max())

    # 默认下限为 890，如果数据还没跑到 890，就退回到真实最小值
    default_min = 890.0 if sim_max >= 890.0 else sim_min

    # Heading for the sim time filter (translated)
    st.markdown(f"#### ⏱ {tr('Sim Time Filter')}")
    min_sim_filter = st.slider(
        tr("Min sim_time to show"),
        min_value=sim_min,
        max_value=sim_max,
        value=default_min,
        step=max((sim_max - sim_min) / 100.0, 0.1),
        help="只显示 sim_time ≥ 这里设置值 的帧（默认 890）",
    )

    df = df[df["sim_time"] >= min_sim_filter].copy()

    if df.empty:
        st.info("No 'monitor' records found to animate (check filters).")
        return

    # 多 tank 支持 —— Filters 中已经过滤
    tank_ids = sorted(df["tank_id"].unique().tolist())
    if not tank_ids:
        st.warning("No tank_id values in filtered data.")
        return

    df = df.sort_values("sim_time").copy()

    # Show frame count before sampling
    total_frames = df["sim_time"].nunique()

    # Add animation controls
    col1, col2, col3, col4 = st.columns([2, 2, 2, 2])
    with col1:
        # Frame sampling - reduce frames for better performance

        max_frames = st.slider(
            tr("Max Frames"),
            min_value=10,
            max_value=total_frames,
            value=min(100, total_frames),
            step=10,
            help="Reduce frames for smoother animation. Lower = faster response."
        )

    with col2:
        # Animation speed
        frame_duration = st.slider(
            tr("Frame Duration (ms)"),
            min_value=1,
            max_value=1000,
            value=200,
            step=10,
            help="Time per frame. Lower = faster animation."
        )

    with col3:
        st.metric(tr("Total Data Points"), total_frames, help="Total simulation snapshots available")

    with col4:
        # Add reset button
        st.write("")  # Spacing
        if st.button("🔄 Stop & Reset", key="reset_animation", width='stretch',
                     help="Reset animation to beginning"):
            st.session_state.animation_reset_counter += 1
            st.rerun()

    # Sample data if too many frames
    if total_frames > max_frames:
        unique_times = sorted(df["sim_time"].unique())
        step = len(unique_times) // max_frames
        sampled_times = unique_times[::max(1, step)][:max_frames]
        df = df[df["sim_time"].isin(sampled_times)].copy()
        st.info(f"ℹ️ Showing {len(sampled_times)} frames (sampled from {total_frames} total frames)")

    df["sim_time_str"] = df["sim_time"].round(1).astype(str)

    # 最大/最小液位（如果多 tank，用所有 tank 的 max/min）
    global_capacity = df["capacity"].max() if "capacity" in df.columns else df["current_level"].max() * 1.2

    # Build base bar figure with consistent category order
    fig = px.bar(
        df,
        x="tank_id",
        y="current_level",
        color="tank_id",
        animation_frame="sim_time_str",
        range_y=[0, global_capacity * 1.1],
        title=tr("Tank Level Animation (Monitored Only, Multiple Tanks)"),
        labels={
            "current_level": "Tank Level (m³)",
            "tank_id": "Tank ID",
            "sim_time_str": "Sim Time (s)",
        },
    )

    # Ensure consistent category ordering
    fig.update_layout(xaxis=dict(categoryorder='array', categoryarray=tank_ids))

    # Helper: compute paper-domain x-range for each tank category
    n = len(tank_ids)
    domain_map = {}
    for i, t in enumerate(tank_ids):
        # small padding so lines sit roughly inside bar width
        left = i / n + 0.02 / n
        right = (i + 1) / n - 0.02 / n
        domain_map[t] = (left, right)

    def build_shapes_for_frame(frame_name: str):
        """根据 frame（sim_time_str）构造每个 tank 的 min/max 横线 shapes（使用 paper xref）"""
        frame_df = df[df["sim_time_str"] == frame_name]
        shapes = []
        for t in tank_ids:
            row = frame_df[frame_df["tank_id"] == t]
            if row.empty:
                continue
            dom0, dom1 = domain_map[t]
            # 兼容列可能不存在
            if "min_volume" in row.columns:
                min_v = float(row["min_volume"].iloc[0])
                shapes.append({
                    "type": "line",
                    "xref": "paper",
                    "x0": dom0,
                    "x1": dom1,
                    "yref": "y",
                    "y0": min_v,
                    "y1": min_v,
                    "line": {"color": "green", "width": 2, "dash": "dash"},
                    "opacity": 0.8,
                })
            if "max_volume" in row.columns:
                max_v = float(row["max_volume"].iloc[0])
                shapes.append({
                    "type": "line",
                    "xref": "paper",
                    "x0": dom0,
                    "x1": dom1,
                    "yref": "y",
                    "y0": max_v,
                    "y1": max_v,
                    "line": {"color": "orange", "width": 2, "dash": "dash"},
                    "opacity": 0.8,
                })
        return shapes

    # Apply shapes to initial layout (first frame) and to each frame
    initial_frame = fig.frames[0].name if fig.frames else df["sim_time_str"].iloc[0]
    fig.layout.shapes = build_shapes_for_frame(initial_frame)

    for frame in fig.frames:
        frame_name = frame.name
        frame.layout = frame.layout if frame.layout is not None else {}
        frame.layout["shapes"] = build_shapes_for_frame(frame_name)

    # Update animation controls similar to before
    fig.update_layout(
        showlegend=False,
        updatemenus=[{
            "buttons": [
                {
                    "args": [None, {
                        "frame": {"duration": frame_duration, "redraw": True},
                        "fromcurrent": True,
                        "transition": {"duration": 0}
                    }],
                    "label": "▶ Play",
                    "method": "animate"
                },
                {
                    "args": [[None], {
                        "frame": {"duration": 0, "redraw": False},
                        "mode": "immediate",
                        "transition": {"duration": 0}
                    }],
                    "label": "⏸ Pause",
                    "method": "animate"
                }
            ],
            "direction": "left",
            "pad": {"r": 10, "t": 87},
            "showactive": False,
            "type": "buttons",
            "x": 0.1,
            "xanchor": "right",
            "y": 0,
            "yanchor": "top"
        }]
    )

    fig.update_xaxes(showticklabels=True)
    fig.update_traces(texttemplate="%{y:.2f}", textposition="outside")

    # Use unique key based on reset counter to force re-render
    st.plotly_chart(
        fig,
        width='stretch',
        key=f"animation_chart_{st.session_state.animation_reset_counter}"
    )

    st.caption(
        "🎬 每帧在各自柱子上显示该 Tank 的 Min/Max 液位参考线（绿色 = Min，橙色 = Max）。"
    )

def page_bar_step_mode(df: pd.DataFrame):
    st.subheader("Tank Level Step Animation (Vertical Containers, Monitored Only)")

    # 只用 monitor
    if "action" in df.columns:
        df = df[df["action"] == "monitor"].copy()

    needed = {"sim_time", "current_level", "tank_id"}
    if not needed.issubset(df.columns):
        st.info(f"Columns {needed} not all present.")
        return

    # ===== 🔹 sim_time 下限过滤器（和原来保持一致）=====
    sim_min = float(df["sim_time"].min())
    sim_max = float(df["sim_time"].max())

    default_min = 890.0 if sim_max >= 890.0 else sim_min

    st.markdown("#### ⏱ Sim Time Filter")
    min_sim_filter = st.slider(
        tr("Min sim_time to show"),
        min_value=sim_min,
        max_value=sim_max,
        value=default_min,
        step=max((sim_max - sim_min) / 100.0, 0.1),
        help="只显示 sim_time ≥ 这里设置值 的帧（默认 890）",
    )

    df = df[df["sim_time"] >= min_sim_filter].copy()

    if df.empty:
        st.info("No 'monitor' records found to animate (check filters).")
        return

    # 多 tank 支持 —— Filters 中已经过滤
    tank_ids = sorted(df["tank_id"].unique().tolist())
    if not tank_ids:
        st.warning("No tank_id values in filtered data.")
        return

    df = df.sort_values("sim_time").copy()

    # 所有可用帧（sim_time 唯一值）
    frame_times = sorted(df["sim_time"].unique().tolist())
    total_frames = len(frame_times)

    if total_frames == 0:
        st.info("No frames to display.")
        return

    # ===== Session state: 当前帧索引 & step 大小 =====
    if "current_frame_idx" not in st.session_state:
        st.session_state.current_frame_idx = 0
    if "step_size" not in st.session_state:
        st.session_state.step_size = 1

    # 控件区域：Step 大小 + Step 按钮 + Reset + 信息
    col1, col2, col3, col4 = st.columns([2, 2, 2, 2])

    with col1:
        step_size = st.slider(
            "Step Size (frames)",
            min_value=1,
            max_value=total_frames,
            value=int(st.session_state.step_size),
            step=1,
            help="每次 Step 前进的帧数（默认 1 帧）"
        )
        st.session_state.step_size = step_size

    with col2:
        st.write("")  # spacing
        if st.button("▶ Step", width='stretch',
                     help="按照 Step Size 前进若干帧，并停在该帧"):
            new_idx = st.session_state.current_frame_idx + st.session_state.step_size
            st.session_state.current_frame_idx = min(new_idx, total_frames - 1)

    with col3:
        st.write("")  # spacing
        if st.button("⏮ Reset", width='stretch',
                     help="回到第一帧 (最小 sim_time)"):
            st.session_state.current_frame_idx = 0

    with col4:
        current_idx = st.session_state.current_frame_idx
        current_time = frame_times[current_idx]
        st.metric(
            "Current Frame",
            f"{current_idx + 1} / {total_frames}",
            help=f"sim_time = {current_time:.2f}s"
        )

    # 当前帧数据
    current_idx = st.session_state.current_frame_idx
    current_time = frame_times[current_idx]
    frame_df = df[df["sim_time"] == current_time].copy()
    frame_df["sim_time_str"] = frame_df["sim_time"].round(1).astype(str)

    # 最大/最小液位（如果多 tank，用所有 tank 的 max/min）
    global_capacity = (
        frame_df["capacity"].max()
        if "capacity" in frame_df.columns
        else frame_df["current_level"].max() * 1.2
    )

    # Build static bar figure for current frame
    fig = px.bar(
        frame_df,
        x="tank_id",
        y="current_level",
        color="tank_id",
        range_y=[0, global_capacity * 1.1],
        title=f"Tank Level at sim_time = {current_time:.2f}s",
        labels={
            "current_level": "Tank Level (m³)",
            "tank_id": "Tank ID",
        },
    )

    # Ensure consistent category ordering
    fig.update_layout(xaxis=dict(categoryorder='array', categoryarray=tank_ids))

    # —— 画 min/max 横线（和原来逻辑相同，只是对当前帧）——
    n = len(tank_ids)
    domain_map = {}
    for i, t in enumerate(tank_ids):
        left = i / n + 0.02 / n
        right = (i + 1) / n - 0.02 / n
        domain_map[t] = (left, right)

    shapes = []
    for t in tank_ids:
        row = frame_df[frame_df["tank_id"] == t]
        if row.empty:
            continue
        dom0, dom1 = domain_map[t]

        if "min_volume" in row.columns:
            min_v = float(row["min_volume"].iloc[0])
            shapes.append({
                "type": "line",
                "xref": "paper",
                "x0": dom0,
                "x1": dom1,
                "yref": "y",
                "y0": min_v,
                "y1": min_v,
                "line": {"color": "green", "width": 2, "dash": "dash"},
                "opacity": 0.8,
            })
        if "max_volume" in row.columns:
            max_v = float(row["max_volume"].iloc[0])
            shapes.append({
                "type": "line",
                "xref": "paper",
                "x0": dom0,
                "x1": dom1,
                "yref": "y",
                "y0": max_v,
                "y1": max_v,
                "line": {"color": "orange", "width": 2, "dash": "dash"},
                "opacity": 0.8,
            })

    fig.update_layout(
        showlegend=False,
        shapes=shapes,
    )
    fig.update_xaxes(showticklabels=True)
    fig.update_traces(texttemplate="%{y:.2f}", textposition="outside")

    st.plotly_chart(fig, width='stretch')

    st.caption(
        "🎬 使用 Step 按钮按帧推进（Step Size 控制步长），每帧显示各 Tank 的液位，"
        "并在柱体上方绘制 Min/Max 液位参考线（绿色 = Min，橙色 = Max）。"
    )

def page_raw_table(df: pd.DataFrame):
    show_full_width = st.checkbox("🔍 Use full-width table", value=True)

    st.subheader(f"📋 {tr('Raw Tank Recorder Data')}")

    if df is None or df.empty:
        st.info("No data available.")
        return

    # 如果有 level 上下限列，算 level_in_range，供后面统计使用
    if {'current_level', 'min_volume', 'max_volume'}.issubset(df.columns):
        df = df.copy()
        df['level_in_range'] = (
                (df['current_level'] >= df['min_volume']) &
                (df['current_level'] <= df['max_volume'])
        )

    # ✅ 不再做第二套过滤：直接使用上层 tab 里已经过滤好的 df
    st.info(f"📊 Showing {len(df):,} records (after global filters)")

    # 显示表格
    st.markdown(f"### 📊 Data Table")
    st.dataframe(df, width='stretch', height=400)

    # ===== Tank Volume Summary（只看 action = put / get）=====
    if {'action', 'volume', 'tank_id'}.issubset(df.columns):
        st.markdown("---")
        st.subheader("📈 Tank Volume Summary (Put / Get Only)")

        # 只保留 put / get
        df_pg = df[df['action'].isin(['put', 'get'])].copy()
        if df_pg.empty:
            st.info("No 'put' or 'get' records found in current filters.")
            return

        # 每个 Tank 按 action 汇总体积
        summary_per_tank = (
            df_pg.groupby(['tank_id', 'action'])['volume']
            .sum()
            .unstack(fill_value=0)
        )
        summary_per_tank.columns.name = None
        summary_per_tank = summary_per_tank.reset_index()

        # 确保列存在
        if 'put' not in summary_per_tank.columns:
            summary_per_tank['put'] = 0.0
        if 'get' not in summary_per_tank.columns:
            summary_per_tank['get'] = 0.0

        # 计算净流量 put - get
        summary_per_tank['net'] = summary_per_tank['put'] - summary_per_tank['get']

        # 重命名列
        summary_per_tank = summary_per_tank.rename(columns={
            'tank_id': 'Tank ID',
            'put': 'Total Put (m³)',
            'get': 'Total Get (m³)',
            'net': 'Net Flow (m³)'
        })

        # 列顺序
        summary_per_tank = summary_per_tank[
            ['Tank ID', 'Total Put (m³)', 'Total Get (m³)', 'Net Flow (m³)']
        ]

        st.markdown("**Per Tank:**")
        st.dataframe(summary_per_tank, width='stretch')

        # Overall totals（同样只基于 put/get）
        st.markdown("**Overall Totals:**")
        col_total1, col_total2, col_total3 = st.columns(3)

        with col_total1:
            total_put = summary_per_tank['Total Put (m³)'].sum()
            st.metric("Total Put", f"{total_put:.2f} m³")

        with col_total2:
            total_get = summary_per_tank['Total Get (m³)'].sum()
            st.metric("Total Get", f"{total_get:.2f} m³")

        with col_total3:
            net_flow = summary_per_tank['Net Flow (m³)'].sum()
            st.metric("Net Flow", f"{net_flow:.2f} m³", delta=f"{net_flow:.2f}")

    # ===== Level Compliance（如果有 level_in_range）=====
    if 'level_in_range' in df.columns:
        st.markdown("---")
        st.markdown("**Level Compliance:**")

        compliance_stats = df.groupby('tank_id').agg({
            'level_in_range': ['sum', 'count']
        }).reset_index()
        compliance_stats.columns = ['Tank ID', 'In Range Count', 'Total Records']
        compliance_stats['Compliance %'] = (
                compliance_stats['In Range Count'] / compliance_stats['Total Records'] * 100
        ).round(2)

        st.dataframe(compliance_stats, width='stretch')

        overall_compliance = (df['level_in_range'].sum() / len(df) * 100)
        st.metric(tr("Overall Level Compliance"), f"{overall_compliance:.2f}%")
