from __future__ import annotations

from typing import TYPE_CHECKING, Any, Callable, Optional

from simpy.core import BoundClass
from simpy.resources.store import Store, StoreGet


class UpperLowerStoreGet(StoreGet):
    def __init__(
        self,
        resource: "UpperLowerBoundStore",
        select: Optional[Callable[[list], Any]] = None,
    ):
        self.select = select
        super().__init__(resource)


class UpperLowerBoundStore(Store):
    """
    Single Store representing Upper rack with derived Lower level.

    Internal:
      - items: upper items (papers)

    Derived:
      - lower_level = total_slots - upper_level

    Gates:
      - put(): blocked by capacity (= upper_cap)
      - get(): blocked if (upper_level - 1) < upper_min

    This is a *single* Store abstraction.
    """

    if TYPE_CHECKING:
        def get(self, select: Optional[Callable[[list], Any]] = None) -> UpperLowerStoreGet:
            return UpperLowerStoreGet(self, select)
    else:
        get = BoundClass(UpperLowerStoreGet)

    def __init__(
        self,
        env,
        *,
        total_slots: int,
        upper_cap: int,
        upper_min: int,
    ):
        if not (0 <= upper_min <= upper_cap <= total_slots):
            raise ValueError(
                f"Require 0 <= upper_min <= upper_cap <= total_slots, "
                f"got {upper_min}, {upper_cap}, {total_slots}"
            )

        super().__init__(env, capacity=upper_cap)
        self.total_slots = int(total_slots)
        self.upper_min = int(upper_min)

    # ---------- derived levels ----------
    @property
    def upper_level(self) -> int:
        return len(self.items)

    @property
    def lower_level(self) -> int:
        return self.total_slots - self.upper_level

    # ---------- get gate ----------
    def _do_get(self, event: StoreGet):
        # upper min-level gate
        if len(self.items) - 1 < self.upper_min:
            return True  # keep scanning queue (FilterStore style)

        # select-get support
        if isinstance(event, UpperLowerStoreGet) and getattr(event, "select", None) is not None:
            if not self.items:
                return True
            selected = event.select(self.items)
            if selected is not None and selected in self.items:
                self.items.remove(selected)
                event.succeed(selected)
                return True
            return True

        return super()._do_get(event)

    # ---------- helpers ----------
    def snapshot(self, tail_n: int = 8) -> dict:
        return {
            "t": float(self.env.now),
            "upper": self.upper_level,
            "lower": self.lower_level,
            "total": self.upper_level + self.lower_level,
            "upper_min": self.upper_min,
            "upper_cap": self.capacity,
            "upper_items_head": list(self.items[:tail_n]),
        }