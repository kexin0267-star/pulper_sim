import shutil

from tank import TankManager
from sim_settings import *
from pulper import *
from logger import log,get_logger
from datetime import datetime
from commons import Scenario
class SimManager:
    def __init__(self, sim_setting: SimSetting):
        """
        Initializes the SimManager with a given simulation setting.

        :param sim_setting: SimSetting object containing simulation config
        """
        self.sim_setting = sim_setting
        self.env = simpy.Environment()
        self.tank_instances = []
        for sample_tank_config in self.sim_setting.tank_configs:
            self.tank_instances.append(Tank(sim_settings=self.sim_setting, config=sample_tank_config, env=self.env))
        self.pulper_instances = []
        for sample_pulper_config in self.sim_setting.pulper_configs:
            self.pulper_instances.append(Pulper(sim_settings=self.sim_setting, config=sample_pulper_config,
                                                env=self.env, linked_tanks=self.tank_instances))
        self.pulper_store = CustomStore(self.env, capacity=len(self.pulper_instances))
        for pulper in self.pulper_instances:
            self.pulper_store.put(pulper)
        
        self.pulper_station_manager = PulperStationManager(
        env=self.env, 
        pulper_store=self.pulper_store,
        sim_settings=self.sim_setting)

        self.tank_manager = TankManager(self.tank_instances)

        self.init_process()

    def init_process(self):
        self.pulper_station_manager.init_process()
        self.tank_manager.init_process()

    def run(self):
        self.env.run(until=16*60)

    def show_info(self):
                 # show pulper instances
            log("Pulper Instances:")
            for pulper in self.pulper_instances:
                log(pulper)
            
            # show tank instances
            log("Tank Instances:")
            for tank in self.tank_instances:
                log(tank)

            # === NEW: 清空 output 目录（只保留目录本身）===
            output_dir = os.path.join(os.path.dirname(__file__), "output")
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
            tank_log_filename = f"tank_recorder_{self.sim_setting.scenario_value}_{datetime.now().strftime('%Y%m%d_%H%M')}"
            tank_recorder.save(tank_log_filename)
            output_dir = os.path.join(os.path.dirname(__file__), "output")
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
    scenario = Scenario.OnePulperTwoTanks.value
    setting = SimSetting(sim_start, sim_end)
    setting.load_scenario_from_file(f'scenario_config_{scenario}_new.json')
    get_logger(filename=setting.scenario_value)
    log(f"Simulation Start Time: {setting.sim_start_time}")
    log(f"Simulatoion End Time: {setting.sim_end_time}")
    log(f"Simulation Duration in sec: {setting.sim_duration}")
    log("Sim Info:")
    setting.show_info()
    sim_manager = SimManager(setting)

    sim_manager.run()
    sim_manager.show_info()