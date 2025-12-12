import json
import os
import shutil
import pandas as pd
from .tank import TankManager, Tank
from .sim_settings import *
from .pulper import *
from .logger import log,get_logger
from datetime import datetime
from .commons import ScenarioDeviceRegistry, PulperParams, TankParams, TankPosition, to_decimal, PulperID, RoutingPlanID


class SimManager:
    def __init__(self, sim_setting: SimSetting):
        """
        Initializes the SimManager with a given simulation setting.

        :param sim_setting: SimSetting object containing simulation config
        """
        self.sim_setting = sim_setting
        self.env = simpy.Environment()
        self.instance_dict: dict[str,FluidContainer] = {}
        self.pulper_instances : List[Pulper] = []
        # create device instances based on sim_setting
        registry: ScenarioDeviceRegistry = self.sim_setting.registry
        pulper_ids = registry.get_unique_pulper_ids()
        for pulper_id in pulper_ids:
            params: PulperParams = registry.get_pulper_params_grouped(pulper_id)
            pulper = Pulper(
                sim_settings=self.sim_setting,
                config=params,
                env=self.env,
            )
            self.pulper_instances.append(pulper)
            self.instance_dict[pulper.id] = pulper


        self.tank_instances = []
        tank_ids = registry.get_unique_tank_ids()  # List[TankID]
        for tank_id in tank_ids:

            raw = registry.get_tank_info(tank_id)  # 来自 device_info.json 的 dict

            sample_tank_config = TankParams(
                position=TankPosition(raw["position"]),
                device_id=tank_id,
                capacity=to_decimal(raw["capacity"]),
                in_flow_rate=to_decimal(raw.get("in_flow_rate", 0)),
                out_flow_rate=to_decimal(raw.get("out_flow_rate", 0)),
                min_level=to_decimal(raw.get("min_level", 0)),
                max_level=to_decimal(raw.get("max_level", 1)),
                init_volume=to_decimal(raw.get("init_volume", 0)),
            )
            tank = Tank(
                sim_settings=self.sim_setting,
                config=sample_tank_config,
                env=self.env
            )
            self.instance_dict[tank.id] = tank
            self.tank_instances.append(tank)

        self.sim_setting.instance_dict = self.instance_dict

        for tank_id in tank_ids:
            current_tank = self.instance_dict[tank_id]
             # 获取这个 tank 的默认下游 tanks 列表
            linked_tanks = []
            # default_target_ids is now: List[Tuple[target_id: str, link_info: dict]]
            default_targets = registry.get_default_targets_tank_ids(tank_id)

            log(f"[LINK-DEFAULT] Tank {tank_id} default targets: {default_targets}")
            linked_tank_link_info = {}
            for (target_id, link_info) in default_targets:
                # get actual tank instance
                target_tank_inst = self.instance_dict[target_id]
                linked_tanks.append(target_tank_inst)
                linked_tank_link_info[target_id] = link_info

            current_tank.set_linked_container(linked_tanks)
            current_tank.set_linked_container_info(linked_tank_link_info)
            x = 3
        if False:
        # === LINK WIRING: 根据 scenario_links 做 from -> [to...] 绑定 ===
        # 支持多条 link 指向同一个 from_id
            links_by_from: dict[str, list[FluidContainer]] = {}
            flow_rates_cache = {}
            flow_dealy_cache = {}
            for link in self.sim_setting.scenario_links:
                from_id = link.from_id
                if from_id not in flow_rates_cache:
                    flow_rates_cache[from_id] = {}
                    flow_dealy_cache[from_id] = {}

                to_id = link.to_id

                flow_rates_cache[from_id][to_id] =  link.flow_rate
                flow_dealy_cache[from_id][to_id] = link.flow_delay

                from_inst = self.instance_dict.get(from_id)
                to_inst = self.instance_dict.get(to_id)

                if from_inst is None or to_inst is None:
                    log(f"[WARN] Invalid link: {from_id} -> {to_id}, instance not found.")
                    continue

                links_by_from.setdefault(from_id, []).append(to_inst)

                # 对每个 from 实例调用 set_linked_container([...])
            for from_id, targets in links_by_from.items():
                from_inst = self.instance_dict[from_id]
                try:
                    from_inst.set_linked_container(targets)
                    link_flow_rates = flow_rates_cache[from_id]
                    # 如果实例上没有这个属性就加一个
                    if not hasattr(from_inst, "link_flow_rates"):
                        from_inst.link_flow_rates = {}
                    if not hasattr(from_inst, "link_flow_delay"):
                        from_inst.link_flow_delay = {}
                    from_inst.link_flow_rates.update(link_flow_rates)
                    from_inst.link_flow_delay.update(flow_dealy_cache[from_id])
                    log(f"[LINK] {from_id} -> {[t.id for t in targets]} with flow_rates={link_flow_rates} established.")
                except NotImplementedError as e:
                    log(f"[WARN] Instance {from_id} does not support set_linked_container: {e}")


        
        self.pulper_station_manager = PulperStationManager(
        env=self.env, 
        fluid_instances=self.pulper_instances,
        sim_settings=self.sim_setting)

        self.tank_manager = TankManager(self.tank_instances)
        # 关键：一个 routing 调度进程

        self.init_process()



    def init_process(self):

        self.pulper_station_manager.init_process()
        self.tank_manager.init_process()

    def run(self):
        self.env.run(until=60*60*24)

    def merge_recorders(self) -> pd.DataFrame:
        """
        Merge tank recorder and pulper recorder into a single DataFrame.
        Adds a 'device_type' column to distinguish rows.
        """
        # Tank side
        tank_recorder = self.tank_manager.tank_recorder
        tank_df = tank_recorder.to_dataframe().copy()
        if not tank_df.empty:
            tank_df["device_type"] = "tank"

        # Pulper side
        pulper_recorder = self.pulper_station_manager.tank_recorder
        pulper_df = pulper_recorder.to_dataframe().copy()
        if not pulper_df.empty:
            pulper_df["device_type"] = "pulper"

        # Concatenate
        if not tank_df.empty and not pulper_df.empty:
            merged = pd.concat([tank_df, pulper_df], ignore_index=True)
        elif not tank_df.empty:
            merged = tank_df
        elif not pulper_df.empty:
            merged = pulper_df
        else:
            merged = pd.DataFrame()

        return merged

    def show_info(self):
                 # show pulper instances
            log("Pulper Instances:")
            for pulper in self.pulper_instances:
                log(pulper)
            
            # show tank instances
            log("Tank Instances:")
            for tank in self.tank_instances:
                log(tank)

            base_dir = os.path.abspath(os.path.join(os.path.dirname(__file__), os.pardir))
            output_dir = os.path.join(base_dir, "output")  # <- 现在是 D:\pulper_sim_new\IndusSim\output
            if not os.path.exists(output_dir):
                os.makedirs(output_dir)
            else:
                # 删除 output 目录下所有文件（不删文件夹本身）
                for filename in os.listdir(output_dir):
                    file_path = os.path.join(output_dir, filename)
                    try:
                        if os.path.isfile(file_path) or os.path.islink(file_path):
                            os.remove(file_path)
                        elif os.path.isdir(file_path):
                            shutil.rmtree(file_path)
                    except Exception as e:
                        log(f"[WARN] Could not remove {file_path}: {e}")

            tank_recorder = self.tank_manager.tank_recorder
            log("Tank Recorder:")
            log(tank_recorder.to_dataframe())

            # === NEW: merge tank & pulper recorder ===
            merged_df = self.merge_recorders()
            log("Merged Recorder (tank + pulper):")
            log(merged_df)

            merged_log_filename = f"tank_recorder_{self.sim_setting.scenario_value}_{datetime.now().strftime('%Y%m%d_%H%M')}.csv"
            merged_path = os.path.join(output_dir, merged_log_filename)
            merged_df.to_csv(merged_path, index=False)
            log(f"[INFO] Saved merged recorder to {merged_path}")
            scenario_info = {
                "current_scenario": self.sim_setting.scenario_value,
                "saved_at": datetime.now().strftime("%Y-%m-%d %H:%M:%S")
            }

            scenario_json_path = os.path.join(output_dir, "current_scenario.json")
            with open(scenario_json_path, "w", encoding="utf-8") as f:
                json.dump(scenario_info, f, indent=4)

            log(f"[INFO] Saved current scenario to {scenario_json_path}")


if __name__ == "__main__":


    sim_start, sim_end = time_loader()
    scenario = Scenario.TwoPulperTwoTanks.value
    setting = SimSetting(sim_start, sim_end)
    setting.load_scenario_from_file(f'scenario_config_{scenario}.json')
    get_logger(filename=setting.scenario_value)
    log(f"Simulation Start Time: {setting.sim_start_time}")
    log(f"Simulatoion End Time: {setting.sim_end_time}")
    log(f"Simulation Duration in sec: {setting.sim_duration}")
    log("Sim Info:")
    setting.show_info()
    sim_manager = SimManager(setting)

    sim_manager.run()
    sim_manager.show_info()
