import math
import os
from typing import List
from commons import TankConfig, LevelThreshold, TankRecorder, DeviceType
from sim_settings import SimSetting
import simpy
import pandas as pd
from logger import log
from fluid_container import FluidContainer


class Tank(FluidContainer):
    def __init__(self, sim_settings: SimSetting,
                 config: TankConfig,
                 env: simpy.Environment = None,
                 linked_tanks: List["Tank"] | None = None):
        # 先让父类管理 id & capacity
        super().__init__(device_id=config.device_id, 
        capacity=config.capacity, 
        sim_settings=sim_settings,
        device_type=DeviceType.Tank)
        self.config = config
        self.id = config.device_id
        self.capacity = config.capacity
        self.env = env

        self.in_flow_rate = config.in_flow_rate
        self.out_flow_rate = config.out_flow_rate
        self.tank_position = config.tank_position
        self.machine_count = config.machine_count
        self.level_range = LevelThreshold.get_range(self.machine_count, self.tank_position)

        self.minimum_level_volume = config.min_level * self.capacity
        self.maximum_level_volume = config.max_level * self.capacity
        self.container = simpy.Container(env, capacity=self.maximum_level_volume, init=config.init_volume)

        # how much volume has been "reserved" by in-flight put() operations
        self.pending_inflow: float = 0.0
        self.pending_in_flow_times = []

        self.linked_tanks: List["Tank"] = linked_tanks or []

        # ⭐ event: pulper can wait on this when tank is full
        self.space_available_event = self.env.event()
        # ⭐ event: tank get wait on this when tank is empty
        self.volume_available_event = self.env.event()

    def set_linked_container(self, linked_tanks: List["Tank"]):
        """Set / update downstream linked tanks (e.g. mo_qian -> mo_hou)."""
        self.linked_tanks = linked_tanks or []


    def put(self, source_id, volume: float, source:'FluidContainer' = None):
        """
        Public API: start a process to put `volume` m³ into the tank.
        Caller typically: yield tank.put(volume)
        """

        return self.env.process(self._put_process(source_id=source_id, volume=volume, source=source))


    def _put_process(self, source_id, volume: float, source: 'Tank'):
        if source.device_type == DeviceType.Pulper:
            flow_dealy = source.link_flow_delay[self.id]
            yield self.env.timeout(flow_dealy)
        current_time = self.sim_settings.get_current_time(self.env.now)

        log(f'[{current_time}] {source_id} start put to tank {self.id} with volume {volume} m³ with level {self.container.level} and pending {self.pending_inflow}.')
        level_after = self.container.level + volume
        if source.device_type == DeviceType.Pulper:
            self._reserve_inflow(volume)
            yield self.container.put(volume)
            log(f"[{current_time}] Pulper {source_id} Tank {self.id} success to put  {volume}  m³ current level {self.container.level}.")
        else:

            flow_dealy = source.link_flow_delay[self.id]
            expected_level_after_get = source.container.level - volume
            expected_level_after_get = math.floor(expected_level_after_get * 10) / 10.0
            self._reserve_inflow(volume)
            yield source.container.get(volume)

            current_time = self.sim_settings.get_current_time(self.env.now)
            log(f"[{current_time}] Tank {source_id} success to GET {volume}  m³ source current level {source.container.level}.")
            self.tank_recorder.record(source.id, self.id, 'get',
                                      volume,
                                      current_time,
                                      source.maximum_level_volume,
                                      source.minimum_level_volume,
                                      expected_level_after_get,
                                      source.env.now,
                                      source.capacity)
            yield self.env.timeout(flow_dealy)
            current_time = self.sim_settings.get_current_time(self.env.now)
            log(f"[{current_time}] Tank {self.id} plan to put  {volume}  m³ current level {self.container.level}.")
            volume = round(volume, 3)
            yield self.container.put(volume)
            current_time = self.sim_settings.get_current_time(self.env.now)
            log(f"[{current_time}] Tank {self.id} success to put  {volume}  m³ current level {self.container.level}.")
            # add tank recorder
            self.tank_recorder.record(self.id,
                                      source_id, 'put',
                                      volume,
                                      current_time,
                                      self.maximum_level_volume,
                                      self.minimum_level_volume,
                                      level_after,
                                      self.env.now,
                                      self.capacity)
        self._release_inflow(volume)

        self.volume_available_event.succeed()
        self.volume_available_event = self.env.event()


        self.get()
        return


    def get(self):
        self.env.process(self._get_process())

    def _get_process_old(self):
        dt = self.sim_settings.pipe_flow_dt
        while True:
            requested = self.out_flow_rate * dt
            if requested <= 0:
                # No outflow configured, just wait dt to avoid busy loop
                yield self.env.timeout(dt)
                continue

            expected_volume = self.out_flow_rate * dt
            # 计算当前真实可抽量（考虑最低液位）
            level_now = self.container.level
            available_for_out = max(0.0, level_now - self.minimum_level_volume)
            actual_get = min(requested, available_for_out)
            if actual_get <= 1e-9:
                # 已经到或低于最低液位，这一步不出流
                current_time = self.sim_settings.get_current_time(self.env.now)

                yield self.volume_available_event

            current_time = self.sim_settings.get_current_time(self.env.now)
            level_now = self.container.level
            available_for_out = max(0.0, level_now - self.minimum_level_volume)
            actual_get = min(requested, available_for_out)
            log(f"[{current_time}] Tank {self.id} before get {actual_get}  m³ with level {self.container.level}.")
            level_after = self.container.level - actual_get
            yield self.container.get(actual_get)

            free_after = self.container.capacity - self.container.level
            if free_after > 1e-6:

                self.space_available_event.succeed()
                self.space_available_event = self.env.event()

            current_time = self.sim_settings.get_current_time(self.env.now)
            log(f"[{current_time}] Tank {self.id}  succeed to get  {actual_get}  m³ with level {self.container.level}.")
            self.tank_recorder.record(self.id, 'fake','get',
                                      actual_get,
                                      current_time,
                                      self.maximum_level_volume,
                                      self.minimum_level_volume,
                                      level_after,
                                      self.env.now,
                                      self.capacity)
            yield self.env.timeout(dt)

    def _get_process(self):
        dt = self.sim_settings.pipe_flow_dt

        if self.linked_tanks:


            level_now = self.container.level
            available_for_out = max(0.0, level_now - self.minimum_level_volume)
            if available_for_out <= 1e-6:
                # 液位太低，不出流，等上游补浆
                yield self.volume_available_event
            procs = []
            level_now = self.container.level
            available_for_out = max(0.0, level_now - self.minimum_level_volume)
            expected_remain = available_for_out

            current_time = self.sim_settings.get_current_time(self.env.now)
            log(f"[{current_time}] Tank {self.id} linked tanks: {self.linked_tanks}")
            for tank in self.linked_tanks:
                free_capacity = tank.get_plannable_free_capacity()
                if free_capacity <= 1e-6:
                    continue
                flow_rate = self.link_flow_rates[tank.id]
                planned = flow_rate * dt
                volume_to_put = min(planned, free_capacity, expected_remain)
                if volume_to_put <= 1e-6:
                    continue
                current_time = self.sim_settings.get_current_time(self.env.now)
                log(
                    f"[{current_time}] Tank {self.id} plan to get {volume_to_put:.3f} m³ "
                    f"plan to send to tank {tank.id} (level={tank.container.level} free={free_capacity:.3f} m³, pending flow {tank.pending_inflow} {tank.pending_in_flow_times} "
                    f"source tank {self.id} level={self.container.level:.3f} m³)."
                )

                put_to_target_tank = tank.put(self.id, volume_to_put, self)
                expected_remain -= volume_to_put
                procs.append(put_to_target_tank)

            if procs:
                # 有实际排浆动作 → 等这一“轮”所有 put 完成
                yield self.env.all_of(procs)


        else:

            while True:
                requested = self.out_flow_rate * dt
                if requested <= 0:
                    # No outflow configured, just wait dt to avoid busy loop
                    yield self.env.timeout(dt)
                    continue

                expected_volume = self.out_flow_rate * dt
                # 计算当前真实可抽量（考虑最低液位）
                level_now = self.container.level
                available_for_out = max(0.0, level_now - self.minimum_level_volume)
                actual_get = min(requested, available_for_out)
                if actual_get <= 1e-9:
                    # 已经到或低于最低液位，这一步不出流
                    current_time = self.sim_settings.get_current_time(self.env.now)

                    yield self.volume_available_event

                current_time = self.sim_settings.get_current_time(self.env.now)
                level_now = self.container.level
                available_for_out = max(0.0, level_now - self.minimum_level_volume)
                actual_get = min(requested, available_for_out)
                log(f"[{current_time}] Tank {self.id} before get {actual_get}  m³ with level {self.container.level}.")
                level_after = self.container.level - actual_get
                yield self.container.get(actual_get)

                free_after = self.container.capacity - self.container.level
                if free_after > 1e-6:

                    self.space_available_event.succeed()
                    self.space_available_event = self.env.event()

                current_time = self.sim_settings.get_current_time(self.env.now)
                log(f"[{current_time}] Tank {self.id}  succeed to get  {actual_get}  m³ with level {self.container.level}.")
                self.tank_recorder.record(self.id, 'fake','get',
                                          actual_get,
                                          current_time,
                                          self.maximum_level_volume,
                                          self.minimum_level_volume,
                                          level_after,
                                          self.env.now,
                                          self.capacity)
                yield self.env.timeout(dt)

    def init_process(self):
        pass
        #self.get()

    def __str__(self):
        return (f"Tank(id={self.id}, capacity={self.capacity} m³, upper_level_volume={self.maximum_level_volume} m³, lower_level_volume={self.minimum_level_volume} m³, "
                f"current_volume={self.container.level} m³)")

    def __repr__(self):
        return self.__str__()

    def set_recorder(self, tank_recorder: TankRecorder):
        self.tank_recorder = tank_recorder

    def get_plannable_free_capacity(self) -> float:
        free = self.container.capacity - self.container.level - self.pending_inflow
        # 消掉 5 - 3.9000000000000004 这种尾巴
        if abs(free) < 1e-9:
            free = 0.0
        return max(0.0, free)

    def _reserve_inflow(self, volume: float):
        current_time = self.sim_settings.get_current_time(self.env.now)
        self.pending_in_flow_times.append(current_time)
        log(f"[{current_time}] Tank {self.id} reserve {volume} with {self.pending_inflow} {self.pending_in_flow_times}.")
        self.pending_inflow += volume



    def _release_inflow(self, volume: float):
        current_time = self.sim_settings.get_current_time(self.env.now)
        log(f"[{current_time}] Tank {self.id} release {volume} with {self.pending_inflow}.")
        self.pending_inflow = max(0.0, self.pending_inflow - volume)
        self.pending_in_flow_times=self.pending_in_flow_times[1:]



class TankManager:
    def __init__(self, tanks: List[Tank]):
        """
        Manage a group of Tank instances.

        :param tanks: List of Tank objects
        """
        self.tanks = tanks
        self.env = tanks[0].env
        self.sim_settings = tanks[0].sim_settings
        # add tank recorder
        self.tank_recorder = TankRecorder()
        for tank in tanks:
            tank.set_recorder(self.tank_recorder)

    def init_process(self):
        """
        Start the get process for all managed tanks.
        """
        for tank in self.tanks:
            #continue
            tank.init_process()

        self.env.process(self.monitor())
    def monitor(self):
        """
        Monitor tank level every (pipe_flow_dt + 0.1) seconds.
        If dt = 1.0 -> monitor at 0.1, 1.1, 2.1, 3.1 ...
        """
        dt = self.sim_settings.pipe_flow_dt
        offset = 0.1
        yield self.env.timeout(15*60)
        # wait offset from time 0
        yield self.env.timeout(offset)

        while True:
            current_time = self.sim_settings.get_current_time(self.env.now)

            for tank in self.tanks:
                level = tank.container.level
                log(f"[{current_time}] LEVEL MONITOR | Tank {tank.id}: {level:.3f} m³")

                # optionally record into recorder
                self.tank_recorder.record(
                    tank_id=tank.id,
                    source_id="monitor",
                    action="monitor",
                    volume=0.0,
                    timestamp=current_time,
                    max_volume=tank.maximum_level_volume,
                    min_volume=tank.minimum_level_volume,
                    current_level=level,
                    sim_time=self.env.now,
                    capacity=tank.capacity,
                )
                x=3

            # wait next cycle
            yield self.env.timeout(dt)
    def get_tank_by_id(self, tank_id):
        """
        Retrieve a tank by its device ID.

        :param tank_id: str, the device ID of the tank
        :return: Tank object or None
        """
        for tank in self.tanks:
            if tank.id == tank_id:
                return tank
        return None

    def __str__(self):
        tank_list = "\n".join([str(tank) for tank in self.tanks])
        return f"TankManager managing tanks:\n{tank_list}"

    def __repr__(self):
        return self.__str__()
