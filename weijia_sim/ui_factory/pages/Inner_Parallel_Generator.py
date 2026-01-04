# ui_factory/pages/Inner_Parallel_Generator.py
from __future__ import annotations

import importlib.util
import time
from pathlib import Path
from typing import List

import streamlit as st


def _load_module_from_path(module_name: str, path: Path):
    spec = importlib.util.spec_from_file_location(module_name, str(path))
    if spec is None or spec.loader is None:
        raise ImportError(f"Cannot load module {module_name} from {path}")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)  # type: ignore[attr-defined]
    return mod


# repo_root = ui_factory/pages/..(ui_factory)/..(repo_root)
REPO_ROOT = Path(__file__).resolve().parents[2]
COMMON_DIR = REPO_ROOT / "common"

GEN_PATH = COMMON_DIR / "generate_inner_parallel_convs.py"
Y2J_PATH = COMMON_DIR / "yaml_to_json.py"

if not GEN_PATH.exists():
    st.error(f"Missing: {GEN_PATH}")
    st.stop()
if not Y2J_PATH.exists():
    st.error(f"Missing: {Y2J_PATH}")
    st.stop()

gen_mod = _load_module_from_path("common_generate_inner_parallel_convs", GEN_PATH)
y2j_mod = _load_module_from_path("common_yaml_to_json", Y2J_PATH)

# Try to locate input/ folder:
# Prefer INPUT_DIR constant from generator, fallback to repo_root/input
try:
    INPUT_DIR = Path(gen_mod.INPUT_DIR)  # type: ignore[attr-defined]
except Exception:
    INPUT_DIR = REPO_ROOT / "input"
INPUT_DIR.mkdir(parents=True, exist_ok=True)


def _load_sim_manager():
    """
    Prefer importing from your installed package layout.
    Fallback to loading a local file if your repo isn't installed as a package.
    """
    try:
        from weijia_sim.common.config_loader import load_scenario
        from weijia_sim.sim_factory.logger import get_logger
        from weijia_sim.sim_factory.sim_manager import SimManager
        return SimManager, load_scenario, get_logger
    except Exception:
        sim_path = REPO_ROOT / "sim_factory" / "sim_manager.py"
        if not sim_path.exists():
            raise
        sim_mod = _load_module_from_path("repo_weijia_sim_manager", sim_path)
        SimManager = getattr(sim_mod, "SimManager")
        load_scenario = getattr(sim_mod, "load_scenario")
        get_logger = getattr(sim_mod, "get_logger")
        return SimManager, load_scenario, get_logger


def _parse_int_list(s: str) -> List[int]:
    s = (s or "").replace(",", " ").strip()
    if not s:
        return []
    return [int(tok) for tok in s.split()]


st.title("Inner Parallel Conveyor Generator")
st.caption(f"common generator: {GEN_PATH}")
st.caption(f"yaml->json compiler: {Y2J_PATH}")
st.caption(f"input dir: {INPUT_DIR}")

tab_yaml, tab_run = st.tabs(["YAML Editing", "Run Sim"])

# ============================================================
# TAB 1: YAML Editing
# ============================================================
with tab_yaml:
    with st.expander("说明 / Workflow", expanded=False):
        st.markdown(
            """
1) 配置参数  
2) 点击 **Generate YAML** 写入 `input/<name>.yaml`  
3) 点击 **YAML -> JSON** 写入 `input/<name>.json`
"""
        )

    col1, col2, col3 = st.columns([0.36, 0.32, 0.32], gap="large")

    with col1:
        scenario_id = st.text_input("scenario_id", value="scenario_test")
        out_yaml_name = st.text_input("output yaml filename", value="scenario_test.yaml")
        until = st.number_input("until", min_value=1.0, value=500.0, step=10.0)
        dt = st.number_input("dt", min_value=0.01, value=1.0, step=0.1)

    with col2:
        inner_roll_length_slots = st.number_input(
            "inner roll_length_slots",
            min_value=1,
            value=5,
            step=1,
            help="会强制每条 path 的第一个 conveyor 的 n_slots == roll_length_slots（请确保 generator 已修正）",
        )
        n_paths = st.number_input("n_paths", min_value=1, value=1, step=1)
        n_convs_per_path = st.number_input("n_convs_per_path", min_value=1, value=3, step=1)

    with col3:
        out_path_count = st.number_input(
            "out_path_count (outer_2 split + final batch count)",
            min_value=1,
            value=1,
            step=1,
        )
        drop_positions_str = st.text_input(
            "rack_drop_positions (space/comma separated)",
            value="5",
            help="数量必须等于 n_paths，例如 n_paths=4 可写: 5 6 7 8",
        )

    try:
        drop_positions = _parse_int_list(drop_positions_str)
    except Exception as e:
        st.error(f"Invalid rack_drop_positions: {e}")
        st.stop()

    if len(drop_positions) != int(n_paths):
        st.warning(f"rack_drop_positions length={len(drop_positions)} must equal n_paths={int(n_paths)}")

    out_yaml_path = INPUT_DIR / out_yaml_name
    out_json_path = out_yaml_path.with_suffix(".json")

    st.divider()

    cA, cB, cC = st.columns([0.34, 0.33, 0.33], gap="large")

    with cA:
        gen_btn = st.button("Generate YAML", type="primary", use_container_width=True)

    with cB:
        compile_btn = st.button("YAML -> JSON", type="secondary", use_container_width=True)

    with cC:
        refresh_btn = st.button("Reload Preview", use_container_width=True)

    if gen_btn:
        if len(drop_positions) != int(n_paths):
            st.error("Cannot generate: rack_drop_positions count must equal n_paths.")
        else:
            try:
                with st.spinner("Generating YAML..."):
                    gen_mod.build_full_yaml(
                        scenario_id=scenario_id,
                        until=float(until),
                        dt=float(dt),
                        inner_roll_length_slots=int(inner_roll_length_slots),
                        n_paths=int(n_paths),
                        rack_drop_positions=tuple(drop_positions),
                        n_convs_per_path=int(n_convs_per_path),
                        out_path_count=int(out_path_count),
                        out_path=str(out_yaml_path),
                    )
                st.success(f"YAML generated: {out_yaml_path}")
            except Exception as e:
                st.exception(e)

    if compile_btn:
        if not out_yaml_path.exists():
            st.error(f"YAML not found: {out_yaml_path} (generate first)")
        else:
            try:
                with st.spinner("Compiling YAML -> JSON..."):
                    jp = y2j_mod.compile_yaml_file_to_json_file(  # type: ignore[attr-defined]
                        yaml_path=str(out_yaml_path),
                        json_path=str(out_json_path),
                        indent=2,
                    )
                st.success(f"JSON generated: {jp}")
            except Exception as e:
                st.exception(e)

    if refresh_btn or True:
        colL, colR = st.columns([0.5, 0.5], gap="large")

        with colL:
            st.subheader("YAML Preview")
            if out_yaml_path.exists():
                st.code(out_yaml_path.read_text(encoding="utf-8"), language="yaml")
            else:
                st.info("No YAML yet. Click Generate YAML.")

        with colR:
            st.subheader("JSON Preview")
            if out_json_path.exists():
                st.code(out_json_path.read_text(encoding="utf-8"), language="json")
            else:
                st.info("No JSON yet. Click YAML -> JSON.")

# ============================================================
# TAB 2: Run Sim
# ============================================================
with tab_run:
    st.caption("选择一个 input/*.json，然后点击 Run Sim。默认 scenario_test.json。")

    json_files = sorted(INPUT_DIR.glob("*.json"))
    if not json_files:
        st.info("No JSON in input/. Please generate YAML then compile to JSON first.")
        st.stop()

    default_idx = 0
    for i, p in enumerate(json_files):
        if p.name == "scenario_test.json":
            default_idx = i
            break

    picked_json = st.selectbox(
        "Pick a scenario JSON (input/)",
        options=json_files,
        index=default_idx,
        format_func=lambda p: p.name,
        key="run_sim_pick_json",
    )

    run_col1, run_col2 = st.columns([0.45, 0.55], gap="large")

    with run_col1:
        run_until_override = st.number_input(
            "Run until override (optional, <=0 means use scenario meta until)",
            value=0.0,
            step=10.0,
            help="留 0 使用 scenario meta.sim_time.until；填正数则覆盖",
        )

    with run_col2:
        st.caption("运行提示：会阻塞当前 Streamlit 会话直到仿真结束。输出 CSV 通常写到 output/。")

    run_btn = st.button("Run Sim", type="primary", use_container_width=True, key="run_sim_btn")

    if run_btn:
        try:
            SimManager, load_scenario, get_logger = _load_sim_manager()
        except Exception as e:
            st.error("Failed to import SimManager / load_scenario. Check PYTHONPATH or repo layout.")
            st.exception(e)
            st.stop()

        scenario_name = picked_json.stem  # load_scenario expects name without suffix
        try:
            with st.spinner(f"Running simulation: {scenario_name} ..."):
                scfg = load_scenario(scenario_name)
                get_logger(filename=scenario_name)

                manager = SimManager(scenario_cfg=scfg)

                t0 = time.time()
                if float(run_until_override) > 0:
                    manager.run(until=float(run_until_override))
                else:
                    manager.run()
                t1 = time.time()

                info = manager.save_info()

            st.success(f"Simulation finished in {t1 - t0:0.2f} seconds.")
            st.write("save_info():")
            st.write(info)
        except Exception as e:
            st.exception(e)
