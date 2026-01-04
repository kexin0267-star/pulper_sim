from typing import Optional

import simpy

from weijia_sim.common.data_config import BatchPutGetDeviceConfig, Item, batch_size_str
from weijia_sim.sim_factory.break_gate import BreakGate
from weijia_sim.sim_factory.conveyor import Conveyor
from weijia_sim.sim_factory.logger import log
from weijia_sim.sim_factory.put_get_device import PutGetDevice


class BatchPutGetDevice(PutGetDevice):
    def __init__(self, env: simpy.Environment, cfg: BatchPutGetDeviceConfig):
        super().__init__(env=env, id=cfg.id, break_gate=BreakGate(getattr(cfg, "break_windows", []) or []))

        self.capacity = cfg.capacity
        self.store = []
        self.upstream: Conveyor | None = None
        self.downstream: PutGetDevice | None = None
        params = cfg.params or {}
        #self.batch_get:bool = bool(params.get("batch_get", True))
        self.timeout =  bool(params.get("time_out", 1))
        self.explode_rows = bool(params.get("explode_rows", True))

        init_count = params.get("init_count", 0)
        assert init_count <= self.capacity, "init_count cant exceed capacity"
        for i in range(init_count):
            self.put(Item(id=f"{self.id}_init_{i + 1}"))

    def add_upstream(self, upstream: PutGetDevice):
        self.upstream = upstream

    def set_downstream(self, downstream: PutGetDevice):
        self.downstream = downstream

    def can_put(self) -> bool:
        return len(self.store) < self.capacity

    def put(self, item: Item):
        self._put(item)

    def _put(self, item: Item):
        if self.can_put():
            item = item.copy(deep=True)
            item.payload[f'put_to_{self.id}'] = float(self.env.now)
            self.store.append(item)
            log(f"[{self.env.now:0.2f}] {self.id} put | item={item.id}")
            if self.can_get() and self.downstream is not None and self.downstream.can_put():
                self.get()
        else:
            log(f"[{self.env.now:0.2f}] {self.id} cannot put | store full")

    def can_get(self) -> bool:
        return len(self.store) >= self.capacity

    def get(self):
        self.env.process(self._get())

    def _get(self):
        assert self.can_get() and self.downstream is not None and self.downstream.can_put()

        timeout_event = self.env.timeout(self.timeout)
        yield timeout_event
        items_to_push = self.store[:]
        self.store.clear()
        unique_id = f"{self.id}_batch_{int(self.env.now * 1000)}"

        combined_item = Item(id=unique_id, payload={"items": [item for item in items_to_push], "is_batch": True, batch_size_str: len(items_to_push)})
        combined_item.payload[f'put_to_{self.downstream.id}'] = float(self.env.now)
        combined_item.payload['parent_roll'] = unique_id
        self.downstream.put(combined_item)
        self.upstream.poke_push(target=self)  # try to pull more from upstream

    def snapshot(self):
        stall = len(self.store) >= self.capacity

        # ---------- normal (non-exploded) ----------
        if not getattr(self, "explode_rows", False):
            N = 10
            item_ids_head = [it.id for it in self.store[:N]]
            return {
                "id": self.id,
                "store_size": len(self.store),
                "capacity": self.capacity,
                "items_head": item_ids_head,
                "stall": stall,
                "downstream_id": self.downstream.id if self.downstream else None,
            }

        # ---------- explode to "conveyor-like" rows ----------
        n_slots = int(self.capacity)
        items = list(self.store)
        size = min(len(items), n_slots)

        rows = []
        for slot_id in range(n_slots):
            if slot_id < size:
                it = items[slot_id]
                rows.append({
                    "slot_id": slot_id,
                    "position": slot_id,
                    "occupied": 1,
                    "item": it.id,
                    "payload": it.payload,
                    "store_size": len(self.store),
                    "capacity": self.capacity,
                    "stall": stall,
                    "device_id": self.id,
                    "device_type": "BatchPutGetDevice",
                })
            else:
                rows.append({
                    "slot_id": slot_id,
                    "position": slot_id,
                    "occupied": 0,
                    "item": None,
                    "payload": None,
                    "store_size": len(self.store),
                    "capacity": self.capacity,
                    "stall": stall,
                    "device_id": self.id,
                    "device_type": "BatchPutGetDevice",
                })

        return rows

