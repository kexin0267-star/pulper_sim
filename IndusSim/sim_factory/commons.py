import json
from typing import Tuple, List
from sim_time import SimTime
import pandas as pd
from dataclasses import dataclass
import os

@dataclass
class LinkConfig:
    from_id: str
    to_id: str
    flow_rate: float
    flow_delay: float


@dataclass
class PulperParams:
    """
    High-level pulper parameters as loaded from JSON.
    """
    device_id_prefix: str      # e.g. "CQSJ"
    count: int                 # how many identical pulpers
    process_time: int          # seconds per batch
    capacity: float            # m³ per batch
    power: float               # kW


@dataclass
class TankParams:
    """
    High-level tank parameters as loaded from JSON.
    position: "mo_qian" / "mo_hou" etc.
    """
    position: str              # "mo_qian", "mo_hou", ...
    device_id_prefix: str
    count: int                 # how many identical tanks at this position
    capacity: float            # m³ per tank
    in_flow_rate: float        # m³/s
    out_flow_rate: float       # m³/s
    min_level: float = 0.0     # dimensionless 0–1 (or whatever you use)
    max_level: float = 1.0
    init_volume: float = 0.0   # m³, default 0

@dataclass
class ScenarioConfig:
    scenario_name: str
    pulpers: List[PulperParams]
    tanks: List[TankParams]
    links: List[LinkConfig]




def load_scenario_config_from_json(path: str) -> ScenarioConfig:
    with open(path, "r", encoding="utf-8") as f:
        raw = json.load(f)

    pulpers = [
        PulperParams(
            device_id_prefix=p["device_id_prefix"],
            count=p["count"],
            process_time=p["process_time"],
            capacity=p["capacity"],
            power=p["power"]
        )
        for p in raw.get("pulpers", [])
    ]

    tanks = [
        TankParams(
            position=t["position"],
            device_id_prefix=t["device_id_prefix"],
            count=t["count"],
            capacity=t["capacity"],
            in_flow_rate=t["in_flow_rate"],
            out_flow_rate=t["out_flow_rate"],
            min_level=t["min_level"],
            max_level=t["max_level"],
            init_volume=t["init_volume"]
        )
        for t in raw.get("tanks", [])
    ]

    links = [
        LinkConfig(
            from_id=link["from"],
            to_id=link["to"],
        )
        for link in raw.get("links", [])
    ]

    return ScenarioConfig(
        scenario_name=raw["scenario_name"],
        pulpers=pulpers,
        tanks=tanks,
        links=links,
    )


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


class DeviceType:
    Pulper = 'Pulper'
    Tank = 'Tank'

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
class TankLevelRange:
    def __init__(self, lower: float, upper: float):
        self.lower = lower
        self.upper = upper

    def __iter__(self):
        return iter((self.lower, self.upper))

    def __repr__(self):
        return f"LevelRange(lower={self.lower}, upper={self.upper})"

class LevelThreshold(Enum):
    # value: (machine_count, position, lower, upper)
    MO_QIAN_ONE_MACHINE = (MachineCount.ONE, TankPosition.MO_QIAN, TankLevelRange(0.0, 1.0))
    MO_QIAN_TWO_MACHINE = (MachineCount.TWO, TankPosition.MO_QIAN, TankLevelRange(0.0, 1.0))

    MO_HOU_ONE_MACHINE  = (MachineCount.ONE, TankPosition.MO_HOU, TankLevelRange(0.20, 0.8))
    MO_HOU_TWO_MACHINE  = (MachineCount.TWO, TankPosition.MO_HOU, TankLevelRange(0.35, 0.8))

    @staticmethod
    def get_range(
        machine_count: MachineCount,
        position: TankPosition
    ) -> TankLevelRange:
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
    min_level: float
    max_level: float

def load_tanks_from_json(config_json):
    tank_list = []

    for t in config_json["tanks"]:
        position = TankPosition(t["position"])
        count = t["count"]

        for i in range(count):
            tank_id = f"{t['position']}_{i+1}"

            # determine threshold automatically OR use json min/max
            if "min_level" in t and "max_level" in t:
                min_level = t["min_level"]
                max_level = t["max_level"]
            else:
                # auto get from LevelThreshold
                level_range = LevelThreshold.get_range(
                    machine_count=MachineCount(config_json["pulpers"][0]["count"]),
                    position=position
                )
                min_level, max_level = level_range.lower, level_range.upper

            tank_cfg = TankConfig(
                device_id=tank_id,
                capacity=t["capacity"],
                in_flow_rate=t["in_flow_rate"],
                out_flow_rate=t["out_flow_rate"],
                init_volume=0.0,
                tank_position=position,
                machine_count=MachineCount(config_json["pulpers"][0]["count"])
            )

            tank_list.append(tank_cfg)

    return tank_list


class TankRecorder:
    def __init__(self):
        # Columns: tank_id, action, volume, timestamp
        self.records = []

    def record(self, tank_id,
               source_id,
               action,
               volume,
               timestamp,
               max_volume,
               min_volume,
               current_level,
               sim_time,
               capacity
               ):
        self.records.append({
            'tank_id': tank_id,
            'source_id': source_id,
            'action': action,
            'volume': volume,
            'timestamp': timestamp,
            'max_volume': max_volume,
            'min_volume': min_volume,
            'current_level': current_level,
            'sim_time': sim_time,
            'capacity': capacity
        })

    def to_dataframe(self):
        return pd.DataFrame(self.records)

    def save(self, filename):
        """
        Save the recorded tank data to a CSV file in the input/ directory.

        :param filename: Name of the CSV file to save (string)
        """
        df = self.to_dataframe()
        if 'source_id' in df.columns and False:
            df = df.drop(columns=['source_id'])
        if not filename.endswith('.csv'):
            filename += '.csv'

        path = os.path.join(os.path.dirname(__file__), 'output',filename)
        df.to_csv(path, index=False)
