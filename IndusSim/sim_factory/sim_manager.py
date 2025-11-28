import simpy
from sim_settings import *
from pulper import *

class SimManager:
    def __init__(self, sim_setting):
        """
        Initializes the SimManager with a given simulation setting.

        :param sim_setting: SimSetting object containing simulation config
        """
        self.sim_setting = sim_setting
        self.env = simpy.Environment()
        self.pulper_instances = [Pulper(config=self.sim_setting.sample_pulper_config, env=self.env)]
        self.tank_instances = [Tank(config=self.sim_setting.sample_tank_config, env=self.env)]

        self.pulper_store = CustomStore(self.env, capacity=len(self.pulper_instances))
        for pulper in self.pulper_instances:
            self.pulper_store.put(pulper)
        
        self.pulper_station_manager = PulperStationManager(
        env=self.env, 
        pulper_store=self.pulper_store,
        sim_settings=self.sim_setting)

        self.init_process()
    def init_process(self):
        self.pulper_station_manager.init_process()

    def run(self):
        self.env.run(until=20*60)

    def show_info(self):
                 # show pulper instances
            print("Pulper Instances:")
            for pulper in self.pulper_instances:
                print(pulper)
            
            # show tank instances
            print("Tank Instances:")
            for tank in self.tank_instances:
                print(tank)
if __name__ == "__main__":


    sim_start, sim_end = time_loader()

    setting = SimSetting(sim_start, sim_end)

    print("Simulation Start Time:", setting.sim_start_time)
    print("Simulatoion End Time:", setting.sim_end_time)
    print("Simulation Duration in sec:", setting.sim_duration)
    print("Sim Info:", setting.show_info())
    sim_manager = SimManager(setting)
    sim_manager.show_info()
    sim_manager.run()