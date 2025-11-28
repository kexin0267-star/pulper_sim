from dataclasses import dataclass
from typing import List, Tuple
from sim_time import SimTime

@dataclass
class PulperConfig:
    device_id: str
    shifts: List[Tuple[SimTime, SimTime]]
    dry_weights: List[float]
    process_time: int # in seconds
    capacity: float # in m³ 
    power: float # in kW
    cool_down_time: int # in seconds

@dataclass
class TankConfig:
    device_id: str
    capacity: float  # in m³
    float_rate: float
    init_volume: float


from enum import Enum

class PulperStatus(Enum):
    ON = "On"
    OFF = "Off"
