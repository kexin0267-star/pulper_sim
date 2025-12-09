# D:\pulper_sim_new\run_sim.py
from IndusSim.sim_factory.sim_manager import SimManager, SimSetting
from IndusSim.sim_factory.commons import Scenario
from IndusSim.sim_factory.data_loader import time_loader
from IndusSim.sim_factory.logger import get_logger, log

def main():
    sim_start, sim_end = time_loader()
    scenario = Scenario.TwoPulperTwoTanks.value

    setting = SimSetting(sim_start, sim_end)
    setting.load_scenario_from_file(f'scenario_config_{scenario}.json')

    get_logger(filename=setting.scenario_value)
    sim = SimManager(setting)

    sim.run()
    sim.show_info()

if __name__ == "__main__":
    main()
