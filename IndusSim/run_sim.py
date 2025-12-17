# D:\pulper_sim_new\run_sim.py
import time

from sim_factory.sim_manager import SimManager, SimSetting
from sim_factory.commons import Scenario
from sim_factory.data_loader import time_loader
from sim_factory.logger import get_logger

def main():
    print("Starting IndusSim simulation...")
    start_time = time.time()
    scenario = Scenario.TwoPulperOneTank
    scenario_value = scenario.value
    setting = SimSetting(device_info_file='device_info_1.json')


    get_logger(filename=scenario_value)
    sim = SimManager(setting)

    ONE_DAY = 24 * 60 * 60  # seconds in one day
    three_hours = 3 * 60 * 60  # seconds in three hours
    twenty_mins = 20 * 60 # seconds in twenty minutes

    sim.run(until=setting.start_default_link_offfset +three_hours)
    sim.show_info()
    print("Finished IndusSim simulation.")
    end_time = time.time()
    elapsed_time = end_time - start_time
    print(f'elapsed_time time is ', elapsed_time/60, 'minutes')
if __name__ == "__main__":
    main()
