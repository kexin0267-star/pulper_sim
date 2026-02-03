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

        params = cfg.params or {}
        self.explode_rows = bool(params.get("explode_rows", True))
        self.batch_size = params.get("batch_size", 3)
        self._init_tokens(cfg.init_upper)

        self.fill_ratio_history: list[dict]  = []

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
            self.store.items.append(Item(id=f"{self.id}_{i}", payload={f'put_to_{self.id}': self.env.now, 'parent_roll':f'{self.id}_{i}'}))

        # 派生检查
        assert self.upper_level + self.lower_level == self.cfg.total_slots
        assert self.cfg.upper_min <= self.upper_level <= self.store.capacity
        assert self.lower_min <= self.lower_level <= self.lower_max

    # ---------- unified interface ----------
    def can_put(self) -> bool:

        return self.upper_level < self.store.capacity


    def congestion_ratio(self) -> float:
        cap = self.store.capacity
        upper = float(self.upper_level)
        r = upper / cap
        assert r <= 1.0
        return r

    def cal_full(self, action = ''):
        t = round(float(self.env.now), 2)
        upper = self.upper_level
        cap = self.store.capacity

        note = 'NORMAL'
        if upper == cap:
            note = 'FULL'
        if upper == self.cfg.upper_min:
            note = 'MIN_LEVEL'

        self.fill_ratio_history.append({
            "time": t,
            "action": action,
            "upper_level": upper,
            "upper_cap": cap,
            "fill_ratio": (upper - self.upper_min)/ (cap - self.upper_min),
            "status": note,
        })

    def can_get(self) -> bool:
        return self.upper_level > self.cfg.upper_min


    # ---------- physics actions ----------

    def put(self, item: Item) -> None:
        """
        Synchronous put (to support being downstream of Conveyor).
        Usage: rack.put(item)  # no yield
        """
        if not self.can_put():
            raise ValueError(f"OuterRack '{self.id}' cannot put now (full/break).")

        # 直接塞入 upper（UpperLowerBoundStore 的 upper_level 通常由 len(items) 派生）
        item = item.copy(deep=True)
        item.payload[f'put_to_{self.id}'] = float(self.env.now)
        self.store.items.append(item)

        # invariants
        assert self.upper_level + self.lower_level == self.cfg.total_slots
        assert self.upper_level <= self.store.capacity
        assert self.lower_min <= self.lower_level <= self.lower_max

    def get(self, *, select=None) -> Item:
        """
        Synchronous get.
        Usage: item = rack.get()
        """
        if not self.can_get():
            raise ValueError(f"OuterRack '{self.id}' cannot get now (min-level/break).")

        if not self.store.items:
            raise ValueError(f"OuterRack '{self.id}' store is empty unexpectedly.")

        # 支持选择策略：select(items)->item
        if select is None:
            item = self.store.items.pop(0)
        else:
            chosen = select(self.store.items)
            # 从 list 里移除 chosen
            idx = self.store.items.index(chosen)
            item = self.store.items.pop(idx)

        # invariants
        assert self.upper_level + self.lower_level == self.cfg.total_slots
        assert self.cfg.upper_min <= self.upper_level <= self.store.capacity
        assert self.lower_min <= self.lower_level <= self.lower_max

        return item

    def apply_state(self, params: dict) -> None:
        """
        Apply one-shot state override for OuterRack.

        Only supported:
          {"occupied_slots": N}

        Semantics (OVERRIDE):
          - ALWAYS clear current items then set upper_level to N (clamped).

        Why:
          - OuterRack "slots" are virtual (items index). To support N < current, we must remove items.
        """
        params = params or {}
        if "occupied_slots" not in params or params["occupied_slots"] is None:
            raise ValueError(
                f"OuterRack.apply_state: missing 'occupied_slots' for {self.id}: {params}"
            )

        target = int(params["occupied_slots"])

        # clamp to legal range: [upper_min, capacity]
        upper_min = int(self.cfg.upper_min)
        cap = int(self.store.capacity)

        if target < upper_min:
            target = upper_min
        if target > cap:
            target = cap

        # override: clear + rebuild
        self.store.items.clear()

        t = int(float(self.env.now) * 1000)
        for i in range(target):
            rid = f"{self.id}_occ_{i}_{t}"
            self.store.items.append(
                Item(
                    id=rid,
                    payload={
                        f"put_to_{self.id}": float(self.env.now),
                        "parent_roll": rid,
                        "source": "occupancy_set",
                    },
                )
            )

        self.cal_full(action="occupancy_set_occupied_slots")

    # ---------- debug helper ----------
    def snapshot(self):
        assert self.upper_level + self.lower_level == self.cfg.total_slots
        assert self.cfg.upper_min <= self.upper_level <= self.store.capacity
        assert self.lower_min <= self.lower_level <= self.lower_max

        self.cal_full(action='monitor')
        stall = (
                self.upper_level == self.store.capacity
                or self.lower_level == self.lower_max
        )

        if not self.explode_rows:
            N = 20
            item_ids_head = [it for it in self.store.items[:N]]
            return {
                "upper_level": self.upper_level,
                "lower_level": self.lower_level,
                "total": self.upper_level + self.lower_level,
                "upper_min": self.cfg.upper_min,
                "upper_cap": self.store.capacity,
                "items_head": item_ids_head,
                "stall": stall,
            }

        # ✅ explode to "conveyor-like" rows
        n_slots = int(self.store.capacity)
        items = list(self.store.items)  # 当前 upper items（顺序：pop(0) 从前拿）【:contentReference[oaicite:1]{index=1}】
        size = min(len(items), n_slots)

        rows = []
        for slot_id in range(n_slots):
            if slot_id < size:
                it = items[slot_id]  # ✅ attach items from back to position 0
                rows.append({
                    "slot_id": slot_id,
                    "position": slot_id,
                    "occupied": 1,
                    "item": it.id,
                    "payload": it.payload,
                    # 也可以把 rack 状态注入每一行，方便统一画图
                    "upper_level": self.upper_level,
                    "lower_level": self.lower_level,
                    "total": self.upper_level + self.lower_level,
                    "upper_min": self.cfg.upper_min,
                    "upper_cap": self.store.capacity,
                    "stall": stall,
                })
            else:
                rows.append({
                    "slot_id": slot_id,
                    "position": slot_id,
                    "occupied": 0,
                    "item": None,
                    "payload": None,
                    "upper_level": self.upper_level,
                    "lower_level": self.lower_level,
                    "total": self.upper_level + self.lower_level,
                    "upper_min": self.cfg.upper_min,
                    "upper_cap": self.store.capacity,
                    "stall": stall,
                })

        return rows
