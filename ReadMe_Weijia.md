# WeijiaSim Quickstart

## Prerequisites

1. Install Python 3.10+ and create/activate a virtual environment (optional but recommended).
2. Install project dependencies from the repository root:
   ```bash
   pip install -r requirements.txt
   ```

## 1. Run the rack simulation with a scenario JSON

1. Prepare a scenario JSON under `weijia_sim/input/` (e.g. `scenario_001.json`) with:
   - `outer_rack`: `total_slots`, `upper_min`, `upper_cap`, `init_upper`.
   - `inner_rack`: `total_slots`, `drop_positions`, `rotate_interval`.
   - `folder_machine`: `interval`, `name`, `start_index`.
2. Choose the scenario to load by editing `scenario = load_scenario("<Name>")` near the bottom of `weijia_sim/sim_factory/sim_manager.py`. Optionally adjust `SimMonitorConfig(name="...")` and `SimManagerConfig(until=...)` to control the monitor filename and run length.
3. From the repository root, start the simulation:
   ```bash
   python weijia_sim/sim_factory/sim_manager.py
   ```
   This constructs `SimManager` (outer rack + inner rack + folder machine), starts `SimMonitor`, and writes a monitor log to `weijia_sim/output/<monitor_name>_monitor.csv`. Use a unique `monitor_cfg.name` per run to avoid overwriting logs.

## 2. Launch the Streamlit monitor viewer

1. Make sure at least one monitor CSV exists in `weijia_sim/output/`.
2. Launch Streamlit from the repository root:
   ```bash
   python -m streamlit run weijia_sim/ui_factory/streamlit_main.py
   ```
3. Pick a monitor CSV from the dropdown to inspect timestamps, rack snapshots, and slot occupancy. The page shows the row count and the full DataFrame for quick debugging.

## Simulation notes

- `OuterRack` enforces `upper_min`/`upper_cap` bounds while `InnerRack` rotates slots every `rotate_interval` seconds.
- The folder machine is wired into `SimManager`; call `self.folder.start_making()` inside `SimManager.setup_process()` if you want it to continuously feed new papers during a run.
- make movie. ffmpeg -framerate 30 -i frame_%05d.png ^
       -c:v libx264 -pix_fmt yuv420p demo.mp4
