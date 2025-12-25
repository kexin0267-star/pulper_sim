from __future__ import annotations

from weijia_sim.sim_factory.put_get_device import PutGetDevice
from typing import Any, Optional, Callable

import simpy

from weijia_sim.common.upper_lower_bound_store import UpperLowerBoundStore
from weijia_sim.common.data_config import OuterRackConfig, Item
from weijia_sim.sim_factory.break_gate import BreakGate

class OuterRack(PutGetDevice):
    """
    外纸架（单 Store + lower 派生模型）
    - upper_store: 存 paper items
    - lower_level: 派生变量 = total_slots - upper_level

    不变量：
      upper_level + lower_level == total_slots

    约束：
      put 受 upper_max(capacity) 限制
      get 受 upper_min(min-level) 限制
      lower 的范围自动镜像：
         lower ∈ [total-upper_max, total-upper_min]
    """

    def __init__(self, env: simpy.Environment, cfg: OuterRackConfig):
        super().__init__(env=env, id=cfg.id)
        self.cfg = cfg
        self.store = UpperLowerBoundStore(
            env,
            total_slots=cfg.total_slots,
            upper_min=cfg.upper_min,
            upper_cap=cfg.upper_cap,
        )
        self._gate = BreakGate(cfg.break_windows)
        self.lower_min = cfg.total_slots - cfg.upper_cap
        self.lower_max = cfg.total_slots - cfg.upper_min
        self._init_tokens(cfg.init_upper)

    # ---------- basic properties ----------
    @property
    def upper_level(self) -> int:
        return self.store.upper_level

    @property
    def upper_min(self) -> int:
        return self.cfg.upper_min

    @property
    def lower_level(self) -> int:
        return self.store.lower_level

    # ---------- init ----------
    def _init_tokens(self, init_upper: int) -> None:
        if not (self.cfg.upper_min <= init_upper <= self.cfg.upper_cap):
            raise ValueError(
                f"init_upper={init_upper} must be within "
                f"[{self.cfg.upper_min}, {self.cfg.upper_cap}]"
            )

        # 原型：直接塞 items
        self.store.items.clear()
        for i in range(init_upper):
            self.store.items.append(Item(id=f"init_paper_roll_{i}", payload={'created_at': self.env.now}))

        # 派生检查
        assert self.upper_level + self.lower_level == self.cfg.total_slots
        assert self.cfg.upper_min <= self.upper_level <= self.store.capacity
        assert self.lower_min <= self.lower_level <= self.lower_max

    # ---------- unified interface ----------
    def can_put(self) -> bool:
        # 只判断 capacity gate（UpperLowerBoundStore.put 自己也会 gate）
        return self.upper_level < self.store.capacity


    def can_get(self) -> bool:
        # 只要高于 upper_min，就允许取
        return self.upper_level > self.cfg.upper_min


    # ---------- physics actions ----------

    def put(self, paper: Any):
        """
        对外接口：返回一个 Event，内部用 env.process 包装 _put 协程。
        用法：yield rack.put(paper)
        """
        return self.env.process(self._put(paper))

    def _put(self, item: Item):
        """
        左侧折叠机放入新纸条（单 store）：
          - 直接 upper.put(paper)
          - lower_level 自动减少（派生）
        """
        yield self.store.put(item)

        # invariants
        assert self.upper_level + self.lower_level == self.cfg.total_slots
        assert self.upper_level <= self.store.capacity
        assert self.lower_min <= self.lower_level <= self.lower_max

    def get(self, *, select: Optional[Callable[[list], Any]] = None):
        """
        对外接口：返回一个 Event，内部用 env.process 包装 _get 协程。
        用法：paper = yield rack.get()
        """
        return self.env.process(self._get(select=select))

    def _get(self, *, select: Optional[Callable[[list], Any]] = None):
        """
        右侧抽纸（单 store）：
          - 直接 upper.get(select)
          - min-level gate 保证不会抽到 < upper_min
          - lower_level 自动增加（派生）
        """
        paper = yield self.store.get(select=select)

        # invariants
        assert self.upper_level + self.lower_level == self.cfg.total_slots
        assert self.cfg.upper_min <= self.upper_level <= self.store.capacity
        assert self.lower_min <= self.lower_level <= self.lower_max

        return paper

    # ---------- debug helper ----------
    def snapshot(self) -> dict:
        assert self.upper_level + self.lower_level == self.cfg.total_slots
        assert self.cfg.upper_min <= self.upper_level <= self.store.capacity
        assert self.lower_min <= self.lower_level <= self.lower_max
        N = 10
        item_ids_head = [it.id for it in self.store.items[:N]]
        stall = (
            self.upper_level == self.store.capacity
            or self.lower_level == self.lower_max
        )
        return {
            "upper_level": self.upper_level,
            "lower_level": self.lower_level,
            "total": self.upper_level + self.lower_level,
            "upper_min": self.cfg.upper_min,
            "upper_cap": self.store.capacity,
            "items_head": item_ids_head,
            "stall": stall,
        }
