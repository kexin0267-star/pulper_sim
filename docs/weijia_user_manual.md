# WeijiaSim User Manual

## 1. What This Project Is

WeijiaSim is a paper-roll and conveyor-line simulation toolkit built around:

- A SimPy-based simulator in `weijia_sim/sim_factory`
- Scenario loaders and config models in `weijia_sim/common`
- A PyQt desktop app for editing, running, auto-loading, playback, and frame recording
- A Streamlit app for scenario generation, event CSV generation, Monte Carlo runs, and result analysis
- A small FastAPI service for headless simulation runs

The current workspace is centered on the `weijia_sim/` package. The path root used by the code is the `weijia_sim` folder itself, not the repository root.

## 2. Directory Layout

Key folders:

- `weijia_sim/input/`
  Scenario JSON/YAML and event CSV inputs
- `weijia_sim/output/`
  Default output for single runs and the Qt app auto-load source
- `weijia_sim/montecarlo/<scenario>/<run_id>/`
  Parallel Monte Carlo output folders
- `weijia_sim/ui_factory/`
  Qt and Streamlit user interfaces
- `weijia_sim/sim_factory/`
  Core simulation engine
- `weijia_sim/api/`
  FastAPI wrapper
- `weijia_sim/iot_data/`
  Real-data HTML files used by the Streamlit comparison page
- `weijia_sim/model_doc/`
  Images and evaluation docs

Important sample files already present:

- `weijia_sim/input/s_multi_4_real_rate_change.json`
- `weijia_sim/input/folder_rates.csv`

## 3. Install And Environment

From the repository root:

```bash
cd "$(git rev-parse --show-toplevel)"; python -m venv .venv
.venv\Scripts\activate
pip install -r requirements.txt
```

Main Python dependencies from `requirements.txt`:

- `simpy`
- `pandas`
- `streamlit`
- `pyqt6`
- `fastapi`
- `uvicorn`
- `graphviz`

Notes:

- The simulator and UI assume local file access under `weijia_sim/input`, `weijia_sim/output`, and `weijia_sim/montecarlo`.
- Some code paths reference database support in `sim_monitor.py`. Normal file-based usage does not require the API or UI user to configure a database first.

## 4. Main Ways To Use WeijiaSim

There are four practical user workflows:

1. Run one scenario directly with Python.
2. Use the Qt desktop app to run, auto-load, inspect, and replay outputs.
3. Use the Streamlit app to generate scenarios, build event CSVs, run Monte Carlo jobs, and compare results.
4. Use the FastAPI service for scripted or external calls.

## 5. Quick Start

### 5.1 Run A Single Simulation

The default CLI entry point currently calls `single_run()` inside `weijia_sim/sim_factory/sim_manager.py`, which uses:

- scenario: `s_multi_4_real_rate_change`
- run id: `r001`

Command:

```bash
cd "$(git rev-parse --show-toplevel)"; python -m weijia_sim.sim_factory.sim_manager
```

Expected result:

- output files are written into `weijia_sim/output/`
- per-device monitor CSVs appear there
- fill-ratio CSVs appear there
- rate-change CSVs may appear for devices that record interval changes

### 5.2 Open The Qt Desktop App

Command:

```bash
cd "$(git rev-parse --show-toplevel)"; python -m weijia_sim.ui_factory.chain_app_new
```

Typical user flow:

1. Select a scenario from `weijia_sim/input/*.json`.
2. Optionally open that JSON in the built-in editor.
3. Optionally open an input CSV in the built-in CSV editor.
4. Click `Run Simulation`.
5. Click `Auto Load`.
6. Use `Play`, `Pause`, `Step`, `Reset`, the speed slider, and the frame slider to inspect playback.
7. Optionally start frame recording to save screenshots under `demo_frames/`.

### 5.3 Open The Streamlit App

Command:

```bash
cd "$(git rev-parse --show-toplevel)"; python -m streamlit run weijia_sim/ui_factory/streamlit_main.py
```

Main pages currently registered in the app:

- `scenarios_generate`
- `run_id_compard`
- `Conveyor Dropped Counter`

These pages cover scenario generation, event CSV authoring, Monte Carlo batch execution, and result analysis.

### 5.4 Run The API

Command:

```bash
cd "$(git rev-parse --show-toplevel)"; python -m uvicorn weijia_sim.api.main:app --host 0.0.0.0 --port 8000 --reload
```


Open:

- `http://127.0.0.1:8000/docs`

## 6. Supported Inputs

### 6.1 Scenario Files

Runtime loading uses JSON files in `weijia_sim/input/`. The loader in `weijia_sim/common/config_loader.py` expects a scenario name with or without `.json`.

Top-level scenario sections supported by the loader:

- `meta`
- `event_source`
- `outer_rack`
- `storage_rack`
- `inner_rack`
- `conveyors`
- `batchputgetdevices`
- `end_devices`
- `links`
- `rack_to_conveyor_drops`

### 6.2 Event Source CSV

If `event_source.file` is set, the loader resolves it relative to `weijia_sim/input/`. This CSV is used to drive run-level changes such as:

- break windows
- rate changes
- run-specific overrides keyed by `run_id`

The sample scenario `s_multi_4_real_rate_change.json` points to:

- `folder_rates.csv`

### 6.3 YAML Inputs

The Streamlit generator can create YAML and then convert it to JSON. Runtime simulation is JSON-based. YAML is a generation/editing convenience layer, not the final runtime format.

## 7. Scenario Structure Explained

The config dataclasses in `weijia_sim/common/data_config.py` define the main device families.

### 7.1 Outer Rack

Fields:

- `id`
- `total_slots`
- `upper_min`
- `upper_cap`
- `init_upper`
- optional `params`

Purpose:

- upstream storage
- fill-ratio monitoring
- upper/lower level visualization in the Qt app

### 7.2 Storage Rack

Same core shape as outer rack, with optional params such as:

- `batch_size`

Purpose:

- downstream accumulation or buffer rack

### 7.3 Inner Rack

Fields:

- `id`
- `total_slots`
- `rotate_interval`
- optional `drop_positions`
- optional `pickup_position`
- optional `params`

Important inner-rack params used by current code:

- `roll_length_slots`
- `init_filled_slots`

Purpose:

- rotating distribution rack
- feeder to multiple downstream conveyors

### 7.4 Conveyors

Fields:

- `id`
- `n_slots`
- `interval`
- optional `params`

Common params:

- `init_filled_slots`

Purpose:

- slot-based movement of items over time
- optional connection to end devices

### 7.5 Batch Put/Get Devices

Fields:

- `id`
- `capacity`
- optional `params`

Purpose:

- batch accumulation or batch transfer points

### 7.6 End Devices

Fields:

- `id`
- `type`
- `hook_device_ids`
- optional `params`

Current end-device types used by code:

- `KnifeEnd`
- `PackageEnd`

Important params:

- `action`
- `hook_port`

### 7.7 Folder Machine

Fields:

- `id`
- `interval`
- `start_index`
- optional `params`

Purpose:

- generates or feeds items into the line
- is started automatically by `SimManager`

### 7.8 Links

A link describes a device-to-device connection.

Fields:

- `from_id`
- `from_port`
- `to_id`
- `to_port`
- optional `params`

The simulator binds links after creating all devices. The current system supports common line connections such as:

- inner rack drop to conveyor upstream
- conveyor discharge to target device
- outer/storage/folder-related device chains defined in scenario JSON

## 8. Single-Run Workflow

This is the simplest reliable workflow for a new user.

1. Put a scenario JSON and any referenced event CSV into `weijia_sim/input/`.
2. If needed, copy and edit `weijia_sim/input/s_multi_4_real_rate_change.json`.
3. Run:

```bash
cd "$(git rev-parse --show-toplevel)"; python -m weijia_sim.sim_factory.sim_manager
```

4. Inspect generated files in `weijia_sim/output/`.
5. Open the Qt app and click `Auto Load` to replay those outputs.

What the simulator does internally:

- loads the scenario
- constructs racks, conveyors, batch devices, folder machines, and end devices
- binds links
- applies breaks, rate changes, and occupancy sets if present
- starts folder machines, inner racks, conveyors, and monitor processes
- runs until `meta.sim_time.until`

## 9. Qt Desktop App Manual

File:

- `weijia_sim/ui_factory/chain_app_new.py`

### 9.1 What The Qt App Is For

The Qt app is the main desktop viewer/editor for:

- selecting a scenario JSON
- running a simulation
- opening and editing scenario JSON
- opening and editing input CSV
- auto-loading generated output CSVs
- playing the system state forward in time
- inspecting raw output tables
- recording rendered frames to PNG

### 9.2 Main Panels

The top-level tabs are:

- `Simulation (Run & View)`
- `Raw Data Tables`

Additional tabs are opened dynamically when you open JSON or CSV files.

### 9.3 Scenario Selection

The app scans:

- `weijia_sim/input/*.json`

When you change the selected scenario:

- the JSON is loaded
- the physical layout is rebuilt
- playback state resets

### 9.4 JSON Editor

`Open` next to the scenario selector opens the selected JSON in an editor tab.

Use it to:

- inspect scenario structure
- make small edits
- save back into `weijia_sim/input/`

If the saved JSON stays in the input folder, it is refreshed into the scenario dropdown automatically.

### 9.5 CSV Editor

`Open` next to the event source selector opens the selected CSV in an editor tab.

Use it to:

- inspect event-source rows
- edit break or rate-change data
- save back into `weijia_sim/input/`

### 9.6 Run Simulation

The `Run Simulation` button launches a worker thread that:

- loads the selected scenario
- runs the simulator
- writes output via `save_info(output_others=True)`

When it finishes, the app prompts you to use `Auto Load`.

### 9.7 Auto Load

The `Auto Load` button is the key playback step.

It scans:

- `weijia_sim/output/*.csv`

Then it attempts to match files by device id from the currently loaded scenario:

- outer racks
- storage racks
- inner racks
- conveyors
- batch devices
- folder machines

It populates:

- playback data
- data tables
- visualization widgets

If a file is missing for a device, the load report shows that explicitly.

### 9.8 Playback Controls

Controls available:

- `Play`
- `Pause`
- `Step`
- `Reset`
- speed slider in milliseconds per step
- frame slider for manual seek

During playback, the app interpolates current time between monitor frames and updates:

- outer/storage rack levels
- inner rack visuals
- conveyor slot occupancy
- folder-machine state
- some rate displays
- knife and pack status where corresponding CSVs exist

### 9.9 Recording Frames

The Qt app supports frame capture to:

- `demo_frames/`

Recorded files use names like:

- `frame_00000.png`

You can turn a recorded sequence into a video with `ffmpeg`, for example:

```bash
cd "$(git rev-parse --show-toplevel)"; ffmpeg -framerate 30 -i demo_frames/frame_%05d.png -c:v libx264 -pix_fmt yuv420p demo.mp4
```

### 9.10 Raw Data Tables

The app creates table tabs for loaded devices so you can inspect the underlying CSV data without leaving the desktop UI.

This is useful for:

- validating device matching
- checking timestamps
- comparing what the widget shows against the underlying rows

## 10. Streamlit App Manual

File:

- `weijia_sim/ui_factory/streamlit_main.py`

Launch:

```bash
cd "$(git rev-parse --show-toplevel)"; python -m streamlit run weijia_sim/ui_factory/streamlit_main.py
```

### 10.1 `scenarios_generate`

Primary use cases:

- generate a YAML scenario from form inputs
- convert YAML to JSON
- preview YAML and JSON files
- build event CSV rows and save them to `weijia_sim/input/`

Key sections visible in the page:

- global meta
- folder settings
- outer rack settings
- inner rack settings
- knife action
- conveyor settings
- batch device settings
- outer-2 settings
- topology preview
- YAML preview
- JSON preview
- event CSV generation

Use this page when you want to author or modify a scenario without hand-editing every file.

### 10.2 `run_id_compard`

Primary use cases:

- run parallel Monte Carlo jobs across one or more scenarios
- inspect which `run_id` values exist
- compare fill-ratio curves across runs
- read event-source values per run
- inspect full/first-full timing
- compare simulated outputs with local HTML IOT files

This page reads and writes under:

- `weijia_sim/montecarlo/`
- `weijia_sim/input/`
- `weijia_sim/iot_data/`

Typical flow:

1. Select one or more scenario JSON files.
2. Review run-id summaries derived from the event source.
3. Start batch simulation.
4. Open a scenario and run directory from Monte Carlo output.
5. Compare fill-ratio curves or snapshot metrics.

### 10.3 `Conveyor Dropped Counter`

Primary use cases:

- load a conveyor CSV
- filter by time window
- inspect only one slot, usually the first slot
- extract `parent_roll` from payload
- count distinct arrivals
- calculate arrival rate per minute
- export filtered results

It supports three input modes:

- pick from default output
- pick from Monte Carlo output
- upload a CSV directly

## 11. Monte Carlo Workflow

The simulator exposes parallel Monte Carlo execution in `sim_manager.py` through:

- `run_montecarlo_parallel_for_scenario(...)`

Output path convention:

- `weijia_sim/montecarlo/<scenario_id>/<run_id>/`

Run IDs are collected from the event manager. If no event manager is present, the fallback is:

- `r001`

Important Windows note from the code:

- process-based parallel execution must be launched under a normal Python entry point guarded by `if __name__ == "__main__":`

For most users, the easiest way to use Monte Carlo is through the Streamlit `run_id_compard` page instead of calling these functions manually.

## 12. Output Files

The monitor writes several categories of CSV files depending on device type and options.

### 12.1 Default Single-Run Output

Default folder:

- `weijia_sim/output/`

Typical file patterns from current code:

- `monitor_<device>.csv`
- `monitor__<device>_fill_ratio.csv`
- `monitor_<device>_rate_change.csv`
- `monitor__<device>_made.csv`

Examples from this workspace:

- `monitor_outer_1.csv`
- `monitor_outer_2.csv`
- `monitor_inner_1.csv`
- `monitor__outer_1_fill_ratio.csv`
- `monitor__outer_2_fill_ratio.csv`
- `monitor_folder_1.csv`
- `monitor_folder_1_rate_change.csv`

### 12.2 Monte Carlo Output

Parallel Monte Carlo results use:

- `weijia_sim/montecarlo/<scenario>/<run_id>/`

This keeps runs isolated and is the source used by the Streamlit comparison page.

### 12.3 What The Files Mean

- device monitor CSV
  Raw time-series snapshot rows for a device
- fill-ratio CSV
  Fill-ratio history for racks or rack-like devices
- rate-change CSV
  Recorded interval/rate changes for devices that support them
- made CSV
  Production or output history for devices with `made_history`

## 13. API Manual

Files:

- `weijia_sim/api/main.py`
- `weijia_sim/api/service.py`
- `weijia_sim/api/schemas.py`

Launch:

```bash
cd "$(git rev-parse --show-toplevel)"; python -m uvicorn weijia_sim.api.main:app --host 0.0.0.0 --port 8000 --reload
```

Important:

- these commands assume you are somewhere inside the Git repository
- `cd "$(git rev-parse --show-toplevel)"; <command>` moves the shell to the repository root and then runs the command on the same line
- this avoids import and relative-path failures when you start from `docs` or another subfolder

### 13.1 Endpoints

`GET /health`

- basic health check

`GET /scenarios`

- returns available scenario ids from `weijia_sim/input/*.json`

`GET /scenarios/{scenario_id}/runs`

- returns run ids derived from the scenario event source

`POST /simulate`

- runs parallel simulation for the given scenario

Request body:

```json
{
  "scenario_id": "s_multi_4_real_rate_change",
  "until": 300,
  "output_others": true,
  "out_dir": "D:/some/output/path"
}
```

Notes:

- `scenario_id` is the file stem, not the full filename
- `until` overrides `meta.sim_time.until`
- `out_dir` is optional
- the service returns a 400 if simulation fails

## 14. Common User Tasks

### 14.1 Create A New Scenario

Recommended path:

1. Open Streamlit.
2. Go to `scenarios_generate`.
3. Fill the meta and device parameters.
4. Save YAML.
5. Convert YAML to JSON.
6. Save the JSON into `weijia_sim/input/`.
7. If needed, build an event CSV on the same page and save it into `weijia_sim/input/`.
8. Open the Qt app or run the simulator directly.

### 14.2 Edit An Existing Scenario

Two options:

- use the Qt JSON editor for direct JSON edits
- use Streamlit if you want form-driven regeneration

### 14.3 Change Rate Or Break Rules

Edit the event CSV referenced by:

- `event_source.file`

The Qt app can open that CSV directly, or you can rebuild it in Streamlit.

### 14.4 Replay Existing Results

1. Ensure the target CSVs are present in `weijia_sim/output/`.
2. Open the Qt app.
3. Select the matching scenario.
4. Click `Auto Load`.
5. Use playback controls.

### 14.5 Compare Multiple Runs

1. Open Streamlit.
2. Go to `run_id_compard`.
3. Run or load Monte Carlo outputs.
4. Select a scenario, then multiple run ids.
5. Inspect charts, snapshots, event tables, and full-time statistics.

## 15. Troubleshooting

### 15.1 No Scenarios In The Dropdown

Check:

- JSON files exist in `weijia_sim/input/`
- filenames end with `.json`
- JSON parses successfully

### 15.2 `Auto Load` Finds Missing Files

Check:

- you ran a simulation first
- outputs were written into `weijia_sim/output/`
- device ids in the scenario match substrings in output filenames

### 15.3 Monte Carlo Comparison Shows Nothing

Check:

- run folders exist under `weijia_sim/montecarlo/<scenario>/<run_id>/`
- the scenario has an event source or at least a fallback run
- the run actually produced CSV files

### 15.4 Scenario Loads But Playback Looks Wrong

Check:

- the selected scenario matches the generated output files
- conveyor and rack ids are consistent between JSON and CSV filenames
- `roll_length_slots` is set correctly when using `KnifeEnd`

### 15.5 API Cannot Find A Scenario

Check:

- the JSON file is in `weijia_sim/input/`
- you used the scenario stem, not `file.json`, in the request body

### 15.6 Old README Instructions Mention Missing Paths

This workspace does not currently contain:

- `archive_data/weijia_sim_input`

Use the real active folders instead:

- `weijia_sim/input/`
- `weijia_sim/output/`
- `weijia_sim/montecarlo/`

## 16. Known Behavior And Practical Notes

- The direct CLI entry point currently runs the hardcoded sample scenario `s_multi_4_real_rate_change`.
- The Qt app is the best option for visual playback and quick JSON/CSV edits.
- The Streamlit app is the best option for scenario generation, event-table creation, and run comparison.
- The comparison page reads local HTML files from `weijia_sim/iot_data/` for real-data reference.
- Single-run output is overwritten in `weijia_sim/output/` because the monitor clears that directory before saving.
- Monte Carlo output is safer for preserving multiple runs because each run gets its own subfolder.

## 17. Recommended Working Pattern

For daily use, the most reliable workflow is:

1. Generate or edit scenario files in Streamlit or the Qt editor.
2. Keep final scenario JSON and event CSV in `weijia_sim/input/`.
3. Run a quick local simulation.
4. Inspect it in the Qt app with `Auto Load`.
5. When you need batch comparison, run Monte Carlo from Streamlit.
6. Use the comparison page to analyze fill-ratio behavior across runs.

## 18. Command Reference

Single run:

```bash
cd "$(git rev-parse --show-toplevel)"; python -m weijia_sim.sim_factory.sim_manager
```

Qt desktop app:

```bash
cd "$(git rev-parse --show-toplevel)"; python -m weijia_sim.ui_factory.chain_app_new
```

Streamlit app:

```bash
cd "$(git rev-parse --show-toplevel)"; python -m streamlit run weijia_sim/ui_factory/streamlit_main.py
```

API:

```bash
cd "$(git rev-parse --show-toplevel)"; python -m uvicorn weijia_sim.api.main:app --host 0.0.0.0 --port 8000 --reload
```

Optional video export from recorded frames:

```bash
cd "$(git rev-parse --show-toplevel)"; ffmpeg -framerate 30 -i demo_frames/frame_%05d.png -c:v libx264 -pix_fmt yuv420p demo.mp4
```
