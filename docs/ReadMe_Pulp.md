# IndusSim Quickstart

## Prerequisites

1. Install Python 3.10+ and create/activate a virtual environment (optional but recommended).
2. Install project dependencies from the repository root:
   ```bash
   pip install -r requirements.txt
   ```

## 1. Run a simulation with the correct input files
For newcomers, copy data from 'archive_data/indussim_input' to 'IndusSim/input/' as demo input files. Skip step 1 and 2.
1. Populate the required JSON inputs under `IndusSim/input/`:
   - `device_info_demo.json` - defines all pulpers, tanks, links, and workflows in the plan.
   - `scenario_config_<ScenarioName>.json` - lists which workflow  participate in the current simulation. The `<ScenarioName>` must match the `Scenario` enum selected in `IndusSim/run_sim.py`.
2. Edit 'IndusSim/input/current_sim.json' to set:
   - `scenario_name`: sim name.
   - `scenario_file`: workflow file (telling which workflows to use for the plan (start times)).
   - 'device_info_file': device info file containing all information (tank, workflow).
4. From the repository root, start the simulation:
   ```bash
   python IndusSim/run_sim.py
   ```
   This loads the duration and input files, runs `SimManager`, and writes merged tank/pulper logs under `IndusSim/output/` (e.g., `tank_recorder_<scenario>_<timestamp>.csv` plus `current_scenario.json`).

## 2. Launch the QT animation

1. Make sure at least one simulation has been run so that `IndusSim/output/` contains a `tank_recorder_*.csv` file.
2. From the repository root, launch QT:
   ```bash
   python IndusSim/ui_factory/tank_animation_qt.py
   ```
3. In QT, select tank recorder csv file; load device_info_demo.json as device info file. Run sim
![tank_ui.png](../tank_ui.png)
## Simulation assumptions

- When multiple tanks share the same source and that source does not have enough to satisfy all of them, allocation is greedy: the first scanned/linked tank draws from the source first and later tanks may receive less or none.

### Backup patch
# 只导出“modified in (changes)”（不包含 ?? 新文件）
git diff --binary > backup_modified.patch


### record movie
ffmpeg -framerate 30 -i frame_%05d.png ^
  -vf "crop=floor(iw/2)*2:floor(ih/2)*2" ^
  -c:v libx264 -pix_fmt yuv420p demo.mp4
