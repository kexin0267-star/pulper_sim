
# Now you can import IndusSim correctly
# from pulper import Pulper
from commons import PulperConfig, TankConfig, Scenario, ScenarioConfig
from sim_time import SimTime
import datetime
from data_loader import *
from enum import Enum
from collections import namedtuple
from logger import log
from commons import MachineCount, TankPosition
from commons import ScenarioConfig, PulperParams, TankParams  # adjust import path if needed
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
        self.nb_changxian_pulpers = 1

        self.pulper_configs = []
        self.tank_configs = []

    def load_scenario_from_file(self, scenario_json_file: str):
        raw = ConfigLoader('input', scenario_json_file).load()  # dict

        pulpers = PulperParams(
            count=raw["pulpers"]["count"],
            device_id_prefix=raw["pulpers"]["device_id_prefix"],
            process_time=raw["pulpers"]["process_time"],
            capacity=raw["pulpers"]["capacity"],
            power=raw["pulpers"]["power"],
        )

        tanks = TankParams(
            position=raw["tanks"]["position"],
            device_id_prefix=raw["tanks"]["device_id_prefix"],
            count=raw["tanks"]["count"],
            capacity=raw["tanks"]["capacity"],
            in_flow_rate=raw["tanks"]["in_flow_rate"],
            out_flow_rate=raw["tanks"]["out_flow_rate"],
            min_level=raw["tanks"].get("min_level", 0.0),
            max_level=raw["tanks"].get("max_level", 1.0),
            init_volume=raw["tanks"].get("init_volume", 0.0),

        )

        scenario_config = ScenarioConfig(
            scenario_name=raw["scenario_name"],
            pulpers=pulpers,
            tanks=tanks,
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

    def load_scenario_old(self, scenario_config: ScenarioConfig):
        self.scenario_value = scenario_config.scenario_name
        self.nb_moqian_tanks = scenario_config.nb_moqian_tanks
        self.nb_changxian_pulpers = scenario_config.nb_changxian_pulper
        sample_process_time = scenario_config.pulper_process_time  # in seconds
        sample_start = (self.sim_start_time.get_time_by_offset(offset=12 * 10))
        sample_end = (sample_start.get_time_by_offset(offset=sample_process_time))
        sample_pulper_id_prefix = "CQSJ"  # 长纤碎浆机

        for i in range(self.nb_changxian_pulpers):
            sample_pulper_id = sample_pulper_id_prefix + str(i)
            sample_pulper_config = PulperConfig(
                device_id=sample_pulper_id,
                shifts=[(sample_start, sample_end)],
                dry_weights=[2],  # tons
                process_time=sample_process_time,  # in seconds
                capacity=scenario_config.pulper_capacity,  # m³
                power=scenario_config.pulper_power,  # kW
                cool_down_time=150  # in seconds 2 and half mins
            )
            self.pulper_configs.append(sample_pulper_config)

        sample_tank_id_prefix = "CQMQ"
        for i in range(self.nb_moqian_tanks):
            sample_tank_id = sample_tank_id_prefix + str(i + 1)
            sample_tank_init_volume = 0  # m³
            sample_tank_config = TankConfig(
                device_id=sample_tank_id,
                capacity=scenario_config.mo_qian_tank_capacity,  # m³
                in_flow_rate=scenario_config.tank_in_flow_rate,  # m³/s
                out_flow_rate=scenario_config.tank_out_flow_rate,  # m³/s
                init_volume=sample_tank_init_volume,  # m³
                tank_position=TankPosition.MO_QIAN,
                machine_count=MachineCount.ONE
            )
            self.tank_configs.append(sample_tank_config)

        self.pipe_flow_dt = 1  # 1sec per flow simulation
    def load_scenario(self, scenario_config: ScenarioConfig):

        self.scenario_value = scenario_config.scenario_name

        # reset previous configs
        self.pulper_configs = []
        self.tank_configs = []

        # === machine count ===
        total_pulper_count = scenario_config.pulpers.count
        machine_count_enum = MachineCount.ONE if total_pulper_count == 1 else MachineCount.TWO
        self.nb_changxian_pulpers = total_pulper_count

        # === PULPERS ===
        p = scenario_config.pulpers

        sample_start = self.sim_start_time.get_time_by_offset(offset=12 * 10)

        for i in range(p.count):
            device_id = f"{p.device_id_prefix}{i + 1}" if p.count > 1 else p.device_id_prefix
            sample_end = sample_start.get_time_by_offset(offset=p.process_time)

            pulper = PulperConfig(
                device_id=device_id,
                shifts=[(sample_start, sample_end)],
                dry_weights=[2],
                process_time=p.process_time,
                capacity=p.capacity,
                power=p.power,
                cool_down_time=150,
            )
            self.pulper_configs.append(pulper)

            # === TANKS ===
        t = scenario_config.tanks
        position = TankPosition(t.position)

        self.nb_moqian_tanks = 0

        for i in range(t.count):
            device_id = f"{t.device_id_prefix}{i + 1}" if t.count > 1 else t.device_id_prefix
            tank = TankConfig(
                device_id=device_id,
                capacity=t.capacity,
                in_flow_rate=t.in_flow_rate,
                out_flow_rate=t.out_flow_rate,
                init_volume=t.init_volume,
                tank_position=position,
                machine_count=machine_count_enum,
                min_level=t.min_level,
                max_level=t.max_level,
            )

            self.tank_configs.append(tank)

            if position == TankPosition.MO_QIAN:
                self.nb_moqian_tanks += 1
        self.pipe_flow_dt = 1  # 1sec per flow simulation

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

