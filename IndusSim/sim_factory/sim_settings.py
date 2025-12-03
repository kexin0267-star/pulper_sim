
# Now you can import IndusSim correctly
# from pulper import Pulper
from commons import PulperConfig, TankConfig, Scenario
from sim_time import SimTime
import datetime
from data_loader import *
from enum import Enum
from collections import namedtuple
from logger import log
from commons import MachineCount, TankPosition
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
        #connection_loader = ConfigLoader('config','device_connections.json')
        #self.connection_info = connection_loader.load()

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
        scenario_file = ConfigLoader('input', 'scenario_config.json').load()
        scenario_value = scenario_file['scenario_name']
        # map sceanrio value to sceanrio enum
        self.scenario = self.map_scenario_value_to_enum(scenario_value)
        self.scenario_name = scenario_value
        if  self.scenario == Scenario.OnePulperOneTank:

            
            self.single_pulper_single_tank_scenario()
        elif self.scenario == Scenario.OnePulperTwoTanks:

            self.single_pulper_two_tanks_scenario()
        elif self.scenario == Scenario.TwoPulperOneTank:
            self.two_pulper_one_tank_scenario()
        elif self.scenario == Scenario.TwoPulperTwoTanks:
            self.two_pulper_two_tanks_scenario()
        else:
            raise ValueError(f"Scenario {self.scenario} not supported")
    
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

    def two_pulper_one_tank_scenario(self):
        self.nb_moqian_tanks = 1
        self.nb_changxian_pulpers = 2
        sample_process_time = 15 * 60  # in seconds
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
                capacity=10,  # m³
                power=10,  # kW
                cool_down_time=150  # in seconds 2 and half mins
            )
            self.pulper_configs.append(sample_pulper_config)
        sample_tank_id_prefix = "CQMQ"
        for i in range(self.nb_moqian_tanks):
            sample_tank_id = sample_tank_id_prefix + str(i+1)
            sample_tank_capacity = 2.6  # m³
            sample_tank_init_volume = 36.441  # m³
            sample_tank_init_volume = 0  # m³
            sample_tank_config = TankConfig(
                device_id=sample_tank_id,
                capacity=sample_tank_capacity,  # m³

                in_flow_rate=1.5,  # m³/s
                out_flow_rate=1.3,  # m³/s
                init_volume=sample_tank_init_volume,  # m³
                tank_position=TankPosition.MO_QIAN,
                machine_count=MachineCount.ONE
            )
            self.tank_configs.append(sample_tank_config)

        self.pipe_flow_dt = 1  # 1sec per flow simulation

    def two_pulper_two_tanks_scenario(self):
        self.nb_moqian_tanks = 2
        self.nb_changxian_pulpers = 2
        sample_process_time = 15 * 60  # in seconds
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
                capacity=10,  # m³
                power=10,  # kW
                cool_down_time=150  # in seconds 2 and half mins
            )
            self.pulper_configs.append(sample_pulper_config)
        sample_tank_id_prefix = "CQMQ"
        for i in range(self.nb_moqian_tanks):
            sample_tank_id = sample_tank_id_prefix + str(i+1)
            sample_tank_capacity = 2.6  # m³
            sample_tank_init_volume = 36.441  # m³
            sample_tank_init_volume = 0  # m³
            sample_tank_config = TankConfig(
                device_id=sample_tank_id,
                capacity=sample_tank_capacity,  # m³

                in_flow_rate=1.5,  # m³/s
                out_flow_rate=1.3,  # m³/s
                init_volume=sample_tank_init_volume,  # m³
                tank_position=TankPosition.MO_QIAN,
                machine_count=MachineCount.ONE
            )
            self.tank_configs.append(sample_tank_config)

        self.pipe_flow_dt = 1  # 1sec per flow simulation

    def single_pulper_two_tanks_scenario(self):
        self.nb_moqian_tanks = 2
        self.nb_changxian_pulpers = 1
        # Define one sample pulper config
        sample_process_time = 15 * 60  # in seconds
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
                capacity=10,  # m³
                power=10,  # kW
                cool_down_time=150  # in seconds 2 and half mins
            )
            self.pulper_configs.append(sample_pulper_config)
        sample_tank_id_prefix = "CQMQ"
        for i in range(self.nb_moqian_tanks):
            sample_tank_id = sample_tank_id_prefix + str(i+1)
            sample_tank_capacity = 2.6  # m³
            sample_tank_init_volume = 36.441  # m³
            sample_tank_init_volume = 0  # m³
            sample_tank_config = TankConfig(
                device_id=sample_tank_id,
                capacity=sample_tank_capacity,  # m³

                in_flow_rate=1.5,  # m³/s
                out_flow_rate=1.3,  # m³/s
                init_volume=sample_tank_init_volume,  # m³
                tank_position=TankPosition.MO_QIAN,
                machine_count=MachineCount.ONE
            )
            self.tank_configs.append(sample_tank_config)

        self.pipe_flow_dt = 1  # 1sec per flow simulation

    def single_pulper_single_tank_scenario(self):
        self.nb_moqian_tanks = 1
        self.nb_changxian_pulpers = 1

        # Define one sample pulper config
        sample_process_time = 15 * 60  # in seconds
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
                capacity=3,  # m³
                power=10,  # kW
                cool_down_time=150  # in seconds 2 and half mins
            )
            self.pulper_configs.append(sample_pulper_config)

        sample_tank_id_prefix = "CQMQ"
        for i in range(self.nb_changxian_pulpers):
            sample_tank_id = sample_tank_id_prefix + str(i+1)

            sample_tank_capacity = 2.6  # m³
            sample_tank_init_volume = 36.441  # m³
            sample_tank_init_volume = 0  # m³
            sample_tank_config = TankConfig(
                device_id=sample_tank_id,
                capacity=sample_tank_capacity,  # m³
                in_flow_rate=1.5,  # m³/s
                out_flow_rate=1.3,  # m³/s
                init_volume=sample_tank_init_volume,  # m³
                tank_position=TankPosition.MO_QIAN,
                machine_count=MachineCount.ONE
            )
            self.tank_configs.append(sample_tank_config)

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

