from __future__ import annotations

from dataclasses import dataclass, field
from typing import Optional, Any, List

import simpy

from weijia_sim.sim_factory.outer_rack import OuterRack
from weijia_sim.sim_factory.logger import log  # 你项目里已有的 logger :contentReference[oaicite:2]{index=2}
from weijia_sim.common.data_config import FolderMachineConfig, Item
from weijia_sim.sim_factory.break_gate import BreakGate

class FolderMachine:
    """
    折叠机：按 interval 往 OuterRack 的 tail 投料（put_to_tail）
    - __init__ 自动 env.process 启动
    - stop() 可以停止
    """

    def __init__(self, env: simpy.Environment, cfg: FolderMachineConfig):
        self.env = env
        self.downstream: OuterRack | None = None
        self.cfg = cfg
        self.id = cfg.id

        self._i = cfg.start_index
        params = cfg.params or {}
        self.allow_change_interval = params.get("allow_change_interval", False)

        self._running = True
        # 列式存储，便于 pandas.DataFrame(self.made_history)
        self.made_history: list[dict] = []

        self._gate = BreakGate(cfg.break_windows)

        self.interval = cfg.interval  # 每隔多少秒投一条纸

        self.interval_change_records: list[dict] = []

        self.record_interval(self.interval)

    def set_downstream(self, target_rack: OuterRack):
        self.downstream = target_rack

    def start_making(self):
        if self.cfg.interval > 0 and self.downstream is not None:
            self.proc = self.env.process(self._run())

    def _wait_until_open(self):
        t = self._gate.next_open_time(self.env.now)
        if t is None:
            return
        yield self.env.timeout(t - self.env.now)


    def is_working(self) -> bool:
        return self._running and self._gate.is_open(self.env.now)

    def record_interval(self, interval: float):
        rec = {
            "time": float(self.env.now),
            "id": self.id,
            "interval": interval
        }
        self.interval_change_records.append(rec)

    def set_interval(self, interval):
        if not self.allow_change_interval:
            return

        self.interval = interval
        self.record_interval(interval)

    def stop(self) -> None:
        self._running = False

    def _make_item(self, i: int) -> Item:
        return Item(
            id=f"p_roll_{i}",
            payload={
                "parent_roll": f"p_roll_{i}",
                "created_at": float(self.env.now),
            }
        )

    def _run(self):
        while self._running:
            if not self._gate.is_open(self.env.now):
                yield self.env.process(self._wait_until_open())
                continue

            yield self.env.timeout(self.interval)
            if not self.is_working():
                # avoid making during break
                continue
            item = self._make_item(self._i)
            if self.downstream is not None and self.downstream.can_put():
                self.downstream.put(item)
                self.record_made(item)
                self._i += 1

                log(f"[{self.env.now:4.1f}] {self.cfg.id} PUT {item} ")
            else:
                continue


    def record_made(self, item: Any) -> None:
        """在产出 item 的那一刻调用，记录 env.now 时间戳。"""
        self.made_history.append({'sim_time': float(self.env.now),
                                  'item_id': item.id,
                                  'payload': item.payload})

    def snapshot(self) -> dict:
        ts = float(self.env.now)

        in_break = (not self._gate.is_open(ts))  # 你已有 BreakGate
        is_working = self.is_working()

        downstream_id = getattr(self.downstream, "id", None)
        downstream_can_put = None
        if self.downstream is not None and hasattr(self.downstream, "can_put"):
            try:
                downstream_can_put = bool(self.downstream.can_put())
            except TypeError:
                # 有些 can_put 需要参数（比如 RotatingRack 的 can_put(slot)），那就不给
                downstream_can_put = None



        # reason
        if not self._running:
            reason = "stop"
        elif in_break:
            reason = "break"
        elif self.downstream is None:
            reason = "no_downstream"
        elif downstream_can_put is False:
            reason = "downstream_full"
        else:
            reason = ""

        return {
            "running": self._running,
            "interval": self.interval,
            "in_break": in_break,
            "is_working": is_working,
            "downstream_id": downstream_id,
            "downstream_can_put": downstream_can_put,
            "next_index": self._i,
            "blocked_reason": reason,
        }
