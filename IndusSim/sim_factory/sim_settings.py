
from commons import PulperConfig, TankConfig, Scenario, ScenarioConfig
from sim_time import SimTime
import datetime
from data_loader import *
from enum import Enum
from collections import namedtuple
from logger import log
from commons import MachineCount, TankPosition

from commons import (
    PulperConfig,
    TankConfig,
    Scenario,
    ScenarioConfig,
    PulperParams,
    TankParams,
    MachineCount,
    TankPosition,
    LinkConfig,
    load_scenario_config_from_json,  # 👈 新增：直接复用 commons 里的解析函数
)
# Define the named tuple for device data
DeviceData = namedtuple('DeviceData', ['id', 'type', 'params'])

class EntityType(Enum):
    PULPER = 'Pulper'
    TANK = 'Tank'
    PIPE = 'Pipe'
    CONVEYOR = 'Conveyor'
    ENTITY_GENERATOR = 'EntityGenerator'
    ENTITY_TERMINATOR = 'EntityTerminator'
    FLUID_PROCESSOR = 'GeneralFluidProcessor'

class SimSetting:
    def __init__(self, sim_start_time, sim_end_time):
        """
        Initialize SimSetting with the simulation start time.

        :param sim_start_time: datetime.datetime object representing the simulation start time
        """
        self.sim_start_time = SimTime(sim_start_time)
        self.sim_end_time = SimTime(sim_end_time)
        device_loader = ConfigLoader('config','general_device_parameters_new.json')
        self.device_info = device_loader.load()



        # Initialize a map to store devices by entity type
        self.entity_type_map = {}
        for entity_type in EntityType:
            self.entity_type_map[entity_type] = []

            for device in self.device_info['devices']:
                device_data = self.device_info['devices'][device]
                device_id = device_data['id']
                device_type = device_data['type']
                device_params = device_data['params']

                # If the device type matches the current entity type, store it in the map
                if device_type == entity_type.value:
                    self.entity_type_map[entity_type].append(DeviceData(id=device_id, type=device_type, params=device_params))


        self.nb_moqian_tanks = 1
        self.nb_mohou_tanks = 1
        self.nb_changxian_pulpers = 1

        self.pulper_configs = []
        self.tank_configs = []
        self.scenario_links: list[LinkConfig] = []

    def load_scenario_from_file(self, scenario_json_file: str):
        raw = ConfigLoader('input', scenario_json_file).load()  # dict

        start_link_time = raw["start_link_time"]
        pulpers = [
            PulperParams(
                count=p["count"],
                device_id_prefix=p["device_id_prefix"],
                process_time=p["process_time"],
                capacity=p["capacity"],
                power=p["power"],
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
                min_level=t.get("min_level", 0.0),
                max_level=t.get("max_level", 1.0),
                init_volume=t.get("init_volume", 0.0),
            )
            for t in raw.get("tanks", [])
        ]

        links = [
            LinkConfig(
                from_id=link["from"],
                to_id=link["to"],
                flow_rate=link['flow_rate'],
                flow_delay = link['flow_delay'],
            )
            for link in raw.get("links", [])
        ]

        scenario_config = ScenarioConfig(
            scenario_name=raw["scenario_name"],
            pulpers=pulpers,
            tanks=tanks,
            links=links,
            start_link_time=start_link_time
        )

        self.load_scenario(scenario_config)

    def map_scenario_value_to_enum(self, scenario_value):
        """
        Maps the scenario name value to the Scenario enum.

        :param scenario_value: str, scenario value from config file
        :return: Scenario Enum value
        """
        # Assuming scenario_value directly matches the name of the Scenario Enum member
        # Or, if values are different, map them accordingly here
        for scenario in Scenario:
            if scenario.name == scenario_value or scenario.value == scenario_value:
                return scenario
        raise ValueError(f"Unknown scenario value: {scenario_value}")

    def load_scenario(self, scenario_config: ScenarioConfig):

        self.scenario_value = scenario_config.scenario_name
        self.start_link_time = scenario_config.start_link_time

        self.pulper_configs = []
        self.tank_configs = []

        self.scenario_links = getattr(scenario_config, "links", []) or []

        # --- expand pulpers ---
        for p in scenario_config.pulpers:
            for i in range(p.count):
                device_id = f"{p.device_id_prefix}{i+1}"
                sample_start = self.sim_start_time.get_time_by_offset(offset=120)
                sample_end = sample_start.get_time_by_offset(offset=p.process_time)

                self.pulper_configs.append(
                    PulperConfig(
                        device_id=device_id,
                        shifts=[(sample_start, sample_end)],
                        dry_weights=[2],
                        process_time=p.process_time,
                        capacity=p.capacity,
                        power=p.power,
                        cool_down_time=150
                    )
                )

        for t in scenario_config.tanks:
            position = TankPosition(t.position)

            for i in range(t.count):
                device_id = f"{t.device_id_prefix}{i + 1}"

                self.tank_configs.append(
                    TankConfig(
                        device_id=device_id,
                        capacity=t.capacity,
                        in_flow_rate=t.in_flow_rate,
                        out_flow_rate=t.out_flow_rate,
                        init_volume=t.init_volume,
                        tank_position=position,
                        machine_count=MachineCount.ONE if len(scenario_config.pulpers) == 1 else MachineCount.TWO,
                        min_level=t.min_level,
                        max_level=t.max_level
                    )
                )
        self.pipe_flow_dt = 1.0

    def show_info(self):
            """
            Prints summarized statistics for each entity type.
            Displays the total count of devices for each entity type and optionally more detailed stats.
            """
            for entity_type, devices in self.entity_type_map.items():
                log(f"Entity Type: {entity_type.value}")
                log(f"  Total Count: {len(devices)} devices")
                if len(devices) > 0 and False:
                    log("  Sample Devices:")
                    for device in devices[:3]:  # Print details of the first 5 devices as a sample
                        log(f"    ID: {device.id}, Type: {device.type}, Params: {device.params}")
                log("-" * 40)  # Separator for better readability
            
        
    @property
    def sim_duration(self):
        """
        Returns the duration of the simulation in minutes.
        """
        return (self.sim_end_time - self.sim_start_time)

    def get_current_time(self, offset: int) -> datetime.datetime:
        return self.sim_start_time.get_time_by_offset(offset)


if __name__ == "__main__":


    sim_start, sim_end = time_loader()

    setting = SimSetting(sim_start, sim_end, Scenario.OnePulperOneTank)

    log(f"Simulation Start Time: {setting.sim_start_time}")
    log(f"Simulatoion End Time: {setting.sim_end_time}")
    log(f"Simulation Duration in sec: {setting.sim_duration}")
    log("Sim Info:")
    setting.show_info()

