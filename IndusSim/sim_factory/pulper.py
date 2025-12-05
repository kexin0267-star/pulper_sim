
from types import SimpleNamespace
from typing import List

from simpy.core import SimTime
from sim_settings import SimSetting
from commons import PulperConfig, PulperStatus
from custom_store import CustomStore
import simpy
from tank import Tank
from logger import log
from fluid_container import FluidContainer

class Pulper(FluidContainer):
    def __init__(self, config: PulperConfig,
                 sim_settings: SimSetting,
                 env: simpy.Environment = None,
                 linked_containers: List[Tank] = None):

        super().__init__(device_id=config.device_id, capacity=config.capacity, sim_settings=sim_settings)

        self.config = config
        self.shifts = config.shifts
        self.dry_weights = config.dry_weights
        self.process_time = config.process_time
        self.power = config.power       # in kW

        self.env = env
        self.linked_tanks = linked_containers
        self.last_start_time = None
        self.last_end_time = None
        self.status = PulperStatus.OFF
        self.cool_down_time = config.cool_down_time

    def set_linked_container(self,  linked_containers: List[Tank]):
        self.linked_tanks = linked_containers

    def pulp_making(self, pulper_store: CustomStore):
        current_time = self.sim_settings.get_current_time(self.env.now)
        log(f"[{current_time}] Pulper {self.id} is running")
        yield self.env.timeout(self.process_time)
        current_time = self.sim_settings.get_current_time(self.env.now)
        log(f"[{current_time}] Pulper {self.id} making is finished")

        # transfer made pulp to linked tanks
        yield self.get(volume=self.capacity)
        self.set_last_end_time(self.env.now)
        yield self.env.timeout(self.cool_down_time)
        current_time = self.sim_settings.get_current_time(self.env.now)
        log(f"[{current_time}] Pulper {self.id} is cooled down")

        pulper_store.put(self)

    def get(self, volume: float):
        return self.env.process(self._get_process(volume=volume))

    def _get_process(self, volume: float):
        """
        Discharge pulp to linked tanks:
        - Never push more into a tank than its free capacity.
        - Never push more than 'remaining' total pulp.
        - If all tanks are full, WAIT until some capacity is freed,
          then continue; do NOT break until remaining ~ 0.
        """
        current_time = self.sim_settings.get_current_time(self.env.now)
        log(f"[{current_time}] Pulper {self.id} start discharging total {volume:.3f} m³.")

        remaining = volume
        dt = self.sim_settings.pipe_flow_dt
        eps = 1e-6

        while remaining > eps:
            procs = []

            # 计算每个 tank 当前剩余空间
            for tank in self.linked_tanks:
                if remaining <= eps:
                    break


                free_capacity = tank.get_plannable_free_capacity()

                if free_capacity <= eps:
                    continue  # 这个 tank 现在没空间
                flow_rate = self.link_flow_rates[tank.id]
                planned = flow_rate * dt
                volume_to_put = min(planned, free_capacity, remaining)

                if volume_to_put <= eps:
                    continue

                current_time = self.sim_settings.get_current_time(self.env.now)
                log(
                    f"[{current_time}] Pulper {self.id} plan PUT {volume_to_put:.3f} m³ "
                    f"to tank {tank.id} (free={free_capacity:.3f} m³, remaining={remaining:.3f} m³)."
                )

                tank_process = tank.put(source_id=self.id, volume=volume_to_put)
                procs.append(tank_process)
                remaining -= volume_to_put

            if procs:
                # 有实际排浆动作 → 等这一“轮”所有 put 完成
                yield self.env.all_of(procs)
            else:
                # 关键点：这里 **不 break**，只等待 tank 抽走一点再重试
                current_time = self.sim_settings.get_current_time(self.env.now)
                log(
                    f"[{current_time}] WARNING: all linked tanks are FULL, "
                    f"pulper {self.id} waiting for free capacity..."
                )
                events = [tank.space_available_event for tank in self.linked_tanks]
                yield self.env.any_of(events)
                x = 3

        current_time = self.sim_settings.get_current_time(self.env.now)
        log(
            f"[{current_time}] Pulper {self.id} finished discharging total={volume:.3f} m³, "
            f"remaining={remaining:.3f} m³."
        )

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
 