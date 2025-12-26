# IndusSim Quickstart

## Prerequisites

1. Install Python 3.10+ and create/activate a virtual environment (optional but recommended).
2. Install project dependencies from the repository root:
   ```bash
   pip install -r requirements.txt
   ```

## 1. Run a simulation with the correct input files

1. Populate the required JSON inputs under `IndusSim/input/`:
   - `device_info.json` - defines all pulpers, tanks, links, and default links available in the plant.
   - `scenario_config_<ScenarioName>.json` - lists which devices participate in the current simulation. The `<ScenarioName>` must match the `Scenario` enum selected in `IndusSim/run_sim.py`.
2. Set the simulation start/end timestamps in `IndusSim/config/duration.json`. They must be valid ISO strings (for example "2025-01-01T00:00:00").
3. Choose the scenario to run by editing `scenario = Scenario.<Name>` inside `IndusSim/run_sim.py`. Ensure there is a matching `scenario_config_<Name>.json` file.
4. From the repository root, start the simulation:
   ```bash
   python IndusSim/run_sim.py
   ```
   This loads the duration and input files, runs `SimManager`, and writes merged tank/pulper logs under `IndusSim/output/` (e.g., `tank_recorder_<scenario>_<timestamp>.csv` plus `current_scenario.json`).

## 2. Launch the Streamlit dashboard

1. Make sure at least one simulation has been run so that `IndusSim/output/` contains a `tank_recorder_*.csv` file.
2. From the repository root, launch Streamlit:
   ```bash
   python -m streamlit run IndusSim/ui_factory/main.py
   ```
3. In the Streamlit sidebar, pick the tank recorder CSV you want to analyze. Use the dashboard tabs to view:
   - Static tank-level trends.
   - Either the autoplay or step-mode bar animation (selectable via the sidebar toggle).
   - Raw recorder data with aggregate statistics.
4. Optionally switch to the "Scenario Config & Run" page in the sidebar to edit scenario JSON and trigger simulations directly from the UI.

## Simulation assumptions

- When multiple tanks share the same source and that source does not have enough to satisfy all of them, allocation is greedy: the first scanned/linked tank draws from the source first and later tanks may receive less or none.

### Backup patch
# 只导出“modified in (changes)”（不包含 ?? 新文件）
git diff --binary > backup_modified.patch
