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
       - scenario config selector
       - "Run simulation" button
    Returns:
       (config_data, scenario_path, scenario_label) or (None, None, None)
    """

    st.sidebar.markdown("---")
    st.sidebar.markdown("### ⚙️ " + tr("Scenario Config Files"))

    # 1. 列出 scenario_config_*.json
    scenario_files = list_scenario_files(input_dir)
    if not scenario_files:
        st.sidebar.warning("No scenario_config_*.json files found.")
        return None, None, None

    labels = [label for (label, path) in scenario_files]
    paths = {label: path for (label, path) in scenario_files}

    # 2. 看看有没有 main page 那边建议的目标文件（例如 current_sim Tab 改过的）
    desired_label = st.session_state.get("scenario_selector_sync")

    if desired_label in labels:
        default_index = labels.index(desired_label)
    else:
        # 如果没有 sync，保留原来的默认（你也可以用 0 或回读 scenario_selector 的旧值）
        default_index = 0

    # 3. 真正的侧边栏选择器（唯一拥有 key="scenario_selector" 的 widget）
    selected_scenario_label = st.sidebar.selectbox(
        tr("Select scenario config"),
        labels,
        index=default_index,
        key="scenario_selector",
    )

    # 4. 双向同步：无论是 sidebar 改，还是 current_sim Tab 改，都以这个为最终真相
    st.session_state["scenario_selector_sync"] = selected_scenario_label

    scenario_path = paths[selected_scenario_label]

    # 5. 读 JSON
    with open(scenario_path, "r", encoding="utf-8") as f:
        config_data = json.load(f)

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

        except Exception as e:
            st.sidebar.error(f"❌ {tr('Simulation failed:')} {str(e)}")
            with st.sidebar.expander("Show error details"):
                st.exception(e)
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
    主页面：配置编辑器
    - 上：展示 current_sim.json 与当前 scenario_config_* 对应关系
    - 下：两个 Tab
        1) current_sim.json 编辑（场景名 / 场景文件 / device_info 文件）
        2) scenario_config_*.json 中 pulper_runs 编辑（结构化表单 + Save / Save As New）
    """

    st.subheader("⚙️ " + tr("Scenario Configuration Editor"))

    # ===== TOP: current_sim.json vs selected scenario_config_*.json =====
    col_left, col_right = st.columns(2)

    # --- LEFT: current_sim.json info ---
    current_cfg = None
    with col_left:
        st.markdown("#### 🧩 " + tr("Current Simulation (current_sim.json)"))

        try:
            current_cfg = load_current_sim_config()   # sim_factory BASE_DIR/input/current_sim.json
            st.markdown(f"- **{tr('Scenario Name')}**: `{current_cfg.scenario_name}`")
            st.markdown(f"- **{tr('Scenario File')}**: `{current_cfg.scenario_file}`")
            st.markdown(f"- **{tr('Device Info File')}**: `{current_cfg.device_info_file}`")

            # sim_factory 侧路径
            sim_scenario_exists = os.path.exists(current_cfg.scenario_path)
            sim_device_exists = os.path.exists(current_cfg.device_info_path)

            # ui_factory/input 侧 scenario 路径
            ui_scenario_path = os.path.join(input_dir, current_cfg.scenario_file)
            ui_scenario_exists = os.path.exists(ui_scenario_path)

            lines = []
            lines.append(
                ("✅ " if sim_scenario_exists else "⚠️ ")
                + tr("Sim scenario path")
                + f": `{current_cfg.scenario_path}`"
            )
            lines.append(
                ("✅ " if ui_scenario_exists else "⚠️ ")
                + tr("UI scenario path")
                + f": `{ui_scenario_path}`"
            )
            lines.append(
                ("✅ " if sim_device_exists else "⚠️ ")
                + tr("Device info path")
                + f": `{current_cfg.device_info_path}`"
            )

            for line in lines:
                st.caption(line)

        except FileNotFoundError:
            st.warning(tr("current_sim.json not found. Simulation will fail until it is created."))
        except Exception as e:
            st.error(tr("Failed to load current_sim.json"))
            with st.expander(tr("Show error details")):
                st.exception(e)

    # --- RIGHT: selected scenario_config_* info ---
    with col_right:
        st.markdown("#### 📝 " + tr("Selected Scenario File"))

        scenario_file_name = os.path.basename(scenario_path)
        scenario_name_in_file = config_data.get("scenario_name", "N/A")

        pulper_runs_count = len(config_data.get("pulper_runs", []))
        links_count = len(config_data.get("links", []))

        st.markdown(f"- **{tr('File Name')}**: `{scenario_file_name}`")
        st.markdown(f"- **{tr('Scenario Name in file')}**: `{scenario_name_in_file}`")
        st.markdown(f"- **pulper_runs[]**: `{pulper_runs_count}`")
        st.markdown(f"- **links[]**: `{links_count}`")

        # Compare with current_sim.json
        if current_cfg is not None:
            if scenario_file_name == current_cfg.scenario_file:
                st.success("✅ " + tr("This scenario file matches current_sim.json"))
            else:
                st.warning(
                    "⚠️ "
                    + tr("This scenario is different from current_sim.json")
                    + "<br/>"
                    + tr("CurrentSim uses")
                    + f": `{current_cfg.scenario_file}`",
                )

    # ===== Raw JSON 仅做参考，不再直接编辑 =====
    with st.expander(tr("📄 View JSON Configuration (read-only)"), expanded=False):
        st.json(config_data)

    st.info(f"{tr('Editing:')} `{os.path.basename(scenario_path)}`")

    st.markdown("---")

    # ===== TABS: 1) current_sim.json 2) scenario_config_* pulper_runs =====
    tab_current_sim, tab_scenario = st.tabs([
        "🧩 " + tr("Edit current_sim.json"),
        "📝 " + tr("Edit scenario_config (pulper_runs)")
    ])

    # ---------------------------------------------------------------------
    # TAB 1: current_sim.json 编辑
    # ---------------------------------------------------------------------
    with tab_current_sim:
        st.markdown("### 🧩 " + tr("Edit current_sim.json"))

        # 从 sim_factory 的 commons 重新加载，保证是最新
        cfg = None
        try:
            cfg = load_current_sim_config()
        except FileNotFoundError:
            st.warning(tr("current_sim.json does not exist yet. You can create a new one below."))
        except Exception as e:
            st.error(tr("Failed to load current_sim.json"))
            with st.expander(tr("Show error details")):
                st.exception(e)

        # 列出 UI input_dir 下所有 scenario_config_*.json，作为可选场景文件
        scenario_files = list_scenario_files(input_dir)
        scenario_labels = [os.path.basename(p) for (_, p) in scenario_files]
        scenario_label_to_path = {os.path.basename(p): p for (_, p) in scenario_files}

        # 默认值
        default_scenario_file = cfg.scenario_file if cfg else (
            scenario_labels[0] if scenario_labels else ""
        )
        if default_scenario_file not in scenario_labels and scenario_labels:
            default_scenario_file = scenario_labels[0]

        default_scenario_index = scenario_labels.index(default_scenario_file) if default_scenario_file in scenario_labels else 0

        scenario_name_value = st.text_input(
            tr("Scenario Name"),
            value=(cfg.scenario_name if cfg else "DefaultScenario"),
            key="current_sim_scenario_name",
        )

        selected_scenario_file = st.selectbox(
            tr("Scenario File (scenario_config_*.json)"),
            options=scenario_labels or [tr("No scenario_config_*.json found")],
            index=default_scenario_index if scenario_labels else 0,
            key="current_sim_scenario_file",
        )
        if scenario_labels:
            st.session_state["scenario_selector_sync"] = selected_scenario_file

        device_info_value = st.text_input(
            tr("Device Info File"),
            value=(cfg.device_info_file if cfg else "device_info.json"),
            key="current_sim_device_info_file",
            help="File name under sim_factory BASE_DIR/input",
        )

        # 保存按钮：写入 sim_factory/input/current_sim.json
        sim_input_dir = os.path.join(PULP_BASE_DIR, "input")
        current_sim_path = os.path.join(sim_input_dir, "current_sim.json")

        if st.button("💾 " + tr("Save current_sim.json"), key="btn_save_current_sim"):
            payload = {
                "scenario_name": scenario_name_value,
                "scenario_file": selected_scenario_file,
                "device_info_file": device_info_value,
            }
            try:
                os.makedirs(sim_input_dir, exist_ok=True)
                with open(current_sim_path, "w", encoding="utf-8") as f:
                    json.dump(payload, f, indent=4, ensure_ascii=False)
                st.success("✅ " + tr("current_sim.json saved to sim_factory input directory."))
                st.caption(f"`{current_sim_path}`")

            except Exception as e:
                st.error("❌ " + tr("Failed to save current_sim.json"))
                with st.expander(tr("Show error details")):
                    st.exception(e)

    # ---------------------------------------------------------------------
    # TAB 2: scenario_config_* 中 pulper_runs 编辑（基于 device_info.json 可能的 routing_plan）
    # ---------------------------------------------------------------------
    with tab_scenario:
        st.markdown("### 📝 " + tr("Edit pulper_runs in scenario_config_*"))

        # ---------- 1) 从 sim_factory 的 device_info.json 读取 pulpers & routing_presets ----------
        # 优先用 current_sim.json 里的 device_info_file，否则回退到 device_info.json
        sim_input_dir = os.path.join(PULP_BASE_DIR, "input")
        device_info_file = None
        if current_cfg is not None:
            device_info_file = current_cfg.device_info_file
        if not device_info_file:
            device_info_file = "device_info.json"

        device_info_path = os.path.join(sim_input_dir, device_info_file)

        pulper_ids: list[str] = []
        plans_by_pulper: dict[str, list[str]] = {}
        process_time_by_pulper: dict[str, int] = {}

        try:
            with open(device_info_path, "r", encoding="utf-8") as f:
                device_info = json.load(f)

            # pulpers: [{"id": "CQSJ1", "capacity":..., "power":..., "process_time":...}, ...]
            for p in device_info.get("pulpers", []):
                pid = p.get("id")
                if not pid:
                    continue
                pulper_ids.append(pid)
                process_time_by_pulper[pid] = int(p.get("process_time", 900))

            # routing_presets: { "CQSJ1": { "plan_xxx": [...links...] }, "CQSJ2": {...}, "all": [...] }
            raw_presets = device_info.get("routing_presets", {})
            for pid, plans in raw_presets.items():
                if isinstance(plans, dict):
                    plans_by_pulper[pid] = sorted(plans.keys())

        except FileNotFoundError:
            st.error(tr("device_info.json not found in sim_factory input directory."))
            return
        except Exception as e:
            st.error(tr("Failed to load device_info.json"))
            with st.expander(tr("Show error details")):
                st.exception(e)
            return

        if not pulper_ids:
            st.warning(tr("No pulpers defined in device_info.json; cannot build pulper_runs editor."))
            return

        # ---------- 2) 场景名（保存在 scenario_config_* 里） ----------
        scenario_file_name = os.path.basename(scenario_path)
        state_prefix = f"scenario_runs_{scenario_file_name}"

        scenario_name_default = config_data.get("scenario_name", os.path.splitext(scenario_file_name)[0])
        scenario_name_input = st.text_input(
            tr("Scenario Name in scenario_config"),
            value=scenario_name_default,
            key=f"{state_prefix}_scenario_name",
        )

        st.markdown("#### 📋 " + tr("Pulper Runs"))

        st.caption(
            tr("Each row represents one job of a pulper: select pulper, start time, routing plan, and process time.")
        )

        # 初始 pulper_runs 放入 session_state，之后只通过表单修改
        if state_prefix not in st.session_state:
            runs_raw = config_data.get("pulper_runs", [])
            if not runs_raw:
                # 创建一个默认 run
                default_pulper = pulper_ids[0]
                default_plans = plans_by_pulper.get(default_pulper, [])
                default_plan = default_plans[0] if default_plans else ""
                default_pt = process_time_by_pulper.get(default_pulper, 900)

                runs_raw = [{
                    "pulper_id": default_pulper,
                    "start": "00:00:00",
                    "routing_plan": default_plan,
                    "process_time": default_pt,
                }]
            st.session_state[state_prefix] = runs_raw

        runs_state: list[dict] = st.session_state[state_prefix]

        # ---------- 3) 表格形式渲染 pulper_runs ----------
        for idx, run in enumerate(runs_state):
            st.markdown(f"**Run #{idx + 1}**")
            c1, c2, c3, c4, c_del = st.columns([1.2, 1.2, 1.6, 1.0, 0.4])

            # 主要 key 前缀
            k_pulper = f"{state_prefix}_pulper_{idx}"
            k_start = f"{state_prefix}_start_{idx}"
            k_plan = f"{state_prefix}_plan_{idx}"
            k_pt = f"{state_prefix}_ptime_{idx}"
            k_del_btn = f"{state_prefix}_del_{idx}"

            # pulper_id
            current_pulper = run.get("pulper_id") or pulper_ids[0]
            if current_pulper not in pulper_ids:
                current_pulper = pulper_ids[0]

            with c1:
                sel_pulper = st.selectbox(
                    tr("Pulper"),
                    options=pulper_ids,
                    index=pulper_ids.index(current_pulper),
                    key=k_pulper,
                )

            # start time
            with c2:
                start_val = run.get("start", "00:00:00")
                st.text_input(
                    tr("Start (HH:MM:SS)"),
                    value=start_val,
                    key=k_start,
                    help="e.g. 00:00:00, 00:15:00, 01:30:00",
                )

            # routing_plan depends on pulper
            plan_options = plans_by_pulper.get(sel_pulper, [])
            cur_plan = run.get("routing_plan") or (plan_options[0] if plan_options else "")
            if plan_options and cur_plan not in plan_options:
                cur_plan = plan_options[0]

            with c3:
                if plan_options:
                    st.selectbox(
                        tr("Routing Plan"),
                        options=plan_options,
                        index=plan_options.index(cur_plan),
                        key=k_plan,
                    )
                else:
                    st.text_input(
                        tr("Routing Plan"),
                        value=cur_plan,
                        key=k_plan,
                        help="No routing_presets defined for this pulper in device_info.json",
                    )

            # process_time
            default_pt = run.get("process_time", process_time_by_pulper.get(sel_pulper, 900))
            with c4:
                st.number_input(
                    tr("Process Time (sec)"),
                    min_value=1,
                    max_value=36000,
                    value=int(default_pt),
                    step=30,
                    key=k_pt,
                )

            # delete row
            with c_del:
                if st.button("🗑", key=k_del_btn, help=tr("Delete this run")):
                    # 删除后重新写回并 rerun
                    new_list = [r for j, r in enumerate(runs_state) if j != idx]
                    if not new_list:
                        # 保证至少留一行
                        default_pulper = pulper_ids[0]
                        default_plans = plans_by_pulper.get(default_pulper, [])
                        default_plan = default_plans[0] if default_plans else ""
                        default_pt2 = process_time_by_pulper.get(default_pulper, 900)
                        new_list = [{
                            "pulper_id": default_pulper,
                            "start": "00:00:00",
                            "routing_plan": default_plan,
                            "process_time": default_pt2,
                        }]
                    st.session_state[state_prefix] = new_list
                    st.rerun()

            st.markdown("---")

        # “Add run” 按钮：在列表末尾追加一行
        if st.button("➕ " + tr("Add run"), key=f"{state_prefix}_add_run"):
            default_pulper = pulper_ids[0]
            default_plans = plans_by_pulper.get(default_pulper, [])
            default_plan = default_plans[0] if default_plans else ""
            default_pt = process_time_by_pulper.get(default_pulper, 900)
            runs_state.append({
                "pulper_id": default_pulper,
                "start": "00:00:00",
                "routing_plan": default_plan,
                "process_time": default_pt,
            })
            st.session_state[state_prefix] = runs_state
            st.rerun()

        st.markdown("---")

        # ---------- 4) SAVE / SAVE AS NEW ----------
        # 用表单里的值重建 pulper_runs
        reconstructed_runs: list[dict] = []
        for idx in range(len(runs_state)):
            k_pulper = f"{state_prefix}_pulper_{idx}"
            k_start = f"{state_prefix}_start_{idx}"
            k_plan = f"{state_prefix}_plan_{idx}"
            k_pt = f"{state_prefix}_ptime_{idx}"

            pulper_val = st.session_state.get(k_pulper, pulper_ids[0])
            start_val = st.session_state.get(k_start, "00:00:00")
            plan_val = st.session_state.get(k_plan, "")
            pt_val = int(st.session_state.get(k_pt, process_time_by_pulper.get(pulper_val, 900)))

            reconstructed_runs.append(
                {
                    "pulper_id": pulper_val,
                    "start": start_val,
                    "routing_plan": plan_val,
                    "process_time": pt_val,
                }
            )

        # 准备要写回的 config JSON
        config_to_save = dict(config_data)  # 复制一份，保留其它字段（例如 links）
        config_to_save["scenario_name"] = scenario_name_input
        config_to_save["pulper_runs"] = reconstructed_runs

        col_save, col_save_as = st.columns(2)

        # 目标：ui_factory/input & sim_factory/input 各一份
        ui_scenario_path = scenario_path
        sim_scenario_path = os.path.join(sim_input_dir, scenario_file_name)

        # --- Save（覆盖当前文件名） ---
        with col_save:
            if st.button("💾 " + tr("Save scenario file"), key=f"{state_prefix}_save"):
                try:
                    # 写 ui 侧
                    os.makedirs(os.path.dirname(ui_scenario_path), exist_ok=True)
                    with open(ui_scenario_path, "w", encoding="utf-8") as f:
                        json.dump(config_to_save, f, indent=4, ensure_ascii=False)

                    # 写 sim_factory 侧（同名）
                    os.makedirs(os.path.dirname(sim_scenario_path), exist_ok=True)
                    with open(sim_scenario_path, "w", encoding="utf-8") as f:
                        json.dump(config_to_save, f, indent=4, ensure_ascii=False)

                    st.success("✅ " + tr("Scenario configuration saved (UI & Sim input)."))
                    st.caption(f"UI: `{ui_scenario_path}`")
                    st.caption(f"Sim: `{sim_scenario_path}`")
                except Exception as e:
                    st.error("❌ " + tr("Failed to save scenario configuration"))
                    with st.expander(tr("Show error details")):
                        st.exception(e)

        # --- Save As New ---
        with col_save_as:
            new_name = st.text_input(
                tr("New scenario file name (without path)"),
                value=scenario_file_name,
                key=f"{state_prefix}_new_name",
                help="e.g. scenario_config_MyNewPlan.json",
            )

            if st.button("🧬 " + tr("Save As New"), key=f"{state_prefix}_save_as"):
                name = new_name.strip()
                if not name:
                    st.error(tr("New file name cannot be empty."))
                else:
                    # 自动补后缀 & 前缀
                    if not name.endswith(".json"):
                        name = name + ".json"
                    if not name.startswith("scenario_config_"):
                        name = "scenario_config_" + name

                    new_ui_path = os.path.join(input_dir, name)
                    new_sim_path = os.path.join(sim_input_dir, name)

                    try:
                        os.makedirs(input_dir, exist_ok=True)
                        os.makedirs(sim_input_dir, exist_ok=True)

                        with open(new_ui_path, "w", encoding="utf-8") as f:
                            json.dump(config_to_save, f, indent=4, ensure_ascii=False)
                        with open(new_sim_path, "w", encoding="utf-8") as f:
                            json.dump(config_to_save, f, indent=4, ensure_ascii=False)

                        st.success("✅ " + tr("Scenario saved as new file (UI & Sim input)."))
                        st.caption(f"UI: `{new_ui_path}`")
                        st.caption(f"Sim: `{new_sim_path}`")
                    except Exception as e:
                        st.error("❌ " + tr("Failed to save new scenario file"))
                        with st.expander(tr("Show error details")):
                            st.exception(e)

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
    # 时间过滤：优先用 timestamp 作为 UI 展示，如果没有就退回 sim_time 数值
    if "timestamp" in df.columns and not df.empty:
        ts_min_raw = df["timestamp"].min()
        ts_max_raw = df["timestamp"].max()

        # 转成 Python datetime，避免 Pandas Timestamp 触发 Streamlit 的 KeyError
        ts_min = ts_min_raw.to_pydatetime() if hasattr(ts_min_raw, "to_pydatetime") else ts_min_raw
        ts_max = ts_max_raw.to_pydatetime() if hasattr(ts_max_raw, "to_pydatetime") else ts_max_raw

        if ts_min == ts_max:
            selected_range = (ts_min, ts_max)
        else:
            selected_range = st.slider(
                tr("Time Range"),
                min_value=ts_min,
                max_value=ts_max,
                value=(ts_min, ts_max),
                format="YYYY-MM-DD HH:mm:ss",
                help=tr("Restrict records to a specific timestamp window."),
            )

        start_dt, end_dt = selected_range
        df = df[(df["timestamp"] >= start_dt) & (df["timestamp"] <= end_dt)]

    elif "sim_time" in df.columns and not df.empty:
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

    needed = { "current_level", "tank_id"}
    if not needed.issubset(df.columns):
        st.info(f"Columns {needed} not all present.")
        return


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

    needed = {"current_level", "tank_id"}
    if not needed.issubset(df.columns):
        st.info(f"Columns {needed} not all present.")
        return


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
