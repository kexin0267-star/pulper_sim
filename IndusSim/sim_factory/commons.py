from dataclasses import dataclass
from typing import List, Tuple
from sim_time import SimTime

@dataclass
class ScenarioConfig:
    scenario_name: str
    nb_moqian_tanks: int
    nb_changxian_pulper: int
    pulper_process_time: int  # in seconds
    pulper_capacity: float  # in m³
    pulper_power: float  # in kW
    tank_in_flow_rate: float  # m³/s
    tank_out_flow_rate: float  # m³/s
    mo_qian_tank_capacity: float

@dataclass
class PulperConfig:
    device_id: str
    shifts: List[Tuple[SimTime, SimTime]]
    dry_weights: List[float]
    process_time: int # in seconds
    capacity: float # in m³ 
    power: float # in kW
    cool_down_time: int # in seconds




from enum import Enum

class Scenario(Enum):
    OnePulperOneTank = "OnePulperOneTank"
    OnePulperTwoTanks = "OnePulperTwoTanks"
    TwoPulperOneTank = "TwoPulperOneTank"
    TwoPulperTwoTanks = "TwoPulperTwoTanks"

class PulperStatus(Enum):
    ON = "On"
    OFF = "Off"



class MachineCount(Enum):
    ONE = 1     # 一台纸机
    TWO = 2     # 两台纸机

class TankPosition(Enum):
    MO_QIAN = "mo_qian"     # 磨前池
    MO_HOU = "mo_hou"       # 磨后池

from typing import Optional, Tuple
class LevelRange:
    def __init__(self, lower: float, upper: float):
        self.lower = lower
        self.upper = upper

    def __iter__(self):
        return iter((self.lower, self.upper))

    def __repr__(self):
        return f"LevelRange(lower={self.lower}, upper={self.upper})"

class LevelThreshold(Enum):
    # value: (machine_count, position, lower, upper)
    MO_QIAN_ONE_MACHINE = (MachineCount.ONE, TankPosition.MO_QIAN, LevelRange(0.0, 1.0))
    MO_QIAN_TWO_MACHINE = (MachineCount.TWO, TankPosition.MO_QIAN, LevelRange(0.0, 1.0))

    MO_HOU_ONE_MACHINE  = (MachineCount.ONE, TankPosition.MO_HOU, LevelRange(0.20, 0.8))
    MO_HOU_TWO_MACHINE  = (MachineCount.TWO, TankPosition.MO_HOU, LevelRange(0.35, 0.8))

    @staticmethod
    def get_range(
        machine_count: MachineCount,
        position: TankPosition
    ) -> LevelRange:
        for item in LevelThreshold:
            mc, pos, level_range = item.value
            if mc == machine_count and pos == position:
                return level_range
        return None

@dataclass
class TankConfig:
    device_id: str
    capacity: float  # in m³
    in_flow_rate: float
    out_flow_rate: float
    init_volume: float
    tank_position: TankPosition
    machine_count: MachineCount