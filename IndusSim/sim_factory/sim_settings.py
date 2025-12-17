
from __future__ import annotations

import datetime,os
from .commons import (
    Scenario,
    ScenarioConfig,
    load_current_sim_config,
    TankPosition,
    LinkConfig,
    ScenarioDeviceRegistry,
    PULP_BASE_DIR,
    CurrentSimConfig
)
from .sim_time import SimTime
from .data_loader import ConfigLoader, time_loader
from .logger import log
from IndusSim.common.paths import today_start

class SimSetting:
    def __init__(self, sim_start_time=None, sim_end_time=None, device_info_file='device_info.json'):
        """
        Initialize SimSetting with the simulation start time.

        :param sim_start_time: datetime.datetime object representing the simulation start time
        """

        if sim_start_time is None:

            self.sim_start_time = SimTime(today_start)

            default_end = self.sim_start_time.time_value + datetime.timedelta(days=1)

            self.sim_end_time = SimTime(sim_end_time)
        self.device_info_path = os.path.join(PULP_BASE_DIR, 'input', device_info_file)

        self.registry: ScenarioDeviceRegistry = None

        self.nb_moqian_tanks = 1
        self.nb_mohou_tanks = 1
        self.nb_changxian_pulpers = 1

        self.pulper_configs = []
        self.tank_configs = []
        self.scenario_links: list[LinkConfig] = []

        self.instance_dict: dict[str, 'FluidContainer'] = {}

        self.cfg:CurrentSimConfig = None

        self.load_current_sim()

    def load_current_sim(self):
        self.cfg = load_current_sim_config()
        # load scenario file
        self.load_scenario_from_file()


    def load_scenario_from_file(self):

        self.registry = ScenarioDeviceRegistry(self.cfg.device_info_path, self.cfg.scenario_path)
        self.scenario_value = self.cfg.scenario_name
        earliest_finish = self.registry.get_earliest_pulper_finish_time()
        self.start_default_link_offfset = earliest_finish - self.sim_start_time
        self.pipe_flow_dt = 1.0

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

