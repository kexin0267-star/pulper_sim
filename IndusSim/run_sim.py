# D:\pulper_sim_new\run_sim.py
from IndusSim.sim_factory.sim_manager import SimManager, SimSetting
from IndusSim.sim_factory.commons import Scenario
from IndusSim.sim_factory.data_loader import time_loader
from IndusSim.sim_factory.logger import get_logger

def main():
    sim_start, sim_end = time_loader()
    scenario = Scenario.OnePulperOneTank
    scenario_value = scenario.value
    setting = SimSetting(sim_start, sim_end)
    setting.load_scenario_from_file(f'scenario_config_{scenario}.json')

    get_logger(filename=scenario_value)
    sim = SimManager(setting)

    sim.run()
    sim.show_info()

if __name__ == "__main__":
    main()
