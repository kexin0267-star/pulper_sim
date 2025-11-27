
# Now you can import IndusSim correctly
from sim_time import SimTime
import datetime
from data_loader import *

class SimSetting:
    def __init__(self, sim_start_time, sim_end_time):
        """
        Initialize SimSetting with the simulation start time.

        :param sim_start_time: datetime.datetime object representing the simulation start time
        """
        self.sim_start_time = SimTime(sim_start_time)
        self.sim_end_time = SimTime(sim_end_time)
        
    @property
    def sim_duration(self):
        """
        Returns the duration of the simulation in minutes.
        """
        return (self.sim_end_time - self.sim_start_time)


    def get_current_time(self, offset: int) -> datetime.datetime:
        return self.sim_start_time.get_current_time(offset)


if __name__ == "__main__":


    sim_start, sim_end = time_loader()

    setting = SimSetting(sim_start, sim_end)

    print("Simulation Start Time:", setting.sim_start_time)
    print("Simulatoion End Time:", setting.sim_end_time)
    print("Simulation Duration:", setting.sim_duration)

