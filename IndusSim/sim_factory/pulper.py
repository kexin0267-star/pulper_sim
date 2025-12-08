import math
from decimal import Decimal
from types import SimpleNamespace
from typing import List

from simpy.core import SimTime

from commons import to_decimal
from sim_settings import SimSetting
from commons import DeviceType, PulperConfig, PulperStatus, TankRecorder, ZERO
from custom_store import CustomStore
import simpy
from logger import log
from fluid_container import FluidContainer, FluidContainerManager

class Pulper(FluidContainer):
    def __init__(self, config: PulperConfig,
                 sim_settings: SimSetting,
                 env: simpy.Environment = None,
                 linked_containers: List[FluidContainer] = None):

        super().__init__(device_id=config.device_id, 
        capacity=config.capacity, 
        sim_settings=sim_settings,
        device_type=DeviceType.Pulper)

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
        self.current_volume = None

    def record(self):
        current_time = self.sim_settings.get_current_time(self.env.now)
        level = self.current_volume
        log(f"[{current_time}] LEVEL MONITOR | Tank {self.id}: {level:.3f} m³")

        # optionally record into recorder
        self.tank_recorder.record(
            tank_id=self.id,
            source_id="monitor",
            action="monitor",
            volume=0.0,
            timestamp=current_time,
            max_volume=self.capacity,
            min_volume=0.0,
            current_level=level,
            sim_time=self.env.now,
            capacity=self.capacity,
        )

    def set_linked_container(self,  linked_containers: List[FluidContainer]):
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

    def set_current_volume(self, volume: Decimal):
        self.current_volume = volume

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
        volume = to_decimal(volume)
        self.current_volume = volume
        yield self.env.timeout(self.sim_settings.pipe_flow_dt)
        current_time = self.sim_settings.get_current_time(self.env.now)
        log(f"[{current_time}] Pulper {self.id} start discharging total {volume:.3f} m³.")

        remaining = volume
        dt = self.sim_settings.pipe_flow_dt

        while remaining > ZERO:

            procs = []

            # 计算每个 tank 当前剩余空间
            for tank in self.linked_tanks:
                if remaining == ZERO:
                    break


                free_capacity = tank.get_plannable_free_capacity()

                if free_capacity == ZERO:
                    continue  # 这个 tank 现在没空间
                flow_rate = self.link_flow_rates[tank.id]
                planned = flow_rate * to_decimal(dt)
                volume_to_put = min(planned, free_capacity, remaining)
                if volume_to_put == ZERO:
                    continue

                current_time = self.sim_settings.get_current_time(self.env.now)
                log(
                    f"[{current_time}] Pulper {self.id} plan PUT {volume_to_put:.3f} m³ "
                    f"to tank {tank.id} (free={free_capacity:.3f} m³, level {tank.container.level } "
                    f"pending {tank.container.pending_inflow} remaining={remaining:.3f} m³)."
                )

                tank_process = tank.put(source_id=self.id, volume=volume_to_put, source=self)
                procs.append(tank_process)
                remaining -= volume_to_put
                self.set_current_volume(remaining)

            if len(procs) == 0:
                # 关键点：这里 **不 break**，只等待 tank 抽走一点再重试
                current_time = self.sim_settings.get_current_time(self.env.now)
                log(
                    f"[{current_time}] WARNING: all linked tanks are FULL, "
                    f"pulper {self.id} waiting for free capacity..."
                )
                #events = [tank.space_available_event for tank in self.linked_tanks]
                #yield self.env.any_of(events)

            last_pulper_get = self.sim_settings.get_current_time(self.env.now)
            yield self.env.timeout(self.sim_settings.pipe_flow_dt)
            next_pulper_get = self.sim_settings.get_current_time(self.env.now)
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

    def set_tank_recorder(self, tank_recorder: TankRecorder):
        self.tank_recorder = tank_recorder

    def get_monitor_state(self):
        """
        For FluidContainerManager.monitor()
        Pulper is simple: current_volume (may be None at beginning),
        max is its capacity, min is 0.
        """
        level = self.current_volume if self.current_volume is not None else ZERO
        max_volume = self.capacity
        min_volume = ZERO
        return level, max_volume, min_volume

class PulperStationManager(FluidContainerManager):
    def __init__(self,
                 env: simpy.Environment,
                 fluid_instances: List[FluidContainer],
                 sim_settings: SimSetting = None):
        super().__init__(env=env,
                         sim_settings=sim_settings,
                         fluid_instances=fluid_instances)

        self.pulper_store = CustomStore(self.env, capacity=len(self.fluid_instances))
        for pulper in self.fluid_instances:
            self.pulper_store.put(pulper)


    def init_process(self):
        self.env.process(self.run())
        self.env.process(self.monitor())

    def monitor_old(self):
        """
        Monitor tank level every (pipe_flow_dt + 0.1) seconds.
        If dt = 1.0 -> monitor at 0.1, 1.1, 2.1, 3.1 ...
        """
        dt = self.sim_settings.pipe_flow_dt
        offset = 0.1
        #yield self.env.timeout(15*60)
        # wait offset from time 0
        yield self.env.timeout(offset)

        while True:
            current_time = self.sim_settings.get_current_time(self.env.now)

            for pulper in self.fluid_instances:
                level = pulper.current_volume
                log(f"[{current_time}] LEVEL MONITOR | Tank {pulper.id}: {level:.3f} m³")

                # optionally record into recorder
                self.tank_recorder.record(
                    tank_id=pulper.id,
                    source_id="monitor",
                    action="monitor",
                    volume=0.0,
                    timestamp=current_time,
                    max_volume=pulper.capacity,
                    min_volume=0.0,
                    current_level=level,
                    sim_time=self.env.now,
                    capacity=pulper.capacity,
                )
                x=3

            # wait next cycle
            yield self.env.timeout(dt)

    def run(self):
        # start pulping
        while True:
            pulper = yield self.pulper_store.get()
            self.env.process(pulper.pulp_making(self.pulper_store))
 