from commons import TankConfig, LevelThreshold
from sim_settings import SimSetting
import simpy
from logger import log


class Tank:
    """
    Event-driven Tank model with inflow and continuous outflow.

    - NO simpy.Container
    - State: self.volume (m³)
    - Limits: minimum_level_volume, maximum_level_volume

    Inflow:
        tank.put(volume)
        - If tank is FULL (volume >= maximum_level_volume): block upstream until space exists
        - Else: accept as much as fits up to maximum_level_volume
                overflow (extra) is logged and discarded

    Outflow (background):
        - TankManager.init_process() starts tank.get_process()
        - Each step tries to remove out_flow_rate * dt
        - If that would violate minimum_level_volume, the process blocks
          until enough volume is available (via an event signalled by put()).
    """

    def __init__(self, sim_settings: SimSetting, config: TankConfig, env: simpy.Environment):
        self.config = config
        self.id = config.device_id
        self.env = env
        self.sim_settings = sim_settings

        # Physical properties
        self.capacity = config.capacity          # m³ (physical tank)
        self.in_flow_rate = config.in_float_rate # m³/s
        self.out_flow_rate = config.out_float_rate  # m³/s

        # Thresholds from LevelThreshold
        self.tank_position = config.tank_position
        self.machine_count = config.machine_count
        self.level_range = LevelThreshold.get_range(self.machine_count, self.tank_position)

        # Business limits in m³
        self.minimum_level_volume = self.level_range.lower * self.capacity
        self.maximum_level_volume = self.level_range.upper * self.capacity

        # Actual state
        self.volume = float(config.init_volume)

        # Events for blocking behavior
        self.space_available_event = None       # upstream waits here when tank is FULL
        self.volume_available_event = None      # outflow loop waits here when tank too low

    # ----------------------------------------------------------------------
    # Inflow: upstream calls this
    # ----------------------------------------------------------------------
    def put(self, volume: float):
        """
        Public API: start a process to put `volume` m³ into the tank.
        Caller typically: yield tank.put(volume)
        """
        return self.env.process(self._put_process(volume))

    def _put_process(self, volume: float):
        """
        Inflow semantics:
        - If tank is FULL (volume >= max working level) -> block until some space is made
        - Else:
            * available_capacity = max_level - volume
            * actual_put = min(volume, available_capacity)
            * overflow = volume - actual_put
            * model flow time via actual_put / in_flow_rate
        """
        dt = self.sim_settings.pipe_flow_dt
        current_time = self.sim_settings.get_current_time(self.env.now)
        log(f"[{current_time}] Tank {self.id}: request PUT {volume:.3f} m³ (current={self.volume:.3f} m³), max={self.maximum_level_volume:.3f}.")

        # 1) If tank is truly full, block until there is some free space
        while self.volume >= self.maximum_level_volume:
            current_time = self.sim_settings.get_current_time(self.env.now)
            log(
                f"[{current_time}] Tank {self.id} is FULL "
                f"(current={self.volume:.3f}, max={self.maximum_level_volume:.3f}). "
                "Upstream WAITING..."
            )

            if self.space_available_event is None or self.space_available_event.triggered:
                self.space_available_event = self.env.event()

            # Wait until outflow loop frees some space
            yield self.space_available_event

        # 2) Tank is not full: accept as much as possible, cut off extra
        available_capacity = self.maximum_level_volume - self.volume
        actual_put = min(volume, available_capacity)
        overflow = volume - actual_put

        # Optional: model inflow time
        if self.in_flow_rate > 0 and actual_put > 0:
            flow_time = actual_put / self.in_flow_rate

        yield self.env.timeout(dt)

        self.volume += actual_put

        current_time = self.sim_settings.get_current_time(self.env.now)
        log(
            f"[{current_time}] Tank {self.id}: PUT accepted={actual_put:.3f} m³ "
            f"(overflow={overflow:.3f} m³), level={self.volume:.3f} m³, max={self.maximum_level_volume:.3f}."
        )

        if overflow > 0:
            log(
                f"[{current_time}] Tank {self.id} is FULL overflow occured "
                f"(current={self.volume:.3f}, max={self.maximum_level_volume:.3f}). "
                "Upstream WAITING..."
            )
            if self.space_available_event is None or self.space_available_event.triggered:
                self.space_available_event = self.env.event()

            # Wait until outflow loop frees some space
            yield self.space_available_event

        # 3) After inflow, wake any downstream / outflow loop waiting for volume
        if self.volume_available_event is not None and not self.volume_available_event.triggered:
            self.volume_available_event.succeed()
            self.volume_available_event = None

    # ----------------------------------------------------------------------
    # Continuous outflow loop: started by TankManager
    # ----------------------------------------------------------------------
    def get_process(self):
        """
        Continuous outflow loop, to be started once by TankManager.

        - Uses sim_settings.pipe_flow_dt as time step for outflow.
        - Each step tries to remove out_flow_rate * dt, respecting minimum_level_volume.
        - If not enough volume, it waits on volume_available_event until inflow happens.
        """
        dt = self.sim_settings.pipe_flow_dt

        while True:
            requested = self.out_flow_rate * dt
            if requested <= 0:
                # If no outflow configured, just sleep to avoid busy loop
                yield self.env.timeout(dt)
                continue

            # If taking this requested amount would violate lower bound, wait
            while self.volume <= self.minimum_level_volume:
                current_time = self.sim_settings.get_current_time(self.env.now)
                log(
                    f"[{current_time}] Tank {self.id} at/below MIN for outflow step "
                    f"(current={self.volume:.3f}, min={self.minimum_level_volume:.3f}). "
                    "Outflow WAITING for volume..."
                )

                if self.volume_available_event is None or self.volume_available_event.triggered:
                    self.volume_available_event = self.env.event()

                # Wait until inflow adds enough volume and triggers this event
                yield self.volume_available_event


            # 计算这一步最大可出量（考虑业务下限）
            available_for_out = max(0.0, self.volume - self.minimum_level_volume)
            actual_get = min(requested, available_for_out)

            self.volume -= actual_get

            current_time = self.sim_settings.get_current_time(self.env.now)
            log(
                f"[{current_time}] Tank {self.id}: GET {actual_get:.3f} m³ in dt={dt}s, "
                f"level={self.volume:.3f} m³."
            )

            # After outflow, if someone upstream is waiting for free space, wake them
            if self.space_available_event is not None and not self.space_available_event.triggered:
                self.space_available_event.succeed()
                self.space_available_event = None
            # Now we have enough volume to take requested amount
            # Model the dt time step
            yield self.env.timeout(dt)

    def init_process(self):
        """
        Backwards-compatible entry: start the continuous get_process loop.
        This is called by TankManager.init_process().
        """
        pass
        #self.env.process(self.get_process())

    # ----------------------------------------------------------------------
    # Representation
    # ----------------------------------------------------------------------
    def __str__(self):
        return (
            f"Tank(id={self.id}, "
            f"capacity={self.capacity} m³, "
            f"upper_level_volume={self.maximum_level_volume:.3f} m³, "
            f"lower_level_volume={self.minimum_level_volume:.3f} m³, "
            f"current_volume={self.volume:.3f} m³)"
        )

    def __repr__(self):
        return self.__str__()


class TankManager:
    """
    Manages a list of Tank instances.
    For your current architecture, its main role is to start
    each tank's continuous outflow loop.
    """

    def __init__(self, tanks):
        self.tanks = tanks

    def init_process(self):
        """
        Start the continuous get_process loop for all tanks.
        """
        for tank in self.tanks:
            tank.init_process()

    def get_tank_by_id(self, tank_id):
        for tank in self.tanks:
            if tank.id == tank_id:
                return tank
        return None

    def __str__(self):
        tank_list = "\n".join([str(tank) for tank in self.tanks])
        return f"TankManager managing tanks:\n{tank_list}"

    def __repr__(self):
        return self.__str__()
