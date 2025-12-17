from typing import List
from .commons import TankParams, TankRecorder, DeviceType, to_decimal, ZERO, TankPosition
from .device_info import TankID
from .sim_settings import SimSetting
import simpy
from decimal import Decimal
from .logger import log
from .fluid_container import FluidContainer, FluidContainerManager
from .custom_container import MinLevelContainer

class Tank(FluidContainer):
    def __init__(self, sim_settings: SimSetting,
                 config: TankParams,
                 env: simpy.Environment = None,
                 linked_tanks: List["Tank"] | None = None):
        # 先让父类管理 id & capacity
        super().__init__(device_id=config.device_id.value,
        capacity=config.capacity, 
        sim_settings=sim_settings,
        device_type=DeviceType.Tank)

        self.config = config
        self.id: TankID = config.device_id
        self.capacity: Decimal = config.capacity
        self.env = env

        self.in_flow_rate = config.in_flow_rate
        self.out_flow_rate = config.out_flow_rate
        self.tank_position: TankPosition = config.position
        self.minimum_level_volume = config.min_level * self.capacity
        self.maximum_level_volume = config.max_level * self.capacity
        self.container = MinLevelContainer(env,
                                           capacity=self.maximum_level_volume,
                                           init=config.init_volume,
                                           min_level=self.minimum_level_volume,
                                           pending_inflow = to_decimal(ZERO),
                                           use_pending=True,
                                           id = self.id.value)

        # how much volume has been "reserved" by in-flight put() operations
        self.pending_inflow: Decimal = to_decimal(0.0)
        self.pending_in_flow_times = []

        self.linked_tanks: List["Tank"] = linked_tanks or []

        # ⭐ event: pulper can wait on this when tank is full
        self.space_available_event = self.env.event()
        # ⭐ event: tank get wait on this when tank is empty
        self.volume_available_event = self.env.event()

    def set_linked_container(self, linked_tanks: List["Tank"]):
        """Set / update downstream linked tanks (e.g. mo_qian -> mo_hou)."""
        self.linked_tanks = linked_tanks or []

    def  set_linked_container_info(self,  value:dict):
        self.linked_tank_link_info = value

    def put(self, source_id, volume: Decimal, source:'FluidContainer' = None):
        """
        Public API: start a process to put `volume` m³ into the tank.
        Caller typically: yield tank.put(volume)
        """
        self.container.reserve_inflow(volume)
        return self.env.process(self._put_process(source_id=source_id, volume=volume, source=source))

    def _put_process(self, source_id, volume: Decimal, source: 'FluidContainer'):


        flow_dealy = source.linked_tank_link_info[self.id]['flow_delay']
        expected_level_after_get = source.container.level - volume

        yield source.container.get(volume)

        source_time = self.sim_settings.get_current_time(self.env.now)
        #log(f"[{current_time}] Tank {source_id} success to GET {volume}  m³ source current level {source.container.level}.")
        if self.tank_recorder.record_put_get:
            self.tank_recorder.record(source.id, self.id, 'get',
                                      volume,
                                      source_time,
                                      source.container.capacity,
                                      source.container.min_level,
                                      expected_level_after_get,
                                      source.env.now,
                                      source.capacity)
        yield self.env.timeout(flow_dealy)
        current_time = self.sim_settings.get_current_time(self.env.now)
        log(f"[{current_time}] Tank {self.id} plan to put  {volume}  m³ current level {self.container.level} from {source_id} {source_time} .")
        level_after = self.container.level + volume
        yield self.container.put(volume)
        current_time = self.sim_settings.get_current_time(self.env.now)
        #log(f"[{current_time}] Tank {self.id} success to put  {volume}  m³ current level {self.container.level}.")
        # add tank recorder
        if self.tank_recorder.record_put_get:
            self.tank_recorder.record(self.id,
                                      source_id, 'put',
                                      volume,
                                      current_time,
                                      self.container.capacity,
                                      self.container.min_level,
                                      level_after,
                                      self.env.now,
                                      self.capacity)


        self.volume_available_event.succeed()
        self.volume_available_event = self.env.event()

        return



    def _put_process_pulper_no_container(self, source_id, volume: Decimal, source: 'FluidContainer'):
        if source.device_type == DeviceType.Pulper:
            flow_dealy = source.link_flow_delay[self.id]

            yield self.env.timeout(flow_dealy)
            current_time = self.sim_settings.get_current_time(self.env.now)

            log(f'[{current_time}] Pulper {source_id} start put to tank {self.id} with volume {volume} m³ with level {self.container.level} and pending {self.container.pending_inflow}.')
            level_after = self.container.level + volume
            yield self.container.put(volume)
            current_time = self.sim_settings.get_current_time(self.env.now)

            log(f"[{current_time}] Pulper {source_id} Tank {self.id} success to put  {volume}  m³ current level {self.container.level},"
                f"with pending {self.container.pending_inflow} {self.container.pending_in_flow_times}.")
        else:

            flow_dealy = source.link_flow_delay[self.id]
            expected_level_after_get = source.container.level - volume

            yield source.container.get(volume)

            current_time = self.sim_settings.get_current_time(self.env.now)
            log(f"[{current_time}] Tank {source_id} success to GET {volume}  m³ source current level {source.container.level}.")
            if self.tank_recorder.record_put_get:
                self.tank_recorder.record(source.id, self.id, 'get',
                                          volume,
                                          current_time,
                                          source.container.capacity,
                                          source.container.min_level,
                                          expected_level_after_get,
                                          source.env.now,
                                          source.capacity)
            yield self.env.timeout(flow_dealy)
            current_time = self.sim_settings.get_current_time(self.env.now)
            log(f"[{current_time}] Tank {self.id} plan to put  {volume}  m³ current level {self.container.level}.")
            level_after = self.container.level + volume
            yield self.container.put(volume)
            current_time = self.sim_settings.get_current_time(self.env.now)
            log(f"[{current_time}] Tank {self.id} success to put  {volume}  m³ current level {self.container.level}.")
        # add tank recorder
        if self.tank_recorder.record_put_get:
            self.tank_recorder.record(self.id,
                                      source_id, 'put',
                                      volume,
                                      current_time,
                                      self.container.capacity,
                                      self.container.min_level,
                                      level_after,
                                      self.env.now,
                                      self.capacity)


        self.volume_available_event.succeed()
        self.volume_available_event = self.env.event()

        return


    def get(self):
        self.env.process(self._get_process_while_loop())

    def _get_process_while_loop(self):
        dt = self.sim_settings.pipe_flow_dt
        if self.linked_tanks:
            while True:
                level_now = self.container.level
                available_for_out = max(ZERO, level_now - self.minimum_level_volume)
                available_for_out = to_decimal(available_for_out)
                if available_for_out == ZERO:
                    # 液位太低，不出流，等上游补浆
                    yield self.volume_available_event
                    continue
                procs = []
                current_time = self.sim_settings.get_current_time(self.env.now)
                log(f"[{current_time}] Tank {self.id} linked tanks: {self.linked_tanks}")
                expected_remain = available_for_out
                for tank in self.linked_tanks:
                    if expected_remain == ZERO:
                        break

                    free_capacity = tank.get_plannable_free_capacity()
                    if free_capacity == ZERO:
                        continue # ignore this tank
                    link_info = self.linked_tank_link_info[tank.id.value]
                    flow_rate = to_decimal(link_info['flow_rate'])
                    if flow_rate == ZERO:
                        continue # ignore this tank
                    planned = to_decimal(flow_rate * to_decimal(dt))
                    volume_to_put = min(planned, free_capacity, expected_remain)
                    if volume_to_put == ZERO:
                        continue # ignore this tank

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
                x = 3

    def _get_process_pulper_driven(self):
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
                    f"plan to send to tank {tank.id} (level={tank.container.level} free={free_capacity:.3f} m³, pending flow {tank.pending_inflow} {tank.container.pending_in_flow_times} "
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

        self.env.process(self._delayed_get_start())

    def _delayed_get_start(self):
        """
        Wait until start_link_time, then start the continuous get loop.
        """
        yield self.env.timeout(self.sim_settings.start_default_link_offfset)
        self.get()

    def __str__(self):
        return (f"Tank(id={self.id}, capacity={self.capacity} m³, upper_level_volume={self.maximum_level_volume} m³, lower_level_volume={self.minimum_level_volume} m³, "
                f"current_volume={self.container.level} m³)")

    def __repr__(self):
        return self.__str__()

    def set_recorder(self, tank_recorder: TankRecorder):
        self.tank_recorder = tank_recorder

    def get_plannable_free_capacity(self) -> Decimal:

        free = self.container.capacity - self.container.level - self.container.pending_inflow
        assert isinstance(free, Decimal)
        return free

    def get_monitor_state(self):
        """
        For FluidContainerManager.monitor()
        """
        level = self.container.level
        max_volume = self.maximum_level_volume
        min_volume = self.minimum_level_volume
        return level, max_volume, min_volume


class TankManager(FluidContainerManager):
    def __init__(self, tanks: List[Tank]):
        """
        Manage a group of Tank instances.

        :param tanks: List of Tank objects
        """
        # super() will also create TankRecorder and attach to each tank
        env = tanks[0].env
        sim_settings = tanks[0].sim_settings

        super().__init__(env=env,
                         sim_settings=sim_settings,
                         fluid_instances=tanks)

        # add tank recorder
        #self.tank_recorder = TankRecorder()
        #for tank in tanks:
        #    tank.set_recorder(self.tank_recorder)

    def init_process(self):
        """
        Start the get process for all managed tanks.
        """
        for tank in self.fluid_instances:
            #continue
            tank.init_process()

        self.env.process(self.monitor())

    def get_tank_by_id(self, tank_id):
        """
        Retrieve a tank by its device ID.

        :param tank_id: str, the device ID of the tank
        :return: Tank object or None
        """
        for tank in self.fluid_instances:
            if tank.id == tank_id:
                return tank
        return None

    def __str__(self):
        tank_list = "\n".join([str(tank) for tank in self.fluid_instances])
        return f"TankManager managing tanks:\n{tank_list}"

    def __repr__(self):
        return self.__str__()
