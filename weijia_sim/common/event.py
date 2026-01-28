from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Dict, Optional, Literal, List

from dataclasses import dataclass, field
from typing import Any, Dict, Optional


@dataclass(slots=True)
class Event:
    """
    Base event.

    - `start` matches CSV column name
    - `event_type` is defined by subclasses
    """
    run_id: str
    device_id: str
    start: float

    params: Dict[str, Any] = field(default_factory=dict)
    note: str = ""
    end: Optional[float] = None

    # 由子类固定，不进 __init__
    event_type: str = field(init=False)
from typing import Literal


@dataclass(slots=True)
class BreakEvent(Event):
    event_type: Literal["break"] = field(init=False, default="break")

    def __post_init__(self):
        if self.end is None:
            raise ValueError("BreakEvent requires end")
        if self.end <= self.start:
            raise ValueError("BreakEvent end must be > start")


@dataclass(slots=True)
class RateChangeEvent(Event):
    event_type: Literal["rate_change"] = field(init=False, default="rate_change")

    @property
    def interval(self) -> float:
        if "interval" not in self.params:
            raise ValueError("RateChangeEvent requires params['interval']")
        return float(self.params["interval"])

@dataclass
class OccupancySetEvent:
    """
    One-shot state override event.
    Semantics:
      - At time=start, apply params to device occupancy/state.
      - end is optional and currently unused (kept for CSV compatibility).
    """
    run_id: str
    device_id: str
    start: float
    end: Optional[float] = None
    params: Dict[str, Any] = field(default_factory=dict)
    note: str = ""

# -----------------------------
# Simple EventManager (only 2 dicts)
# -----------------------------
@dataclass
class EventManager:
    """
    Minimal storage:

      break_events[run_id][device_id] = List[BreakEvent]
      rate_change_events[run_id][device_id] = List[RateChangeEvent]
    """
    break_events: Dict[str, Dict[str, List[BreakEvent]]] = field(default_factory=dict)
    rate_change_events: Dict[str, Dict[str, List[RateChangeEvent]]] = field(default_factory=dict)
    # ✅ NEW
    occupancy_set_events: Dict[str, Dict[str, List[OccupancySetEvent]]] = field(default_factory=dict)

    def add_break(self, ev: BreakEvent) -> None:
        self.break_events.setdefault(ev.run_id, {}).setdefault(ev.device_id, []).append(ev)

    def add_rate_change(self, ev: RateChangeEvent) -> None:
        self.rate_change_events.setdefault(ev.run_id, {}).setdefault(ev.device_id, []).append(ev)

    def add_occupancy_set(self, ev: OccupancySetEvent) -> None:
        self.occupancy_set_events.setdefault(ev.run_id, {}).setdefault(ev.device_id, []).append(ev)

    def finalize(self) -> None:
        # sort for determinism
        for rid, m in self.break_events.items():
            for did, lst in m.items():
                lst.sort(key=lambda x: (x.start, x.end))
        for rid, m in self.rate_change_events.items():
            for did, lst in m.items():
                lst.sort(key=lambda x: x.start)

        for run_id, dev_map in self.occupancy_set_events.items():
            for dev_id, lst in dev_map.items():
                lst.sort(key=lambda e: float(e.start))