from commons import TankConfig
class Tank:
    def __init__(self, config: TankConfig):
        self.config = config
        self.id = config.device_id
        self.capacity = config.capacity

    def __str__(self):
        return f"Tank(id={self.id}, capacity={self.capacity} m³)"

    def __repr__(self):
        return self.__str__()

