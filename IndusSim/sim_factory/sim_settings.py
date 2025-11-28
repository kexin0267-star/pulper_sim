
# Now you can import IndusSim correctly
from sim_time import SimTime
import datetime
from data_loader import *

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
        connection_loader = ConfigLoader('config','device_connections.json')
        self.connection_info = connection_loader.load()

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

    def show_info(self):
            """
            Prints summarized statistics for each entity type.
            Displays the total count of devices for each entity type and optionally more detailed stats.
            """
            for entity_type, devices in self.entity_type_map.items():
                print(f"Entity Type: {entity_type.value}")
                print(f"  Total Count: {len(devices)} devices")
                if len(devices) > 0:
                    print("  Sample Devices:")
                    for device in devices[:5]:  # Print details of the first 5 devices as a sample
                        print(f"    ID: {device.id}, Type: {device.type}, Params: {device.params}")
                print("-" * 40)  # Separator for better readability
        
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
    print("Simulation Duration in sec:", setting.sim_duration)
    print("Sim Info:", setting.show_info())

