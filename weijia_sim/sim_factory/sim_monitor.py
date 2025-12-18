from __future__ import annotations

import os
from dataclasses import dataclass, field
from typing import Any, Dict, List, Optional, Protocol, Callable

import pandas as pd
import simpy
from weijia_sim.common.data_config import SimMonitorConfig
from weijia_sim.common.paths import WEIJIA_BASE_DIR

class Snapshotable(Protocol):
    def snapshot(self) -> Dict[str, Any]: ...


@dataclass
class SimMonitor:
    env: simpy.Environment
    cfg: SimMonitorConfig
    log_fn: Callable[[str], None] = print

    targets: Dict[str, Snapshotable] = field(default_factory=dict)
    records: List[Dict[str, Any]] = field(default_factory=list)
    proc: Optional[simpy.Process] = None
    _running: bool = True

    def add_target(self, name: str, obj: Snapshotable) -> None:
        self.targets[name] = obj

    def start(self) -> None:
        if self.proc is None:
            self.proc = self.env.process(self._run())

    def stop(self) -> None:
        self._running = False

    def to_df(self) -> pd.DataFrame:
        """需要 DataFrame 时再构建（更快更省内存/CPU）。"""
        if not self.records:
            return pd.DataFrame()
        return pd.DataFrame(self.records)

    def to_csv(self, filename: Optional[str] = None) -> str:
        """导出到 CSV 文件，返回文件路径。"""
        if filename is None:
            filename = f"{self.cfg.name}_monitor.csv"
        filepath = os.path.join(WEIJIA_BASE_DIR, 'output', filename)
        df = self.to_df()
        df.to_csv(filepath, index=False)
        return str(filepath)

    def _run(self):
        yield self.env.timeout(self.cfg.offset)
        while self._running:

            ts = float(self.env.now)  # ✅ 统一 timestamp

            for name, obj in self.targets.items():
                snap = obj.snapshot()

                if isinstance(snap, list):
                    for row in snap:
                        rec = {
                            "sim_time": ts,
                            "target": name,
                            **row,
                        }
                        self.records.append(rec)
                else:
                    rec = {"sim_time": ts, "target": name, **snap}
                    self.records.append(rec)

                if self.cfg.enable_log:
                    self.log_fn(f"[{ts:6.1f}] {self.cfg.name} {name}: {snap}")
            yield self.env.timeout(self.cfg.interval)