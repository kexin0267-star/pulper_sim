from commons import TankConfig
import simpy
class Tank:
    def __init__(self, config: TankConfig, env: simpy.Environment = None):
        self.config = config
        self.id = config.device_id
        self.capacity = config.capacity
        self.env = env
        self.container = simpy.Container(env, capacity=self.capacity, init=config.init_volume)

    def __str__(self):
        return f"Tank(id={self.id}, capacity={self.container.capacity} m³, init_volume={self.container.level} m³)"

    def __repr__(self):
        return self.__str__()

