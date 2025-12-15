import datetime

import simpy
from simpy.resources.container import Container, ContainerGet,ContainerPut
from typing import Optional
from decimal import Decimal

from IndusSim.common.paths import today_start
from .commons import to_decimal, LEVEL_QUANT
from .logger import log
from IndusSim.sim_factory.sim_time import SimTime


class MinLevelContainer(Container):
    def __init__(self,
                 env,
                 capacity: Decimal=Decimal('Infinity'),
                 init: Decimal=Decimal(0.0),
                 min_level: Decimal=Decimal(0.0),
                 pending_inflow: Decimal=Decimal(0.0),
                 use_pending: bool = False,
                 id:str = ''):
        capacity = to_decimal(capacity)
        init = to_decimal(init)
        min_level = to_decimal(min_level)

        super().__init__(env, capacity=capacity, init=init)
        self.id = id
        self.min_level = min_level
        self.pending_inflow = pending_inflow
        self.pending_in_flow_times = []
        self.use_pending = use_pending

        # 统一量化
        self._level = self._level.quantize(LEVEL_QUANT)
        self.min_level = self.min_level.quantize(LEVEL_QUANT)

        # Infinity 不能 quantize，要跳过
        if self._capacity != Decimal("Infinity"):
            self._capacity = self._capacity.quantize(LEVEL_QUANT)
    # 对外接口：仍然可以传 float / int
    def put(self, amount):
        amount = to_decimal(amount)
        return super().put(amount)

    def get(self, amount):
        amount = to_decimal(amount)
        return super().get(amount)

    def reserve_inflow(self, amount):
        amount = to_decimal(amount)
        self.pending_inflow += amount
        self.pending_in_flow_times.append(self._env.now)

    def release_inflow(self, amount):
        amount = to_decimal(amount)
        self.pending_inflow -= amount
        self.pending_in_flow_times = self.pending_in_flow_times[1:]

    # 核心：用 Decimal 做下限判断
    def _do_put(self, event: ContainerPut) -> Optional[bool]:
        if self._capacity - self._level >= event.amount:
            self._level += event.amount
            self._level = self._level.quantize(LEVEL_QUANT)
            if self.use_pending:
                self.release_inflow(event.amount)
            current_time = SimTime(today_start + datetime.timedelta(seconds=self._env.now))
            log(f'{[current_time]} {self.id} put {event.amount}, new level: {self._level}')
            event.succeed()
            return True
        else:
            return None
    def _do_get(self, event: ContainerGet) -> Optional[bool]:
        new_level = self._level - event.amount

        if new_level >= self.min_level:
            self._level = new_level
            # 如果你希望 level 永远是“干净的几位小数”，可以在这里 round / quantize 一下
            # 比如：self._level = self._level.quantize(Decimal('0.0001'))
            self._level = self._level.quantize(LEVEL_QUANT)
            current_time = SimTime(today_start + datetime.timedelta(seconds=self._env.now))
            log(f'{[current_time]} {self.id} get {event.amount}, new level: {self._level}')
            event.succeed()
            return True
        else:
            # 不满足条件，让事件继续等待
            return None
if __name__ == "__main__":
    env = simpy.Environment()
    tank = MinLevelContainer(env, init=10.000001, min_level=3)

    def consumer():
        print("Try get 5")
        yield tank.get(1.3)
        print("Success, new level:", tank.level)

    env.process(consumer())
    env.run()

    from decimal import Decimal

    print(0.1 + 0.2)                  # 0.30000000000000004 (float)
    print(Decimal("0.1") + Decimal("0.2"))  # 0.3 (Decimal)