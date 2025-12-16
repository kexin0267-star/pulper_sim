import datetime
from decimal import Decimal
from typing import List

from .device_info import PulperID, RoutingPlanID
from .sim_settings import SimSetting
from .commons import DeviceType, PulperParams, PulperStatus, TankRecorder, ZERO, to_decimal
from IndusSim.common.custom_store import CustomStore
import simpy
from .logger import log
from .fluid_container import FluidContainer, FluidContainerManager
from .custom_container import MinLevelContainer   # 新增

class Pulper(FluidContainer):
    def __init__(self, config: PulperParams,
                 sim_settings: SimSetting,
                 env: simpy.Environment = None,
                 linked_containers: List[FluidContainer] = None):

        super().__init__(device_id=config.pulper_id.value,
        capacity=config.capacity, 
        sim_settings=sim_settings,
        device_type=DeviceType.Pulper)
        self.id: PulperID = config.pulper_id
        self.config = config
        self.shifts = config.shifts
        #self.dry_weights = config.dry_weights
        self.process_times = config.process_times
        self.power = config.power       # in kW

        self.env = env
        self.linked_tanks = linked_containers
        self.last_start_time = None
        self.last_end_time = None
        self.status = PulperStatus.OFF
        self.cool_down_time = config.cool_down_time

        self.minimum_level_volume = ZERO


        self.current_volume = ZERO
 

    def routing_schedule(self):
        for idx, (start_time, end_time) in enumerate(self.shifts):
            offset = start_time - self.sim_settings.sim_start_time
            routing_plan = self.config.routing_plans[idx]
            process_time = self.process_times[idx]
            self.env.process(self.schedule_next_batch(offset, routing_plan, process_time))


    def schedule_next_batch(self, offset, routing_plan: RoutingPlanID, process_time: Decimal):
        yield self.env.timeout(offset)
        current_time = self.sim_settings.get_current_time(self.env.now)
        log(f"[{current_time}] Scheduling next batch for Pulper {self.id} with routing plan {routing_plan}")
        linked_tank_ids = self.sim_settings.registry.get_containers_and_links_for_plan(routing_plan, self.id.value, self.id.value)
        linked_tanks: list[FluidContainer] = []

        for (target_id, target_link) in linked_tank_ids:
            tank_instance = self.sim_settings.instance_dict.get(target_id)
            assert tank_instance is not None
            linked_tanks.append(tank_instance)
            self.linked_tank_link_info[target_id] = target_link

        self.linked_tanks = linked_tanks
        yield self.env.process(self.pulp_making(process_time))



    def set_container(self, container: MinLevelContainer):

        self.container = container

    def  set_linked_container_info(self,  value:dict):
        self.linked_tank_link_info = value

    def set_linked_container(self,  linked_containers: List[FluidContainer]):
        self.linked_tanks = linked_containers

    def pulp_making(self, process_time: Decimal):
        current_time = self.sim_settings.get_current_time(self.env.now)
        log(f"[{current_time}] Pulper {self.id} is running expecting to finish at {self.sim_settings.sim_start_time.get_time_by_offset(self.env.now + self.process_times[0])}")
        yield self.env.timeout(process_time)
        current_time = self.sim_settings.get_current_time(self.env.now)
        log(f"[{current_time}] Pulper {self.id} making is finished")


        container = MinLevelContainer(
            env=self.env,
            capacity=self.capacity,  # Pulper 暂时不设上限
            init=self.capacity,  # 初始没浆
            min_level=ZERO,  # Pulper 暂时不设下限
            pending_inflow=ZERO,
            use_pending=False,  # 目前 pulper 没有 inflight inflow 的需求
            id = self.id.value
        )
        self.set_container(container) # initialize container

        # transfer made pulp to linked tanks
        yield self.get(volume=self.capacity)
        self.set_last_end_time(self.sim_settings.get_current_time(self.env.now))
        yield self.env.timeout(float(self.cool_down_time))
        current_time = self.sim_settings.get_current_time(self.env.now)
        log(f"[{current_time}] Pulper {self.id} is cooled down")



    def set_current_volume(self, volume: Decimal):
        self.current_volume = volume

    def get(self, volume: Decimal):
        return self.env.process(self._get_process(volume=volume))


    def _get_process(self, volume: Decimal):
        """
        Discharge pulp to linked tanks:
        - Never push more into a tank than its free capacity.
        - Never push more than 'remaining' total pulp.
        - If all tanks are full, WAIT until some capacity is freed,
          then continue; do NOT break until remaining ~ 0.
        """
        dt = self.sim_settings.pipe_flow_dt
        volume = to_decimal(volume)
        self.current_volume = self.container.level
        yield self.env.timeout(self.sim_settings.pipe_flow_dt)
        current_time = self.sim_settings.get_current_time(self.env.now)
        log(f"[{current_time}] Pulper {self.id} start discharging total {volume:.3f} m³.")

        if self.linked_tanks:
            while True:
                level_now = self.container.level
                available_for_out = max(Decimal("0"), level_now - self.minimum_level_volume)
                available_for_out = to_decimal(available_for_out)
                if available_for_out == ZERO:
                    break # finish discharge if no available volume
                procs = []
                expected_remain = available_for_out
                for tank in self.linked_tanks:
                    if expected_remain == ZERO:
                        break
                    free_capacity = tank.get_plannable_free_capacity()
                    if free_capacity == ZERO:
                        continue  # ignore this tank

                    link_info = self.linked_tank_link_info[tank.id.value]
                    flow_rate = to_decimal(link_info['flow_rate'])
                    if flow_rate == ZERO:
                        continue  # ignore this tank
                    planned = to_decimal(flow_rate * to_decimal(dt))
                    volume_to_put = min(planned, free_capacity, expected_remain)
                    if volume_to_put == ZERO:
                        continue  # ignore this tank
                    current_time = self.sim_settings.get_current_time(self.env.now)
                    log(
                        f"[{current_time}] Tank {self.id} plan to get {volume_to_put:.3f} m³ "
                        f"plan to send to tank {tank.id} (level={tank.container.level} free={free_capacity:.3f} m³, pending flow {tank.container.pending_inflow} {tank.container.pending_in_flow_times} "
                        f"source tank {self.id} level={self.container.level:.3f} m³)."
                    )
                    # fire and forget. no need to block
                    put_to_target_tank = tank.put(self.id, volume_to_put, self)

                    expected_remain -= volume_to_put
                    procs.append(put_to_target_tank)
                if len(procs) == 0:
                    current_time = self.sim_settings.get_current_time(self.env.now)
                    log(
                        f"[{current_time}] WARNING: all linked tanks are FULL, "
                        f"Tank  {self.id} waiting for free capacity..."
                    )
                    #events = [tank.space_available_event for tank in self.linked_tanks]
                    #yield self.env.any_of(events)

                last_get_time = self.sim_settings.get_current_time(self.env.now)
                yield self.env.timeout(dt)
                next_get_time = self.sim_settings.get_current_time(self.env.now)


    def _get_process_no_container(self, volume: Decimal):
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

    def set_last_start_time(self, last_start_time: datetime.datetime):
        self.last_start_time = last_start_time
        self.status = PulperStatus.ON
    
    def set_last_end_time(self, last_end_time: datetime.datetime):
        self.last_end_time = last_end_time
        self.status = PulperStatus.OFF
    
    def get_status(self):
        return self.status
    
    def get_last_start_time(self):
        return self.last_start_time
    
    def get_last_end_time(self):
        return self.last_end_time
    
    def get_process_time(self):
        return self.process_times
    
    def get_cool_down_time(self):
        return self.cool_down_time
    def __str__(self):
        return (
            f"Pulper(id={self.id}, "
            f"shifts={self.shifts}, "
            f"process_time(min)={self.process_times}, "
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
        level = self.container.level if self.container is not None else ZERO
        max_volume = self.capacity
        min_volume = self.minimum_level_volume
        return level, max_volume, min_volume

class PulperStationManager(FluidContainerManager):
    def __init__(self,
                 env: simpy.Environment,
                 fluid_instances: List[Pulper],
                 sim_settings: SimSetting = None):
        super().__init__(env=env,
                         sim_settings=sim_settings,
                         fluid_instances=fluid_instances)

        self.pulper_store = CustomStore(self.env, capacity=len(self.fluid_instances))



    def init_process(self):
        for pulper in self.fluid_instances:
            pulper.routing_schedule()
        self.env.process(self.monitor())


 