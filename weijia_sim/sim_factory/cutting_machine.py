# weijia_sim/sim_factory/cutting_machine.py

import simpy
from typing import Optional

from weijia_sim.sim_factory.logger import log
from weijia_sim.sim_factory.put_get_device import PutGetDevice
from weijia_sim.sim_factory.break_gate import BreakGate
from weijia_sim.common.data_config import Item, CuttingMachineConfig, zero_tolerance
from weijia_sim.sim_factory.slot import Slot


class CuttingMachine(PutGetDevice):
    """
    Cutting machine (placeholder init-only version).

    Semantics (to be implemented later):
    - put(): receive roll segments
    - internal process cuts at fixed cut_interval
    - get(): output small rolls
    """

    def __init__(self, env: simpy.Environment, cfg: CuttingMachineConfig, holding_slots_count=5):
        super().__init__(
            env=env,
            id=cfg.id,
            break_gate=BreakGate(cfg.break_windows),
        )
        self.cfg = cfg
        self.n = holding_slots_count  # number of internal holding slots
        # upstream / downstream (consistent with Conveyor)
        self.upstream: Optional[PutGetDevice] = None
        self.downstream: Optional[PutGetDevice] = None
        self.slots = [Slot(env, i, i, capacity=1) for i in range(self.n)]
        self.pickup_pos = 0
        self.dt = cfg.cut_interval


    # ---- minimal PutGetDevice API (stub for now) ----
    def can_put(self) -> bool:
        if not self.is_working():
            return False
        return self.slots[self.pickup_pos].is_empty()

    def put(self, item: Item):
        if not self.can_put():
            return False


    def can_get(self) -> bool:
        pass

    def get(self):
        pass

    def _run(self):
        while True:
            yield self.env.timeout(self.dt)
            if not self.is_working():
                log(f'[{self.env.now:0f}] {self.id} BREAK/STOP')
                continue

            if self.can_get() and self.downstream is not None and self.downstream.can_put():
                item = self.get()
                assert item is not None
                self.downstream.put(item)

            self._advance_one_tick()


    # ---------- advance ----------
    def _advance_one_tick(self):
        for i in range(self.n - 2, -1, -1):
            cur = self.slots[i]
            nxt = self.slots[i + 1]

            if cur.has_item() and nxt.is_empty():
                # 同步位移（不推进 sim time）
                it = cur.store.items.pop(0)
                nxt.store.items.append(it)
                # 如果刚进入 discharge_pos：锁存到下一 tick 才能出料/推送
                if (i + 1) == self.discharge_pos:
                    it.payload["entered_discharge_at"] = float(self.env.now)
                    it.payload["ready_at"] = float(self.env.now) + zero_tolerance

        # ---------- snapshot ----------
        log(f'{self.env.now} Cutter {self.id} advance |   {self.snapshot()}')

    def snapshot(self) -> dict:
        return {
            "type": "CuttingMachine",
            "id": self.id,
            "running": self.running,
            "in_break": self.in_break(),
            "is_working": self.is_working(),
            "in_buf": len(self._in_buf),
            "out_buf": len(self._out_buf),
        }
