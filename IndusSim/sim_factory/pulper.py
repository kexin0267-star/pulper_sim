
from types import SimpleNamespace
from typing import List

from simpy.core import SimTime
from commons import PulperConfig, PulperStatus
import simpy
from tank import Tank
class Pulper:
    def __init__(self, config: PulperConfig, 
    env: simpy.Environment = None,
    linked_tanks: List[Tank] = None):
        self.config = config
        self.id = config.device_id
        self.shifts = config.shifts
        self.dry_weights = config.dry_weights
        self.process_time = config.process_time
        self.capacity = config.capacity
        self.power = config.power       # in kW
        self.env = env
        self.linked_tanks = linked_tanks
        self.last_start_time = None
        self.last_end_time = None
        self.status = PulperStatus.OFF


    def set_last_start_time(self, last_start_time: SimTime):
        self.last_start_time = last_start_time
        self.status = PulperStatus.ON
    
    def set_last_end_time(self, last_end_time: SimTime):
        self.last_end_time = last_end_time
        self.status = PulperStatus.OFF
    
    def get_status(self):
        return self.status
    
    def get_last_start_time(self):
        return self.last_start_time
    
    def get_last_end_time(self):
        return self.last_end_time
    
    def get_process_time(self):
        return self.process_time

    def __str__(self):
        return (
            f"Pulper(id={self.id}, "
            f"shifts={self.shifts}, "
            f"dry_weights(tons)={self.dry_weights}, "
            f"process_time(min)={self.process_time / 60:.2f}, "
            f"capacity(m³)={self.capacity}, "
            f"power(kW)={self.power})"
        )

    def __repr__(self):
        return self.__str__()
