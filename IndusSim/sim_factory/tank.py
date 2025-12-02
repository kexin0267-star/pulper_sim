from commons import TankConfig, LevelThreshold
from sim_settings import SimSetting
import simpy
from logger import log
class Tank:
    def __init__(self, sim_settings: SimSetting, config: TankConfig, env: simpy.Environment = None):
        self.config = config
        self.id = config.device_id
        self.capacity = config.capacity
        self.env = env

        self.in_flow_rate = config.in_float_rate
        self.out_flow_rate = config.out_float_rate
        self.sim_settings = sim_settings
        self.tank_position = config.tank_position
        self.machine_count = config.machine_count
        self.level_range = LevelThreshold.get_range(self.machine_count, self.tank_position)

        self.minimum_level_volume = self.level_range.lower * self.capacity
        self.maximum_level_volume = self.level_range.upper * self.capacity
        self.container = simpy.Container(env, capacity=self.maximum_level_volume, init=config.init_volume)

    def put(self, volume: float):
        """
        Public API: start a process to put `volume` m³ into the tank.
        Caller typically: yield tank.put(volume)
        """
        return self.env.process(self._put_process(volume))

    def _put_process(self, volume: float):
        dt = self.sim_settings.pipe_flow_dt
        current_time = self.sim_settings.get_current_time(self.env.now)
        log(f'[{current_time}] start put to tank {self.id} with volume {volume} m³ in {self.sim_settings.pipe_flow_dt}s.')
        yield self.env.timeout(dt)
        yield self.container.put(volume)

        current_time = self.sim_settings.get_current_time(self.env.now)
        log(f"[{current_time}] Tank {self.id} success to put {volume}  m³ with level {self.container.level}.")
        return

    def get_process(self):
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

                yield self.env.timeout(dt)
                continue
            current_time = self.sim_settings.get_current_time(self.env.now)
            log(f"[{current_time}] Tank {self.id} request {expected_volume}  m³ with level {self.container.level}.")



            yield self.container.get(actual_get)
            current_time = self.sim_settings.get_current_time(self.env.now)
            log(f"[{current_time}] Tank {self.id}  get  {actual_get}  m³ with level {self.container.level}.")
            yield self.env.timeout(dt)

    def init_process(self):
        pass
        self.env.process(self.get_process())

    def __str__(self):
        return f"Tank(id={self.id}, capacity={self.capacity} m³, upper_level_volume={self.maximum_level_volume} m³, lower_level_volume={self.minimum_level_volume} m³, init_volume={self.container.level} m³)"

    def __repr__(self):
        return self.__str__()

class TankManager:
    def __init__(self, tanks):
        """
        Manage a group of Tank instances.

        :param tanks: List of Tank objects
        """
        self.tanks = tanks

    def init_process(self):
        """
        Start the get process for all managed tanks.
        """
        for tank in self.tanks:
            tank.init_process()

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
