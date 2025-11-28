
# Now you can import IndusSim correctly
from pulper import Pulper
from commons import PulperConfig, TankConfig
from sim_time import SimTime
import datetime
from data_loader import *
from tank import Tank
from enum import Enum
from collections import namedtuple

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
        # Define one sample pulper config
        sample_process_time = 15 *60 # in seconds
        sample_start = (self.sim_start_time.get_time_by_offset(offset=12*10))
        sample_end = (sample_start.get_time_by_offset(offset=sample_process_time))
        sample_pulper_id = "CQSJ" # 长纤碎浆机
        sample_pulper_config = PulperConfig(
            device_id=sample_pulper_id,
            shifts=[(sample_start, sample_end)],
            dry_weights=[2], # tons
            process_time=sample_process_time, # in seconds
            capacity=31, # m³
            power=10 # kW
        )
        sample_tank_id = "CQMQ1" # 长碎摩前罐
        sample_tank_capacity = 82 # m³
        sample_tank_config = TankConfig(
            device_id=sample_tank_id,
            capacity=sample_tank_capacity # m³
        )
        self.pulper_instances = [Pulper(config=sample_pulper_config)]
        self.tank_instances = [Tank(config=sample_tank_config)]

    def show_info(self):
            """
            Prints summarized statistics for each entity type.
            Displays the total count of devices for each entity type and optionally more detailed stats.
            """
            for entity_type, devices in self.entity_type_map.items():
                print(f"Entity Type: {entity_type.value}")
                print(f"  Total Count: {len(devices)} devices")
                if len(devices) > 0 and False:
                    print("  Sample Devices:")
                    for device in devices[:3]:  # Print details of the first 5 devices as a sample
                        print(f"    ID: {device.id}, Type: {device.type}, Params: {device.params}")
                print("-" * 40)  # Separator for better readability
            
            # show pulper instances
            print("Pulper Instances:")
            for pulper in self.pulper_instances:
                print(pulper)
            
            # show tank instances
            print("Tank Instances:")
            for tank in self.tank_instances:
                print(tank)
        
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

    setting = SimSetting(sim_start, sim_end)

    print("Simulation Start Time:", setting.sim_start_time)
    print("Simulatoion End Time:", setting.sim_end_time)
    print("Simulation Duration in sec:", setting.sim_duration)
    print("Sim Info:", setting.show_info())

