from __future__ import annotations

from dataclasses import dataclass, field
from typing import Optional, Any, List

import simpy

from weijia_sim.sim_factory.outer_rack import OuterRack
from IndusSim.sim_factory.logger import log  # 你项目里已有的 logger :contentReference[oaicite:2]{index=2}
from weijia_sim.common.data_config import FolderMachineConfig, Item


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
        self._running = True
        # 列式存储，便于 pandas.DataFrame(self.made_history)
        self.made_history: dict[str, list] = {"sim_time": [], "item": []}

    def set_downstream(self, target_rack: OuterRack):
        self.downstream = target_rack

    def start_making(self):
        if self.cfg.interval > 0 and self.downstream is not None:
            self.proc = self.env.process(self._run())

    def stop(self) -> None:
        self._running = False

    def _make_paper(self, i: int) -> Item:
        return Item(
            id=f"paper_roll_{i}",
            payload={
                "created_at": float(self.env.now),
            }
        )

    def _run(self):
        while self._running:
            yield self.env.timeout(self.cfg.interval)

            paper = self._make_paper(self._i)
            yield self.downstream.put(paper)
            self.record_made(paper)
            self._i += 1

            # debug log
            snap = self.downstream.snapshot()
            log(f"[{self.env.now:4.1f}] {self.cfg.id} PUT {paper}, "
                f"upper={snap['upper_level']} lower={snap['lower_level']} total={snap['total']}")


    def record_made(self, item: Any) -> None:
        """在产出 item 的那一刻调用，记录 env.now 时间戳。"""
        self.made_history["sim_time"].append(float(self.env.now))
        self.made_history["item"].append(item)

