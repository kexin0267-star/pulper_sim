# weijia_sim/sim_factory/put_get_device.py
from __future__ import annotations

from abc import ABC, abstractmethod
from typing import Optional, Any
import simpy

from weijia_sim.sim_factory.break_gate import BreakGate


class PutGetDevice(ABC):
    """
    统一的“可收料/可出料”接口：OuterRack / RotatingRack / Conveyor 都继承它。

    约定：
    - can_put(): 当前是否能接收一个 item（不阻塞检查）
    - put(item): 返回 simpy Event；外部用法：yield dev.put(item)
    - can_get(): 当前是否有 item 可取（不阻塞检查）
    - get(): 返回 simpy Event；外部用法：item = yield dev.get()

    注意：put/get 的语义是“设备端口层面的收/出”，并不强行绑定你的物理含义（比如 Conveyor 的 get 是从 discharge_pos 取）。
    """

    def __init__(self, env: simpy.Environment, id: str, break_gate: Optional[BreakGate] = None):
        self.env = env
        self.id = id
        self.running: bool = True
        self._gate: BreakGate = break_gate or BreakGate([])


    # ---- put ----
    @abstractmethod
    def can_put(self,*args, **kwargs) -> bool:
        ...

    @abstractmethod
    def put(self, *args, **kwargs):
        """return simpy.Event"""
        ...

    # ---- get ----
    @abstractmethod
    def can_get(self,*args, **kwargs) -> bool:
        ...

    @abstractmethod
    def get(self,*args, **kwargs):
        """return simpy.Event (yields an item)"""
        ...

    # ---- optional helpers (non-blocking) ----
    def try_put(self, item: Any) -> bool:
        if not self.can_put():
            return False
        # fire-and-forget put as a process; caller can also choose to yield dev.put(item)
        self.env.process(self.put(item))
        return True

    def try_get(self) -> Optional[Any]:
        if not self.can_get():
            return None
        # 同步拿不合 simpy；这里给一个“启动 process 并返回 None”的版本意义不大
        # 所以默认不实现同步 try_get，避免误用
        raise NotImplementedError("Use: item = yield dev.get()")

    def is_working(self) -> bool:
        return self.running and self._gate.is_open(float(self.env.now))

    def in_break(self) -> bool:
        return not self._gate.is_open(float(self.env.now))

    def stop(self):
        self.running = False

    def start(self):
        self.running = True