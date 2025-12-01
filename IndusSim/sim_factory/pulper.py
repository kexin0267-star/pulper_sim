
from types import SimpleNamespace
from typing import List

from simpy.core import SimTime
from sim_settings import SimSetting
from commons import PulperConfig, PulperStatus
from custom_store import CustomStore
import simpy
from tank import Tank
from logger import log
class Pulper:
    def __init__(self, config: PulperConfig, 
    sim_settings: SimSetting,
    env: simpy.Environment = None,
    linked_tanks: List[Tank] = None):
        self.config = config
        self.id = config.device_id
        self.shifts = config.shifts
        self.dry_weights = config.dry_weights
        self.process_time = config.process_time
        self.capacity = config.capacity
        self.power = config.power       # in kW
        self.sim_settings = sim_settings
        self.env = env
        self.linked_tanks = linked_tanks
        self.last_start_time = None
        self.last_end_time = None
        self.status = PulperStatus.OFF
        self.cool_down_time = config.cool_down_time


    def pulp_making(self, pulper_store: CustomStore):
        current_time = self.sim_settings.get_current_time(self.env.now)
        log(f"[{current_time}] Pulper {self.id} is running")
        yield self.env.timeout(self.process_time)
        current_time = self.sim_settings.get_current_time(self.env.now)
        log(f"[{current_time}] Pulper {self.id} making is finished")

        # transfer made pulp to linked tanks
        yield self.env.process(self.discharge_to_tanks(total_volume=self.capacity))
        self.set_last_end_time(self.env.now)
        yield self.env.timeout(self.cool_down_time)
        current_time = self.sim_settings.get_current_time(self.env.now)
        log(f"[{current_time}] Pulper {self.id} is cooled down")

        pulper_store.put(self)


    def discharge_to_tanks(self, total_volume: float) :
        current_time = self.sim_settings.get_current_time(self.env.now)
        log(f"[{current_time}] Pulper {self.id} start discharging total {total_volume:.3f} m³.")
        remaining = total_volume
        while remaining > 1e-6:
            proc = []
            for tank in self.linked_tanks:
                expected_volume = tank.in_flow_rate * self.sim_settings.pipe_flow_dt
                # activate tank put process
                tank_process = self.env.process(tank.put_process(expected_volume))
                proc.append(tank_process)
                remaining -= expected_volume

            if not proc:
                # all tanks are full..what happens?
                current_time = self.sim_settings.get_current_time(self.env.now)
                log(f"[{current_time}] WARNING: all linked tanks are full, pulper {self.id} waiting ...")
            else:
                yield self.env.all_of(proc)

            if remaining <= 1e-6:
                break  # 本次排浆结束
        current_time = self.sim_settings.get_current_time(self.env.now)
        log(f"[{current_time}] Pulper {self.id} finished discharging total {total_volume:.3f} m³.")
        return


    def set_last_start_time(self, last_start_time: SimTime):
        self.last_start_time = last_start_time
        self.status = PulperStatus.ON
    
    def set_last_end_time(self, last_end_time: SimTime):
        self.last_end_time = last_end_time
        self.status = PulperStatus.OFF
    
    def get_status(self):
        return self.status
    
    def get_last_start_time(self):
        return self.last_start_time
    
    def get_last_end_time(self):
        return self.last_end_time
    
    def get_process_time(self):
        return self.process_time
    
    def get_cool_down_time(self):
        return self.cool_down_time
    def __str__(self):
        return (
            f"Pulper(id={self.id}, "
            f"shifts={self.shifts}, "
            f"dry_weights(tons)={self.dry_weights}, "
            f"process_time(min)={self.process_time / 60:.2f}, "
            f"capacity(m³)={self.capacity}, "
            f"power(kW)={self.power}, "
            f"cool_down_time(min)={self.cool_down_time / 60:.2f})"
            f"status={self.status}, "
            f"last_start_time={self.last_start_time}, "
            f"last_end_time={self.last_end_time})"
        )

    def __repr__(self):
        return self.__str__()


class PulperStationManager:
    def __init__(self, 
    env: simpy.Environment, 
    pulper_store: CustomStore,
    sim_settings: SimSetting = None):
        self.env = env
        self.pulper_store = pulper_store
        self.sim_settings = sim_settings

    def init_process(self):
        self.env.process(self.run())

    def run(self):
        # start pulping
        while True:
            pulper = yield self.pulper_store.get()
            self.env.process(pulper.pulp_making(self.pulper_store))
 