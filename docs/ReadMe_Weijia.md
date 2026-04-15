# WeijiaSim Quickstart


For newcomers, copy data from 'archive_data/weijia_sim_input' to 'weijia_sim/input/' as demo input files. Skip section 1
## 1. Run the  simulation with a scenario JSON

1. Choose the json config in 'input' folder by editing `scenario = load_scenario("<Name>")` near the bottom of `weijia_sim/sim_factory/sim_manager.py`. 
2. From the repository root, start the simulation:
   ```bash
   python weijia_sim/sim_factory/sim_manager.py
   ```

## 2. Launch the Streamlit/QT app

1. Launch Streamlit from the repository root:
   ```bash
   python -m streamlit run weijia_sim/ui_factory/streamlit_main.py
   ```
2. The viewer allows the user to construct ymal / json config, run simulation, and visualize results.
3. Run simulation with the selected json file 
![ruanchousim.png](../ruanchousim.png)
4. User can also launch QT app from the repository root:
   ```bash
   python weijia_sim/ui_factory/chain_app_new.py
   ```
   select json sim file. first click, run. then click '一键LOAD'



## Simulation notes

- `OuterRack` enforces `upper_min`/`upper_cap` bounds while `InnerRack` rotates slots every `rotate_interval` seconds.
- The folder machine is wired into `SimManager`; call `self.folder.start_making()` inside `SimManager.setup_process()` if you want it to continuously feed new papers during a run.
- make movie. 
- ffmpeg -framerate 30 -i frame_%05d.png -c:v libx264 -pix_fmt yuv420p demo.mp4
