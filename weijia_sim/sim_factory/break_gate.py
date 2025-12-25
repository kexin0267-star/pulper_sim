# weijia_sim/sim_factory/break_gate.py
from __future__ import annotations
from dataclasses import dataclass
from typing import List, Optional

from weijia_sim.common.data_config import BreakWindow

@dataclass
class BreakGate:
    break_windows: List[BreakWindow]

    def is_open(self, now: float) -> bool:
        for w in self.break_windows or []:
            if w["start"] <= now < w["end"]:
                return False
        return True

    def next_open_time(self, now: float) -> Optional[float]:
        """
        如果现在关机，返回本次关机窗口的 end；否则返回 None
        """
        for w in self.break_windows or []:
            if w["start"] <= now < w["end"]:
                return float(w["end"])
        return None

    def set_windows(self, windows: List[BreakWindow]) -> None:
        self.break_windows = windows or []