from __future__ import annotations

from dataclasses import dataclass
from typing import Optional

import simpy

from weijia_sim.sim_factory.outer_rack import OuterRack
from IndusSim.sim_factory.logger import log  # 你项目里已有的 logger :contentReference[oaicite:2]{index=2}
from weijia_sim.common.data_config import FolderMachineConfig



class FolderMachine:
    """
    折叠机：按 interval 往 OuterRack 的 tail 投料（put_to_tail）
    - __init__ 自动 env.process 启动
    - stop() 可以停止
    """

    def __init__(self, env: simpy.Environment, rack: OuterRack, cfg: FolderMachineConfig):
        self.env = env
        self.rack = rack
        self.cfg = cfg

        self._i = cfg.start_index
        self._running = True

    def start_making(self):
        self.proc = self.env.process(self._run())

    def stop(self) -> None:
        self._running = False

    def _make_paper(self, i: int) -> str:
        return f"paper_in_{i}"

    def _run(self):
        while self._running:
            yield self.env.timeout(self.cfg.interval)

            paper = self._make_paper(self._i)
            yield self.rack.put(paper)
            self._i += 1

            # debug log
            snap = self.rack.snapshot()
            log(f"[{self.env.now:4.1f}] {self.cfg.name} PUT {paper}, upper={snap['upper']} lower={snap['lower']} total={snap['total']}")
