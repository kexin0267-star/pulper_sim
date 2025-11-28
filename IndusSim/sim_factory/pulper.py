
from typing import List
from commons import PulperConfig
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
